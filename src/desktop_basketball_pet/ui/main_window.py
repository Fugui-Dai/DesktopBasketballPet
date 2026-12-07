"""Compact PySide6 control window for Desktop Basketball Pet."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from desktop_basketball_pet.core.assets import (
    AssetBundle,
    discover_assets,
    extract_desktop_icon_pixmap,
    extract_desktop_icon_qicons,
    find_matching_icon_index,
    list_desktop_folder_names,
    make_virtual_basketball_pixmap,
    pixmap_from_qicon,
)
from desktop_basketball_pet.core.audio import BgmPlayer
from desktop_basketball_pet.win32.desktop_icons import (
    DesktopIcon,
    DesktopIconManager,
    WorkArea,
    get_primary_work_area,
)
from desktop_basketball_pet.win32.hotkey_guard import EmergencyRestoreGuard, GlobalHotkeyGuard
from desktop_basketball_pet.ui.overlay import DesktopOverlayPet


class MainWindow(QMainWindow):
    """Compact control window: pure visual desktop-icon basketball animation + 1-click restore."""

    def __init__(
        self,
        icon_manager: DesktopIconManager,
        assets_dir: Path,
        hotkey_guard: GlobalHotkeyGuard | None = None,
        restore_guard: EmergencyRestoreGuard | None = None,
    ):
        super().__init__()
        self.icon_manager = icon_manager
        self.assets_dir = Path(assets_dir)
        self.hotkey_guard = hotkey_guard
        self.restore_guard = restore_guard

        self.assets: AssetBundle = discover_assets(self.assets_dir)
        self.bgm_player = BgmPlayer(self)
        self.overlay = DesktopOverlayPet(icon_manager=self.icon_manager, assets=self.assets, fps=35)
        self.overlay.error_occurred.connect(self._on_overlay_error)

        self._desktop_icons: list[DesktopIcon] = []
        self._icon_qicons: dict[str, QIcon] = {}
        self._has_real_coords = False
        self._work_area: WorkArea = WorkArea(0, 0, 1920, 1040)
        self._screen_offset: tuple[int, int] = (0, 0)
        self._is_running = False

        self.setWindowTitle("桌面篮球桌宠")
        self.setMinimumSize(360, 260)
        self.resize(390, 285)
        self._build_ui()
        self._apply_styles()

        if self.hotkey_guard is not None:
            self.hotkey_guard.triggered.connect(self.emergency_stop_and_restore)

        self.refresh_assets()
        self.refresh_icons()
        self._auto_heal_legacy_backup()

    def _build_ui(self) -> None:
        root = QWidget(self)
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setSpacing(10)
        layout.setContentsMargins(14, 14, 14, 12)

        # Header
        header_row = QHBoxLayout()
        title_label = QLabel("桌面图标蔡徐坤")
        title_font = QFont()
        title_font.setPointSize(12)
        title_font.setBold(True)
        title_label.setFont(title_font)
        header_row.addWidget(title_label)
        header_row.addStretch(1)
        hotkey_text = self.hotkey_guard.label if self.hotkey_guard is not None else "Ctrl+Alt+R"
        self.lbl_hotkey_badge = QLabel(f"急停：{hotkey_text}")
        self.lbl_hotkey_badge.setObjectName("Badge")
        header_row.addWidget(self.lbl_hotkey_badge)
        layout.addLayout(header_row)

        # Icon selection row (choose which icon is the basketball; ALL icons combine into the figure)
        icon_row = QHBoxLayout()
        icon_row.addWidget(QLabel("手里的球："))
        self.combo_icons = QComboBox()
        self.combo_icons.setMinimumWidth(200)
        icon_row.addWidget(self.combo_icons, stretch=1)
        self.btn_refresh_icons = QPushButton("刷新")
        self.btn_refresh_icons.setFixedWidth(56)
        self.btn_refresh_icons.clicked.connect(self.refresh_icons)
        icon_row.addWidget(self.btn_refresh_icons)
        layout.addLayout(icon_row)

        # Assets & BGM row
        asset_row = QHBoxLayout()
        self.lbl_assets = QLabel("内置动画")
        self.lbl_assets.setObjectName("Muted")
        asset_row.addWidget(self.lbl_assets, stretch=1)
        self.btn_open_assets = QPushButton("素材目录")
        self.btn_open_assets.setFixedWidth(74)
        self.btn_open_assets.clicked.connect(self._open_assets_dir)
        self.btn_rescan_assets = QPushButton("重载")
        self.btn_rescan_assets.setFixedWidth(54)
        self.btn_rescan_assets.clicked.connect(self.refresh_assets)
        asset_row.addWidget(self.btn_open_assets)
        asset_row.addWidget(self.btn_rescan_assets)
        layout.addLayout(asset_row)

        # Tuning row (FPS + BGM)
        tuning_row = QHBoxLayout()
        tuning_row.addWidget(QLabel("帧率"))
        self.slider_fps = QSlider(Qt.Orientation.Horizontal)
        self.slider_fps.setRange(15, 60)
        self.slider_fps.setValue(35)
        self.slider_fps.valueChanged.connect(self._on_fps_changed)
        self.lbl_fps_val = QLabel("35")
        self.lbl_fps_val.setFixedWidth(22)
        tuning_row.addWidget(self.slider_fps, stretch=1)
        tuning_row.addWidget(self.lbl_fps_val)

        tuning_row.addSpacing(8)
        self.chk_bgm = QCheckBox("BGM")
        self.chk_bgm.setChecked(True)
        self.chk_bgm.toggled.connect(self._on_bgm_toggled)
        tuning_row.addWidget(self.chk_bgm)

        self.slider_vol = QSlider(Qt.Orientation.Horizontal)
        self.slider_vol.setRange(0, 100)
        self.slider_vol.setValue(60)
        self.slider_vol.setFixedWidth(72)
        self.slider_vol.valueChanged.connect(self.bgm_player.set_volume)
        tuning_row.addWidget(self.slider_vol)
        layout.addLayout(tuning_row)

        layout.addStretch(1)

        # Primary action buttons
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.btn_start = QPushButton("▶ 开始")
        self.btn_start.setObjectName("StartBtn")
        self.btn_start.setMinimumHeight(40)
        self.btn_start.clicked.connect(self.start_pet)

        self.btn_pause = QPushButton("⏸ 暂停")
        self.btn_pause.setObjectName("PauseBtn")
        self.btn_pause.setMinimumHeight(40)
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self.stop_pet)

        self.btn_restore = QPushButton("↺ 一键复原")
        self.btn_restore.setObjectName("RestoreBtn")
        self.btn_restore.setMinimumHeight(40)
        self.btn_restore.clicked.connect(self.restore_icons_clicked)

        action_row.addWidget(self.btn_start, stretch=1)
        action_row.addWidget(self.btn_pause, stretch=1)
        action_row.addWidget(self.btn_restore, stretch=1)
        layout.addLayout(action_row)

        # Single-line status footer
        self.lbl_status = QLabel("就绪：点击【开始】隐藏原桌面图标并飞入组合成蔡徐坤打篮球。")
        self.lbl_status.setObjectName("StatusLine")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QWidget { font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 9.5pt; }
            #Badge { background-color: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; border-radius: 4px; padding: 2px 6px; font-size: 8.5pt; }
            #Muted { color: #475569; font-size: 9pt; }
            #StatusLine { color: #0F766E; background-color: #F0FDFA; border: 1px solid #99F6E4; border-radius: 5px; padding: 6px 8px; font-size: 9pt; }
            #StartBtn { background-color: #2563EB; color: white; font-weight: bold; border-radius: 6px; font-size: 10pt; }
            #StartBtn:disabled { background-color: #93C5FD; }
            #PauseBtn { background-color: #D97706; color: white; font-weight: bold; border-radius: 6px; font-size: 10pt; }
            #PauseBtn:disabled { background-color: #CBD5E1; color: #64748B; }
            #RestoreBtn { background-color: #059669; color: white; font-weight: bold; border-radius: 6px; font-size: 10pt; }
            """
        )

    def _set_status(self, text: str) -> None:
        self.lbl_status.setText(text)

    def _auto_heal_legacy_backup(self) -> None:
        """If an old active backup or hidden-icon lock exists on disk, restore it cleanly."""
        outcome = self.icon_manager.recover_state(force_show=False, clear_on_failure=True)
        if outcome.report is not None:
            self._set_status(f"已自动复原历史备份（{outcome.report.verified}/{outcome.report.total_backed_up}）。")

    def refresh_assets(self) -> None:
        self.assets = discover_assets(self.assets_dir)
        self.overlay.reload_assets(self.assets)
        self.lbl_assets.setText(self.assets.summary_text)
        if self._is_running:
            if self.chk_bgm.isChecked() and self.assets.bgm_path is not None:
                self.bgm_player.play(self.assets.bgm_path)
            else:
                self.bgm_player.stop()

    def _open_assets_dir(self) -> None:
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.assets_dir.resolve())))

    def refresh_icons(self) -> None:
        """Read-only discovery of desktop icons for visual extraction (never moves real icons)."""
        self._desktop_icons = []
        self._has_real_coords = False
        self._screen_offset = (0, 0)
        self._work_area = get_primary_work_area()

        try:
            env = self.icon_manager.check_environment()
            self._work_area = env.work_area
            self._screen_offset = env.listview_screen_offset
            if env.listview_hwnd != 0 and env.error is None:
                self._desktop_icons = self.icon_manager.list_icons()
                self._has_real_coords = True
        except Exception:
            self._desktop_icons = []
            self._has_real_coords = False

        if not self._desktop_icons:
            fallback_names = list_desktop_folder_names()
            self._desktop_icons = [
                DesktopIcon(index=i, name=name, x=0, y=0)
                for i, name in enumerate(fallback_names)
            ]

        self._icon_qicons = extract_desktop_icon_qicons(ic.name for ic in self._desktop_icons)

        prev_name = self.combo_icons.currentData()
        self.combo_icons.clear()
        self.combo_icons.addItem("🏀 默认经典篮球", userData=None)
        for ic in self._desktop_icons:
            qicon = self._icon_qicons.get(ic.name, QIcon())
            if not qicon.isNull():
                self.combo_icons.addItem(qicon, ic.name, userData=ic)
            else:
                self.combo_icons.addItem(ic.name, userData=ic)

        if isinstance(prev_name, DesktopIcon):
            for idx in range(1, self.combo_icons.count()):
                item = self.combo_icons.itemData(idx)
                if isinstance(item, DesktopIcon) and item.name == prev_name.name:
                    self.combo_icons.setCurrentIndex(idx)
                    break
        elif self.combo_icons.count() > 1:
            # Prefer selecting the first non-system desktop icon automatically; fall back to first icon
            selected_idx = 1
            for idx in range(1, self.combo_icons.count()):
                item = self.combo_icons.itemData(idx)
                if isinstance(item, DesktopIcon) and not item.is_system:
                    selected_idx = idx
                    break
            self.combo_icons.setCurrentIndex(selected_idx)

    def _on_fps_changed(self, value: int) -> None:
        self.lbl_fps_val.setText(str(value))
        self.overlay.set_fps(value)

    def _on_bgm_toggled(self, checked: bool) -> None:
        self.bgm_player.set_enabled(checked)
        if checked and self._is_running and self.assets.bgm_path is not None:
            self.bgm_player.play(self.assets.bgm_path)

    def start_pet(self) -> None:
        if self._is_running or self.overlay.is_restoring():
            return

        if self._has_real_coords:
            try:
                env = self.icon_manager.check_environment()
                if env.listview_hwnd != 0 and env.error is None:
                    fresh_icons = self.icon_manager.list_icons()
                    if fresh_icons:
                        self._desktop_icons = fresh_icons
                        self._work_area = env.work_area
                        self._screen_offset = env.listview_screen_offset
            except Exception:
                pass

        selected = self.combo_icons.currentData()
        ball_icon = selected if isinstance(selected, DesktopIcon) else None
        if ball_icon is not None and self._has_real_coords:
            match_idx = find_matching_icon_index(self._desktop_icons, ball_icon)
            if match_idx is not None:
                ball_icon = self._desktop_icons[match_idx]

        def _get_pm(name: str, size: int):
            qicon = self._icon_qicons.get(name)
            if qicon is not None and not qicon.isNull():
                return pixmap_from_qicon(qicon, size=size)
            return extract_desktop_icon_pixmap(name, size=size)

        if ball_icon is not None:
            ball_pixmap = _get_pm(ball_icon.name, 56)
        else:
            ball_pixmap = make_virtual_basketball_pixmap(size=56)

        icon_entries: list[tuple[DesktopIcon, object]] = [
            (ic, _get_pm(ic.name, 28))
            for ic in self._desktop_icons
        ]

        try:
            self.overlay.set_fps(self.slider_fps.value())
            self.overlay.start_mosaic(
                work_area=self._work_area,
                icon_entries=icon_entries,
                ball_icon=ball_icon,
                ball_pixmap=ball_pixmap,
                screen_offset=self._screen_offset,
                has_real_coords=self._has_real_coords,
            )
            hid_icons = self.icon_manager.hide_desktop_icons()
        except Exception as exc:
            self.overlay.stop(immediate=True)
            self.icon_manager.show_desktop_icons()
            self._is_running = False
            self._sync_running_buttons()
            QMessageBox.critical(self, "启动失败", str(exc))
            return

        self._is_running = True
        self.bgm_player.play(self.assets.bgm_path)
        self._sync_running_buttons()
        count_used = len(self._desktop_icons)
        ball_label = f"「{ball_icon.name}」" if ball_icon else "经典篮球"
        hide_note = "，已隐藏原桌面图标" if hid_icons else ""
        self._set_status(f"已调动全部 {count_used} 个图标飞入组合成蔡徐坤打篮球（{ball_label}{hide_note}）。")

    def _finish_animated_restore(self) -> None:
        self.icon_manager.show_desktop_icons()
        self._sync_running_buttons()
        self._set_status("图标已动画归位，桌面图标显示已恢复。")

    def stop_pet(self) -> None:
        """Pause/stop with smooth scatter-back restore animation, then unhide desktop icons."""
        if not self._is_running:
            return
        self.bgm_player.stop()
        self._is_running = False
        started_anim = self.overlay.start_restore_animation(on_finished=self._finish_animated_restore)
        self._sync_running_buttons()
        if started_anim:
            self._set_status("正在播放图标还原动画，完成后自动显示原桌面图标...")
        else:
            self.overlay.stop(immediate=True)
            self._finish_animated_restore()

    def _run_recovery_with_status(
        self,
        *,
        prefix: str,
        empty_msg: str,
    ) -> None:
        outcome = self.icon_manager.recover_state(force_show=True, clear_on_failure=True)
        if outcome.error is not None:
            self._set_status(f"{prefix}并清理历史锁定：{outcome.error}")
            return
        if outcome.report is not None:
            self._set_status(f"{prefix}图标（校验 {outcome.report.verified}/{outcome.report.total_backed_up}）。")
            return
        self._set_status(empty_msg)

    def _finish_one_click_restore(self) -> None:
        self._is_running = False
        self._sync_running_buttons()
        self._run_recovery_with_status(
            prefix="已一键复原",
            empty_msg="已一键复原桌面（未改动任何真实桌面图标与对齐设置）。",
        )

    def restore_icons_clicked(self) -> None:
        """One-click restore: plays return animation when active, or immediately restores if idle/mid-restore."""
        self.bgm_player.stop()
        if self._is_running and not self.overlay.is_restoring():
            self._is_running = False
            started_anim = self.overlay.start_restore_animation(on_finished=self._finish_one_click_restore)
            self._sync_running_buttons()
            if started_anim:
                self._set_status("正在播放还原动画，完成后自动复原桌面图标...")
                return

        self.overlay.stop(immediate=True)
        self._finish_one_click_restore()

    def emergency_stop_and_restore(self) -> None:
        """Immediate emergency stop via global hotkey (skips transition animation)."""
        self.overlay.stop(immediate=True)
        self.bgm_player.stop()
        self._is_running = False
        self._sync_running_buttons()
        self._run_recovery_with_status(
            prefix="已急停并复原",
            empty_msg="已急停并立即恢复桌面图标显示。",
        )

    def _on_overlay_error(self, message: str) -> None:
        self.emergency_stop_and_restore()
        QMessageBox.warning(self, "动画提示", message)

    def _sync_running_buttons(self) -> None:
        busy = self._is_running or self.overlay.is_restoring()
        self.btn_start.setEnabled(not busy)
        self.btn_pause.setEnabled(self._is_running)
        self.combo_icons.setEnabled(not busy)
        self.btn_refresh_icons.setEnabled(not busy)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt override)
        self.overlay.stop(immediate=True)
        self.overlay.close()
        self.bgm_player.stop()
        self.icon_manager.recover_state(force_show=False, clear_on_failure=False)
        if self.hotkey_guard is not None:
            self.hotkey_guard.unregister()
        super().closeEvent(event)
