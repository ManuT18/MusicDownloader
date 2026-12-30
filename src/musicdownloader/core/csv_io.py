"""Robust CSV import/export and free-form text list parsing."""

from __future__ import annotations

import csv
from pathlib import Path
import re

from .models import TrackItem
from .text_utils import is_url, split_artist_title

_ARTIST_HEADERS = ("artista", "artist", "artists", "autor", "author", "band", "interpret", "interprete")
_TITLE_HEADERS = (
    "cancion",
    "canción",
    "titulo",
    "título",
    "title",
    "track",
    "name",
    "nombre",
    "tema",
    "song",
    "query",
)
_GENRE_HEADERS = (
    "genero",
    "género",
    "genre",
    "subgenero",
    "subgénero",
    "nuevo_genero",
    "carpeta",
    "folder",
    "playlist",
    "categoria",
    "categoría",
)
_URL_HEADERS = ("url", "link", "enlace", "youtube", "youtube_url")


def _read_text_with_fallback(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def _fix_backslash_escaped_quotes(content: str) -> str:
    """Repair malformed CSV quotes like '\"Héctor \\\"El Father\\\"\"' -> '\"\"'."""
    return re.sub(r'\\"', '""', content)


def _detect_dialect(sample: str) -> csv.Dialect:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        return csv.excel


def _find_col(normalized_headers: dict[str, str], candidates: tuple[str, ...]) -> str | None:
    for cand in candidates:
        if cand in normalized_headers:
            return normalized_headers[cand]
    return None


def read_tracks_from_csv(path: str | Path, default_genre: str | None = None) -> list[TrackItem]:
    """Read tracks from a CSV file supporting flexible headers and delimiters."""
    csv_path = Path(path)
    if not csv_path.exists():
        return []

    raw = _read_text_with_fallback(csv_path)
    raw = _fix_backslash_escaped_quotes(raw)
    if not raw.strip():
        return []

    fallback_genre = (default_genre or csv_path.stem.replace("_", " ").strip() or "Sin Clasificar")
    lines = raw.splitlines()
    dialect = _detect_dialect("\n".join(lines[:20]))
    reader = csv.DictReader(lines, dialect=dialect)

    if not reader.fieldnames:
        return []

    headers = {h.strip().lower(): h for h in reader.fieldnames if h and h.strip()}
    col_artist = _find_col(headers, _ARTIST_HEADERS)
    col_title = _find_col(headers, _TITLE_HEADERS)
    col_genre = _find_col(headers, _GENRE_HEADERS)
    col_url = _find_col(headers, _URL_HEADERS)

    tracks: list[TrackItem] = []

    for row in reader:
        artist = (row.get(col_artist) or "").strip() if col_artist else ""
        title = (row.get(col_title) or "").strip() if col_title else ""
        genre = (row.get(col_genre) or "").strip() if col_genre else ""
        url = (row.get(col_url) or "").strip() if col_url else ""

        # Fallback if CSV headers are unrecognized
        if not (artist or title or url):
            values = [v.strip() for v in row.values() if v and v.strip()]
            if not values:
                continue
            if len(values) == 1:
                if is_url(values[0]):
                    url = values[0]
                else:
                    artist, title = split_artist_title(values[0])
            else:
                artist, title = values[0], values[1]
                if len(values) >= 3 and not genre:
                    genre = values[2]

        # If URL accidentally placed in title column
        if not url and is_url(title):
            url, title = title, ""
        if not url and is_url(artist):
            url, artist = artist, ""

        # Split single-column "Artist - Song" entries when artist is missing
        if not artist and title and " - " in title:
            artist, title = split_artist_title(title)

        if not (artist or title or url):
            continue

        tracks.append(
            TrackItem(
                artist=artist,
                title=title,
                genre=genre or fallback_genre,
                url=url,
            )
        )

    return tracks


def parse_text_list(text: str, default_genre: str = "Sin Clasificar") -> list[TrackItem]:
    """Parse pasted lines into TrackItem entries.

    Supports:
    - YouTube / media URLs
    - 'Artist - Title'
    - 'Artist - Title | Genre'
    - 'Title' (plain search term)
    """
    items: list[TrackItem] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        genre = default_genre
        if "|" in line and not is_url(line):
            left, right = line.rsplit("|", 1)
            if right.strip():
                line = left.strip()
                genre = right.strip()

        if is_url(line):
            items.append(TrackItem(artist="", title="", genre=genre, url=line))
            continue

        artist, title = split_artist_title(line)
        if artist or title:
            items.append(TrackItem(artist=artist, title=title, genre=genre))

    return items


def export_tracks_to_csv(tracks: list[TrackItem], path: str | Path) -> Path:
    """Export tracks using standard RFC 4180 CSV quoting (UTF-8 with BOM for Excel)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(["artista", "cancion", "genero", "url"])
        for t in tracks:
            writer.writerow([t.artist, t.title, t.genre, t.url])
    return target
