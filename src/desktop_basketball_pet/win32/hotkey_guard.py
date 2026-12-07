"""Global emergency hotkey and crash/exit restore guards (Win64-safe)."""

from __future__ import annotations

import atexit
from ctypes import wintypes
import signal
import sys
import traceback
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

from desktop_basketball_pet.win32.desktop_icons import (
    DesktopIconManager,
    RestoreReport,
    register_global_hotkey_win32,
    unregister_global_hotkey_win32,
)


WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000

VK_R = 0x52
VK_F9 = 0x78
VK_F10 = 0x79

HOTKEY_CANDIDATES: list[tuple[int, int, str]] = [
    (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_R, "Ctrl+Alt+R"),
    (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_F9, "Ctrl+Shift+F9"),
    (MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, VK_F10, "Alt+Shift+F10"),
]


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    """Captures WM_HOTKEY from Windows message loop on Win32/Win64."""

    def __init__(self, hotkey_id: int, on_trigger: Callable[[], None]):
        super().__init__()
        self._hotkey_id = hotkey_id
        self._on_trigger = on_trigger

    def nativeEventFilter(self, eventType, message):  # noqa: N802 (Qt override)
        if sys.platform != "win32" or message is None:
            return False, 0
        try:
            etype = bytes(eventType)
        except Exception:
            return False, 0
        if etype != b"windows_generic_MSG":
            return False, 0
        try:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and int(msg.wParam) == self._hotkey_id:
                self._on_trigger()
                return True, 0
        except Exception:
            return False, 0
        return False, 0


class GlobalHotkeyGuard(QObject):
    """Registers a global emergency stop/restore hotkey across the desktop."""

    triggered = Signal()

    def __init__(self, hotkey_id: int = 0x424B, parent: QObject | None = None):
        super().__init__(parent)
        self._hotkey_id = hotkey_id
        self._registered = False
        self._label: str | None = None
        self._filter: _WinHotkeyEventFilter | None = None

    @property
    def label(self) -> str:
        return self._label or "未注册"

    @property
    def is_registered(self) -> bool:
        return self._registered

    def register(self, app: QCoreApplication | None = None) -> tuple[bool, str]:
        if sys.platform != "win32":
            return False, "仅 Windows 支持全局热键"
        if self._registered:
            return True, self.label

        for mods, vk, label in HOTKEY_CANDIDATES:
            if register_global_hotkey_win32(self._hotkey_id, mods, vk):
                self._registered = True
                self._label = label
                target_app = app or QCoreApplication.instance()
                if target_app is not None:
                    self._filter = _WinHotkeyEventFilter(self._hotkey_id, self.triggered.emit)
                    target_app.installNativeEventFilter(self._filter)
                return True, label

        return False, "全局热键被其他软件占用（仍可使用窗口【停止】/【一键复原图标】）"

    def unregister(self, app: QCoreApplication | None = None) -> None:
        if self._filter is not None:
            target_app = app or QCoreApplication.instance()
            if target_app is not None:
                try:
                    target_app.removeNativeEventFilter(self._filter)
                except Exception:
                    pass
            self._filter = None
        if sys.platform == "win32" and self._registered:
            try:
                unregister_global_hotkey_win32(self._hotkey_id)
            except Exception:
                pass
        self._registered = False
        self._label = None


class EmergencyRestoreGuard:
    """Ensures active desktop icon backups are restored on exit, signal, or crash."""

    def __init__(
        self,
        icon_manager: DesktopIconManager,
        before_restore: Callable[[], None] | None = None,
    ):
        self.icon_manager = icon_manager
        self.before_restore = before_restore
        self._installed = False
        self._restoring = False
        self._prev_excepthook = sys.excepthook

    def restore_if_active(self) -> RestoreReport | None:
        if self._restoring:
            return None
        self._restoring = True
        try:
            if self.before_restore is not None:
                try:
                    self.before_restore()
                except Exception:
                    pass
            outcome = self.icon_manager.recover_state(force_show=False, clear_on_failure=False)
            return outcome.report
        except Exception:
            return None
        finally:
            self._restoring = False

    def install(self) -> None:
        if self._installed:
            return
        self._installed = True
        atexit.register(self._on_atexit)
        self._prev_excepthook = sys.excepthook
        sys.excepthook = self._on_excepthook

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                prev_handler = signal.getsignal(sig)

                def _handler(signum, frame, _prev=prev_handler):
                    self.restore_if_active()
                    if _prev == signal.SIG_IGN:
                        return
                    if callable(_prev):
                        _prev(signum, frame)
                    else:
                        raise SystemExit(128 + signum)

                signal.signal(sig, _handler)
            except (ValueError, OSError):
                pass

    def _on_atexit(self) -> None:
        self.restore_if_active()

    def _on_excepthook(self, exc_type, exc_value, exc_tb) -> None:
        try:
            self.restore_if_active()
        except Exception:
            traceback.print_exc()
        if self._prev_excepthook is not None:
            self._prev_excepthook(exc_type, exc_value, exc_tb)
