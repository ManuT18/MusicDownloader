"""Data models used across the core engine and UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import uuid


class DownloadStatus(str, Enum):
    """Lifecycle status for a queued track."""

    PENDING = "pendiente"
    SEARCHING = "buscando"
    DOWNLOADING = "descargando"
    CONVERTING = "convirtiendo"
    DONE = "completado"
    SKIPPED = "omitido"
    FAILED = "error"
    CANCELLED = "cancelado"


@dataclass
class TrackItem:
    """Represents a track queued for download."""

    artist: str
    title: str
    genre: str = "Sin Clasificar"
    url: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    status: DownloadStatus = DownloadStatus.PENDING
    progress: float = 0.0
    speed: str = ""
    eta: str = ""
    message: str = ""
    output_path: str = ""
    attempts: int = 0

    @property
    def display_name(self) -> str:
        if self.artist and self.title:
            return f"{self.artist} - {self.title}"
        return self.title or self.artist or self.url

    @property
    def search_query(self) -> str:
        base = self.display_name
        return f"{base} audio".strip()


@dataclass
class LibraryTrack:
    """Represents an existing audio file inside the user's music library."""

    path: str
    filename: str
    folder_genre: str
    size_bytes: int
    extension: str
    artist: str = ""
    title: str = ""
    genre: str = ""
    duration_sec: float = 0.0
    bitrate_kbps: int = 0
    sample_rate: int = 0
    has_cover: bool = False
    bpm: str = ""
    album: str = ""
    year: str = ""
    is_corrupt: bool = False
    issue_flags: list[str] = field(default_factory=list)


@dataclass
class DuplicateGroup:
    """Group of library files representing the same track."""

    key: str
    tracks: list[LibraryTrack] = field(default_factory=list)


@dataclass
class DependencyStatus:
    """Availability report for an external tool or Python package."""

    name: str
    required: bool
    installed: bool
    version: str = ""
    path: str = ""
    install_hint: str = ""
    purpose: str = ""
