"""Persistent configuration management for MusicDownloader."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path

DEFAULT_SUBGENRES: list[str] = [
    "RKT y Turreo",
    "Cumbia Villera",
    "Cumbia Santafesina y Clásica",
    "Cumbia Cheta",
    "Cuarteto",
    "Bailongo y Fiesta",
    "Reggaetón Old School",
    "Reggaetón Moderno y Urbano",
    "Trap Latino",
    "Rock Nacional",
    "Pop Latino y Argentino",
    "House y Deep House",
    "Tech House",
    "Techno y Melodic",
    "Dance y EDM Comercial",
    "Hip-Hop Clásico",
    "Hip-Hop Moderno y Trap",
    "Funk, Disco y Groove",
    "Sin Clasificar",
]

SUPPORTED_FORMATS: tuple[str, ...] = ("mp3", "m4a", "opus", "flac", "wav")
SUPPORTED_THEMES: tuple[str, ...] = ("dark", "light")
AUDIO_EXTENSIONS: tuple[str, ...] = (
    ".mp3",
    ".m4a",
    ".wav",
    ".flac",
    ".ogg",
    ".opus",
    ".aac",
    ".webm",
)
MP3_QUALITIES: tuple[str, ...] = ("320", "256", "192", "0")


def default_config_path() -> Path:
    """Return platform-appropriate path for storing settings.json."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "MusicDownloader" / "settings.json"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "musicdownloader" / "settings.json"


def default_output_dir() -> str:
    """Default music folder inside user's home/Music."""
    return str(Path.home() / "Music" / "MusicDownloader")


@dataclass
class AppConfig:
    """User-configurable application settings."""

    output_dir: str = field(default_factory=default_output_dir)
    archive_file: str = ""
    audio_format: str = "mp3"
    audio_quality: str = "320"  # "320", "256", "192", or "0" (VBR best)
    max_download_workers: int = 8
    max_ffmpeg_workers: int = 4
    max_duration_sec: int = 720  # 12 minutes
    search_candidates: int = 5
    min_valid_size_kb: int = 100
    embed_thumbnail: bool = True
    clean_tags_on_download: bool = True
    auto_retry_failed: bool = True
    retry_workers: int = 2
    retry_delay_sec: float = 3.0
    subgenres: list[str] = field(default_factory=lambda: list(DEFAULT_SUBGENRES))
    ffmpeg_location: str = ""
    js_runtime: str = ""  # Optional override e.g. "deno" or "node"
    last_csv_dir: str = ""
    rekordbox_export_dir: str = ""
    theme: str = "dark"
    auto_check_updates: bool = True

    def resolved_archive_path(self) -> Path:
        if self.archive_file.strip():
            return Path(self.archive_file)
        return Path(self.output_dir) / "descargados.txt"

    def normalized(self) -> "AppConfig":
        """Clamp numeric fields and ensure valid enums."""
        if self.audio_format not in SUPPORTED_FORMATS:
            self.audio_format = "mp3"
        if self.theme not in SUPPORTED_THEMES:
            self.theme = "dark"
        self.max_download_workers = max(1, min(16, int(self.max_download_workers)))
        self.max_ffmpeg_workers = max(1, min(16, int(self.max_ffmpeg_workers)))
        self.max_duration_sec = max(60, min(7200, int(self.max_duration_sec)))
        self.search_candidates = max(1, min(10, int(self.search_candidates)))
        self.min_valid_size_kb = max(10, min(5000, int(self.min_valid_size_kb)))
        self.retry_workers = max(1, min(4, int(self.retry_workers)))
        self.retry_delay_sec = max(0.0, min(30.0, float(self.retry_delay_sec)))
        if not self.subgenres:
            self.subgenres = list(DEFAULT_SUBGENRES)
        return self

    def save(self, path: Path | None = None) -> Path:
        target = path or default_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        self.normalized()
        target.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return target

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        target = path or default_config_path()
        if not target.exists():
            return cls().normalized()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls().normalized()
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        return cls(**filtered).normalized()
