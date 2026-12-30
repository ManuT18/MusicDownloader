"""Export helpers for rekordbox: M3U8 playlists and DJ_PLAYLISTS XML collection."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from urllib.parse import quote
import xml.etree.ElementTree as ET

from .models import LibraryTrack
from .text_utils import sanitize_filename

_KIND_MAP = {
    ".mp3": "MP3 File",
    ".m4a": "AAC File",
    ".aac": "AAC File",
    ".wav": "WAV File",
    ".flac": "FLAC File",
    ".aiff": "AIFF File",
    ".aif": "AIFF File",
    ".ogg": "OGG File",
    ".opus": "OPUS File",
}


def path_to_rekordbox_uri(file_path: str | Path) -> str:
    """Convert a local filesystem path into a rekordbox file://localhost/... URI."""
    resolved = Path(file_path).resolve()
    posix = resolved.as_posix()
    # Windows drive path 'C:/Users/...' -> '/C:/Users/...'
    if not posix.startswith("/"):
        posix = "/" + posix
    # Keep drive colon and slashes intact while encoding spaces, accents, #, etc.
    encoded = quote(posix, safe="/:")
    return f"file://localhost{encoded}"


def export_m3u8_playlists(
    tracks: list[LibraryTrack],
    export_dir: str | Path,
    *,
    include_all_playlist: bool = True,
    use_relative_paths: bool = False,
) -> list[Path]:
    """Generate one UTF-8 .m3u8 playlist file per genre plus an optional master list."""
    target_dir = Path(export_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    valid_tracks = [t for t in tracks if not t.is_corrupt]
    by_genre: dict[str, list[LibraryTrack]] = defaultdict(list)
    for t in valid_tracks:
        genre = (t.genre or t.folder_genre or "Sin Clasificar").strip()
        by_genre[genre].append(t)

    created: list[Path] = []
    for genre in sorted(by_genre.keys()):
        playlist_path = target_dir / f"{sanitize_filename(genre)}.m3u8"
        _write_m3u8(playlist_path, by_genre[genre], use_relative_paths=use_relative_paths)
        created.append(playlist_path)

    if include_all_playlist and valid_tracks:
        all_path = target_dir / "00 - Toda la Biblioteca.m3u8"
        _write_m3u8(all_path, valid_tracks, use_relative_paths=use_relative_paths)
        created.insert(0, all_path)

    return created


def _write_m3u8(path: Path, tracks: list[LibraryTrack], *, use_relative_paths: bool) -> None:
    lines = ["#EXTM3U"]
    for t in sorted(tracks, key=lambda x: (x.artist.lower(), x.title.lower(), x.filename.lower())):
        dur = int(round(t.duration_sec)) if t.duration_sec > 0 else -1
        display = f"{t.artist} - {t.title}".strip(" -") or Path(t.filename).stem
        lines.append(f"#EXTINF:{dur},{display}")
        if use_relative_paths:
            try:
                rel = Path(t.path).resolve().relative_to(path.parent.resolve())
                lines.append(rel.as_posix())
            except ValueError:
                lines.append(str(Path(t.path).resolve()))
        else:
            lines.append(str(Path(t.path).resolve()))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_rekordbox_xml(
    tracks: list[LibraryTrack],
    output_path: str | Path,
    *,
    root_folder_name: str = "MusicDownloader",
) -> Path:
    """Export tracks and genre playlists in rekordbox DJ_PLAYLISTS XML 1.0.0 format."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    valid_tracks = [t for t in tracks if not t.is_corrupt]
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(
        root,
        "PRODUCT",
        Name="rekordbox",
        Version="6.0.0",
        Company="AlphaTheta",
    )

    collection = ET.SubElement(root, "COLLECTION", Entries=str(len(valid_tracks)))
    by_genre: dict[str, list[int]] = defaultdict(list)

    for idx, t in enumerate(valid_tracks, start=1):
        genre = (t.genre or t.folder_genre or "Sin Clasificar").strip()
        by_genre[genre].append(idx)

        name = t.title.strip() or Path(t.filename).stem
        ext = t.extension.lower()
        attrib = {
            "TrackID": str(idx),
            "Name": name,
            "Artist": t.artist.strip(),
            "Album": t.album.strip(),
            "Genre": genre,
            "Kind": _KIND_MAP.get(ext, "MP3 File"),
            "Size": str(t.size_bytes),
            "TotalTime": str(int(round(t.duration_sec))),
            "BitRate": str(t.bitrate_kbps),
            "SampleRate": str(t.sample_rate),
            "Location": path_to_rekordbox_uri(t.path),
        }
        if t.year.strip()[:4].isdigit():
            attrib["Year"] = t.year.strip()[:4]
        if t.bpm.strip():
            try:
                attrib["AverageBpm"] = f"{float(t.bpm):.2f}"
            except ValueError:
                pass
        ET.SubElement(collection, "TRACK", **attrib)

    playlists = ET.SubElement(root, "PLAYLISTS")
    root_node = ET.SubElement(playlists, "NODE", Type="0", Name="ROOT", Count="1")
    app_folder = ET.SubElement(
        root_node,
        "NODE",
        Type="0",
        Name=root_folder_name,
        Count=str(len(by_genre)),
    )

    for genre in sorted(by_genre.keys()):
        ids = by_genre[genre]
        pl_node = ET.SubElement(
            app_folder,
            "NODE",
            Name=genre,
            Type="1",
            KeyType="0",
            Entries=str(len(ids)),
        )
        for track_id in ids:
            ET.SubElement(pl_node, "TRACK", Key=str(track_id))

    ET.indent(root, space="  ")
    tree = ET.ElementTree(root)
    tree.write(target, encoding="utf-8", xml_declaration=True)
    return target
