"""Asset discovery, batch desktop icon indexing/caching, and choreography re-exports."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Iterable, Protocol

from PySide6.QtCore import QFileInfo, QRectF, QStandardPaths, Qt
from PySide6.QtGui import QColor, QIcon, QMovie, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFileIconProvider, QStyle

from desktop_basketball_pet.core.choreography import (
    ChoreographyFrame,
    IconMosaicChoreographer,
    MosaicIconPlacement,
    ProceduralBasketballAnimator,
    draw_virtual_basketball,
    make_virtual_basketball_pixmap,
)

__all__ = [
    "AssetBundle",
    "ChoreographyFrame",
    "IconMosaicChoreographer",
    "MosaicIconPlacement",
    "ProceduralBasketballAnimator",
    "SUPPORTED_AUDIO_EXTS",
    "discover_assets",
    "draw_virtual_basketball",
    "extract_desktop_icon_pixmap",
    "extract_desktop_icon_qicon",
    "extract_desktop_icon_qicons",
    "find_matching_icon_index",
    "list_desktop_folder_names",
    "load_frame_pixmaps",
    "load_gif_movie",
    "make_fallback_icon_pixmap",
    "make_virtual_basketball_pixmap",
    "pixmap_from_qicon",
]

SUPPORTED_AUDIO_EXTS = (".mp3", ".wav", ".ogg", ".m4a")


class _NamedIndexedIcon(Protocol):
    index: int
    name: str


@dataclass(frozen=True)
class AssetBundle:
    assets_dir: Path
    mode: str  # "gif" | "frames" | "procedural"
    gif_path: Path | None
    frame_paths: list[Path]
    bgm_path: Path | None

    @property
    def summary_text(self) -> str:
        if self.bgm_path:
            audio = f"BGM：{self.bgm_path.name}"
        else:
            audio = "无自定义 BGM（可在素材目录放入 bgm.mp3）"
        if self.mode == "gif" and self.gif_path:
            return f"桌面图标组合模式 | {audio}（检测到 {self.gif_path.name}）"
        if self.mode == "frames":
            return f"桌面图标组合模式 | {audio}（检测到 {len(self.frame_paths)} 帧图）"
        return f"桌面图标组合模式 | {audio}"


def discover_assets(assets_dir: Path) -> AssetBundle:
    """Scan assets/ for optional BGM audio (and legacy GIF/frames)."""
    assets_dir = Path(assets_dir)
    assets_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = assets_dir / "frames"
    frames_dir.mkdir(exist_ok=True)

    gif_path: Path | None = None
    preferred_gif = assets_dir / "pet.gif"
    if preferred_gif.is_file():
        gif_path = preferred_gif
    else:
        gifs = sorted(assets_dir.glob("*.gif"))
        if gifs:
            gif_path = gifs[0]

    frame_paths = sorted(frames_dir.glob("*.png"))

    bgm_path: Path | None = None
    for ext in SUPPORTED_AUDIO_EXTS:
        candidate = assets_dir / f"bgm{ext}"
        if candidate.is_file():
            bgm_path = candidate
            break
    if bgm_path is None:
        audio_files = sorted(
            p for p in assets_dir.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_AUDIO_EXTS
        )
        if audio_files:
            bgm_path = audio_files[0]

    if gif_path is not None:
        mode = "gif"
    elif frame_paths:
        mode = "frames"
    else:
        mode = "procedural"

    return AssetBundle(
        assets_dir=assets_dir,
        mode=mode,
        gif_path=gif_path,
        frame_paths=frame_paths,
        bgm_path=bgm_path,
    )


def load_gif_movie(gif_path: Path) -> QMovie:
    movie = QMovie(str(gif_path))
    movie.setCacheMode(QMovie.CacheMode.CacheAll)
    return movie


def load_frame_pixmaps(frame_paths: list[Path]) -> list[QPixmap]:
    pixmaps: list[QPixmap] = []
    for p in frame_paths:
        pm = QPixmap(str(p))
        if not pm.isNull():
            pixmaps.append(pm)
    return pixmaps


def find_matching_icon_index(items: Iterable[_NamedIndexedIcon], target: _NamedIndexedIcon | None) -> int | None:
    """Locate target icon index by exact (index, name) first, falling back to name."""
    if target is None:
        return None
    fallback_idx: int | None = None
    for i, item in enumerate(items):
        if item.name == target.name:
            if item.index == target.index:
                return i
            if fallback_idx is None:
                fallback_idx = i
    return fallback_idx


def _desktop_directories() -> list[Path]:
    dirs: list[Path] = []
    qt_desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    if qt_desktop:
        dirs.append(Path(qt_desktop))
    user_profile = os.environ.get("USERPROFILE")
    if user_profile:
        dirs.append(Path(user_profile) / "Desktop")
    public_dir = os.environ.get("PUBLIC", r"C:\Users\Public")
    dirs.append(Path(public_dir) / "Desktop")

    unique: list[Path] = []
    seen: set[str] = set()
    for d in dirs:
        key = str(d).lower()
        if key not in seen and d.is_dir():
            seen.add(key)
            unique.append(d)
    return unique


def list_desktop_folder_names() -> list[str]:
    """Read-only fallback listing of visible desktop shortcut/file names."""
    names: list[str] = []
    seen: set[str] = set()
    for d in _desktop_directories():
        try:
            for entry in sorted(d.iterdir(), key=lambda p: p.name.lower()):
                if entry.name.startswith(".") or entry.name.lower() in ("desktop.ini", "thumbs.db"):
                    continue
                display = entry.stem if entry.suffix.lower() in (".lnk", ".url") else entry.name
                if display and display not in seen:
                    seen.add(display)
                    names.append(display)
        except OSError:
            continue
    return names


def _build_desktop_entry_index() -> dict[str, Path]:
    """Scan desktop folders once and index entries by lowercase full name and stem."""
    index: dict[str, Path] = {}
    for d in _desktop_directories():
        try:
            for entry in d.iterdir():
                name_key = entry.name.lower()
                stem_key = entry.stem.lower()
                if name_key not in index:
                    index[name_key] = entry
                if stem_key not in index:
                    index[stem_key] = entry
        except OSError:
            continue
    return index


def _system_standard_qicon(clean_name: str) -> QIcon:
    app = QApplication.instance()
    if app is None:
        return QIcon()
    style = app.style()
    if clean_name in ("此电脑", "这台电脑", "This PC", "My Computer"):
        return style.standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
    if clean_name in ("回收站", "Recycle Bin"):
        return style.standardIcon(QStyle.StandardPixmap.SP_TrashIcon)
    if clean_name in ("网络", "Network"):
        return style.standardIcon(QStyle.StandardPixmap.SP_DriveNetIcon)
    if clean_name in ("控制面板", "Control Panel"):
        return style.standardIcon(QStyle.StandardPixmap.SP_DesktopIcon)
    return QIcon()


def extract_desktop_icon_qicons(icon_names: Iterable[str]) -> dict[str, QIcon]:
    """Batch-extract QIcons for all given desktop names using a single directory pass."""
    names_list = list(dict.fromkeys(name for name in icon_names if name and name.strip()))
    if not names_list:
        return {}

    entry_index = _build_desktop_entry_index()
    provider = QFileIconProvider()
    results: dict[str, QIcon] = {}

    for raw_name in names_list:
        clean = raw_name.strip()
        path = entry_index.get(clean.lower())
        icon = QIcon()
        if path is not None:
            icon = provider.icon(QFileInfo(str(path)))
        if icon.isNull():
            icon = _system_standard_qicon(clean)
        results[raw_name] = icon
    return results


def extract_desktop_icon_qicon(icon_name: str) -> QIcon:
    """Extract the real Windows icon (QIcon) for a single desktop item without modifying files."""
    clean = icon_name.strip()
    if not clean:
        return QIcon()
    return extract_desktop_icon_qicons([icon_name]).get(icon_name, QIcon())


def pixmap_from_qicon(qicon: QIcon | None, size: int) -> QPixmap | None:
    """Render a crisp QPixmap of target square size from a cached QIcon."""
    if qicon is None or qicon.isNull():
        return None
    pm = qicon.pixmap(size, size)
    if pm.isNull():
        return None
    if pm.width() > size or pm.height() > size:
        pm = pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return pm


def extract_desktop_icon_pixmap(icon_name: str, size: int = 56) -> QPixmap | None:
    """Return a crisp QPixmap for the named desktop icon, or None if unavailable."""
    return pixmap_from_qicon(extract_desktop_icon_qicon(icon_name), size=size)


def make_fallback_icon_pixmap(icon_name: str, size: int = 44) -> QPixmap:
    """Generate a clean shortcut-style tile pixmap when a desktop item has no file icon."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor("#334155"), 1.5))
    painter.setBrush(QColor("#E2E8F0"))
    painter.drawRoundedRect(QRectF(2, 2, size - 4, size - 4), 8, 8)
    painter.setPen(QColor("#0F172A"))
    ch = icon_name.strip()[:1].upper() or "A"
    font = painter.font()
    font.setBold(True)
    font.setPointSize(max(10, int(size * 0.36)))
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, ch)
    painter.end()
    return pm
