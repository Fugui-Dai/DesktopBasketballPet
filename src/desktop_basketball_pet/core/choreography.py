"""Procedural basketball choreography & 1:1 BV15g411r7Av icon-mosaic formation engine."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap


def smoothstep(t: float) -> float:
    """Clamp t to [0, 1] and return standard C1 cubic Hermite smoothstep."""
    x = min(1.0, max(0.0, t))
    return x * x * (3.0 - 2.0 * x)


def compute_arc_step(
    sx: float,
    sy: float,
    tx: float,
    ty: float,
    local_t: float,
    ease: float,
    max_amp: float,
    amp_ratio: float,
    arc_dir: float,
    arena_w: float,
    arena_h: float,
    margin: float = 24.0,
) -> tuple[float, float]:
    """Interpolate (sx, sy) -> (tx, ty) along a perpendicular curved arc clamped to arena bounds."""
    dx = tx - sx
    dy = ty - sy
    dist = math.hypot(dx, dy)
    if dist > 1.0:
        nx, ny = -dy / dist, dx / dist
    else:
        nx, ny = 0.0, -1.0
    arc_amp = min(max_amp, dist * amp_ratio) * math.sin(local_t * math.pi) * arc_dir
    px = sx + dx * ease + nx * arc_amp
    py = sy + dy * ease + ny * arc_amp
    return (
        max(margin, min(px, arena_w - margin)),
        max(margin, min(py, arena_h - margin)),
    )


def draw_virtual_basketball(painter: QPainter, x: float, y: float, radius: float = 22.0) -> None:
    """Draw a vector orange basketball icon."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor("#7C2D12"), 2.5))
    painter.setBrush(QBrush(QColor("#F97316")))
    painter.drawEllipse(QPointF(x, y), radius, radius)

    painter.setPen(QPen(QColor("#431407"), 2.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawLine(QPointF(x - radius, y), QPointF(x + radius, y))
    painter.drawLine(QPointF(x, y - radius), QPointF(x, y + radius))
    painter.drawArc(QRectF(x - radius * 0.65, y - radius, radius * 1.3, radius * 2), -60 * 16, 120 * 16)
    painter.drawArc(QRectF(x - radius * 0.65, y - radius, radius * 1.3, radius * 2), 120 * 16, 120 * 16)
    painter.restore()


def make_virtual_basketball_pixmap(size: int = 56) -> QPixmap:
    """Render a transparent-background virtual basketball QPixmap at target square size."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    center = size * 0.5
    draw_virtual_basketball(painter, center, center, radius=max(6.0, size * 0.43))
    painter.end()
    return pm


@dataclass(frozen=True)
class ChoreographyFrame:
    """Computed pose and basketball anchor for legacy single-pet compatibility mode."""

    char_x: float
    char_y: float
    facing: float  # +1 right, -1 left
    bounce_phase: float
    knee_bend: float
    arm_swing: float
    spin_angle: float
    ball_x: float
    ball_y: float
    hand_x: float
    hand_y: float
    ground_y: float


class ProceduralBasketballAnimator:
    """Legacy single-pet procedural animator retained for GIF/frames/rehearsal API compatibility."""

    def compute_frame(self, elapsed_sec: float, arena_w: float, arena_h: float) -> ChoreographyFrame:
        ground_y = arena_h - 46.0
        center_x = arena_w * 0.5
        cycle = elapsed_sec % 8.0

        if cycle < 3.5:
            patrol = math.sin(cycle * 2.4) * 95.0
            facing = 1.0 if math.cos(cycle * 2.4) >= 0 else -1.0
            dribble_hz = 2.8
            spin_angle = 0.0
            lob = 0.0
        elif cycle < 5.5:
            patrol = math.sin(cycle * 3.8) * 55.0
            facing = 1.0 if math.cos(cycle * 3.8) >= 0 else -1.0
            dribble_hz = 4.2
            spin_angle = 0.0
            lob = 0.0
        elif cycle < 7.0:
            t = (cycle - 5.5) / 1.5
            patrol = math.sin(t * math.pi) * 40.0
            facing = 1.0 if math.cos(t * math.pi * 2.0) >= 0 else -1.0
            dribble_hz = 2.5
            spin_angle = t * 360.0
            lob = math.sin(t * math.pi) * 75.0
        else:
            t = (cycle - 7.0) / 1.0
            patrol = 0.0
            facing = 1.0
            dribble_hz = 1.0
            spin_angle = 0.0
            lob = math.sin(t * math.pi) * 115.0

        char_x = center_x + patrol
        char_y = ground_y
        bounce_wave = abs(math.sin(elapsed_sec * math.pi * dribble_hz))
        knee_bend = (1.0 - bounce_wave) * 10.0
        arm_swing = math.sin(elapsed_sec * math.pi * dribble_hz)

        hand_x = char_x + facing * (54.0 + arm_swing * 8.0)
        hand_y = char_y - 78.0 + knee_bend * 0.7 + (1.0 - bounce_wave) * 12.0

        if lob > 1.0:
            ball_x = char_x + facing * 52.0
            ball_y = (char_y - 95.0) - lob
        else:
            ball_x = hand_x
            floor_ball_y = ground_y - 22.0
            ball_y = floor_ball_y - bounce_wave * (floor_ball_y - (hand_y + 18.0))

        return ChoreographyFrame(
            char_x=char_x,
            char_y=char_y,
            facing=facing,
            bounce_phase=bounce_wave,
            knee_bend=knee_bend,
            arm_swing=arm_swing,
            spin_angle=spin_angle,
            ball_x=ball_x,
            ball_y=ball_y,
            hand_x=hand_x,
            hand_y=hand_y,
            ground_y=ground_y,
        )

    def draw_character(self, painter: QPainter, frame: ChoreographyFrame) -> None:
        """Draw stylized cartoon basketball player (silver parted hair + black turtleneck + suspenders)."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 70))
        painter.drawEllipse(QPointF(frame.char_x, frame.ground_y + 4), 38, 10)

        ball_height_ratio = max(0.25, min(1.0, 1.0 - (frame.ground_y - frame.ball_y) / 180.0))
        painter.setBrush(QColor(0, 0, 0, int(75 * ball_height_ratio)))
        painter.drawEllipse(
            QPointF(frame.ball_x, frame.ground_y + 4),
            24 * ball_height_ratio,
            7 * ball_height_ratio,
        )

        painter.translate(frame.char_x, frame.char_y)
        scale_x = frame.facing * (1.0 - 0.15 * abs(math.sin(math.radians(frame.spin_angle))))
        painter.scale(scale_x, 1.0)

        kb = frame.knee_bend
        hip_y = -62.0 + kb
        shoulder_y = -114.0 + kb * 0.8
        head_y = -142.0 + kb * 0.6

        painter.setPen(QPen(QColor("#9CA3AF"), 11, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        stride = math.sin(frame.arm_swing * 1.4) * 14.0
        painter.drawLine(QPointF(-8, hip_y), QPointF(-16 - stride * 0.5, -30 + kb * 0.4))
        painter.drawLine(QPointF(-16 - stride * 0.5, -30 + kb * 0.4), QPointF(-18 - stride * 0.5, -4))
        painter.drawLine(QPointF(8, hip_y), QPointF(18 + stride * 0.5, -30 + kb * 0.4))
        painter.drawLine(QPointF(18 + stride * 0.5, -30 + kb * 0.4), QPointF(16 + stride * 0.5, -4))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#111827"))
        painter.drawRoundedRect(QRectF(-26 - stride * 0.5, -9, 22, 10), 4, 4)
        painter.drawRoundedRect(QRectF(8 + stride * 0.5, -9, 24, 10), 4, 4)

        painter.setPen(QPen(QColor("#030712"), 2))
        painter.setBrush(QColor("#111827"))
        painter.drawRoundedRect(QRectF(-20, shoulder_y, 40, 54), 10, 10)

        painter.setBrush(QColor("#9CA3AF"))
        painter.drawRoundedRect(QRectF(-21, hip_y - 10, 42, 18), 6, 6)
        painter.setPen(QPen(QColor("#F8FAFC"), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(-12, shoulder_y + 4), QPointF(-12, hip_y - 8))
        painter.drawLine(QPointF(12, shoulder_y + 4), QPointF(12, hip_y - 8))

        painter.setPen(QPen(QColor("#111827"), 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(-18, shoulder_y + 8), QPointF(-38, shoulder_y + 28 - frame.arm_swing * 10))

        local_hand_x = (frame.hand_x - frame.char_x) / (scale_x if abs(scale_x) > 0.1 else 1.0)
        local_hand_y = frame.hand_y - frame.char_y
        elbow_x = 24.0
        elbow_y = shoulder_y + 18.0
        painter.drawLine(QPointF(16, shoulder_y + 8), QPointF(elbow_x, elbow_y))
        painter.drawLine(QPointF(elbow_x, elbow_y), QPointF(local_hand_x, local_hand_y))

        painter.setPen(QPen(QColor("#1E293B"), 2))
        painter.setBrush(QColor("#FED7AA"))
        painter.drawEllipse(QPointF(0, head_y), 20, 21)

        painter.setBrush(QColor("#0F172A"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(4, head_y - 2), 2.5, 3.0)
        painter.drawEllipse(QPointF(13, head_y - 2), 2.5, 3.0)
        painter.setPen(QPen(QColor("#9A3412"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(QRectF(3, head_y + 3, 12, 8), 200 * 16, 140 * 16)

        hair_path = QPainterPath()
        hair_path.moveTo(-22, head_y - 2)
        hair_path.quadTo(-24, head_y - 26, -2, head_y - 25)
        hair_path.lineTo(0, head_y - 12)
        hair_path.lineTo(4, head_y - 25)
        hair_path.quadTo(24, head_y - 24, 21, head_y - 4)
        hair_path.quadTo(12, head_y - 14, 2, head_y - 8)
        hair_path.quadTo(-10, head_y - 14, -22, head_y - 2)
        painter.setPen(QPen(QColor("#475569"), 1.5))
        painter.setBrush(QColor("#CBD5E1"))
        painter.drawPath(hair_path)

        painter.restore()

    def draw_virtual_basketball(self, painter: QPainter, x: float, y: float, radius: float = 22.0) -> None:
        draw_virtual_basketball(painter, x, y, radius=radius)

    def draw_ball_pixmap(
        self,
        painter: QPainter,
        pixmap: QPixmap,
        x: float,
        y: float,
        angle_deg: float = 0.0,
        size: int = 48,
    ) -> None:
        """Draw an extracted desktop icon pixmap bouncing/spinning like a basketball."""
        if pixmap.isNull():
            draw_virtual_basketball(painter, x, y, radius=size * 0.45)
            return
        scaled = pixmap.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.translate(x, y)
        painter.rotate(angle_deg)
        painter.drawPixmap(int(-scaled.width() * 0.5), int(-scaled.height() * 0.5), scaled)
        painter.restore()


@dataclass(frozen=True)
class MosaicIconPlacement:
    """Target screen-local position and style for one icon in the Cai Xukun formation."""

    x: float
    y: float
    role: str  # "hair" | "head" | "shirt" | "suspender" | "necklace" | "arm" | "hand" | "leg" | "shoe" | "ball"
    rotation_deg: float = 0.0
    scale: float = 1.0
    z: float = 0.0
    glow_alpha: float = 1.0


def _kf(
    t: float,
    *,
    patrol: float = 0.0,
    yaw: float = 0.0,
    lean_x: float = 0.0,
    chest_x: float = 0.0,
    sh_tilt: float = 0.0,
    torso_z: float = 12.0,
    hip_x: float = 0.0,
    crouch: float = 16.0,
    jump: float = 0.0,
    head_x: float = 0.0,
    head_y: float = 0.0,
    l_el: tuple[float, float, float] = (-74.0, 42.0, 16.0),
    l_hd: tuple[float, float, float] = (-70.0, 84.0, 32.0),
    r_el: tuple[float, float, float] = (74.0, 42.0, 16.0),
    r_hd: tuple[float, float, float] = (70.0, 84.0, 32.0),
    l_kn: tuple[float, float, float] = (-44.0, -108.0, 20.0),
    l_ak: tuple[float, float, float] = (-52.0, -20.0, 0.0),
    r_kn: tuple[float, float, float] = (44.0, -108.0, 20.0),
    r_ak: tuple[float, float, float] = (52.0, -20.0, 0.0),
    ball: tuple[float, float, float] = (-52.0, -190.0, 44.0),
    b_l: float = 1.0,
    b_r: float = 0.0,
    b_drop: float = 0.0,
    b_free: float = 0.0,
) -> tuple[float, ...]:
    return (
        float(t),
        float(patrol),
        float(yaw),
        float(lean_x),
        float(chest_x),
        float(sh_tilt),
        float(torso_z),
        float(hip_x),
        float(crouch),
        float(jump),
        float(head_x),
        float(head_y),
        float(l_el[0]), float(l_el[1]), float(l_el[2]),
        float(l_hd[0]), float(l_hd[1]), float(l_hd[2]),
        float(r_el[0]), float(r_el[1]), float(r_el[2]),
        float(r_hd[0]), float(r_hd[1]), float(r_hd[2]),
        float(l_kn[0]), float(l_kn[1]), float(l_kn[2]),
        float(l_ak[0]), float(l_ak[1]), float(l_ak[2]),
        float(r_kn[0]), float(r_kn[1]), float(r_kn[2]),
        float(r_ak[0]), float(r_ak[1]), float(r_ak[2]),
        float(ball[0]), float(ball[1]), float(ball[2]),
        float(b_l), float(b_r), float(b_drop), float(b_free),
    )


_CHANNEL_NAMES = (
    "patrol", "yaw", "lean_x", "chest_x", "sh_tilt", "torso_z", "hip_x",
    "crouch", "jump", "head_x", "head_y",
    "l_el_x", "l_el_y", "l_el_z", "l_hd_x", "l_hd_y", "l_hd_z",
    "r_el_x", "r_el_y", "r_el_z", "r_hd_x", "r_hd_y", "r_hd_z",
    "l_kn_x", "l_kn_y", "l_kn_z", "l_ak_x", "l_ak_y", "l_ak_z",
    "r_kn_x", "r_kn_y", "r_kn_z", "r_ak_x", "r_ak_y", "r_ak_z",
    "ball_x", "ball_y", "ball_z",
    "b_l", "b_r", "b_drop", "b_free",
)

(
    _CH_PATROL, _CH_YAW, _CH_LEAN_X, _CH_CHEST_X, _CH_SH_TILT, _CH_TORSO_Z, _CH_HIP_X,
    _CH_CROUCH, _CH_JUMP, _CH_HEAD_X, _CH_HEAD_Y,
    _CH_L_EL_X, _CH_L_EL_Y, _CH_L_EL_Z, _CH_L_HD_X, _CH_L_HD_Y, _CH_L_HD_Z,
    _CH_R_EL_X, _CH_R_EL_Y, _CH_R_EL_Z, _CH_R_HD_X, _CH_R_HD_Y, _CH_R_HD_Z,
    _CH_L_KN_X, _CH_L_KN_Y, _CH_L_KN_Z, _CH_L_AK_X, _CH_L_AK_Y, _CH_L_AK_Z,
    _CH_R_KN_X, _CH_R_KN_Y, _CH_R_KN_Z, _CH_R_AK_X, _CH_R_AK_Y, _CH_R_AK_Z,
    _CH_BALL_X, _CH_BALL_Y, _CH_BALL_Z,
    _CH_B_L, _CH_B_R, _CH_B_DROP, _CH_B_FREE,
) = range(len(_CHANNEL_NAMES))


# 1:1 Keyframe capture of Bilibili BV15g411r7Av (24.0s tight loop with palm-locked ball contact).
# Viewer coordinates: -X = viewer-left (Cai Xukun's right), +X = viewer-right, -Y = up, +Z = toward camera.
_BV15G411R7AV_KEYFRAMES: tuple[tuple[float, ...], ...] = (
    # --- Act 1 (0.0s - 10.6s, Video 00:13 - 00:24): Palm-locked Dribble, Crossovers, Neck-Roll, Back-Wrap & Toss ---
    _kf(0.0, patrol=-10.0, yaw=-0.20, torso_z=12.0, crouch=16.0,
        l_el=(-66, 42, 22), l_hd=(-24, 96, 42), r_el=(64, 46, 20), r_hd=(24, 96, 42),
        l_kn=(-38, -110, 18), l_ak=(-46, -20, 0), r_kn=(42, -110, 18), r_ak=(48, -20, 0),
        b_l=0.5, b_r=0.5, b_drop=0.0, b_free=0.0),
    _kf(0.5, patrol=2.0, yaw=0.04, lean_x=-6.0, torso_z=16.0, crouch=22.0,
        l_el=(-76, 46, 18), l_hd=(-68, 128, 36), r_el=(64, 34, 22), r_hd=(42, 62, 36),
        l_kn=(-48, -108, 22), l_ak=(-56, -20, 0), r_kn=(48, -108, 20), r_ak=(56, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=1.0, b_free=0.0),
    _kf(0.9, patrol=12.0, yaw=0.10, lean_x=10.0, sh_tilt=12.0, torso_z=10.0, crouch=12.0, head_x=-6.0,
        l_el=(-84, 16, 16), l_hd=(-92, 52, 30), r_el=(62, 20, 22), r_hd=(36, 12, 36),
        l_kn=(-46, -112, 18), l_ak=(-54, -20, 4), r_kn=(50, -112, 16), r_ak=(58, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=0.0, b_free=0.0),
    _kf(1.3, patrol=6.0, yaw=0.05, lean_x=4.0, torso_z=28.0, crouch=62.0, head_y=8.0,
        l_el=(-68, 52, 24), l_hd=(-18, 114, 38), r_el=(68, 52, 24), r_hd=(26, 112, 38),
        l_kn=(-56, -90, 36), l_ak=(-52, -20, -4), r_kn=(56, -90, 36), r_ak=(54, -20, 4),
        b_l=0.5, b_r=0.5, b_drop=1.0, b_free=0.0),
    _kf(1.7, patrol=-6.0, yaw=-0.12, lean_x=-12.0, sh_tilt=-12.0, torso_z=20.0, crouch=34.0,
        l_el=(-76, 34, 16), l_hd=(-92, 66, 26), r_el=(84, 22, 18), r_hd=(102, 64, 34),
        l_kn=(-56, -98, 28), l_ak=(-62, -20, 0), r_kn=(56, -100, 30), r_ak=(62, -20, 2),
        b_l=0.0, b_r=1.0, b_drop=0.0, b_free=0.0),
    _kf(2.1, patrol=-12.0, yaw=-0.05, lean_x=-4.0, torso_z=26.0, crouch=52.0,
        l_el=(-72, 48, 22), l_hd=(-24, 112, 38), r_el=(74, 48, 22), r_hd=(22, 110, 38),
        l_kn=(-54, -92, 34), l_ak=(-58, -20, 0), r_kn=(54, -92, 34), r_ak=(58, -20, 0),
        b_l=0.5, b_r=0.5, b_drop=1.0, b_free=0.0),
    _kf(2.5, patrol=-16.0, yaw=0.08, lean_x=12.0, sh_tilt=14.0, torso_z=14.0, crouch=22.0,
        l_el=(-92, 12, 16), l_hd=(-124, 38, 28), r_el=(68, 26, 20), r_hd=(52, 46, 32),
        l_kn=(-52, -102, 24), l_ak=(-60, -20, 0), r_kn=(54, -104, 22), r_ak=(62, -20, 2),
        b_l=1.0, b_r=0.0, b_drop=0.0, b_free=0.0),
    _kf(2.9, patrol=-6.0, yaw=0.04, lean_x=2.0, torso_z=30.0, crouch=64.0, head_y=8.0,
        l_el=(-62, 54, 24), l_hd=(-18, 116, 38), r_el=(62, 54, 24), r_hd=(24, 114, 38),
        l_kn=(-52, -88, 36), l_ak=(-48, -20, 0), r_kn=(52, -88, 36), r_ak=(50, -20, 0),
        b_l=0.6, b_r=0.4, b_drop=1.0, b_free=0.0),
    _kf(3.3, patrol=4.0, yaw=-0.10, lean_x=-10.0, sh_tilt=-10.0, torso_z=22.0, crouch=34.0,
        l_el=(-72, 42, 18), l_hd=(-74, 86, 28), r_el=(78, 30, 22), r_hd=(88, 84, 36),
        l_kn=(-54, -100, 28), l_ak=(-60, -20, 0), r_kn=(54, -100, 28), r_ak=(60, -20, 0),
        b_l=0.0, b_r=1.0, b_drop=0.0, b_free=0.0),
    _kf(3.7, patrol=-6.0, yaw=0.08, lean_x=8.0, sh_tilt=8.0, torso_z=22.0, crouch=38.0,
        l_el=(-76, 42, 20), l_hd=(-68, 106, 36), r_el=(74, 36, 18), r_hd=(78, 76, 28),
        l_kn=(-54, -100, 26), l_ak=(-58, -20, 0), r_kn=(46, -120, 32), r_ak=(50, -44, -12),
        b_l=1.0, b_r=0.0, b_drop=1.0, b_free=0.0),
    _kf(4.2, patrol=-12.0, yaw=0.14, lean_x=14.0, sh_tilt=12.0, torso_z=16.0, crouch=24.0,
        l_el=(-90, 18, 18), l_hd=(-108, 48, 30), r_el=(76, 28, 18), r_hd=(92, 64, 28),
        l_kn=(-58, -104, 24), l_ak=(-64, -20, 0), r_kn=(58, -104, 22), r_ak=(64, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=0.0, b_free=0.0),
    _kf(4.7, patrol=0.0, yaw=-0.04, lean_x=-4.0, torso_z=28.0, crouch=54.0,
        l_el=(-72, 52, 24), l_hd=(-20, 114, 38), r_el=(72, 52, 24), r_hd=(24, 110, 38),
        l_kn=(-54, -92, 36), l_ak=(-56, -20, 0), r_kn=(54, -92, 34), r_ak=(56, -20, 0),
        b_l=0.5, b_r=0.5, b_drop=1.0, b_free=0.0),
    _kf(5.1, patrol=8.0, yaw=-0.14, lean_x=-12.0, sh_tilt=-12.0, torso_z=16.0, crouch=26.0,
        l_el=(-84, 28, 18), l_hd=(-104, 62, 26), r_el=(90, 16, 18), r_hd=(112, 46, 30),
        l_kn=(-58, -102, 24), l_ak=(-64, -20, 0), r_kn=(60, -102, 26), r_ak=(66, -20, 0),
        b_l=0.0, b_r=1.0, b_drop=0.0, b_free=0.0),
    _kf(5.6, patrol=-4.0, yaw=0.12, lean_x=10.0, sh_tilt=10.0, torso_z=14.0, crouch=22.0,
        l_el=(-84, 24, 18), l_hd=(-92, 68, 32), r_el=(60, 28, 22), r_hd=(30, 42, 36),
        l_kn=(-44, -108, 20), l_ak=(-50, -20, 0), r_kn=(46, -108, 20), r_ak=(54, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=1.0, b_free=0.0),
    _kf(6.1, patrol=-8.0, yaw=0.0, lean_x=0.0, torso_z=12.0, crouch=12.0,
        l_el=(-68, 38, 22), l_hd=(-24, 72, 42), r_el=(66, 38, 22), r_hd=(24, 72, 42),
        l_kn=(-36, -112, 18), l_ak=(-42, -20, 0), r_kn=(38, -112, 18), r_ak=(44, -20, 0),
        b_l=0.5, b_r=0.5, b_drop=0.0, b_free=0.0),
    _kf(6.6, patrol=-14.0, yaw=0.10, lean_x=6.0, sh_tilt=10.0, torso_z=6.0, crouch=8.0,
        l_el=(-78, -22, 18), l_hd=(-52, -52, 24), r_el=(58, 34, 20), r_hd=(36, 52, 34),
        l_kn=(-42, -114, 14), l_ak=(-48, -20, 0), r_kn=(44, -114, 14), r_ak=(50, -20, 0),
        ball=(-28, -365, -14), b_l=1.0, b_r=0.0, b_drop=0.0, b_free=0.4),
    _kf(7.0, patrol=-18.0, yaw=0.0, lean_x=0.0, torso_z=4.0, crouch=6.0, head_y=4.0,
        l_el=(-82, -36, 4), l_hd=(-34, -64, -14), r_el=(80, -30, 6), r_hd=(34, -60, -14),
        l_kn=(-42, -115, 14), l_ak=(-48, -20, 0), r_kn=(44, -115, 14), r_ak=(50, -20, 0),
        ball=(0, -368, -24), b_l=0.5, b_r=0.5, b_drop=0.0, b_free=1.0),
    _kf(7.4, patrol=-12.0, yaw=-0.10, lean_x=-6.0, sh_tilt=-8.0, torso_z=8.0, crouch=10.0,
        l_el=(-68, 28, 18), l_hd=(-38, 42, 34), r_el=(74, -14, 18), r_hd=(58, -40, 28),
        l_kn=(-42, -114, 16), l_ak=(-48, -20, 0), r_kn=(44, -114, 16), r_ak=(50, -20, 0),
        ball=(38, -356, 20), b_l=0.0, b_r=1.0, b_drop=0.0, b_free=0.0),
    _kf(7.9, patrol=-6.0, yaw=-0.42, lean_x=-4.0, torso_z=14.0, crouch=18.0,
        l_el=(-62, 38, 22), l_hd=(-22, 68, 40), r_el=(64, 38, 22), r_hd=(22, 68, 40),
        l_kn=(-40, -110, 20), l_ak=(-46, -20, 0), r_kn=(42, -110, 20), r_ak=(48, -20, 0),
        b_l=0.5, b_r=0.5, b_drop=0.0, b_free=0.0),
    _kf(8.4, patrol=-20.0, yaw=-1.25, lean_x=-4.0, torso_z=18.0, crouch=24.0,
        l_el=(-64, 24, -12), l_hd=(-18, 62, -32), r_el=(64, 18, -14), r_hd=(20, 62, -32),
        l_kn=(-38, -108, 22), l_ak=(-42, -20, 4), r_kn=(40, -108, 18), r_ak=(44, -20, -4),
        ball=(0, -228, -28), b_l=0.5, b_r=0.5, b_drop=0.0, b_free=1.0),
    _kf(8.9, patrol=-26.0, yaw=-0.25, lean_x=8.0, torso_z=18.0, crouch=26.0,
        l_el=(-82, 20, 18), l_hd=(-88, 62, 34), r_el=(68, 34, 16), r_hd=(72, 68, 24),
        l_kn=(-46, -106, 22), l_ak=(-52, -20, 0), r_kn=(46, -106, 20), r_ak=(52, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=0.0, b_free=0.0),
    _kf(9.4, patrol=-22.0, yaw=0.0, lean_x=0.0, torso_z=16.0, crouch=22.0,
        l_el=(-66, 38, 22), l_hd=(-24, 74, 42), r_el=(66, 38, 22), r_hd=(24, 74, 42),
        l_kn=(-42, -110, 18), l_ak=(-48, -20, 0), r_kn=(42, -110, 18), r_ak=(48, -20, 0),
        b_l=0.5, b_r=0.5, b_drop=0.0, b_free=0.0),
    _kf(9.9, patrol=-16.0, yaw=0.10, lean_x=8.0, sh_tilt=12.0, torso_z=6.0, crouch=6.0,
        l_el=(-84, -22, 18), l_hd=(-88, -62, 26), r_el=(74, 24, 16), r_hd=(82, 56, 24),
        l_kn=(-42, -114, 16), l_ak=(-48, -20, 0), r_kn=(44, -114, 16), r_ak=(50, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=0.0, b_free=0.0),
    _kf(10.4, patrol=-18.0, yaw=0.06, lean_x=4.0, sh_tilt=6.0, torso_z=6.0, crouch=8.0,
        l_el=(-94, -36, 14), l_hd=(-128, -58, 22), r_el=(86, -12, 16), r_hd=(106, -34, 26),
        l_kn=(-44, -114, 16), l_ak=(-50, -20, 0), r_kn=(46, -114, 16), r_ak=(52, -20, 0),
        ball=(-195, -310, 24), b_l=1.0, b_r=0.0, b_drop=0.0, b_free=1.0),

    # --- Act 2 (10.6s - 14.0s, Video 00:24 - 00:28): Arm Sweep -> 180° Back Turn -> Wide "铁山靠" -> Spin Front ---
    _kf(10.8, patrol=-16.0, yaw=0.18, torso_z=6.0, crouch=6.0,
        l_el=(-84, -32, 16), l_hd=(-56, -78, 26), r_el=(84, -32, 16), r_hd=(52, -78, 26),
        l_kn=(-40, -114, 16), l_ak=(-46, -20, 0), r_kn=(40, -114, 16), r_ak=(46, -20, 0),
        ball=(-220, -165, 22), b_free=1.0),
    _kf(11.3, patrol=-8.0, yaw=math.pi, torso_z=14.0, crouch=16.0,
        l_el=(-70, 32, 18), l_hd=(-46, 56, 30), r_el=(70, 26, 18), r_hd=(48, 48, 30),
        l_kn=(-46, -110, 20), l_ak=(-52, -20, 0), r_kn=(52, -138, 22), r_ak=(60, -68, -28),
        ball=(-220, -24, 22), b_free=1.0),
    _kf(11.8, patrol=6.0, yaw=math.pi, lean_x=-14.0, chest_x=-18.0, sh_tilt=-14.0, torso_z=28.0, hip_x=18.0, crouch=46.0,
        l_el=(-62, 42, 24), l_hd=(-24, 62, 36), r_el=(62, 42, 24), r_hd=(24, 62, 36),
        l_kn=(-78, -98, 26), l_ak=(-88, -20, 0), r_kn=(78, -98, 26), r_ak=(88, -20, 0),
        ball=(-220, -90, 22), b_free=1.0),
    _kf(12.3, patrol=10.0, yaw=math.pi, lean_x=18.0, chest_x=22.0, sh_tilt=18.0, torso_z=34.0, hip_x=-22.0, crouch=58.0,
        l_el=(-62, 46, 24), l_hd=(-24, 64, 36), r_el=(62, 46, 24), r_hd=(24, 64, 36),
        l_kn=(-82, -92, 28), l_ak=(-90, -20, 0), r_kn=(82, -92, 28), r_ak=(90, -20, 0),
        ball=(-220, -24, 22), b_free=1.0),
    _kf(12.8, patrol=12.0, yaw=math.pi, lean_x=-18.0, chest_x=-22.0, sh_tilt=-16.0, torso_z=24.0, hip_x=22.0, crouch=42.0,
        l_el=(-64, 42, 24), l_hd=(-24, 60, 36), r_el=(64, 42, 24), r_hd=(24, 60, 36),
        l_kn=(-78, -100, 24), l_ak=(-86, -20, 0), r_kn=(78, -100, 24), r_ak=(86, -20, 0),
        ball=(-220, -88, 22), b_free=1.0),
    _kf(13.4, patrol=6.0, yaw=math.pi + 0.65, lean_x=8.0, torso_z=14.0, crouch=16.0,
        l_el=(-76, 30, 18), l_hd=(-64, 58, 30), r_el=(74, 22, 18), r_hd=(58, 48, 30),
        l_kn=(-42, -110, 16), l_ak=(-46, -20, 0), r_kn=(54, -142, -16), r_ak=(68, -76, -46),
        ball=(-220, -24, 22), b_free=1.0),
    _kf(13.9, patrol=0.0, yaw=math.pi * 2.0 - 0.12, torso_z=10.0, crouch=12.0,
        l_el=(-94, 10, 14), l_hd=(-126, 22, 24), r_el=(72, 28, 18), r_hd=(54, 52, 30),
        l_kn=(-42, -112, 16), l_ak=(-48, -20, 0), r_kn=(42, -112, 16), r_ak=(48, -20, 0),
        ball=(-220, -86, 22), b_free=1.0),

    # --- Act 3 (14.0s - 18.8s, Video 00:28 - 00:36): Groove -> HIGH JUMP TUCK -> "鸡你太美" Cross-Arm & W-Arms ---
    _kf(14.4, patrol=2.0, yaw=math.pi * 2.0 + 0.10, lean_x=6.0, chest_x=10.0, hip_x=-10.0, crouch=18.0,
        l_el=(-62, 42, 20), l_hd=(-28, 76, 34), r_el=(62, 42, 20), r_hd=(28, 76, 34),
        l_kn=(-40, -110, 18), l_ak=(-46, -20, 0), r_kn=(40, -110, 18), r_ak=(46, -20, 0),
        ball=(-220, -24, 22), b_free=1.0),
    _kf(14.8, patrol=4.0, yaw=math.pi * 2.0, torso_z=20.0, crouch=40.0,
        l_el=(-76, 18, 8), l_hd=(-86, 16, 20), r_el=(76, 18, 8), r_hd=(86, 16, 20),
        l_kn=(-46, -98, 28), l_ak=(-50, -20, 0), r_kn=(46, -98, 28), r_ak=(50, -20, 0),
        ball=(-220, -80, 22), b_free=1.0),
    _kf(15.25, patrol=2.0, yaw=math.pi * 2.0, torso_z=8.0, crouch=16.0, jump=116.0,
        l_el=(-84, -12, 16), l_hd=(-72, -52, 26), r_el=(84, -12, 16), r_hd=(72, -52, 26),
        l_kn=(-48, -164, 46), l_ak=(-40, -90, 16), r_kn=(48, -164, 46), r_ak=(40, -90, 16),
        ball=(-220, -94, 22), b_free=1.0),
    _kf(15.7, patrol=4.0, yaw=math.pi * 2.0, torso_z=22.0, crouch=42.0, jump=0.0,
        l_el=(-72, 22, 20), l_hd=(-52, 34, 34), r_el=(72, 22, 20), r_hd=(52, 34, 34),
        l_kn=(-46, -100, 26), l_ak=(-50, -20, 0), r_kn=(46, -100, 26), r_ak=(50, -20, 0),
        ball=(-220, -24, 22), b_free=1.0),
    _kf(16.2, patrol=0.0, yaw=math.pi * 2.0, torso_z=12.0, crouch=22.0,
        l_el=(-64, 34, 24), l_hd=(14, 26, 38), r_el=(64, 34, 24), r_hd=(-14, 26, 36),
        l_kn=(-66, -104, 22), l_ak=(-76, -20, 0), r_kn=(66, -104, 22), r_ak=(76, -20, 0),
        ball=(-220, -92, 22), b_free=1.0),
    _kf(16.8, patrol=6.0, yaw=math.pi * 2.0 - 0.12, lean_x=-10.0, sh_tilt=-10.0, torso_z=12.0, crouch=22.0,
        l_el=(-62, 26, 22), l_hd=(-6, 24, 36), r_el=(94, 14, 16), r_hd=(134, 26, 24),
        l_kn=(-68, -104, 22), l_ak=(-78, -20, 0), r_kn=(68, -104, 22), r_ak=(78, -20, 0),
        ball=(-220, -24, 22), b_free=1.0),
    _kf(17.4, patrol=4.0, yaw=math.pi * 2.0, lean_x=-8.0, sh_tilt=-12.0, torso_z=28.0, crouch=74.0, head_y=8.0,
        l_el=(-62, 54, 22), l_hd=(-24, 96, 34), r_el=(74, 62, 20), r_hd=(82, 118, 32),
        l_kn=(-82, -88, 24), l_ak=(-98, -20, 0), r_kn=(76, -86, 32), r_ak=(84, -20, 0),
        ball=(-220, -88, 22), b_free=1.0),
    _kf(18.0, patrol=8.0, yaw=math.pi * 2.0 + 0.14, lean_x=10.0, chest_x=16.0, sh_tilt=14.0, hip_x=-16.0, crouch=24.0,
        l_el=(-76, 18, 18), l_hd=(-72, -48, 26), r_el=(76, 18, 18), r_hd=(72, -48, 26),
        l_kn=(-62, -104, 22), l_ak=(-72, -20, 0), r_kn=(62, -104, 22), r_ak=(72, -20, 0),
        ball=(-210, -24, 22), b_free=1.0),
    _kf(18.5, patrol=12.0, yaw=math.pi * 2.0 - 0.16, lean_x=-12.0, chest_x=-18.0, sh_tilt=-14.0, hip_x=16.0, crouch=26.0,
        l_el=(-82, 4, 18), l_hd=(-72, -52, 26), r_el=(82, 4, 18), r_hd=(72, -52, 26),
        l_kn=(-62, -104, 22), l_ak=(-72, -20, 0), r_kn=(62, -104, 22), r_ak=(72, -20, 0),
        ball=(-188, -88, 22), b_free=1.0),

    # --- Act 4 (18.8s - 24.0s, Video 00:41 - 00:45 + Kick-Back Catch & Shimmy): High Side Kick -> Ball Kick-Catch -> Loop! ---
    _kf(19.3, patrol=-8.0, yaw=math.pi * 2.0 + 0.15, lean_x=28.0, sh_tilt=18.0, torso_z=8.0, hip_x=-14.0, crouch=16.0, head_x=-10.0,
        l_el=(-76, 24, 18), l_hd=(-72, 58, 28), r_el=(64, 34, 18), r_hd=(48, 72, 28),
        l_kn=(-84, -158, 18), l_ak=(-136, -138, 24), r_kn=(32, -112, 16), r_ak=(36, -20, 0),
        ball=(-148, -142, 28), b_free=1.0),
    _kf(19.9, patrol=-6.0, yaw=math.pi * 2.5, lean_x=8.0, torso_z=12.0, crouch=14.0,
        l_el=(-72, 26, 20), l_hd=(-48, 48, 32), r_el=(72, 26, 20), r_hd=(48, 48, 32),
        l_kn=(-54, -112, 18), l_ak=(-66, -34, 6), r_kn=(38, -112, 16), r_ak=(42, -20, 0),
        ball=(-112, -295, 30), b_free=1.0),
    _kf(20.5, patrol=0.0, yaw=math.pi * 3.25, torso_z=12.0, crouch=16.0,
        l_el=(-70, 28, 20), l_hd=(-42, 52, 34), r_el=(70, 28, 20), r_hd=(42, 52, 34),
        l_kn=(-42, -110, 18), l_ak=(-48, -20, 0), r_kn=(46, -136, 36), r_ak=(52, -74, 18),
        ball=(-74, -275, 36), b_free=1.0),
    _kf(21.1, patrol=4.0, yaw=math.pi * 4.0 - 0.12, lean_x=-6.0, sh_tilt=-10.0, torso_z=12.0, crouch=18.0,
        l_el=(-84, -8, 16), l_hd=(-88, 28, 30), r_el=(84, -4, 16), r_hd=(82, 36, 28),
        l_kn=(-54, -108, 20), l_ak=(-62, -20, 0), r_kn=(54, -108, 20), r_ak=(62, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=0.0, b_free=0.0),
    _kf(21.8, patrol=6.0, yaw=math.pi * 4.0 + 0.10, lean_x=10.0, chest_x=18.0, sh_tilt=16.0, hip_x=-18.0, crouch=26.0, head_x=-8.0,
        l_el=(-74, 34, 20), l_hd=(-64, 96, 36), r_el=(74, 28, 20), r_hd=(48, 54, 34),
        l_kn=(-56, -104, 22), l_ak=(-64, -20, 0), r_kn=(56, -104, 22), r_ak=(64, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=1.0, b_free=0.0),
    _kf(22.5, patrol=0.0, yaw=math.pi * 4.0 - 0.14, lean_x=-10.0, chest_x=-18.0, sh_tilt=-16.0, hip_x=18.0, crouch=22.0, head_x=8.0,
        l_el=(-76, 28, 20), l_hd=(-72, 62, 36), r_el=(74, 28, 20), r_hd=(44, 56, 34),
        l_kn=(-52, -104, 22), l_ak=(-60, -20, 0), r_kn=(52, -104, 22), r_ak=(60, -20, 0),
        b_l=1.0, b_r=0.0, b_drop=0.0, b_free=0.0),
    _kf(23.2, patrol=-6.0, yaw=math.pi * 4.0 - 0.18, lean_x=2.0, chest_x=6.0, sh_tilt=6.0, hip_x=-6.0, crouch=18.0,
        l_el=(-72, 36, 22), l_hd=(-38, 102, 40), r_el=(68, 38, 20), r_hd=(36, 86, 38),
        l_kn=(-46, -108, 20), l_ak=(-54, -20, 0), r_kn=(48, -108, 20), r_ak=(54, -20, 0),
        b_l=0.6, b_r=0.4, b_drop=1.0, b_free=0.0),
    _kf(24.0, patrol=-10.0, yaw=math.pi * 4.0 - 0.20, torso_z=12.0, crouch=16.0,
        l_el=(-66, 42, 22), l_hd=(-24, 96, 42), r_el=(64, 46, 20), r_hd=(24, 96, 42),
        l_kn=(-38, -110, 18), l_ak=(-46, -20, 0), r_kn=(42, -110, 18), r_ak=(48, -20, 0),
        b_l=0.5, b_r=0.5, b_drop=0.0, b_free=0.0),
)


class IconMosaicChoreographer:
    """Arranges ALL desktop icons into a 1:1 Cai Xukun BV15g411r7Av basketball & dance routine."""

    GATHER_DURATION_SEC = 1.35
    RESTORE_DURATION_SEC = 0.85
    CYCLE_DURATION_SEC = 24.0

    def __init__(self) -> None:
        self._times: list[float] = [kf[0] for kf in _BV15G411R7AV_KEYFRAMES]
        self._n_kf = len(self._times)
        self._n_ch = len(_CHANNEL_NAMES)
        self._tangents: list[list[float]] = []
        n = self._n_kf
        for ch_idx in range(self._n_ch):
            vals = [kf[ch_idx + 1] for kf in _BV15G411R7AV_KEYFRAMES]
            slopes = [
                (vals[k + 1] - vals[k]) / max(1e-6, self._times[k + 1] - self._times[k])
                for k in range(n - 1)
            ]
            m = [0.0] * n
            for k in range(1, n - 1):
                d0, d1 = slopes[k - 1], slopes[k]
                if d0 * d1 > 0.0:
                    m[k] = (2.0 * d0 * d1) / (d0 + d1)
            d_last, d_first = slopes[-1], slopes[0]
            m_wrap = (2.0 * d_last * d_first) / (d_last + d_first) if (d_last * d_first > 0.0) else 0.0
            m[0] = m_wrap
            m[-1] = m_wrap
            self._tangents.append(m)

        # Transpose tangents by keyframe for cache-friendly inner interpolation loop
        self._kf_tangents: list[tuple[float, ...]] = [
            tuple(self._tangents[ch][k] for ch in range(self._n_ch))
            for k in range(n)
        ]
        self._base_pose = self._sample_pose_list(0.0)

    def _sample_pose_list(self, cycle_sec: float) -> list[float]:
        t = cycle_sec % self.CYCLE_DURATION_SEC
        k = bisect_right(self._times, t) - 1
        k = max(0, min(self._n_kf - 2, k))

        t0 = self._times[k]
        t1 = self._times[k + 1]
        h = max(1e-6, t1 - t0)
        u = max(0.0, min(1.0, (t - t0) / h))
        u2 = u * u
        u3 = u2 * u
        h00 = 2.0 * u3 - 3.0 * u2 + 1.0
        h10 = (u3 - 2.0 * u2 + u) * h
        h01 = -2.0 * u3 + 3.0 * u2
        h11 = (u3 - u2) * h

        kf0 = _BV15G411R7AV_KEYFRAMES[k]
        kf1 = _BV15G411R7AV_KEYFRAMES[k + 1]
        tan0 = self._kf_tangents[k]
        tan1 = self._kf_tangents[k + 1]
        return [
            h00 * kf0[ch + 1] + h10 * tan0[ch] + h01 * kf1[ch + 1] + h11 * tan1[ch]
            for ch in range(self._n_ch)
        ]

    def _sample_pose(self, cycle_sec: float) -> dict[str, float]:
        """Return named channel mapping for diagnostics/tests (hot path uses _sample_pose_list)."""
        return dict(zip(_CHANNEL_NAMES, self._sample_pose_list(cycle_sec)))

    def _eval_pose_at_elapsed(self, elapsed_sec: float) -> list[float]:
        live = self._sample_pose_list(elapsed_sec)
        if elapsed_sec >= self.GATHER_DURATION_SEC:
            return live
        motion_blend = smoothstep(elapsed_sec / self.GATHER_DURATION_SEC)
        if motion_blend >= 0.9999:
            return live
        base = self._base_pose
        for ch in range(self._n_ch):
            live[ch] = base[ch] + (live[ch] - base[ch]) * motion_blend
        return live

    @staticmethod
    def ground_y_for_arena(arena_h: float) -> float:
        raw_scale = min(1.15, max(0.55, (arena_h - 64.0) / 620.0))
        return min(arena_h - 36.0, arena_h * 0.5 + 260.0 * raw_scale)

    def _compute_skeleton_points(
        self,
        elapsed_sec: float,
        arena_w: float,
        arena_h: float,
    ) -> list[tuple[float, float, float, str]]:
        raw_scale = min(1.15, max(0.55, (arena_h - 64.0) / 620.0))
        ground_y = self.ground_y_for_arena(arena_h)
        scale = min(raw_scale, max(0.48, (ground_y - 32.0) / 610.0))
        base_x = arena_w * 0.5

        p = self._eval_pose_at_elapsed(elapsed_sec)
        patrol = p[_CH_PATROL]
        yaw = p[_CH_YAW]
        cos_y = math.cos(yaw)
        sin_y = math.sin(yaw)
        lean_x = p[_CH_LEAN_X]
        chest_x = p[_CH_CHEST_X]
        sh_tilt = p[_CH_SH_TILT]
        torso_z = p[_CH_TORSO_Z]
        hip_x = p[_CH_HIP_X]
        crouch = p[_CH_CROUCH]
        jump_lift = p[_CH_JUMP]
        head_tilt_x = p[_CH_HEAD_X]
        head_bob_y = p[_CH_HEAD_Y]
        hair_sway = math.sin(elapsed_sec * 6.2) * 5.0 * min(1.0, elapsed_sec / self.GATHER_DURATION_SEC)

        cx = base_x + patrol * scale

        def pt3(dx: float, dy: float, dz: float, role: str) -> tuple[float, float, float, str]:
            rx = dx * cos_y + dz * sin_y
            rz = -dx * sin_y + dz * cos_y
            px = cx + rx * scale
            py = ground_y + (dy - jump_lift) * scale
            return (px, py, rz, role)

        def interp_limb(
            p0: tuple[float, float, float],
            p1: tuple[float, float, float],
            p2: tuple[float, float, float],
            seg1_range: range,
            seg2_range: range,
            limb_role: str,
            end_point_role: str | None = None,
        ) -> list[tuple[float, float, float, str]]:
            out: list[tuple[float, float, float, str]] = []
            for i in seg1_range:
                f = i / 3.0
                out.append(pt3(
                    p0[0] + (p1[0] - p0[0]) * f,
                    p0[1] + (p1[1] - p0[1]) * f,
                    p0[2] + (p1[2] - p0[2]) * f,
                    limb_role,
                ))
            for i in seg2_range:
                f = i / 3.0
                out.append(pt3(
                    p1[0] + (p2[0] - p1[0]) * f,
                    p1[1] + (p2[1] - p1[1]) * f,
                    p1[2] + (p2[2] - p1[2]) * f,
                    limb_role,
                ))
            if end_point_role is not None:
                out.append(pt3(p2[0], p2[1], p2[2], end_point_role))
            return out

        pts: list[tuple[float, float, float, str]] = []

        hip_y = -212.0 + crouch
        sh_y = -330.0 + crouch * 0.85
        head_cy = -396.0 + crouch * 0.72 + head_bob_y
        upper_x = lean_x + chest_x
        head_x = lean_x + chest_x * 0.75 + head_tilt_x
        head_z = torso_z * 1.1

        # 1. Silver-ash middle-parted curtain hair (16 icons)
        pts.extend([
            pt3(head_x + hair_sway * 0.20, head_cy - 64.0, head_z - 22.0, "hair"),
            pt3(head_x - 22.0 + hair_sway * 0.25, head_cy - 38.0, head_z - 26.0, "hair"),
            pt3(head_x + 22.0 + hair_sway * 0.25, head_cy - 38.0, head_z - 26.0, "hair"),
            pt3(head_x + hair_sway * 0.25, head_cy - 10.0, head_z - 26.0, "hair"),
            pt3(head_x - 20.0 + hair_sway * 0.30, head_cy + 14.0, head_z - 24.0, "hair"),
            pt3(head_x + 20.0 + hair_sway * 0.30, head_cy + 14.0, head_z - 24.0, "hair"),
            pt3(head_x - 24.0 + hair_sway * 0.35, head_cy - 54.0, head_z + 2.0, "hair"),
            pt3(head_x + 24.0 + hair_sway * 0.35, head_cy - 54.0, head_z + 2.0, "hair"),
            pt3(head_x - 44.0 + hair_sway * 0.50, head_cy - 38.0, head_z + 6.0, "hair"),
            pt3(head_x + 44.0 + hair_sway * 0.50, head_cy - 38.0, head_z + 6.0, "hair"),
            pt3(head_x - 24.0 + hair_sway * 0.35, head_cy - 30.0, head_z + 14.0, "hair"),
            pt3(head_x + 24.0 + hair_sway * 0.35, head_cy - 30.0, head_z + 14.0, "hair"),
            pt3(head_x - 50.0 + hair_sway * 0.75, head_cy - 10.0, head_z + 8.0, "hair"),
            pt3(head_x + 50.0 + hair_sway * 0.75, head_cy - 10.0, head_z + 8.0, "hair"),
            pt3(head_x - 40.0 + hair_sway * 0.90, head_cy + 14.0, head_z + 6.0, "hair"),
            pt3(head_x + 40.0 + hair_sway * 0.90, head_cy + 14.0, head_z + 6.0, "hair"),
        ])

        # 2. Clean open face (6 icons)
        pts.extend([
            pt3(head_x, head_cy - 20.0, head_z + 10.0, "head"),
            pt3(head_x - 16.0, head_cy - 2.0, head_z + 14.0, "head"),
            pt3(head_x + 16.0, head_cy - 2.0, head_z + 14.0, "head"),
            pt3(head_x, head_cy + 8.0, head_z + 16.0, "head"),
            pt3(head_x - 12.0, head_cy + 22.0, head_z + 14.0, "head"),
            pt3(head_x + 12.0, head_cy + 22.0, head_z + 14.0, "head"),
        ])

        # 3. Black Turtleneck Sweater (12 icons)
        l_sh = (upper_x - 52.0, sh_y - sh_tilt, torso_z)
        r_sh = (upper_x + 52.0, sh_y + sh_tilt, torso_z)
        mid_x = (upper_x + hip_x) * 0.5
        mid_z = torso_z * 0.55
        low_x = upper_x * 0.22 + hip_x * 0.78
        low_z = torso_z * 0.25
        pts.extend([
            pt3(upper_x, sh_y - 20.0, torso_z + 8.0, "shirt"),
            pt3(upper_x, sh_y - 20.0, torso_z - 10.0, "shirt"),
            pt3(upper_x, sh_y + 4.0, torso_z + 6.0, "shirt"),
            pt3(upper_x - 46.0, sh_y + 6.0 - sh_tilt * 0.7, torso_z + 4.0, "shirt"),
            pt3(upper_x + 46.0, sh_y + 6.0 + sh_tilt * 0.7, torso_z + 4.0, "shirt"),
            pt3(mid_x, sh_y + 46.0, mid_z + 8.0, "shirt"),
            pt3(mid_x - 40.0, sh_y + 46.0, mid_z + 4.0, "shirt"),
            pt3(mid_x + 40.0, sh_y + 46.0, mid_z + 4.0, "shirt"),
            pt3(low_x, sh_y + 88.0, low_z + 8.0, "shirt"),
            pt3(mid_x - 24.0, sh_y + 38.0, mid_z - 12.0, "shirt"),
            pt3(mid_x + 24.0, sh_y + 38.0, mid_z - 12.0, "shirt"),
            pt3(low_x, sh_y + 72.0, low_z - 12.0, "shirt"),
        ])

        # 4. Crisp Slim White Suspenders (right strap slips off shoulder onto arm during 10.4s..23.2s)
        cycle_t = elapsed_sec % self.CYCLE_DURATION_SEC
        if elapsed_sec < self.GATHER_DURATION_SEC:
            strap_slip = 0.0
        elif 10.4 <= cycle_t < 11.4:
            strap_slip = smoothstep((cycle_t - 10.4) / 1.0)
        elif 11.4 <= cycle_t < 22.0:
            strap_slip = 1.0
        elif 22.0 <= cycle_t < 23.2:
            strap_slip = smoothstep(1.0 - (cycle_t - 22.0) / 1.2)
        else:
            strap_slip = 0.0

        l_elbow = (upper_x + p[_CH_L_EL_X], sh_y + p[_CH_L_EL_Y], torso_z + p[_CH_L_EL_Z])
        l_hand = (upper_x + p[_CH_L_HD_X], sh_y + p[_CH_L_HD_Y], torso_z + p[_CH_L_HD_Z])
        r_elbow = (upper_x + p[_CH_R_EL_X], sh_y + p[_CH_R_EL_Y], torso_z + p[_CH_R_EL_Z])
        r_hand = (upper_x + p[_CH_R_HD_X], sh_y + p[_CH_R_HD_Y], torso_z + p[_CH_R_HD_Z])

        inv_slip = 1.0 - strap_slip
        ls_top = (
            (upper_x - 26.0) * inv_slip + ((l_sh[0] + l_elbow[0]) * 0.5) * strap_slip,
            (sh_y + 6.0 - sh_tilt * 0.4) * inv_slip + ((l_sh[1] + l_elbow[1]) * 0.5 + 8.0) * strap_slip,
            (torso_z + 17.0) * inv_slip + (l_elbow[2] + 10.0) * strap_slip,
        )
        ls_mid = (
            (mid_x - 26.0) * inv_slip + (l_elbow[0] * 0.55 + (hip_x - 26.0) * 0.45) * strap_slip,
            (sh_y + 46.0) * inv_slip + (l_elbow[1] * 0.55 + (hip_y - 4.0) * 0.45) * strap_slip,
            (mid_z + 17.0) * inv_slip + (l_elbow[2] + 8.0) * strap_slip,
        )
        ls_low = (
            (low_x - 26.0) * inv_slip + (hip_x - 28.0) * strap_slip,
            (sh_y + 86.0) * inv_slip + (hip_y - 4.0) * strap_slip,
            low_z + 17.0,
        )

        pts.extend([
            pt3(ls_top[0], ls_top[1], ls_top[2], "suspender"),
            pt3(ls_mid[0], ls_mid[1], ls_mid[2], "suspender"),
            pt3(ls_low[0], ls_low[1], ls_low[2], "suspender"),
            pt3(upper_x + 26.0, sh_y + 6.0 + sh_tilt * 0.4, torso_z + 17.0, "suspender"),
            pt3(mid_x + 26.0, sh_y + 46.0, mid_z + 17.0, "suspender"),
            pt3(low_x + 26.0, sh_y + 86.0, low_z + 17.0, "suspender"),
            pt3(upper_x, sh_y + 22.0, torso_z + 18.0, "necklace"),
            pt3(upper_x - 22.0, sh_y + 12.0 - sh_tilt * 0.3, torso_z - 18.0, "suspender"),
            pt3(upper_x + 22.0, sh_y + 12.0 + sh_tilt * 0.3, torso_z - 18.0, "suspender"),
            pt3(mid_x, sh_y + 46.0, mid_z - 19.0, "suspender"),
            pt3(mid_x, sh_y + 82.0, low_z - 19.0, "suspender"),
        ])

        # 5. Trousers Pelvis Waistband (3 icons)
        pts.extend([
            pt3(hip_x - 24.0, hip_y - 2.0, 8.0, "leg"),
            pt3(hip_x, hip_y - 4.0, 10.0, "leg"),
            pt3(hip_x + 24.0, hip_y - 2.0, 8.0, "leg"),
        ])

        # 6. Articulated Black-Sleeved Arms + Skin Hands (6 + 6 = 12 icons)
        pts.extend(interp_limb(l_sh, l_elbow, l_hand, range(1, 3), range(3), "arm", "hand"))
        pts.extend(interp_limb(r_sh, r_elbow, r_hand, range(1, 3), range(3), "arm", "hand"))

        # 7. Grey Plaid Trousers & Black Boots (9 + 9 = 18 icons)
        l_hip = (hip_x - 28.0, hip_y + 14.0, 0.0)
        l_knee = (p[_CH_L_KN_X], p[_CH_L_KN_Y], p[_CH_L_KN_Z])
        l_ankle = (p[_CH_L_AK_X], p[_CH_L_AK_Y], p[_CH_L_AK_Z])
        pts.extend(interp_limb(l_hip, l_knee, l_ankle, range(3), range(4), "leg"))
        pts.append(pt3(l_ankle[0] - 4.0, l_ankle[1] + 10.0, l_ankle[2] + 6.0, "shoe"))
        pts.append(pt3(l_ankle[0] - 18.0, l_ankle[1] + 12.0, l_ankle[2] + 16.0, "shoe"))

        r_hip = (hip_x + 28.0, hip_y + 14.0, 0.0)
        r_knee = (p[_CH_R_KN_X], p[_CH_R_KN_Y], p[_CH_R_KN_Z])
        r_ankle = (p[_CH_R_AK_X], p[_CH_R_AK_Y], p[_CH_R_AK_Z])
        pts.extend(interp_limb(r_hip, r_knee, r_ankle, range(3), range(4), "leg"))
        pts.append(pt3(r_ankle[0] + 4.0, r_ankle[1] + 10.0, r_ankle[2] + 6.0, "shoe"))
        pts.append(pt3(r_ankle[0] + 18.0, r_ankle[1] + 12.0, r_ankle[2] + 16.0, "shoe"))

        # 8. Palm-locked Basketball!
        lh_x, lh_y, lh_z, _ = pt3(l_hand[0], l_hand[1], l_hand[2], "hand")
        rh_x, rh_y, rh_z, _ = pt3(r_hand[0], r_hand[1], r_hand[2], "hand")
        b_l = max(0.0, p[_CH_B_L])
        b_r = max(0.0, p[_CH_B_R])
        w_sum = max(1e-4, b_l + b_r)
        wl = b_l / w_sum
        wr = b_r / w_sum

        palm_x = lh_x * wl + rh_x * wr
        palm_y = lh_y * wl + rh_y * wr
        palm_z = lh_z * wl + rh_z * wr

        two_hand_tightness = 1.0 - abs(wl - wr)
        hand_ball_x = palm_x
        hand_ball_y = palm_y + (6.0 + 18.0 * (1.0 - two_hand_tightness)) * scale
        hand_ball_z = palm_z + 14.0

        b_drop = max(0.0, min(1.0, p[_CH_B_DROP]))
        floor_ball_y = ground_y - 24.0 * scale
        bounce_ball_x = hand_ball_x
        bounce_ball_y = hand_ball_y + (floor_ball_y - hand_ball_y) * b_drop
        bounce_ball_z = hand_ball_z

        b_free = max(0.0, min(1.0, p[_CH_B_FREE]))
        if 6.3 <= cycle_t <= 9.0:
            fx, fy, fz, _ = pt3(p[_CH_BALL_X], p[_CH_BALL_Y], p[_CH_BALL_Z], "ball")
        else:
            fx = base_x + p[_CH_BALL_X] * scale
            fy = ground_y + p[_CH_BALL_Y] * scale
            fz = p[_CH_BALL_Z]

        bx = bounce_ball_x + (fx - bounce_ball_x) * b_free
        by = bounce_ball_y + (fy - bounce_ball_y) * b_free
        bz = bounce_ball_z + (fz - bounce_ball_z) * b_free
        pts.append((bx, by, bz, "ball"))
        return pts

    def compute_placements(
        self,
        elapsed_sec: float,
        arena_w: float,
        arena_h: float,
        icon_count: int,
        start_positions: list[tuple[float, float]] | None = None,
    ) -> list[MosaicIconPlacement]:
        """Compute animated positions for ALL `icon_count` desktop icons."""
        if icon_count <= 0:
            return []

        skeleton = self._compute_skeleton_points(elapsed_sec, arena_w, arena_h)
        body_pts = skeleton[:-1]
        ball_pt = skeleton[-1]

        targets: list[tuple[float, float, float, str]] = []
        if icon_count == 1:
            targets = [ball_pt]
        elif icon_count <= len(skeleton):
            body_needed = icon_count - 1
            step = len(body_pts) / body_needed
            for i in range(body_needed):
                targets.append(body_pts[int(i * step) % len(body_pts)])
            targets.append(ball_pt)
        else:
            targets.extend(body_pts)
            extra = icon_count - len(skeleton)
            for k in range(extra):
                a = body_pts[k % len(body_pts)]
                b = body_pts[(k + 1) % len(body_pts)]
                if a[3] == b[3] and math.hypot(a[0] - b[0], a[1] - b[1]) < 120.0:
                    targets.append(((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5, (a[2] + b[2]) * 0.5, a[3]))
                else:
                    angle = (k * 2.39996) % (2.0 * math.pi)
                    targets.append((a[0] + math.cos(angle) * 16.0, a[1] + math.sin(angle) * 16.0, a[2], a[3]))
            targets.append(ball_pt)

        is_gathering = bool(start_positions) and elapsed_sec < self.GATHER_DURATION_SEC
        ball_spin = (elapsed_sec * 320.0) % 360.0
        gather_dur = max(0.35, self.GATHER_DURATION_SEC - 0.20)
        placements: list[MosaicIconPlacement] = []

        for idx, (tx, ty, tz, role) in enumerate(targets):
            if role == "ball":
                base_scale = 1.15
                base_rot = ball_spin
            elif role in ("suspender", "necklace"):
                base_scale = 0.68
                base_rot = math.sin(elapsed_sec * 4.2 + idx) * 5.0
            else:
                base_scale = 1.0
                base_rot = math.sin(elapsed_sec * 4.2 + idx) * 5.0

            if is_gathering and start_positions and idx < len(start_positions):
                sx, sy = start_positions[idx]
                delay = (idx % 9) * 0.025
                local_t = min(1.0, max(0.0, (elapsed_sec - delay) / gather_dur))
                ease = 1.0 - (1.0 - local_t) ** 4
                px, py = compute_arc_step(
                    sx, sy, tx, ty,
                    local_t=local_t,
                    ease=ease,
                    max_amp=68.0,
                    amp_ratio=0.22,
                    arc_dir=1.0 if idx % 2 == 0 else -1.0,
                    arena_w=arena_w,
                    arena_h=arena_h,
                )
                fly_rot = (1.0 - ease) * (200.0 if idx % 2 == 0 else -200.0)
                rot = base_rot * ease + fly_rot
                scl = 1.0 + (base_scale - 1.0) * ease + 0.22 * math.sin(local_t * math.pi)
                glow_alpha = ease
            else:
                px = max(24.0, min(tx, arena_w - 24.0))
                py = max(24.0, min(ty, arena_h - 24.0))
                rot = base_rot
                scl = base_scale
                glow_alpha = 1.0

            placements.append(
                MosaicIconPlacement(
                    x=px,
                    y=py,
                    role=role,
                    rotation_deg=rot,
                    scale=scl,
                    z=tz,
                    glow_alpha=glow_alpha,
                )
            )

        return placements

    def compute_restore_placements(
        self,
        restore_elapsed_sec: float,
        arena_w: float,
        arena_h: float,
        from_placements: list[MosaicIconPlacement],
        target_starts: list[tuple[float, float]],
    ) -> tuple[list[MosaicIconPlacement], bool]:
        """Animate icons smoothly from their live Cai Xukun formation back to desktop positions."""
        n = min(len(from_placements), len(target_starts))
        if n == 0:
            return [], True

        finished = restore_elapsed_sec >= self.RESTORE_DURATION_SEC
        restore_dur = max(0.30, self.RESTORE_DURATION_SEC - 0.14)
        placements: list[MosaicIconPlacement] = []

        for idx in range(n):
            src = from_placements[idx]
            tx, ty = target_starts[idx]
            delay = ((n - 1 - idx) % 8) * 0.02
            local_t = min(1.0, max(0.0, (restore_elapsed_sec - delay) / restore_dur))
            ease = smoothstep(local_t)

            px, py = compute_arc_step(
                src.x, src.y, tx, ty,
                local_t=local_t,
                ease=ease,
                max_amp=48.0,
                amp_ratio=0.16,
                arc_dir=-1.0 if idx % 2 == 0 else 1.0,
                arena_w=arena_w,
                arena_h=arena_h,
            )

            shortest_rot = ((src.rotation_deg + 180.0) % 360.0) - 180.0
            rot = shortest_rot * (1.0 - ease)
            scl = src.scale + (1.0 - src.scale) * ease
            glow_alpha = src.glow_alpha * (1.0 - ease)
            placements.append(
                MosaicIconPlacement(
                    x=px,
                    y=py,
                    role=src.role,
                    rotation_deg=rot,
                    scale=scl,
                    z=src.z,
                    glow_alpha=glow_alpha,
                )
            )

        return placements, finished
