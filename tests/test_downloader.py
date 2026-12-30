"""Unit and integration tests for musicdownloader.core.downloader."""

from __future__ import annotations

from pathlib import Path
import threading
import time
from unittest.mock import patch

from musicdownloader.core.config import AppConfig
from musicdownloader.core.downloader import DownloadEngine, pick_best_candidate
from musicdownloader.core.metadata import read_audio_tags
from musicdownloader.core.models import DownloadStatus, TrackItem


def _make_minimal_mp3(path: Path, frames: int = 30) -> Path:
    """Create a tiny valid MP3 file (about 12.5 KB with 30 frames)."""
    frame_header = bytes([0xFF, 0xFB, 0x90, 0x00])
    frame = frame_header + b"\x00" * (417 - 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(frame * frames)
    return path


class _FakeYTDL:
    """Minimal context-manager stand-in for yt_dlp.YoutubeDL."""

    def __init__(self, opts: dict, handler) -> None:
        self.opts = opts
        self._handler = handler

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def extract_info(self, url: str, download: bool = False):
        return self._handler(url, download, self.opts)


class TestPickBestCandidate:
    def test_filters_live_too_long_and_too_short(self) -> None:
        item = TrackItem(artist="Fisher", title="Losing It")
        entries = [
            {"title": "Fisher - Losing It", "webpage_url": "https://youtu.be/live", "is_live": True, "duration": 240},
            {"title": "Fisher - Losing It", "webpage_url": "https://youtu.be/long", "duration": 900},
            {"title": "Fisher - Losing It", "webpage_url": "https://youtu.be/short", "duration": 20},
            {"title": "Fisher - Losing It", "webpage_url": "https://youtu.be/good", "duration": 248},
        ]
        best = pick_best_candidate(entries, item, max_duration_sec=720)
        assert best is not None
        assert best["webpage_url"] == "https://youtu.be/good"

    def test_returns_none_when_all_filtered(self) -> None:
        item = TrackItem(artist="Artist", title="Song")
        entries = [
            {"title": "Song", "url": "https://youtu.be/1", "is_live": True, "duration": 200},
            {"title": "Song", "url": "https://youtu.be/2", "duration": 15},
            {"title": "Song", "url": "https://youtu.be/3", "duration": 1000},
        ]
        assert pick_best_candidate(entries, item, max_duration_sec=720) is None

    def test_prefers_topic_and_official_audio_over_cover_karaoke_full_album(self) -> None:
        item = TrackItem(artist="Soda Stereo", title="De Música Ligera")
        entries = [
            {
                "title": "Soda Stereo - De Música Ligera (Cover Acústico)",
                "webpage_url": "https://youtu.be/cover",
                "duration": 210,
                "uploader": "Random Guitar",
            },
            {
                "title": "Soda Stereo - De Música Ligera (Karaoke)",
                "webpage_url": "https://youtu.be/karaoke",
                "duration": 210,
                "uploader": "Karaoke Channel",
            },
            {
                "title": "Soda Stereo - De Música Ligera Full Album",
                "webpage_url": "https://youtu.be/album",
                "duration": 210,
                "uploader": "Channel",
            },
            {
                "title": "De Música Ligera (Official Audio)",
                "webpage_url": "https://youtu.be/topic",
                "duration": 212,
                "uploader": "Soda Stereo - Topic",
            },
        ]
        best = pick_best_candidate(entries, item, max_duration_sec=720)
        assert best is not None
        assert best["webpage_url"] == "https://youtu.be/topic"


class TestDownloadEngine:
    def _config(self, tmp_path: Path, **overrides) -> AppConfig:
        base = dict(
            output_dir=str(tmp_path / "lib"),
            audio_format="mp3",
            audio_quality="320",
            max_download_workers=4,
            max_ffmpeg_workers=2,
            search_candidates=5,
            min_valid_size_kb=10,
            embed_thumbnail=False,
            auto_retry_failed=True,
            retry_workers=2,
            retry_delay_sec=0.0,
        )
        base.update(overrides)
        return AppConfig(**base)

    def test_downloads_only_one_best_candidate_even_with_search_candidates_5(
        self, tmp_path: Path
    ) -> None:
        search_queries: list[str] = []
        downloaded_urls: list[str] = []

        def handler(url: str, download: bool, opts: dict):
            if not download:
                search_queries.append(url)
                return {
                    "entries": [
                        {"title": "Fisher - Losing It (Cover)", "webpage_url": "https://youtu.be/c1", "duration": 200},
                        {"title": "Fisher - Losing It (Karaoke)", "webpage_url": "https://youtu.be/c2", "duration": 200},
                        {"title": "Losing It (Official Audio)", "webpage_url": "https://youtu.be/best", "duration": 248, "uploader": "Fisher - Topic"},
                        {"title": "Fisher - Losing It", "webpage_url": "https://youtu.be/c4", "duration": 248},
                        {"title": "Fisher - Losing It", "webpage_url": "https://youtu.be/c5", "duration": 999},
                    ]
                }
            downloaded_urls.append(url)
            outtmpl = Path(opts["outtmpl"].replace("%(ext)s", "webm"))
            outtmpl.parent.mkdir(parents=True, exist_ok=True)
            outtmpl.write_bytes(b"raw-audio-bytes")
            return {"title": "Losing It"}

        def fake_convert(raw_audio: Path, thumb_file, tmp_dir: Path) -> Path:
            return _make_minimal_mp3(tmp_dir / "output.mp3", frames=30)

        engine = DownloadEngine(
            self._config(tmp_path),
            ytdl_factory=lambda opts: _FakeYTDL(opts, handler),
        )
        item = TrackItem(artist="Fisher", title="Losing It", genre="Tech House")
        with patch.object(engine, "_convert_with_ffmpeg", side_effect=fake_convert):
            summary = engine.run_batch([item])

        assert summary == {"done": 1, "skipped": 0, "failed": 0, "cancelled": 0}
        assert len(search_queries) == 1
        assert search_queries[0].startswith("ytsearch5:")
        assert downloaded_urls == ["https://youtu.be/best"]
        assert item.status == DownloadStatus.DONE
        assert Path(item.output_path).exists()
        assert Path(item.output_path).parent.name == "Tech House"

        # Clean ID3 tags written
        tags = read_audio_tags(item.output_path)
        assert tags["artist"] == "Fisher"
        assert tags["title"] == "Losing It"
        assert tags["genre"] == "Tech House"

        # Temporary folder cleaned up
        assert not (tmp_path / "lib" / ".tmp").exists()

    def test_ffmpeg_semaphore_limits_concurrency(self, tmp_path: Path) -> None:
        lock = threading.Lock()
        active = 0
        max_active = 0

        def handler(url: str, download: bool, opts: dict):
            if not download:
                return {"entries": [{"title": url, "webpage_url": "https://youtu.be/x", "duration": 200}]}
            outtmpl = Path(opts["outtmpl"].replace("%(ext)s", "webm"))
            outtmpl.write_bytes(b"raw")
            return {"title": "Track"}

        def fake_convert(raw_audio: Path, thumb_file, tmp_dir: Path) -> Path:
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.08)
            with lock:
                active -= 1
            return _make_minimal_mp3(tmp_dir / "output.mp3", frames=30)

        cfg = self._config(tmp_path, max_download_workers=6, max_ffmpeg_workers=2)
        engine = DownloadEngine(cfg, ytdl_factory=lambda opts: _FakeYTDL(opts, handler))
        items = [TrackItem(artist="Artist", title=f"Song {i}", genre="Mix") for i in range(6)]

        with patch.object(engine, "_convert_with_ffmpeg", side_effect=fake_convert):
            summary = engine.run_batch(items)

        assert summary["done"] == 6
        assert max_active <= 2
        assert max_active >= 1

    def test_skips_duplicates_from_archive_and_queue(self, tmp_path: Path) -> None:
        cfg = self._config(tmp_path)
        archive = cfg.resolved_archive_path()
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_text("Soda Stereo - De Música Ligera\n", encoding="utf-8")

        def handler(url: str, download: bool, opts: dict):
            if not download:
                return {"entries": [{"title": "Duki - Givenchy", "webpage_url": "https://youtu.be/duki", "duration": 200}]}
            outtmpl = Path(opts["outtmpl"].replace("%(ext)s", "webm"))
            outtmpl.write_bytes(b"raw")
            return {"title": "Givenchy"}

        def fake_convert(raw_audio: Path, thumb_file, tmp_dir: Path) -> Path:
            return _make_minimal_mp3(tmp_dir / "output.mp3", frames=30)

        engine = DownloadEngine(cfg, ytdl_factory=lambda opts: _FakeYTDL(opts, handler))
        items = [
            TrackItem(artist="soda stereo", title="de musica ligera", genre="Rock"),
            TrackItem(artist="Duki", title="Givenchy", genre="Trap Latino"),
            TrackItem(artist="Givenchy", title="Duki", genre="Trap Latino"),  # duplicate in same queue (inverted)
        ]

        with patch.object(engine, "_convert_with_ffmpeg", side_effect=fake_convert):
            summary = engine.run_batch(items)

        assert summary == {"done": 1, "skipped": 2, "failed": 0, "cancelled": 0}
        assert items[0].status == DownloadStatus.SKIPPED
        assert items[1].status == DownloadStatus.DONE
        assert items[2].status == DownloadStatus.SKIPPED

    def test_retry_pass_recovers_transient_http_403(self, tmp_path: Path) -> None:
        attempts_by_url: dict[str, int] = {}

        def handler(url: str, download: bool, opts: dict):
            if not download:
                return {"entries": [{"title": "Bad Bunny - Tití", "webpage_url": "https://youtu.be/bb", "duration": 240}]}
            attempts_by_url[url] = attempts_by_url.get(url, 0) + 1
            if attempts_by_url[url] == 1:
                raise RuntimeError("HTTP Error 403: Forbidden")
            outtmpl = Path(opts["outtmpl"].replace("%(ext)s", "webm"))
            outtmpl.write_bytes(b"raw")
            return {"title": "Tití"}

        def fake_convert(raw_audio: Path, thumb_file, tmp_dir: Path) -> Path:
            return _make_minimal_mp3(tmp_dir / "output.mp3", frames=30)

        cfg = self._config(tmp_path, auto_retry_failed=True, retry_delay_sec=0.0)
        engine = DownloadEngine(cfg, ytdl_factory=lambda opts: _FakeYTDL(opts, handler))
        item = TrackItem(artist="Bad Bunny", title="Tití", genre="Reggaetón Moderno y Urbano")

        with patch.object(engine, "_convert_with_ffmpeg", side_effect=fake_convert):
            summary = engine.run_batch([item])

        assert summary == {"done": 1, "skipped": 0, "failed": 0, "cancelled": 0}
        assert item.attempts == 2
        assert item.status == DownloadStatus.DONE
        assert attempts_by_url["https://youtu.be/bb"] == 2
        assert not (tmp_path / "lib" / ".tmp").exists()

    def test_pause_resume_and_cancel(self, tmp_path: Path) -> None:
        engine = DownloadEngine(self._config(tmp_path))
        assert not engine.is_paused
        engine.pause()
        assert engine.is_paused

        resumed = threading.Event()

        def worker():
            ok = engine._wait_if_paused()
            if ok:
                resumed.set()

        t = threading.Thread(target=worker)
        t.start()
        time.sleep(0.05)
        assert not resumed.is_set()
        engine.resume()
        t.join(timeout=2.0)
        assert resumed.is_set()
        assert not engine.is_paused

        # Cancel marks queued item as cancelled and cleans up .tmp
        started = threading.Event()

        def slow_handler(url: str, download: bool, opts: dict):
            started.set()
            time.sleep(0.15)
            return {"entries": []}

        engine2 = DownloadEngine(
            self._config(tmp_path, max_download_workers=1),
            ytdl_factory=lambda opts: _FakeYTDL(opts, slow_handler),
        )
        items = [
            TrackItem(artist="A", title="One", genre="Mix"),
            TrackItem(artist="B", title="Two", genre="Mix"),
        ]

        def cancel_soon():
            started.wait(timeout=2.0)
            engine2.cancel()

        canceller = threading.Thread(target=cancel_soon)
        canceller.start()
        summary = engine2.run_batch(items)
        canceller.join(timeout=2.0)

        assert engine2.is_cancelled
        assert summary["cancelled"] >= 1
        assert summary["done"] == 0
        assert not (tmp_path / "lib" / ".tmp").exists()
