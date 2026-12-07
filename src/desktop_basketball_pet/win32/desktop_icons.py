"""Non-invasive Win32 desktop icon transaction manager.

Safety guarantees:
1. Never kills/restarts explorer.exe, never modifies registry, never touches real files on disk.
2. Reads LVS_AUTOARRANGE and Snap-to-Grid status (read-only) before allowing real-icon motion.
3. Persists atomic JSON snapshots with an 'active' lock so unrestored layouts are never overwritten.
4. Uses minimal process rights (VM_OPERATION | VM_READ | VM_WRITE), SendMessageTimeoutW, and
   guaranteed VirtualFreeEx / CloseHandle cleanup.
5. Uses LVM_SETITEMPOSITION32 with work-area coordinate clamping and mandatory read-back verification.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
from typing import Protocol


# Win32 constants
GWL_STYLE = -16
LVS_AUTOARRANGE = 0x0100

LVM_FIRST = 0x1000
LVM_GETITEMCOUNT = LVM_FIRST + 4
LVM_GETITEMPOSITION = LVM_FIRST + 16
LVM_GETORIGIN = LVM_FIRST + 41
LVM_SETITEMPOSITION32 = LVM_FIRST + 49
LVM_GETEXTENDEDLISTVIEWSTYLE = LVM_FIRST + 55
LVM_GETITEMTEXTW = LVM_FIRST + 115

LVS_EX_SNAPTOGRID = 0x00080000

SMTO_ABORTIFHUNG = 0x0002
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020

MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04

SPI_GETWORKAREA = 0x0030
SW_HIDE = 0
SW_SHOW = 5
SW_SHOWNA = 8

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

HWND_TOPMOST = ctypes.c_void_p(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

SYSTEM_ICON_NAMES = {
    "此电脑",
    "这台电脑",
    "This PC",
    "My Computer",
    "回收站",
    "Recycle Bin",
    "控制面板",
    "Control Panel",
    "网络",
    "Network",
    "文档",
    "Documents",
}


@dataclass(frozen=True)
class DesktopIcon:
    index: int
    name: str
    x: int
    y: int

    @property
    def is_system(self) -> bool:
        return self.name.strip() in SYSTEM_ICON_NAMES


@dataclass(frozen=True)
class WorkArea:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(1, self.right - self.left)

    @property
    def height(self) -> int:
        return max(1, self.bottom - self.top)


@dataclass(frozen=True)
class DesktopEnvStatus:
    listview_hwnd: int
    explorer_pid: int
    auto_arrange_enabled: bool
    snap_to_grid_enabled: bool | None
    work_area: WorkArea
    icon_count: int
    error: str | None = None
    listview_screen_offset: tuple[int, int] = (0, 0)

    @property
    def can_move_real_icons(self) -> bool:
        return (
            self.error is None
            and self.listview_hwnd != 0
            and not self.auto_arrange_enabled
        )

    @property
    def listview_work_area(self) -> WorkArea:
        """Primary work area expressed in SysListView32 coordinates."""
        ox, oy = self.listview_screen_offset
        return WorkArea(
            left=self.work_area.left - ox,
            top=self.work_area.top - oy,
            right=self.work_area.right - ox,
            bottom=self.work_area.bottom - oy,
        )


@dataclass(frozen=True)
class RestoreMismatch:
    name: str
    index: int
    expected_x: int
    expected_y: int
    actual_x: int | None
    actual_y: int | None
    reason: str


@dataclass(frozen=True)
class RestoreReport:
    total_backed_up: int
    matched: int
    verified: int
    mismatches: list[RestoreMismatch]

    @property
    def success(self) -> bool:
        return self.total_backed_up > 0 and self.verified == self.total_backed_up and not self.mismatches


@dataclass(frozen=True)
class RecoveryOutcome:
    """Result summary for unified visibility + active-backup recovery."""

    showed_icons: bool
    restored_backup: bool
    report: RestoreReport | None
    error: str | None = None


class IconBackend(Protocol):
    """Abstraction over Win32 ListView operations to allow safe mocked testing."""

    def get_environment_status(self) -> DesktopEnvStatus: ...
    def list_icons(self) -> list[DesktopIcon]: ...
    def set_icon_position(self, index: int, x: int, y: int) -> bool: ...
    def are_icons_visible(self) -> bool: ...
    def set_icons_visible(self, visible: bool) -> bool: ...


def clamp_point_to_work_area(
    x: int,
    y: int,
    work_area: WorkArea,
    margin_x: int = 24,
    margin_y: int = 24,
    icon_w: int = 72,
    icon_h: int = 72,
) -> tuple[int, int]:
    """Clamp target coordinates strictly inside the visible primary work area."""
    min_x = work_area.left + margin_x
    min_y = work_area.top + margin_y
    max_x = max(min_x, work_area.right - margin_x - icon_w)
    max_y = max(min_y, work_area.bottom - margin_y - icon_h)
    return max(min_x, min(int(round(x)), max_x)), max(min_y, min(int(round(y)), max_y))


def match_backup_icons_to_current(
    backup_icons: list[DesktopIcon],
    current_icons: list[DesktopIcon],
) -> list[tuple[DesktopIcon, DesktopIcon | None]]:
    """Match backed-up icons to current desktop icons by (name, index), unique name, then index."""
    by_exact = {(ic.name, ic.index): ic for ic in current_icons}
    by_name: dict[str, list[DesktopIcon]] = {}
    for ic in current_icons:
        by_name.setdefault(ic.name, []).append(ic)
    by_index = {ic.index: ic for ic in current_icons}

    used_current_indices: set[int] = set()
    pairs: list[tuple[DesktopIcon, DesktopIcon | None]] = []

    # Pass 1: exact (name, index)
    preliminary: dict[int, DesktopIcon | None] = {}
    for b_idx, b in enumerate(backup_icons):
        hit = by_exact.get((b.name, b.index))
        if hit is not None and hit.index not in used_current_indices:
            preliminary[b_idx] = hit
            used_current_indices.add(hit.index)

    # Pass 2: match by name (first unused item with identical name)
    for b_idx, b in enumerate(backup_icons):
        if b_idx in preliminary:
            continue
        candidates = [c for c in by_name.get(b.name, []) if c.index not in used_current_indices]
        if candidates:
            preliminary[b_idx] = candidates[0]
            used_current_indices.add(candidates[0].index)

    # Pass 3: index fallback (only if name wasn't found anywhere)
    for b_idx, b in enumerate(backup_icons):
        if b_idx in preliminary:
            continue
        hit = by_index.get(b.index)
        if hit is not None and hit.index not in used_current_indices:
            preliminary[b_idx] = hit
            used_current_indices.add(hit.index)
        else:
            preliminary[b_idx] = None

    for b_idx, b in enumerate(backup_icons):
        pairs.append((b, preliminary[b_idx]))
    return pairs


class BackupStore:
    """Atomic, overwrite-protected JSON store for desktop icon coordinates."""

    def __init__(self, backup_path: Path):
        self.backup_path = Path(backup_path)

    def load(self) -> dict | None:
        if not self.backup_path.exists():
            return None
        try:
            data = json.loads(self.backup_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def has_active_backup(self) -> bool:
        data = self.load()
        return bool(data and data.get("status") == "active" and data.get("icons"))

    def load_icons(self) -> list[DesktopIcon]:
        data = self.load()
        if not data:
            return []
        icons: list[DesktopIcon] = []
        for item in data.get("icons", []):
            try:
                icons.append(
                    DesktopIcon(
                        index=int(item["index"]),
                        name=str(item["name"]),
                        x=int(item["x"]),
                        y=int(item["y"]),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        return icons

    def save_active_snapshot(
        self,
        icons: list[DesktopIcon],
        work_area: WorkArea,
        force: bool = False,
    ) -> None:
        if not icons:
            raise ValueError("Cannot save an empty desktop icon snapshot.")
        if self.has_active_backup() and not force:
            raise RuntimeError(
                "检测到上次尚未复原的图标备份（icon_backup.json 处于 active 状态）。"
                "为防止覆盖原始坐标，请先执行“一键复原图标”。"
            )
        payload = {
            "version": 1,
            "status": "active",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "work_area": asdict(work_area),
            "icons": [asdict(ic) for ic in icons],
        }
        self._atomic_write(payload)

    def mark_restored(self, report: RestoreReport) -> None:
        data = self.load()
        if not data:
            return
        if report.success:
            data["status"] = "restored"
        elif data.get("status") not in ("restored", "cleared_by_user"):
            data["status"] = "active"
        data["last_restore_at"] = datetime.now(timezone.utc).isoformat()
        data["last_restore_verified"] = f"{report.verified}/{report.total_backed_up}"
        self._atomic_write(data)

    def clear_active_flag(self) -> None:
        """Explicit user override to mark an active backup as manually cleared."""
        data = self.load()
        if not data:
            return
        data["status"] = "cleared_by_user"
        data["cleared_at"] = datetime.now(timezone.utc).isoformat()
        self._atomic_write(data)

    def _atomic_write(self, payload: dict) -> None:
        self.backup_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.backup_path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.backup_path)


if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    LRESULT = ctypes.c_ssize_t
    WPARAM = ctypes.c_size_t
    LPARAM = ctypes.c_ssize_t
    SIZE_T = ctypes.c_size_t
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, LPARAM)

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    class LVITEMW(ctypes.Structure):
        _fields_ = [
            ("mask", wintypes.UINT),
            ("iItem", ctypes.c_int),
            ("iSubItem", ctypes.c_int),
            ("state", wintypes.UINT),
            ("stateMask", wintypes.UINT),
            ("pszText", ctypes.c_void_p),
            ("cchTextMax", ctypes.c_int),
            ("iImage", ctypes.c_int),
            ("lParam", LPARAM),
            ("iIndent", ctypes.c_int),
            ("iGroupId", ctypes.c_int),
            ("cColumns", wintypes.UINT),
            ("puColumns", ctypes.c_void_p),
            ("piColFmt", ctypes.c_void_p),
            ("iGroup", ctypes.c_int),
        ]

    # Configure exact 64-bit safe argtypes/restypes
    _user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowW.restype = wintypes.HWND

    _user32.FindWindowExW.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
    ]
    _user32.FindWindowExW.restype = wintypes.HWND

    _user32.EnumWindows.argtypes = [WNDENUMPROC, LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL

    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.restype = ctypes.c_int

    _user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(POINT)]
    _user32.ClientToScreen.restype = wintypes.BOOL

    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = ctypes.c_long

    _user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    _user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        WPARAM,
        LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    _user32.SendMessageTimeoutW.restype = LRESULT

    _user32.SystemParametersInfoW.argtypes = [
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    _user32.SystemParametersInfoW.restype = wintypes.BOOL

    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL

    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wintypes.BOOL

    _user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindowAsync.restype = wintypes.BOOL

    _user32.GetParent.argtypes = [wintypes.HWND]
    _user32.GetParent.restype = wintypes.HWND

    _user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT), wintypes.BOOL]
    _user32.InvalidateRect.restype = wintypes.BOOL

    _user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    _user32.RegisterHotKey.restype = wintypes.BOOL

    _user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.UnregisterHotKey.restype = wintypes.BOOL

    _long_ptr_type = ctypes.c_ssize_t
    _get_window_long_ptr = getattr(_user32, "GetWindowLongPtrW", None) or _user32.GetWindowLongW
    _set_window_long_ptr = getattr(_user32, "SetWindowLongPtrW", None) or _user32.SetWindowLongW
    _get_window_long_ptr.argtypes = [wintypes.HWND, ctypes.c_int]
    _get_window_long_ptr.restype = _long_ptr_type
    _set_window_long_ptr.argtypes = [wintypes.HWND, ctypes.c_int, _long_ptr_type]
    _set_window_long_ptr.restype = _long_ptr_type

    _user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _user32.SetWindowPos.restype = wintypes.BOOL

    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE

    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _kernel32.VirtualAllocEx.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        SIZE_T,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    _kernel32.VirtualAllocEx.restype = ctypes.c_void_p

    _kernel32.VirtualFreeEx.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        SIZE_T,
        wintypes.DWORD,
    ]
    _kernel32.VirtualFreeEx.restype = wintypes.BOOL

    _kernel32.ReadProcessMemory.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        ctypes.c_void_p,
        SIZE_T,
        ctypes.POINTER(SIZE_T),
    ]
    _kernel32.ReadProcessMemory.restype = wintypes.BOOL

    _kernel32.WriteProcessMemory.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        ctypes.c_void_p,
        SIZE_T,
        ctypes.POINTER(SIZE_T),
    ]
    _kernel32.WriteProcessMemory.restype = wintypes.BOOL


def enable_per_monitor_dpi_awareness() -> None:
    """Enable Per-Monitor V2 DPI awareness so overlay and Win32 pixels align."""
    if sys.platform != "win32":
        return
    try:
        fn = getattr(_user32, "SetProcessDpiAwarenessContext", None)
        if fn is not None:
            fn.argtypes = [ctypes.c_void_p]
            fn.restype = wintypes.BOOL
            # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
            if fn(ctypes.c_void_p(-4)):
                return
    except Exception:
        pass
    try:
        _user32.SetProcessDPIAware()
    except Exception:
        pass


def register_global_hotkey_win32(hotkey_id: int, modifiers: int, vk: int) -> bool:
    """Register a system-wide hotkey on Win32 using cached user32 bindings."""
    if sys.platform != "win32":
        return False
    return bool(_user32.RegisterHotKey(None, hotkey_id, modifiers, vk))


def unregister_global_hotkey_win32(hotkey_id: int) -> bool:
    """Unregister a previously registered system-wide hotkey on Win32."""
    if sys.platform != "win32":
        return False
    return bool(_user32.UnregisterHotKey(None, hotkey_id))


def apply_click_through_window_style(hwnd: int) -> None:
    """Apply layered, click-through, non-activating topmost Win32 window styles once-bound."""
    if sys.platform != "win32" or not hwnd:
        return
    ex_style = int(_get_window_long_ptr(hwnd, GWL_EXSTYLE))
    ex_style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    _set_window_long_ptr(hwnd, GWL_EXSTYLE, ex_style)
    _user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


def get_primary_work_area() -> WorkArea:
    if sys.platform != "win32":
        return WorkArea(0, 0, 1920, 1040)
    rect = RECT()
    ok = _user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
    if not ok:
        return WorkArea(0, 0, 1920, 1040)
    return WorkArea(rect.left, rect.top, rect.right, rect.bottom)


def _read_snap_to_grid_readonly(listview_hwnd: int = 0) -> bool | None:
    """Read-only check of Windows Explorer desktop Snap-to-Grid flag (never writes)."""
    if sys.platform != "win32":
        return None
    if listview_hwnd:
        ok, ex_style = _send_msg_timeout(listview_hwnd, LVM_GETEXTENDEDLISTVIEWSTYLE, 0, 0)
        if ok:
            return bool(ex_style & LVS_EX_SNAPTOGRID)
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\Shell\Bags\1\Desktop"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
            fflags, _ = winreg.QueryValueEx(key, "FFlags")
            # FWF_SNAPTOGRID = 0x00080000 in Explorer FOLDERFLAGS
            return bool(int(fflags) & 0x00080000)
    except OSError:
        return None


def _get_window_class(hwnd: int) -> str:
    if sys.platform != "win32" or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(64)
    n = _user32.GetClassNameW(hwnd, buf, 64)
    return buf.value if n > 0 else ""


def find_desktop_listview() -> int:
    """Locate desktop SysListView32 under Progman or WorkerW (read-only)."""
    if sys.platform != "win32":
        return 0
    progman = _user32.FindWindowW("Progman", None)
    if progman:
        def_view = _user32.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
        if def_view:
            listview = _user32.FindWindowExW(def_view, None, "SysListView32", None)
            if listview:
                return int(listview)
        # Windows 11 24H2 may host SHELLDLL_DefView under a WorkerW child of Progman
        child_worker = _user32.FindWindowExW(progman, None, "WorkerW", None)
        while child_worker:
            def_view = _user32.FindWindowExW(child_worker, None, "SHELLDLL_DefView", None)
            if def_view:
                listview = _user32.FindWindowExW(def_view, None, "SysListView32", None)
                if listview:
                    return int(listview)
            child_worker = _user32.FindWindowExW(progman, child_worker, "WorkerW", None)

    found_hwnd = 0

    @WNDENUMPROC
    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        nonlocal found_hwnd
        cls = _get_window_class(hwnd)
        if cls not in ("WorkerW", "Progman"):
            return True
        def_view = _user32.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None)
        if def_view:
            listview = _user32.FindWindowExW(def_view, None, "SysListView32", None)
            if listview:
                found_hwnd = int(listview)
                return False
        return True

    _user32.EnumWindows(_enum_cb, 0)
    return found_hwnd


def _send_msg_timeout(hwnd: int, msg: int, wparam: int, lparam: int, timeout_ms: int = 500) -> tuple[bool, int]:
    result = ctypes.c_size_t(0)
    ok = _user32.SendMessageTimeoutW(
        hwnd,
        msg,
        WPARAM(wparam),
        LPARAM(lparam),
        SMTO_ABORTIFHUNG,
        timeout_ms,
        ctypes.byref(result),
    )
    return bool(ok), int(result.value)


class _RemoteListViewSession:
    """Manages minimal-privilege remote memory in explorer.exe with guaranteed cleanup."""

    BUFFER_BYTES = 4096

    def __init__(self, listview_hwnd: int):
        self.listview_hwnd = listview_hwnd
        self.pid = 0
        self.h_process = None
        self.remote_buf = None

    def __enter__(self) -> "_RemoteListViewSession":
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(self.listview_hwnd, ctypes.byref(pid))
        self.pid = int(pid.value)
        if self.pid == 0:
            raise OSError("无法获取桌面控件所属进程 PID。")

        access = PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE
        self.h_process = _kernel32.OpenProcess(access, False, self.pid)
        if not self.h_process:
            err = ctypes.get_last_error()
            raise OSError(f"打开 explorer.exe 进程失败（错误码 {err}），请确认未以更高权限隔离运行。")

        self.remote_buf = _kernel32.VirtualAllocEx(
            self.h_process,
            None,
            self.BUFFER_BYTES,
            MEM_COMMIT | MEM_RESERVE,
            PAGE_READWRITE,
        )
        if not self.remote_buf:
            err = ctypes.get_last_error()
            _kernel32.CloseHandle(self.h_process)
            self.h_process = None
            raise OSError(f"VirtualAllocEx 分配失败（错误码 {err}）。")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.h_process and self.remote_buf:
            _kernel32.VirtualFreeEx(self.h_process, self.remote_buf, 0, MEM_RELEASE)
            self.remote_buf = None
        if self.h_process:
            _kernel32.CloseHandle(self.h_process)
            self.h_process = None

    def read_point(self, index: int) -> tuple[int, int]:
        assert self.remote_buf is not None and self.h_process is not None
        ok, ret = _send_msg_timeout(
            self.listview_hwnd, LVM_GETITEMPOSITION, index, int(self.remote_buf)
        )
        if not ok or ret == 0:
            raise OSError(f"读取第 {index} 个桌面图标坐标失败。")
        pt = POINT()
        bytes_read = SIZE_T(0)
        if not _kernel32.ReadProcessMemory(
            self.h_process,
            self.remote_buf,
            ctypes.byref(pt),
            ctypes.sizeof(pt),
            ctypes.byref(bytes_read),
        ):
            raise OSError(f"ReadProcessMemory 读取图标坐标失败（index={index}）。")
        return int(pt.x), int(pt.y)

    def write_point32(self, index: int, x: int, y: int) -> bool:
        assert self.remote_buf is not None and self.h_process is not None
        pt = POINT(int(x), int(y))
        bytes_written = SIZE_T(0)
        if not _kernel32.WriteProcessMemory(
            self.h_process,
            self.remote_buf,
            ctypes.byref(pt),
            ctypes.sizeof(pt),
            ctypes.byref(bytes_written),
        ):
            return False
        ok, _ = _send_msg_timeout(
            self.listview_hwnd, LVM_SETITEMPOSITION32, index, int(self.remote_buf)
        )
        # LVM_SETITEMPOSITION32 has no defined return value in Win32 (often returns 0)
        return bool(ok)

    def read_origin(self) -> tuple[int, int]:
        assert self.remote_buf is not None and self.h_process is not None
        ok, ret = _send_msg_timeout(
            self.listview_hwnd, LVM_GETORIGIN, 0, int(self.remote_buf)
        )
        if not ok or ret == 0:
            return 0, 0
        pt = POINT()
        bytes_read = SIZE_T(0)
        if not _kernel32.ReadProcessMemory(
            self.h_process,
            self.remote_buf,
            ctypes.byref(pt),
            ctypes.sizeof(pt),
            ctypes.byref(bytes_read),
        ):
            return 0, 0
        return int(pt.x), int(pt.y)

    def read_item_text(self, index: int, max_chars: int = 260) -> str:
        assert self.remote_buf is not None and self.h_process is not None
        lvitem_size = ctypes.sizeof(LVITEMW)
        text_offset = lvitem_size + 16
        remote_text_ptr = int(self.remote_buf) + text_offset

        lvitem = LVITEMW()
        lvitem.mask = 0x0001  # LVIF_TEXT
        lvitem.iItem = index
        lvitem.iSubItem = 0
        lvitem.pszText = remote_text_ptr
        lvitem.cchTextMax = max_chars

        bytes_written = SIZE_T(0)
        if not _kernel32.WriteProcessMemory(
            self.h_process,
            self.remote_buf,
            ctypes.byref(lvitem),
            lvitem_size,
            ctypes.byref(bytes_written),
        ):
            return f"Icon#{index}"

        # Clear text buffer before reading
        zero_buf = (ctypes.c_wchar * max_chars)()
        _kernel32.WriteProcessMemory(
            self.h_process,
            ctypes.c_void_p(remote_text_ptr),
            ctypes.byref(zero_buf),
            ctypes.sizeof(zero_buf),
            ctypes.byref(bytes_written),
        )

        ok, _ = _send_msg_timeout(
            self.listview_hwnd, LVM_GETITEMTEXTW, index, int(self.remote_buf)
        )
        if not ok:
            return f"Icon#{index}"

        local_buf = ctypes.create_unicode_buffer(max_chars)
        bytes_read = SIZE_T(0)
        if not _kernel32.ReadProcessMemory(
            self.h_process,
            ctypes.c_void_p(remote_text_ptr),
            local_buf,
            max_chars * ctypes.sizeof(ctypes.c_wchar),
            ctypes.byref(bytes_read),
        ):
            return f"Icon#{index}"
        return local_buf.value or f"Icon#{index}"


class Win32DesktopBackend:
    """Real Windows desktop SysListView32 backend."""

    def get_environment_status(self) -> DesktopEnvStatus:
        work_area = get_primary_work_area()
        if sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) != 8:
            return DesktopEnvStatus(
                listview_hwnd=0,
                explorer_pid=0,
                auto_arrange_enabled=False,
                snap_to_grid_enabled=None,
                work_area=work_area,
                icon_count=0,
                error="当前为 32 位 Python 进程，请使用 64 位 (Win64) Python 以安全操作 64 位 explorer.exe。",
            )
        hwnd = find_desktop_listview()
        snap_to_grid = _read_snap_to_grid_readonly(hwnd)
        if not hwnd:
            return DesktopEnvStatus(
                listview_hwnd=0,
                explorer_pid=0,
                auto_arrange_enabled=False,
                snap_to_grid_enabled=snap_to_grid,
                work_area=work_area,
                icon_count=0,
                error="未找到 Windows 桌面 SysListView32 控件（可能处于锁屏、无桌面或特殊桌面管理模式）。",
            )

        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        style = _user32.GetWindowLongW(hwnd, GWL_STYLE)
        auto_arrange = bool(style & LVS_AUTOARRANGE)
        ok, count = _send_msg_timeout(hwnd, LVM_GETITEMCOUNT, 0, 0)

        client_pt = POINT(0, 0)
        client_x, client_y = 0, 0
        if _user32.ClientToScreen(hwnd, ctypes.byref(client_pt)):
            client_x, client_y = int(client_pt.x), int(client_pt.y)
        scroll_x, scroll_y = 0, 0
        if ok:
            try:
                with _RemoteListViewSession(hwnd) as sess:
                    scroll_x, scroll_y = sess.read_origin()
            except OSError:
                pass

        return DesktopEnvStatus(
            listview_hwnd=hwnd,
            explorer_pid=int(pid.value),
            auto_arrange_enabled=auto_arrange,
            snap_to_grid_enabled=snap_to_grid,
            work_area=work_area,
            icon_count=count if ok else 0,
            error=None if ok else "桌面 ListView 响应超时。",
            listview_screen_offset=(client_x - scroll_x, client_y - scroll_y),
        )

    def list_icons(self) -> list[DesktopIcon]:
        hwnd = find_desktop_listview()
        if not hwnd:
            raise OSError("未找到桌面图标控件。")
        ok, count = _send_msg_timeout(hwnd, LVM_GETITEMCOUNT, 0, 0)
        if not ok:
            raise OSError("读取桌面图标数量超时。")
        icons: list[DesktopIcon] = []
        with _RemoteListViewSession(hwnd) as sess:
            for i in range(count):
                x, y = sess.read_point(i)
                name = sess.read_item_text(i)
                icons.append(DesktopIcon(index=i, name=name, x=x, y=y))
        return icons

    def set_icon_position(self, index: int, x: int, y: int) -> bool:
        hwnd = find_desktop_listview()
        if not hwnd:
            return False
        with _RemoteListViewSession(hwnd) as sess:
            return sess.write_point32(index, x, y)

    def are_icons_visible(self) -> bool:
        if sys.platform != "win32":
            return True
        hwnd = find_desktop_listview()
        if not hwnd:
            return False
        return bool(_user32.IsWindowVisible(hwnd))

    def set_icons_visible(self, visible: bool) -> bool:
        """Temporarily show/hide the desktop SysListView32 window without touching registry or files."""
        if sys.platform != "win32":
            return False
        hwnd = find_desktop_listview()
        if not hwnd:
            return False
        cmd = SW_SHOWNA if visible else SW_HIDE
        _user32.ShowWindow(hwnd, cmd)
        posted = True
        if bool(_user32.IsWindowVisible(hwnd)) != visible:
            posted = bool(_user32.ShowWindowAsync(hwnd, cmd))
        if visible:
            _user32.InvalidateRect(hwnd, None, True)
        else:
            parent = _user32.GetParent(hwnd)
            if parent:
                _user32.InvalidateRect(parent, None, True)
        return bool(_user32.IsWindowVisible(hwnd)) == visible or posted


class DesktopIconManager:
    """High-level transactional coordinator for safe icon movement and verified restore."""

    def __init__(self, backup_path: Path, backend: IconBackend | None = None):
        self.backup_store = BackupStore(backup_path)
        self.backend: IconBackend = backend or Win32DesktopBackend()
        self._active_work_area: WorkArea | None = None
        self._session: _RemoteListViewSession | None = None
        self._icons_hidden_by_us = False
        self._visibility_lock_path = self.backup_store.backup_path.with_name("icon_visibility.lock")

    def has_hidden_icons_lock(self) -> bool:
        return self._icons_hidden_by_us or self._visibility_lock_path.exists()

    def hide_desktop_icons(self) -> bool:
        """Hide real desktop icons non-destructively only if they are currently visible."""
        if self._icons_hidden_by_us:
            return True
        try:
            if not self.backend.are_icons_visible():
                return False
            ok = self.backend.set_icons_visible(False)
        except Exception:
            return False
        if ok:
            self._icons_hidden_by_us = True
            try:
                self._visibility_lock_path.parent.mkdir(parents=True, exist_ok=True)
                self._visibility_lock_path.write_text("hidden", encoding="utf-8")
            except OSError:
                pass
        return ok

    def show_desktop_icons(self, force: bool = False) -> bool:
        """Restore visibility of desktop icons if hidden by this app (or when forced)."""
        if not force and not self.has_hidden_icons_lock():
            return False
        ok = False
        already_visible = False
        try:
            ok = self.backend.set_icons_visible(True)
            if not ok:
                already_visible = self.backend.are_icons_visible()
        except Exception:
            ok = False
        if ok or already_visible or not self.has_hidden_icons_lock():
            self._icons_hidden_by_us = False
            try:
                self._visibility_lock_path.unlink(missing_ok=True)
            except OSError:
                pass
        return ok or already_visible

    def check_environment(self) -> DesktopEnvStatus:
        return self.backend.get_environment_status()

    def list_icons(self) -> list[DesktopIcon]:
        return self.backend.list_icons()

    def begin_transaction(self) -> tuple[DesktopEnvStatus, list[DesktopIcon]]:
        env = self.check_environment()
        if env.error:
            raise RuntimeError(env.error)
        if env.auto_arrange_enabled:
            raise RuntimeError(
                "检测到 Windows 桌面已开启“自动排列图标”。\n"
                "为防止打乱您的全部桌面图标，请先在桌面空白处右键 -> 查看 -> 取消勾选“自动排列图标”，再重试。"
            )
        if self.backup_store.has_active_backup():
            raise RuntimeError(
                "检测到存在未复原的备份记录（icon_backup.json）。\n"
                "为防止覆盖原始坐标，请先点击【一键复原图标】。"
            )
        icons = self.backend.list_icons()
        if not icons:
            raise RuntimeError("桌面上没有任何可操作的图标。")
        self.backup_store.save_active_snapshot(icons, env.work_area)
        self._active_work_area = env.listview_work_area
        return env, icons

    def open_fast_session(self) -> None:
        """Keep a single remote memory session open during animation to avoid per-frame OpenProcess."""
        if isinstance(self.backend, Win32DesktopBackend) and self._session is None:
            hwnd = find_desktop_listview()
            if hwnd:
                sess = _RemoteListViewSession(hwnd)
                sess.__enter__()
                self._session = sess

    def close_fast_session(self) -> None:
        if self._session is not None:
            try:
                self._session.__exit__(None, None, None)
            finally:
                self._session = None

    def move_icon_clamped(
        self,
        index: int,
        x: int,
        y: int,
        work_area: WorkArea | None = None,
    ) -> tuple[int, int]:
        area = work_area or self._active_work_area or get_primary_work_area()
        cx, cy = clamp_point_to_work_area(x, y, area)
        if self._session is not None:
            self._session.write_point32(index, cx, cy)
        else:
            self.backend.set_icon_position(index, cx, cy)
        return cx, cy

    def restore_and_verify(self, tolerance_px: int = 1) -> RestoreReport:
        self.close_fast_session()
        backup_icons = self.backup_store.load_icons()
        if not backup_icons:
            return RestoreReport(total_backed_up=0, matched=0, verified=0, mismatches=[])

        current_before = self.backend.list_icons()
        pairs = match_backup_icons_to_current(backup_icons, current_before)

        matched_count = 0
        unmatched: list[RestoreMismatch] = []
        target_map: list[tuple[DesktopIcon, DesktopIcon]] = []

        for orig, cur in pairs:
            if cur is None:
                unmatched.append(
                    RestoreMismatch(
                        name=orig.name,
                        index=orig.index,
                        expected_x=orig.x,
                        expected_y=orig.y,
                        actual_x=None,
                        actual_y=None,
                        reason="桌面上未找到对应图标（可能已被删除或重命名）",
                    )
                )
            else:
                matched_count += 1
                target_map.append((orig, cur))

        to_move = [(orig, cur) for orig, cur in target_map if (cur.x, cur.y) != (orig.x, orig.y)]
        if to_move:
            try:
                self.open_fast_session()
                for orig, cur in to_move:
                    if self._session is not None:
                        self._session.write_point32(cur.index, orig.x, orig.y)
                    else:
                        self.backend.set_icon_position(cur.index, orig.x, orig.y)
            finally:
                self.close_fast_session()

        # Read-back verification
        current_after = {ic.index: ic for ic in self.backend.list_icons()}
        verified_count = 0
        mismatches = list(unmatched)
        drift_reason: str | None = None

        for orig, cur in target_map:
            after = current_after.get(cur.index)
            if after is None:
                mismatches.append(
                    RestoreMismatch(
                        name=orig.name,
                        index=cur.index,
                        expected_x=orig.x,
                        expected_y=orig.y,
                        actual_x=None,
                        actual_y=None,
                        reason="复原后回读不到该图标",
                    )
                )
                continue
            if abs(after.x - orig.x) <= tolerance_px and abs(after.y - orig.y) <= tolerance_px:
                verified_count += 1
            else:
                if drift_reason is None:
                    try:
                        env_after = self.backend.get_environment_status()
                        if env_after.auto_arrange_enabled:
                            drift_reason = "坐标回读存在偏差（检测到“自动排列图标”被开启）"
                        elif env_after.snap_to_grid_enabled:
                            drift_reason = "坐标回读存在偏差（受“将图标与网格对齐”影响）"
                        else:
                            drift_reason = "坐标回读存在偏差（可能受系统网格对齐或外部操作影响）"
                    except Exception:
                        drift_reason = "坐标回读存在偏差（可能受“将图标与网格对齐”影响）"
                mismatches.append(
                    RestoreMismatch(
                        name=orig.name,
                        index=cur.index,
                        expected_x=orig.x,
                        expected_y=orig.y,
                        actual_x=after.x,
                        actual_y=after.y,
                        reason=drift_reason,
                    )
                )

        report = RestoreReport(
            total_backed_up=len(backup_icons),
            matched=matched_count,
            verified=verified_count,
            mismatches=mismatches,
        )
        self.backup_store.mark_restored(report)
        return report

    def recover_state(
        self,
        *,
        force_show: bool = True,
        clear_on_failure: bool = False,
    ) -> RecoveryOutcome:
        """Unhide desktop icons if locked/forced and restore any active backup snapshot."""
        showed = False
        if force_show or self.has_hidden_icons_lock():
            try:
                showed = self.show_desktop_icons(force=force_show)
            except Exception:
                showed = False

        if not self.backup_store.has_active_backup():
            return RecoveryOutcome(showed_icons=showed, restored_backup=False, report=None)

        try:
            report = self.restore_and_verify()
            if clear_on_failure and not report.success:
                self.backup_store.clear_active_flag()
            return RecoveryOutcome(showed_icons=showed, restored_backup=True, report=report)
        except Exception as exc:
            if clear_on_failure:
                self.backup_store.clear_active_flag()
            return RecoveryOutcome(
                showed_icons=showed,
                restored_backup=False,
                report=None,
                error=str(exc),
            )
