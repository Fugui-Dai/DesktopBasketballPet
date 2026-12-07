"""Entrypoint for Desktop Basketball Pet (GUI, --restore, --check)."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import shutil
import sys

from desktop_basketball_pet.win32.desktop_icons import DesktopIconManager, enable_per_monitor_dpi_awareness


def get_app_base_dir() -> Path:
    """Resolve workspace/executable directory cleanly in both source and frozen Win64 builds."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def resolve_assets_dir(base_dir: Path) -> Path:
    """Ensure user-editable assets/ exists beside executable, seeding from _MEIPASS if frozen."""
    assets_dir = base_dir / "assets"
    if not assets_dir.exists() and getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = Path(meipass) / "assets"
            if bundled.is_dir():
                try:
                    shutil.copytree(bundled, assets_dir, dirs_exist_ok=True)
                except OSError:
                    pass
    assets_dir.mkdir(parents=True, exist_ok=True)
    return assets_dir


def run_cli_restore(backup_path: Path) -> int:
    manager = DesktopIconManager(backup_path=backup_path)
    restored_visibility = False
    if manager.has_hidden_icons_lock():
        restored_visibility = manager.show_desktop_icons(force=True)
        if restored_visibility:
            print("已恢复桌面图标显示。")
    if not manager.backup_store.load():
        if not restored_visibility:
            print("未找到 icon_backup.json 备份文件，无需复原。")
        return 0
    report = manager.restore_and_verify()
    print(f"复原校验结果：{report.verified}/{report.total_backed_up} 个图标已精确复原。")
    for mm in report.mismatches:
        print(
            f"  [偏差] {mm.name} (#{mm.index}): 期望({mm.expected_x}, {mm.expected_y}) "
            f"实际({mm.actual_x}, {mm.actual_y}) - {mm.reason}"
        )
    return 0 if report.success else 1


def run_cli_check(backup_path: Path) -> int:
    enable_per_monitor_dpi_awareness()
    manager = DesktopIconManager(backup_path=backup_path)
    env = manager.check_environment()
    payload = {
        "listview_hwnd": f"0x{env.listview_hwnd:X}",
        "explorer_pid": env.explorer_pid,
        "auto_arrange_enabled": env.auto_arrange_enabled,
        "snap_to_grid_enabled": env.snap_to_grid_enabled,
        "work_area": asdict(env.work_area),
        "icon_count": env.icon_count,
        "can_move_real_icons": env.can_move_real_icons,
        "has_active_backup": manager.backup_store.has_active_backup(),
        "error": env.error,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if env.error is None else 1


def run_gui(base_dir: Path) -> int:
    # Must be called before QApplication is created so Qt and Win32 coordinates match on Win64.
    enable_per_monitor_dpi_awareness()

    from PySide6.QtWidgets import QApplication
    from desktop_basketball_pet.win32.hotkey_guard import EmergencyRestoreGuard, GlobalHotkeyGuard
    from desktop_basketball_pet.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("DesktopBasketballPet")

    backup_path = base_dir / "icon_backup.json"
    assets_dir = resolve_assets_dir(base_dir)
    manager = DesktopIconManager(backup_path=backup_path)

    hotkey_guard = GlobalHotkeyGuard()
    hotkey_guard.register(app)

    window: MainWindow | None = None

    def _stop_before_restore() -> None:
        if window is not None:
            window.overlay.stop()
            window.bgm_player.stop()

    restore_guard = EmergencyRestoreGuard(icon_manager=manager, before_restore=_stop_before_restore)
    restore_guard.install()

    window = MainWindow(
        icon_manager=manager,
        assets_dir=assets_dir,
        hotkey_guard=hotkey_guard,
        restore_guard=restore_guard,
    )
    window.show()

    try:
        return int(app.exec())
    finally:
        if window is not None:
            try:
                window.close()
            except Exception:
                pass
        hotkey_guard.unregister(app)
        restore_guard.restore_if_active()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="桌面篮球桌宠 - 安全防破坏版 (Win64)")
    parser.add_argument(
        "--restore",
        action="store_true",
        help="无界面紧急复原：从 icon_backup.json 恢复桌面图标并回读校验",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只读预检：输出桌面 SysListView32、自动排列/网格对齐状态，不修改任何图标",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    base_dir = get_app_base_dir()
    backup_path = base_dir / "icon_backup.json"

    if args.restore:
        return run_cli_restore(backup_path)
    if args.check:
        return run_cli_check(backup_path)
    return run_gui(base_dir)


if __name__ == "__main__":
    raise SystemExit(main())
