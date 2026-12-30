"""Two-stage concurrent download engine built on yt-dlp with FFmpeg semaphore.

Key improvements over the original script:
- Fixes the `ytsearch3:` triple-download bug by running `extract_info(..., download=False)`,
  scoring candidates, filtering out live streams / >max_duration videos, and downloading
  ONLY the single best candidate URL.
- Separates network concurrency (`max_download_workers`) from FFmpeg conversion concurrency
  (`max_ffmpeg_workers` semaphore) so high parallelism doesn't choke CPU or disk.
- Downloads each track into its own isolated temporary folder before validating and moving
  to `<output>/<genre>/<Artist - Title>.<ext>`.
- Supports pause/resume, cancellation, progress hooks, URL/playlist expansion, and automatic
  retry pass with gentler concurrency for transient HTTP 403 / network errors.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Callable
import uuid

from .config import AppConfig
from .dedup import DuplicateTracker
from .dependencies import find_ffmpeg, find_js_runtime
from .metadata import write_audio_tags
from .models import DownloadStatus, TrackItem
from .text_utils import clean_display_text, normalize_key, sanitize_filename, split_artist_title

TrackCallback = Callable[[TrackItem], None]
LogCallback = Callable[[str], None]


class _SilentLogger:
    """Suppress yt-dlp stdout/stderr spam while keeping optional error messages."""

    def __init__(self, on_log: LogCallback | None = None) -> None:
        self._on_log = on_log
        self.last_error: str = ""

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        self.last_error = str(msg).strip()
        if self._on_log:
            self._on_log(self.last_error)


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "").strip()


def pick_best_candidate(
    entries: list[dict],
    item: TrackItem,
    max_duration_sec: int,
) -> dict | None:
    """Choose the single best YouTube search result matching the requested track."""
    valid: list[tuple[float, dict]] = []
    target_artist = normalize_key(item.artist)
    target_title = normalize_key(item.title)

    for idx, entry in enumerate(entries):
        if not entry:
            continue
        url = entry.get("webpage_url") or entry.get("url")
        if not url:
            continue
        if entry.get("is_live"):
            continue
        duration = entry.get("duration")
        if duration is not None and duration > max_duration_sec:
            continue
        if duration is not None and duration < 30:
            # Skip ultra-short teasers/shorts
            continue

        raw_title = str(entry.get("title") or "")
        title_norm = normalize_key(raw_title)
        uploader = str(entry.get("uploader") or entry.get("channel") or "").lower()

        score = 0.0
        # Slight preference for earlier search rank
        score += max(0.0, 10.0 - idx * 1.5)

        if target_title and target_title in title_norm:
            score += 20.0
        elif target_title:
            words = [w for w in target_title.split() if len(w) > 2]
            if words:
                hits = sum(1 for w in words if w in title_norm)
                score += 12.0 * (hits / len(words))

        if target_artist:
            artist_tokens = [w for w in target_artist.split() if len(w) > 2]
            if artist_tokens:
                hits = sum(1 for w in artist_tokens if w in title_norm or w in normalize_key(uploader))
                score += 10.0 * (hits / len(artist_tokens))

        # Prefer official audio / Topic channels over covers/reactions/full albums
        lower_title = raw_title.lower()
        if "topic" in uploader:
            score += 6.0
        if "audio oficial" in lower_title or "official audio" in lower_title:
            score += 5.0
        elif "official video" in lower_title or "video oficial" in lower_title:
            score += 2.0

        for penalty_word in ("cover", "karaoke", "reaction", "reacción", "tutorial", "slowed", "sped up", "8d", "full album", "álbum completo", "album completo", "playlist"):
            if penalty_word in lower_title and penalty_word not in f"{item.title} {item.artist}".lower():
                score -= 15.0

        valid.append((score, entry))

    if not valid:
        return None
    valid.sort(key=lambda pair: pair[0], reverse=True)
    return valid[0][1]


def expand_url_to_tracks(
    url: str,
    default_genre: str = "Sin Clasificar",
    *,
    ffmpeg_location: str = "",
    js_runtime: str = "",
) -> list[TrackItem]:
    """Expand a YouTube video or playlist URL into TrackItem entries without downloading."""
    import yt_dlp

    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "ignoreerrors": True,
        "logger": _SilentLogger(),
    }
    ff = find_ffmpeg(ffmpeg_location)
    if ff:
        opts["ffmpeg_location"] = ff
    js = find_js_runtime(js_runtime)
    if js:
        opts["js_runtimes"] = {js[0]: {"path": js[1]}}

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        return []

    items: list[TrackItem] = []
    if info.get("_type") == "playlist" and info.get("entries"):
        playlist_title = (info.get("title") or "").strip()
        genre = default_genre if default_genre != "Sin Clasificar" else (playlist_title or default_genre)
        for entry in info["entries"]:
            if not entry:
                continue
            entry_url = entry.get("url") or entry.get("webpage_url") or ""
            if entry_url and not entry_url.startswith("http"):
                vid_id = entry.get("id") or entry_url
                entry_url = f"https://www.youtube.com/watch?v={vid_id}"
            raw_title = str(entry.get("title") or "").strip()
            artist, title = split_artist_title(raw_title)
            if not artist:
                artist = str(entry.get("uploader") or entry.get("channel") or "").strip()
            items.append(
                TrackItem(
                    artist=artist,
                    title=title or raw_title,
                    genre=genre,
                    url=entry_url,
                )
            )
    else:
        raw_title = str(info.get("title") or "").strip()
        artist, title = split_artist_title(raw_title)
        if not artist:
            artist = str(info.get("artist") or info.get("uploader") or "").strip()
        items.append(
            TrackItem(
                artist=artist,
                title=title or raw_title,
                genre=default_genre,
                url=info.get("webpage_url") or url,
            )
        )
    return items


class DownloadEngine:
    """Thread-safe batch downloader with pause/resume/cancel, FFmpeg semaphore, and retry pass."""

    def __init__(
        self,
        config: AppConfig,
        *,
        on_track_update: TrackCallback | None = None,
        on_log: LogCallback | None = None,
        ytdl_factory: Callable[[dict], object] | None = None,
    ) -> None:
        self.config = config.normalized()
        self.on_track_update = on_track_update
        self.on_log = on_log
        self._ytdl_factory = ytdl_factory
        self._cancel_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # Set means "running" (not paused)
        self._ffmpeg_semaphore = threading.Semaphore(self.config.max_ffmpeg_workers)
        self._file_lock = threading.Lock()
        self.tracker = DuplicateTracker(self.config.resolved_archive_path())

    def cancel(self) -> None:
        self._cancel_event.set()
        self._pause_event.set()  # Unblock any paused workers

    def pause(self) -> None:
        self._pause_event.clear()
        self._log("Descargas en pausa. Los temas en curso terminarán su paso actual.")

    def resume(self) -> None:
        self._pause_event.set()
        self._log("Descargas reanudadas.")

    @property
    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def _emit(self, item: TrackItem) -> None:
        if self.on_track_update:
            self.on_track_update(item)

    def _log(self, msg: str) -> None:
        if self.on_log:
            self.on_log(msg)

    def _wait_if_paused(self) -> bool:
        """Block while paused. Returns False if cancelled."""
        while not self._pause_event.wait(timeout=0.2):
            if self._cancel_event.is_set():
                return False
        return not self._cancel_event.is_set()

    def _build_ytdl(self, options: dict):
        if self._ytdl_factory is not None:
            return self._ytdl_factory(options)
        import yt_dlp

        return yt_dlp.YoutubeDL(options)

    def _base_ytdl_options(self, logger: _SilentLogger) -> dict:
        opts: dict = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "ignoreerrors": False,
            "retries": 3,
            "fragment_retries": 3,
            "concurrent_fragment_downloads": 2,
            "socket_timeout": 20,
            "logger": logger,
        }
        ff = find_ffmpeg(self.config.ffmpeg_location)
        if ff:
            opts["ffmpeg_location"] = ff
        js = find_js_runtime(self.config.js_runtime)
        if js:
            opts["js_runtimes"] = {js[0]: {"path": js[1]}}
        return opts

    def _resolve_target_url(self, item: TrackItem, logger: _SilentLogger) -> tuple[str | None, dict | None]:
        """Resolve exact single video URL for a TrackItem."""
        if item.url:
            return item.url, None

        search_opts = self._base_ytdl_options(logger)
        search_opts.update({
            "skip_download": True,
            "extract_flat": False,
        })
        query = f"ytsearch{self.config.search_candidates}:{item.search_query}"
        with self._build_ytdl(search_opts) as ydl:
            info = ydl.extract_info(query, download=False)

        if not info:
            return None, None
        entries = info.get("entries") if isinstance(info, dict) else None
        if not entries:
            return None, None
        best = pick_best_candidate(list(entries), item, self.config.max_duration_sec)
        if not best:
            return None, None
        return best.get("webpage_url") or best.get("url"), best

    def _download_raw_audio(
        self,
        item: TrackItem,
        target_url: str,
        tmp_dir: Path,
        logger: _SilentLogger,
    ) -> tuple[Path | None, Path | None]:
        """Phase 1 (network): download bestaudio and optional thumbnail into tmp_dir."""
        def _progress_hook(data: dict) -> None:
            if self._cancel_event.is_set():
                raise RuntimeError("Cancelado por el usuario")
            status = data.get("status")
            if status == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                downloaded = data.get("downloaded_bytes") or 0
                if total > 0:
                    # Allocate 0..78% for download phase
                    item.progress = min(78.0, (downloaded / total) * 78.0)
                item.status = DownloadStatus.DOWNLOADING
                item.speed = _strip_ansi(data.get("_speed_str", ""))
                item.eta = _strip_ansi(data.get("_eta_str", ""))
                self._emit(item)
            elif status == "finished":
                item.progress = 80.0
                item.speed = ""
                item.eta = ""
                self._emit(item)

        fmt = self.config.audio_format
        format_selector = (
            "bestaudio[ext=m4a]/bestaudio/best"
            if fmt == "m4a"
            else "bestaudio/best"
        )
        dl_opts = self._base_ytdl_options(logger)
        dl_opts.update({
            "format": format_selector,
            "outtmpl": str(tmp_dir / "source.%(ext)s"),
            "writethumbnail": bool(self.config.embed_thumbnail and fmt in ("mp3", "m4a", "flac", "opus")),
            "progress_hooks": [_progress_hook],
        })

        with self._build_ytdl(dl_opts) as ydl:
            info = ydl.extract_info(target_url, download=True)

        # Populate artist/title if user supplied a bare URL
        if info and not item.title:
            raw_title = str(info.get("title") or "")
            a, t = split_artist_title(raw_title)
            if not item.artist:
                item.artist = a or str(info.get("artist") or info.get("uploader") or "").strip()
            item.title = t or clean_display_text(raw_title)

        audio_file = None
        thumb_file = None
        for f in tmp_dir.iterdir():
            if not f.is_file():
                continue
            ext = f.suffix.lower()
            if ext in (".webp", ".jpg", ".jpeg", ".png"):
                thumb_file = f
            elif ext not in (".part", ".ytdl", ".temp") and f.name.startswith("source."):
                audio_file = f
        return audio_file, thumb_file

    def _convert_with_ffmpeg(
        self,
        raw_audio: Path,
        thumb_file: Path | None,
        tmp_dir: Path,
    ) -> Path:
        """Phase 2 (CPU, semaphore-gated): convert audio to target format cleanly."""
        import subprocess
        from .metadata import embed_cover_art

        fmt = self.config.audio_format
        out_path = tmp_dir / f"output.{fmt}"
        ffmpeg_bin = find_ffmpeg(self.config.ffmpeg_location)
        if not ffmpeg_bin:
            raise RuntimeError("FFmpeg no encontrado. Instalalo desde la pestaña Configuración.")

        # Fast stream copy when already m4a/aac and target is m4a
        if fmt == "m4a" and raw_audio.suffix.lower() == ".m4a":
            shutil.copy2(raw_audio, out_path)
        else:
            cmd = [ffmpeg_bin, "-y", "-i", str(raw_audio), "-vn"]
            if fmt == "mp3":
                if self.config.audio_quality == "0":
                    cmd.extend(["-c:a", "libmp3lame", "-q:a", "0"])
                else:
                    cmd.extend(["-c:a", "libmp3lame", "-b:a", f"{self.config.audio_quality}k"])
            elif fmt == "m4a":
                bitrate = "192k" if self.config.audio_quality == "0" else f"{self.config.audio_quality}k"
                cmd.extend(["-c:a", "aac", "-b:a", bitrate, "-movflags", "+faststart"])
            elif fmt == "opus":
                bitrate = "160k" if self.config.audio_quality == "0" else f"{self.config.audio_quality}k"
                cmd.extend(["-c:a", "libopus", "-b:a", bitrate])
            elif fmt == "flac":
                cmd.extend(["-c:a", "flac"])
            elif fmt == "wav":
                cmd.extend(["-c:a", "pcm_s16le"])
            cmd.append(str(out_path))

            kwargs = {}
            import os
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, **kwargs)
            if proc.returncode != 0 or not out_path.exists():
                tail = (proc.stderr or "").strip().splitlines()[-3:]
                raise RuntimeError("Error FFmpeg: " + " | ".join(tail))

        if thumb_file and self.config.embed_thumbnail and fmt in ("mp3", "m4a", "flac"):
            embed_cover_art(out_path, thumb_file)

        return out_path

    def _move_to_final_destination(self, converted: Path, item: TrackItem) -> Path:
        genre = sanitize_filename(item.genre or "Sin Clasificar", max_len=80)
        dest_dir = Path(self.config.output_dir) / genre
        dest_dir.mkdir(parents=True, exist_ok=True)
        base_name = sanitize_filename(item.display_name or "track")
        ext = converted.suffix.lower()

        with self._file_lock:
            dest = dest_dir / f"{base_name}{ext}"
            if dest.exists():
                counter = 2
                while True:
                    cand = dest_dir / f"{base_name} ({counter}){ext}"
                    if not cand.exists():
                        dest = cand
                        break
                    counter += 1
            shutil.move(str(converted), str(dest))
        return dest

    def _process_single(self, item: TrackItem) -> TrackItem:
        if not self._wait_if_paused():
            item.status = DownloadStatus.CANCELLED
            item.message = "Cancelado"
            self._emit(item)
            return item

        item.attempts += 1
        item.progress = 2.0
        item.speed = ""
        item.eta = ""
        item.message = ""
        item.status = DownloadStatus.SEARCHING
        self._emit(item)

        logger = _SilentLogger()
        tmp_root = Path(self.config.output_dir) / ".tmp"
        tmp_dir = tmp_root / uuid.uuid4().hex
        tmp_dir.mkdir(parents=True, exist_ok=True)

        try:
            target_url, _ = self._resolve_target_url(item, logger)
            if not target_url:
                item.status = DownloadStatus.FAILED
                item.message = "Sin resultados válidos (o supera duración máxima)"
                self._emit(item)
                return item

            if not self._wait_if_paused():
                item.status = DownloadStatus.CANCELLED
                item.message = "Cancelado"
                self._emit(item)
                return item

            item.status = DownloadStatus.DOWNLOADING
            item.progress = 8.0
            self._emit(item)

            raw_audio, thumb_file = self._download_raw_audio(item, target_url, tmp_dir, logger)
            if not raw_audio or not raw_audio.exists():
                item.status = DownloadStatus.FAILED
                item.message = logger.last_error or "No se descargó el archivo de audio"
                self._emit(item)
                return item

            if not self._wait_if_paused():
                item.status = DownloadStatus.CANCELLED
                item.message = "Cancelado"
                self._emit(item)
                return item

            item.status = DownloadStatus.CONVERTING
            item.progress = 84.0
            item.speed = ""
            item.eta = ""
            self._emit(item)

            with self._ffmpeg_semaphore:
                converted = self._convert_with_ffmpeg(raw_audio, thumb_file, tmp_dir)

            min_bytes = self.config.min_valid_size_kb * 1024
            if converted.stat().st_size < min_bytes:
                item.status = DownloadStatus.FAILED
                item.message = f"Archivo demasiado pequeño (< {self.config.min_valid_size_kb} KB)"
                self._emit(item)
                return item

            # Write clean tags before moving into final genre directory
            write_audio_tags(
                converted,
                artist=item.artist,
                title=item.title,
                genre=item.genre or "Sin Clasificar",
                clean_values=self.config.clean_tags_on_download,
            )

            final_path = self._move_to_final_destination(converted, item)
            self.tracker.record_completed(item)

            item.output_path = str(final_path)
            item.status = DownloadStatus.DONE
            item.progress = 100.0
            item.message = f"Guardado en {final_path.parent.name}"
            self._emit(item)
            return item
        except Exception as exc:
            if self._cancel_event.is_set():
                item.status = DownloadStatus.CANCELLED
                item.message = "Cancelado"
            else:
                item.status = DownloadStatus.FAILED
                item.message = str(exc)[:180]
            self._emit(item)
            return item
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def run_batch(self, items: list[TrackItem], *, skip_duplicates: bool = True) -> dict[str, int]:
        """Download a batch of tracks with deduplication and optional retry pass."""
        self._cancel_event.clear()
        self._pause_event.set()
        output_root = Path(self.config.output_dir)
        output_root.mkdir(parents=True, exist_ok=True)

        summary = {"done": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        pending: list[TrackItem] = []

        if skip_duplicates:
            self._log("Escaneando historial y biblioteca para evitar repetidos...")
            self.tracker.load_archive()
            self.tracker.load_library_dir(output_root, read_tags=True)

        for item in items:
            if item.status == DownloadStatus.DONE:
                continue
            if skip_duplicates and self.tracker.is_duplicate(item):
                item.status = DownloadStatus.SKIPPED
                item.progress = 100.0
                item.message = "Ya existe (duplicado omitido)"
                summary["skipped"] += 1
                self._emit(item)
                continue
            if skip_duplicates:
                self.tracker.mark_seen(item)
            pending.append(item)

        if not pending:
            self._log("No hay canciones nuevas para descargar.")
            return summary

        self._log(
            f"Iniciando {len(pending)} descargas ({self.config.max_download_workers} hilos de red, "
            f"{self.config.max_ffmpeg_workers} conversiones FFmpeg en paralelo, "
            f"{self.config.audio_format.upper()} {self.config.audio_quality})."
        )

        failed = self._execute_pool(pending, self.config.max_download_workers, summary)

        if failed and self.config.auto_retry_failed and not self._cancel_event.is_set():
            self._log(
                f"Reintentando {len(failed)} fallidas con {self.config.retry_workers} hilos "
                f"tras {self.config.retry_delay_sec:.0f}s..."
            )
            if self.config.retry_delay_sec > 0:
                deadline = time.monotonic() + self.config.retry_delay_sec
                while time.monotonic() < deadline and not self._cancel_event.is_set():
                    time.sleep(0.2)
            if not self._cancel_event.is_set():
                # Decrement prior failed count before retrying
                summary["failed"] = max(0, summary["failed"] - len(failed))
                self._execute_pool(failed, self.config.retry_workers, summary)

        # Clean up empty .tmp root
        tmp_root = output_root / ".tmp"
        if tmp_root.exists():
            shutil.rmtree(tmp_root, ignore_errors=True)

        self._log(
            f"Lote finalizado: {summary['done']} OK, {summary['skipped']} omitidas, "
            f"{summary['failed']} errores, {summary['cancelled']} canceladas."
        )
        return summary

    def _execute_pool(
        self,
        tracks: list[TrackItem],
        workers: int,
        summary: dict[str, int],
    ) -> list[TrackItem]:
        failed: list[TrackItem] = []
        with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
            future_map = {executor.submit(self._process_single, it): it for it in tracks}
            for future in as_completed(future_map):
                item = future.result()
                if item.status == DownloadStatus.DONE:
                    summary["done"] += 1
                    self._log(f"[OK] {item.display_name} -> {item.genre}")
                elif item.status == DownloadStatus.CANCELLED:
                    summary["cancelled"] += 1
                else:
                    summary["failed"] += 1
                    failed.append(item)
                    self._log(f"[ERROR] {item.display_name}: {item.message}")
        return failed
