"""Duplicate detection across archive history, existing library files, and current queue."""

from __future__ import annotations

import os
from pathlib import Path
import threading

from .config import AUDIO_EXTENSIONS
from .metadata import read_audio_tags
from .models import TrackItem
from .text_utils import normalize_key, split_artist_title


def track_keys(artist: str, title: str, url: str = "") -> set[str]:
    """Generate normalized comparison keys (normal + inverted) for a track."""
    keys: set[str] = set()
    clean_url = (url or "").strip()
    if clean_url:
        keys.add(f"url:{clean_url.lower()}")

    a = (artist or "").strip()
    t = (title or "").strip()
    if a and t:
        k1 = normalize_key(f"{a} {t}")
        k2 = normalize_key(f"{t} {a}")
        if k1:
            keys.add(k1)
        if k2:
            keys.add(k2)
    elif a or t:
        k = normalize_key(a or t)
        if k:
            keys.add(k)
    return keys


class DuplicateTracker:
    """Thread-safe tracker backed by archive file and disk scan."""

    def __init__(self, archive_path: str | Path | None = None) -> None:
        self.archive_path = Path(archive_path) if archive_path else None
        self._keys: set[str] = set()
        self._lock = threading.Lock()

    def load_archive(self) -> int:
        if not self.archive_path or not self.archive_path.exists():
            return 0
        count = 0
        with self._lock:
            for line in self.archive_path.read_text(encoding="utf-8", errors="replace").splitlines():
                raw = line.strip()
                if not raw:
                    continue
                if raw.startswith("url:"):
                    self._keys.add(raw.lower())
                    count += 1
                    continue
                artist, title = split_artist_title(raw)
                keys = track_keys(artist, title)
                if keys:
                    self._keys.update(keys)
                    count += 1
        return count

    def load_library_dir(self, root_dir: str | Path, read_tags: bool = True) -> int:
        root = Path(root_dir)
        if not root.exists():
            return 0
        added = 0
        ext_set = set(AUDIO_EXTENSIONS)
        for dirpath, _, filenames in os.walk(root):
            for name in filenames:
                ext = os.path.splitext(name)[1].lower()
                if ext not in ext_set:
                    continue
                full = Path(dirpath) / name
                stem = full.stem
                file_artist, file_title = split_artist_title(stem)
                found_keys = track_keys(file_artist, file_title)
                if read_tags and ext in (".mp3", ".m4a", ".flac", ".ogg", ".opus"):
                    tags = read_audio_tags(full)
                    if tags.get("artist") or tags.get("title"):
                        found_keys.update(track_keys(tags.get("artist", ""), tags.get("title", "")))
                if found_keys:
                    with self._lock:
                        self._keys.update(found_keys)
                    added += 1
        return added

    def is_duplicate(self, item: TrackItem) -> bool:
        keys = track_keys(item.artist, item.title, item.url)
        if not keys:
            return False
        with self._lock:
            return any(k in self._keys for k in keys)

    def mark_seen(self, item: TrackItem) -> None:
        keys = track_keys(item.artist, item.title, item.url)
        if not keys:
            return
        with self._lock:
            self._keys.update(keys)

    def record_completed(self, item: TrackItem) -> None:
        """Mark item as completed and append it to the archive file."""
        self.mark_seen(item)
        if not self.archive_path:
            return
        entry = item.display_name if (item.artist or item.title) else f"url:{item.url}"
        with self._lock:
            self.archive_path.parent.mkdir(parents=True, exist_ok=True)
            with self.archive_path.open("a", encoding="utf-8") as f:
                f.write(f"{entry}\n")
