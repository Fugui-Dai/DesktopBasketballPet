"""Optional looping BGM player for custom assets/bgm.* with safe fallback."""

from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtCore import QObject, QUrl


class BgmPlayer(QObject):
    """Plays user-supplied BGM cleanly without ever failing the main animation."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._enabled = True
        self._volume = 0.6
        self._current_path: Path | None = None
        self._player = None
        self._audio_output = None
        self._backend_initialized = False
        self._using_winsound = False
        self._backend_error: str | None = None

    def _ensure_qt_backend(self) -> bool:
        if self._backend_initialized:
            return self._player is not None
        self._backend_initialized = True
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

            self._audio_output = QAudioOutput(self)
            self._audio_output.setVolume(self._volume)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio_output)
            self._player.setLoops(QMediaPlayer.Loops.Infinite)
            self._player.errorOccurred.connect(self._on_media_error)
            return True
        except Exception as exc:
            self._backend_error = str(exc)
            self._player = None
            self._audio_output = None
            return False

    def _on_media_error(self, _error, error_string: str) -> None:
        self._backend_error = error_string
        path = self._current_path
        if (
            self._enabled
            and path is not None
            and sys.platform == "win32"
            and path.suffix.lower() == ".wav"
            and path.is_file()
            and not self._using_winsound
        ):
            self._play_winsound_wav(path)

    def _play_winsound_wav(self, path: Path) -> None:
        try:
            import winsound

            flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP
            winsound.PlaySound(str(path.resolve()), flags)
            self._using_winsound = True
        except Exception:
            self._using_winsound = False

    @property
    def backend_available(self) -> bool:
        return self._player is not None

    @property
    def backend_error(self) -> str | None:
        return self._backend_error

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not self._enabled:
            self.stop()

    def set_volume(self, volume_0_to_100: int) -> None:
        self._volume = max(0.0, min(1.0, volume_0_to_100 / 100.0))
        if self._audio_output is not None:
            self._audio_output.setVolume(self._volume)

    def play(self, bgm_path: Path | None) -> None:
        self.stop()
        if not self._enabled or bgm_path is None or not Path(bgm_path).is_file():
            return
        path = Path(bgm_path)
        self._current_path = path

        if self._ensure_qt_backend() and self._player is not None:
            try:
                self._player.setSource(QUrl.fromLocalFile(str(path.resolve())))
                self._player.play()
                return
            except Exception as exc:
                self._backend_error = str(exc)

        if sys.platform == "win32" and path.suffix.lower() == ".wav":
            self._play_winsound_wav(path)

    def cleanup(self) -> None:
        self.stop()
        if self._player is not None:
            try:
                self._player.setAudioOutput(None)
                self._player.deleteLater()
            except Exception:
                pass
            self._player = None
        if self._audio_output is not None:
            try:
                self._audio_output.deleteLater()
            except Exception:
                pass
            self._audio_output = None

    def stop(self) -> None:
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass
        if self._using_winsound and sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(None, 0)
            except Exception:
                pass
            self._using_winsound = False
        self._current_path = None
