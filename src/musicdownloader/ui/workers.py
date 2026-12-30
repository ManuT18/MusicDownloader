"""Qt background workers bridging core logic and the UI thread safely."""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from musicdownloader.core.config import AppConfig
from musicdownloader.core.dependencies import check_dependencies, update_yt_dlp
from musicdownloader.core.downloader import DownloadEngine, expand_url_to_tracks
from musicdownloader.core.library import scan_library
from musicdownloader.core.models import TrackItem


class DownloadWorker(QObject):
    """Runs DownloadEngine.run_batch inside a dedicated QThread."""

    track_updated = Signal(object)
    log_message = Signal(str)
    finished = Signal(dict)

    def __init__(self, config: AppConfig, items: list[TrackItem], *, skip_duplicates: bool = True) -> None:
        super().__init__()
        self.config = config
        self.items = items
        self.skip_duplicates = skip_duplicates
        self.engine = DownloadEngine(
            config,
            on_track_update=lambda it: self.track_updated.emit(it),
            on_log=lambda msg: self.log_message.emit(msg),
        )

    def run(self) -> None:
        try:
            summary = self.engine.run_batch(self.items, skip_duplicates=self.skip_duplicates)
        except Exception as exc:
            self.log_message.emit(f"Error inesperado en el motor de descarga: {exc}")
            summary = {"done": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        self.finished.emit(summary)

    def pause(self) -> None:
        self.engine.pause()

    def resume(self) -> None:
        self.engine.resume()

    def cancel(self) -> None:
        self.engine.cancel()


class ExpandUrlWorker(QObject):
    """Expands a YouTube URL or playlist URL without blocking the UI."""

    finished = Signal(list, str)  # (tracks, error_message)

    def __init__(self, url: str, default_genre: str, config: AppConfig) -> None:
        super().__init__()
        self.url = url
        self.default_genre = default_genre
        self.config = config

    def run(self) -> None:
        try:
            tracks = expand_url_to_tracks(
                self.url,
                self.default_genre,
                ffmpeg_location=self.config.ffmpeg_location,
                js_runtime=self.config.js_runtime,
            )
            self.finished.emit(tracks, "")
        except Exception as exc:
            self.finished.emit([], str(exc))


class ScanLibraryWorker(QObject):
    """Scans the library directory recursively in the background."""

    finished = Signal(list, str)  # (tracks, error_message)

    def __init__(self, root_dir: str, min_valid_size_kb: int) -> None:
        super().__init__()
        self.root_dir = root_dir
        self.min_valid_size_kb = min_valid_size_kb

    def run(self) -> None:
        try:
            tracks = scan_library(self.root_dir, min_valid_size_kb=self.min_valid_size_kb)
            self.finished.emit(tracks, "")
        except Exception as exc:
            self.finished.emit([], str(exc))


class DependencyCheckWorker(QObject):
    """Runs external binary/package checks in the background."""

    finished = Signal(list)

    def __init__(self, ffmpeg_location: str = "", js_runtime: str = "") -> None:
        super().__init__()
        self.ffmpeg_location = ffmpeg_location
        self.js_runtime = js_runtime

    def run(self) -> None:
        self.finished.emit(check_dependencies(self.ffmpeg_location, self.js_runtime))


class UpdateYtDlpWorker(QObject):
    """Updates yt-dlp via pip in the background."""

    finished = Signal(bool, str)

    def run(self) -> None:
        ok, msg = update_yt_dlp()
        self.finished.emit(ok, msg)


class UpdateCheckWorker(QObject):
    """Checks for app updates via GitHub Releases (.exe) or git origin/main."""

    finished = Signal(object)  # UpdateInfo

    def run(self) -> None:
        from musicdownloader.core.updater import check_for_updates

        self.finished.emit(check_for_updates())


class ApplyUpdateWorker(QObject):
    """Downloads and applies a pending update in the background."""

    finished = Signal(bool, bool, str)  # (success, needs_restart, message)

    def __init__(self, info) -> None:
        super().__init__()
        self.info = info

    def run(self) -> None:
        from musicdownloader.core.updater import apply_update

        ok, needs_restart, msg = apply_update(self.info)
        self.finished.emit(ok, needs_restart, msg)


def start_worker(worker: QObject, parent: QObject | None = None) -> tuple[QThread, QObject]:
    """Utility to move a QObject worker onto a managed QThread and start it."""
    thread = QThread(parent)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)  # type: ignore[attr-defined]
    if hasattr(worker, "finished"):
        worker.finished.connect(thread.quit)  # type: ignore[attr-defined]
    thread.finished.connect(worker.deleteLater)
    thread.finished.connect(thread.deleteLater)
    thread.start()
    return thread, worker
