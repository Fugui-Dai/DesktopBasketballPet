"""Transparent, click-through, non-activating desktop pet overlay window."""

from __future__ import annotations

import sys
import time
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QMovie, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from desktop_basketball_pet.core.assets import (
    AssetBundle,
    ChoreographyFrame,
    IconMosaicChoreographer,
    MosaicIconPlacement,
    ProceduralBasketballAnimator,
    find_matching_icon_index,
    load_frame_pixmaps,
    load_gif_movie,
    make_fallback_icon_pixmap,
)
from desktop_basketball_pet.win32.desktop_icons import (
    DesktopIcon,
    DesktopIconManager,
    WorkArea,
    apply_click_through_window_style,
)


def _apply_win32_click_through(hwnd: int) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    if QGuiApplication.platformName() != "windows":
        return
    apply_click_through_window_style(hwnd)


class DesktopOverlayPet(QWidget):
    """Transparent topmost click-through overlay supporting Icon Mosaic & single-pet modes."""

    ARENA_W = 540
    ARENA_H = 400
    ICON_VISUAL_OFFSET = 32
    MIN_MOSAIC_SLOTS = 79

    _TILE_RECT = QRectF(-14, -14, 28, 28)
    _WASH_RECT = QRectF(-13, -13, 26, 26)
    _TILE_BAKE_HALF = 15
    _TILE_BAKE_SIZE = 30
    # 1:1 BV15g411r7Av Cai Xukun outfit palette: (border, fill, steady_wash_alpha)
    _MOSAIC_ROLE_STYLES: dict[str, tuple[QColor, QColor, int]] = {
        "hair": (QColor(148, 163, 184, 245), QColor(203, 213, 225, 240), 115),
        "head": (QColor(217, 119, 6, 195), QColor(253, 224, 190, 235), 55),
        "shirt": (QColor(3, 7, 18, 250), QColor(17, 24, 39, 246), 150),
        "suspender": (QColor(203, 213, 225, 248), QColor(255, 255, 255, 252), 150),
        "necklace": (QColor(148, 163, 184, 245), QColor(241, 245, 249, 245), 55),
        "arm": (QColor(3, 7, 18, 248), QColor(17, 24, 39, 242), 150),
        "hand": (QColor(217, 119, 6, 195), QColor(254, 215, 170, 232), 55),
        "leg": (QColor(120, 113, 108, 242), QColor(168, 162, 158, 238), 115),
        "shoe": (QColor(3, 7, 18, 250), QColor(15, 23, 42, 246), 150),
    }

    error_occurred = Signal(str)

    def __init__(
        self,
        icon_manager: DesktopIconManager,
        assets: AssetBundle,
        fps: int = 35,
    ):
        super().__init__(None)
        self.icon_manager = icon_manager
        self.assets = assets
        self.fps = max(15, min(60, fps))

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.resize(self.ARENA_W, self.ARENA_H)

        self._animator = ProceduralBasketballAnimator()
        self._mosaic = IconMosaicChoreographer()
        self._movie: QMovie | None = None
        self._frames: list[QPixmap] = []
        self._load_visual_assets(assets)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)

        self._running = False
        self._mosaic_mode = False
        self._rehearsal_mode = True
        self._target_icon: DesktopIcon | None = None
        self._ball_pixmap: QPixmap | None = None
        self._work_area = WorkArea(0, 0, 1920, 1040)
        self._lv_work_area = self._work_area
        self._screen_offset: tuple[int, int] = (0, 0)
        self._dpr = 1.0
        self._start_time = 0.0
        self._last_frame: ChoreographyFrame | None = None

        # Mosaic runtime buffers
        self._mosaic_pixmaps: list[QPixmap] = []
        self._mosaic_starts: list[tuple[float, float]] = []
        self._mosaic_placements: list[MosaicIconPlacement] = []
        self._baked_tile_cache: dict[tuple[int, str], QPixmap] = {}
        self._cached_gif_frame: tuple[int, QPixmap] | None = None

        # Smooth restore animation state
        self._restoring_anim = False
        self._restore_start_time = 0.0
        self._restore_from_placements: list[MosaicIconPlacement] = []
        self._restore_callback: Callable[[], None] | None = None

    def _load_visual_assets(self, assets: AssetBundle) -> None:
        self.assets = assets
        if self._movie is not None:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None
        self._frames = []
        self._cached_gif_frame = None

        if assets.mode == "gif" and assets.gif_path is not None:
            movie = load_gif_movie(assets.gif_path)
            movie.finished.connect(self._on_movie_finished)
            self._movie = movie
        elif assets.mode == "frames" and assets.frame_paths:
            raw_frames = load_frame_pixmaps(assets.frame_paths)
            self._frames = [
                pm.scaled(
                    180,
                    180,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                for pm in raw_frames
            ]

    def _on_movie_finished(self) -> None:
        if self._running and self._movie is not None:
            self._movie.start()

    def reload_assets(self, assets: AssetBundle) -> None:
        self._load_visual_assets(assets)
        if self._running and self._movie is not None:
            self._movie.start()

    def is_restoring(self) -> bool:
        return self._restoring_anim

    def set_fps(self, fps: int) -> None:
        self.fps = max(15, min(60, fps))
        if self._timer.isActive():
            self._timer.setInterval(max(16, int(1000 / self.fps)))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _apply_win32_click_through(int(self.winId()))

    def start_mosaic(
        self,
        work_area: WorkArea,
        icon_entries: list[tuple[DesktopIcon, QPixmap | None]],
        ball_icon: DesktopIcon | None = None,
        ball_pixmap: QPixmap | None = None,
        screen_offset: tuple[int, int] = (0, 0),
        has_real_coords: bool = False,
    ) -> None:
        """Assemble ALL desktop icons into the animated Cai Xukun basketball figure (non-destructive)."""
        self._restoring_anim = False
        self._restore_callback = None
        self._baked_tile_cache.clear()
        self._mosaic_mode = True
        self._rehearsal_mode = True
        self._target_icon = None
        self._work_area = work_area
        self._screen_offset = screen_offset

        screen = QGuiApplication.primaryScreen()
        self._dpr = float(screen.devicePixelRatio()) if screen else 1.0

        wa_dip_left = int(round(work_area.left / self._dpr))
        wa_dip_top = int(round(work_area.top / self._dpr))
        wa_dip_w = max(360, int(round(work_area.width / self._dpr)))
        wa_dip_h = max(320, int(round(work_area.height / self._dpr)))
        self.setGeometry(wa_dip_left, wa_dip_top, wa_dip_w, wa_dip_h)

        # Normalize icon pool (every desktop icon gets a crisp 36x36 pixmap)
        if not icon_entries:
            icon_entries = [(DesktopIcon(0, "App", 0, 0), None)]

        pool_pixmaps: list[QPixmap] = []
        pool_starts: list[tuple[float, float]] = []
        ox, oy = screen_offset
        for idx, (ic, pm) in enumerate(icon_entries):
            usable = pm if (pm is not None and not pm.isNull()) else make_fallback_icon_pixmap(ic.name, size=28)
            if usable.width() > 28 or usable.height() > 28:
                usable = usable.scaled(
                    28,
                    28,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            pool_pixmaps.append(usable)
            if has_real_coords:
                sx = (ic.x + ox) / self._dpr + self.ICON_VISUAL_OFFSET - wa_dip_left
                sy = (ic.y + oy) / self._dpr + self.ICON_VISUAL_OFFSET - wa_dip_top
            else:
                cols = max(4, min(8, len(icon_entries)))
                sx = 80.0 + (idx % cols) * 95.0
                sy = 80.0 + (idx // cols) * 95.0
            pool_starts.append((max(24.0, min(sx, wa_dip_w - 24.0)), max(24.0, min(sy, wa_dip_h - 24.0))))

        # Keep the chosen basketball icon exclusive to the ball slot when >= 2 desktop icons exist
        body_indices = list(range(len(icon_entries)))
        ball_match_idx = find_matching_icon_index((ic for ic, _ in icon_entries), ball_icon)
        if ball_match_idx is not None and len(icon_entries) >= 2:
            body_indices = [i for i in body_indices if i != ball_match_idx]

        # Expand to at least MIN_MOSAIC_SLOTS so silhouette is dense & unmistakable,
        # while guaranteeing every desktop icon appears.
        total_slots = max(self.MIN_MOSAIC_SLOTS, len(pool_pixmaps))
        body_slots = total_slots - 1
        self._mosaic_pixmaps = [pool_pixmaps[body_indices[i % len(body_indices)]] for i in range(body_slots)]
        self._mosaic_starts = [pool_starts[body_indices[i % len(body_indices)]] for i in range(body_slots)]

        # Ball slot (last element)
        if ball_pixmap is not None and not ball_pixmap.isNull():
            ball_pm = ball_pixmap if (ball_pixmap.width() <= 56 and ball_pixmap.height() <= 56) else ball_pixmap.scaled(
                56,
                56,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        elif ball_match_idx is not None:
            ball_pm = pool_pixmaps[ball_match_idx].scaled(
                56,
                56,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        else:
            ball_pm = pool_pixmaps[-1].scaled(
                56,
                56,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

        if ball_icon is not None and has_real_coords:
            bsx = (ball_icon.x + ox) / self._dpr + self.ICON_VISUAL_OFFSET - wa_dip_left
            bsy = (ball_icon.y + oy) / self._dpr + self.ICON_VISUAL_OFFSET - wa_dip_top
            ball_start = (max(24.0, min(bsx, wa_dip_w - 24.0)), max(24.0, min(bsy, wa_dip_h - 24.0)))
        elif ball_match_idx is not None:
            ball_start = pool_starts[ball_match_idx]
        else:
            ball_start = pool_starts[-1]

        self._mosaic_pixmaps.append(ball_pm)
        self._mosaic_starts.append(ball_start)

        self._start_time = time.monotonic()
        self._running = True
        self._mosaic_placements = self._mosaic.compute_placements(
            0.0,
            float(wa_dip_w),
            float(wa_dip_h),
            len(self._mosaic_pixmaps),
            start_positions=self._mosaic_starts,
        )
        self.show()
        self._timer.start(max(16, int(1000 / self.fps)))

    def start(
        self,
        work_area: WorkArea,
        rehearsal_mode: bool,
        target_icon: DesktopIcon | None = None,
        screen_offset: tuple[int, int] = (0, 0),
        ball_pixmap: QPixmap | None = None,
    ) -> None:
        self._mosaic_mode = False
        self._work_area = work_area
        self._screen_offset = screen_offset
        ox, oy = screen_offset
        self._lv_work_area = WorkArea(
            left=work_area.left - ox,
            top=work_area.top - oy,
            right=work_area.right - ox,
            bottom=work_area.bottom - oy,
        )
        self._rehearsal_mode = rehearsal_mode
        self._target_icon = target_icon
        self._ball_pixmap = ball_pixmap if (ball_pixmap is not None and not ball_pixmap.isNull()) else None
        self.resize(self.ARENA_W, self.ARENA_H)

        screen = QGuiApplication.primaryScreen()
        self._dpr = float(screen.devicePixelRatio()) if screen else 1.0

        wa_dip_left = work_area.left / self._dpr
        wa_dip_top = work_area.top / self._dpr
        wa_dip_right = work_area.right / self._dpr
        wa_dip_bottom = work_area.bottom / self._dpr

        if target_icon is not None:
            anchor_x = (target_icon.x + ox + self.ICON_VISUAL_OFFSET) / self._dpr
            anchor_y = (target_icon.y + oy + self.ICON_VISUAL_OFFSET) / self._dpr
        else:
            anchor_x = (wa_dip_left + wa_dip_right) * 0.5
            anchor_y = (wa_dip_top + wa_dip_bottom) * 0.5

        win_x = int(round(anchor_x - self.ARENA_W * 0.5))
        win_y = int(round(anchor_y - self.ARENA_H * 0.65))
        win_x = max(int(wa_dip_left), min(win_x, max(int(wa_dip_left), int(wa_dip_right) - self.ARENA_W)))
        win_y = max(int(wa_dip_top), min(win_y, max(int(wa_dip_top), int(wa_dip_bottom) - self.ARENA_H)))
        self.move(win_x, win_y)

        if not self._rehearsal_mode:
            self.icon_manager.open_fast_session()

        self._start_time = time.monotonic()
        self._running = True
        if self._movie is not None:
            self._movie.start()
        self._last_frame = self._animator.compute_frame(0.0, self.ARENA_W, self.ARENA_H)
        self.show()
        self._timer.start(max(16, int(1000 / self.fps)))

    def start_restore_animation(self, on_finished: Callable[[], None] | None = None) -> bool:
        """Play smooth scatter-back animation returning icons to their original desktop positions."""
        if (
            not self._mosaic_mode
            or not self.isVisible()
            or not self._mosaic_placements
            or not self._mosaic_starts
        ):
            if on_finished is not None:
                on_finished()
            return False

        self._running = False
        self._restoring_anim = True
        self._restore_start_time = time.monotonic()
        self._restore_from_placements = list(self._mosaic_placements)
        self._restore_callback = on_finished
        if not self._timer.isActive():
            self._timer.start(max(16, int(1000 / self.fps)))
        return True

    def stop(self, immediate: bool = True) -> None:
        self._running = False
        self._restoring_anim = False
        self._restore_callback = None
        self._timer.stop()
        if self._movie is not None:
            self._movie.stop()
        self.icon_manager.close_fast_session()
        if immediate:
            self.hide()

    def _on_tick(self) -> None:
        if self._restoring_anim:
            restore_elapsed = time.monotonic() - self._restore_start_time
            placements, finished = self._mosaic.compute_restore_placements(
                restore_elapsed,
                float(self.width()),
                float(self.height()),
                self._restore_from_placements,
                self._mosaic_starts,
            )
            self._mosaic_placements = placements
            self.update()
            if finished:
                self._restoring_anim = False
                self._timer.stop()
                cb = self._restore_callback
                self._restore_callback = None
                self.hide()
                if cb is not None:
                    cb()
            return

        if not self._running:
            return
        elapsed = time.monotonic() - self._start_time

        if self._mosaic_mode:
            self._mosaic_placements = self._mosaic.compute_placements(
                elapsed,
                float(self.width()),
                float(self.height()),
                len(self._mosaic_pixmaps),
                start_positions=self._mosaic_starts,
            )
            self.update()
            return

        frame = self._animator.compute_frame(elapsed, self.ARENA_W, self.ARENA_H)
        self._last_frame = frame

        if not self._rehearsal_mode and self._target_icon is not None:
            try:
                ox, oy = self._screen_offset
                global_dip_x = self.x() + frame.ball_x
                global_dip_y = self.y() + frame.ball_y
                phys_x = int(round(global_dip_x * self._dpr)) - self.ICON_VISUAL_OFFSET - ox
                phys_y = int(round(global_dip_y * self._dpr)) - self.ICON_VISUAL_OFFSET - oy
                self.icon_manager.move_icon_clamped(
                    self._target_icon.index,
                    phys_x,
                    phys_y,
                    work_area=self._lv_work_area,
                )
            except Exception as exc:
                self.stop()
                self.error_occurred.emit(f"桌面图标联动异常，已自动停止：{exc}")
                return

        self.update()

    def _get_baked_tile(self, pm: QPixmap, role: str) -> QPixmap | None:
        """Pre-render steady-state (glow_alpha == 1.0) mosaic tile to minimize per-frame painter calls."""
        style = self._MOSAIC_ROLE_STYLES.get(role)
        if style is None:
            return None
        key = (int(pm.cacheKey()), role)
        cached = self._baked_tile_cache.get(key)
        if cached is not None:
            return cached

        pen_col, fill_col, wash_alpha = style
        baked = QPixmap(self._TILE_BAKE_SIZE, self._TILE_BAKE_SIZE)
        baked.fill(Qt.GlobalColor.transparent)
        p = QPainter(baked)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.translate(self._TILE_BAKE_HALF, self._TILE_BAKE_HALF)

        p.setPen(QPen(pen_col, 1.5))
        p.setBrush(fill_col)
        p.drawRoundedRect(self._TILE_RECT, 7, 7)

        p.save()
        p.scale(0.68, 0.68)
        p.setOpacity(0.84)
        p.drawPixmap(int(-pm.width() * 0.5), int(-pm.height() * 0.5), pm)
        p.restore()

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(fill_col.red(), fill_col.green(), fill_col.blue(), wash_alpha))
        p.drawRoundedRect(self._WASH_RECT, 6, 6)
        p.end()

        self._baked_tile_cache[key] = baked
        return baked

    def _paint_mosaic(self, painter: QPainter) -> None:
        if self._mosaic_placements:
            shoe_x_sum = 0.0
            shoe_count = 0
            max_shoe_y = 0.0
            alpha_sum = 0.0
            ball_node: MosaicIconPlacement | None = None
            for nd in self._mosaic_placements:
                alpha_sum += nd.glow_alpha
                if nd.role == "shoe":
                    shoe_x_sum += nd.x
                    shoe_count += 1
                    if nd.y > max_shoe_y:
                        max_shoe_y = nd.y
            last_nd = self._mosaic_placements[-1]
            if last_nd.role == "ball":
                ball_node = last_nd

            avg_alpha = alpha_sum / len(self._mosaic_placements)
            if shoe_count > 0 and avg_alpha > 0.05:
                cx_shadow = shoe_x_sum / shoe_count
                ground_shadow_y = max(
                    self._mosaic.ground_y_for_arena(float(self.height())) - 6.0,
                    max_shoe_y + 12.0,
                )
                painter.save()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(0, 0, 0, int(74 * avg_alpha)))
                painter.drawEllipse(QPointF(cx_shadow, ground_shadow_y), 78.0, 14.0)
                if ball_node is not None:
                    dist_above = max(0.0, ground_shadow_y - ball_node.y)
                    b_ratio = max(0.25, min(1.0, 1.0 - dist_above / 260.0))
                    painter.setBrush(QColor(0, 0, 0, int(84 * avg_alpha * b_ratio)))
                    painter.drawEllipse(
                        QPointF(ball_node.x, ground_shadow_y),
                        24.0 * b_ratio,
                        7.0 * b_ratio,
                    )
                painter.restore()

        ordered = sorted(
            zip(self._mosaic_pixmaps, self._mosaic_placements),
            key=lambda pair: pair[1].z,
        )
        for pm, node in ordered:
            painter.save()
            painter.translate(node.x, node.y)
            if node.scale != 1.0:
                painter.scale(node.scale, node.scale)
            if node.rotation_deg != 0.0:
                painter.rotate(node.rotation_deg)

            if node.role == "ball":
                # Pure desktop icon as the basketball — no frame, border, wash, or seams
                painter.drawPixmap(int(-pm.width() * 0.5), int(-pm.height() * 0.5), pm)
                painter.restore()
                continue

            if node.glow_alpha >= 0.98:
                baked = self._get_baked_tile(pm, node.role)
                if baked is not None:
                    painter.drawPixmap(-self._TILE_BAKE_HALF, -self._TILE_BAKE_HALF, baked)
                    painter.restore()
                    continue

            style = self._MOSAIC_ROLE_STYLES.get(node.role)
            if style is not None and node.glow_alpha > 0.02:
                pen_col, fill_col, _ = style
                pen_c = QColor(pen_col.red(), pen_col.green(), pen_col.blue(), int(pen_col.alpha() * node.glow_alpha))
                fill_c = QColor(fill_col.red(), fill_col.green(), fill_col.blue(), int(fill_col.alpha() * node.glow_alpha))
                painter.setPen(QPen(pen_c, 1.5))
                painter.setBrush(fill_c)
                painter.drawRoundedRect(self._TILE_RECT, 7, 7)

            icon_scale = 1.0 - 0.32 * node.glow_alpha
            painter.save()
            if icon_scale != 1.0:
                painter.scale(icon_scale, icon_scale)
            painter.setOpacity(1.0 - 0.16 * node.glow_alpha)
            painter.drawPixmap(int(-pm.width() * 0.5), int(-pm.height() * 0.5), pm)
            painter.restore()

            if style is not None and node.glow_alpha > 0.15:
                _, fill_col, base_wash = style
                wash_alpha = int(base_wash * node.glow_alpha)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(fill_col.red(), fill_col.green(), fill_col.blue(), wash_alpha))
                painter.drawRoundedRect(self._WASH_RECT, 6, 6)

            painter.restore()

    @staticmethod
    def _draw_oriented_sprite(painter: QPainter, scaled: QPixmap, frame: ChoreographyFrame) -> None:
        draw_y = frame.ground_y - scaled.height()
        if frame.facing < 0:
            painter.save()
            painter.translate(frame.char_x, 0)
            painter.scale(-1, 1)
            painter.drawPixmap(int(-scaled.width() * 0.5), int(draw_y), scaled)
            painter.restore()
        else:
            draw_x = frame.char_x - scaled.width() * 0.5
            painter.drawPixmap(int(draw_x), int(draw_y), scaled)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if self._mosaic_mode:
            self._paint_mosaic(painter)
            painter.end()
            return

        if self._last_frame is None:
            painter.end()
            return

        frame = self._last_frame

        if self._movie is not None and self._movie.isValid():
            frame_idx = self._movie.currentFrameNumber()
            scaled = None
            if self._cached_gif_frame is not None and self._cached_gif_frame[0] == frame_idx:
                scaled = self._cached_gif_frame[1]
            else:
                pm = self._movie.currentPixmap()
                if not pm.isNull():
                    scaled = pm.scaled(
                        180,
                        180,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    self._cached_gif_frame = (frame_idx, scaled)
            if scaled is not None:
                self._draw_oriented_sprite(painter, scaled, frame)
        elif self._frames:
            idx = int((time.monotonic() - self._start_time) * 14) % len(self._frames)
            self._draw_oriented_sprite(painter, self._frames[idx], frame)
        else:
            self._animator.draw_character(painter, frame)

        if self._rehearsal_mode:
            if self._ball_pixmap is not None:
                spin_deg = ((time.monotonic() - self._start_time) * 200.0) % 360.0
                self._animator.draw_ball_pixmap(
                    painter,
                    self._ball_pixmap,
                    frame.ball_x,
                    frame.ball_y,
                    angle_deg=spin_deg,
                    size=50,
                )
            else:
                self._animator.draw_virtual_basketball(painter, frame.ball_x, frame.ball_y, radius=22.0)

        painter.end()
