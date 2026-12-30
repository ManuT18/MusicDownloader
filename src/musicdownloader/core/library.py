"""Library scanner, duplicate finder, subgenre classifier, and batch organizer."""

from __future__ import annotations

from collections import defaultdict
import os
from pathlib import Path
import shutil

from .config import AUDIO_EXTENSIONS
from .metadata import read_audio_tags, write_audio_tags
from .models import DuplicateGroup, LibraryTrack
from .text_utils import clean_display_text, normalize_key, sanitize_filename, split_artist_title

_LEFTOVER_EXTENSIONS = {".webp", ".jpg", ".jpeg", ".png", ".part", ".ytdl", ".temp"}

# Heuristic artist -> subgenre rules tailored to Argentine & global DJ sets
_SUBGENRE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    (
        "RKT y Turreo",
        (
            "callejero fino",
            "l-gante",
            "lgante",
            "la joaqui",
            "el noba",
            "kaleb di masi",
            "dj tao",
            "ponte perro",
            "gusty dj",
            "perro primo",
            "salastkbron",
            "peipper",
            "juano dskt",
            "lezcano alan",
            "lauta",
            "turreo",
            "rkt",
        ),
    ),
    (
        "Cumbia Villera",
        (
            "damas gratis",
            "pibes chorros",
            "yerba brava",
            "mala fama",
            "supermerk2",
            "amar azul",
            "nestor en bloque",
            "néstor en bloque",
            "el polaco",
            "meta guacha",
            "altos cumbieros",
            "eh guacho",
            "los gedes",
            "la liga",
        ),
    ),
    (
        "Cumbia Cheta",
        (
            "agapornis",
            "marama",
            "rombai",
            "ke personajes",
            "los totora",
            "max carra",
            "roze oficial",
            "emanero",
            "the la planta",
            "valentino merlo",
        ),
    ),
    (
        "Cumbia Santafesina y Clásica",
        (
            "los palmeras",
            "gilda",
            "leo mattioli",
            "los del fuego",
            "la nueva luna",
            "rafaga",
            "ráfaga",
            "antonio rios",
            "antonio ríos",
            "jambao",
            "karina",
            "mario luis",
            "dalila",
            "grupo sombras",
            "rodrigo tapari",
            "la banda de lechuga",
        ),
    ),
    (
        "Cuarteto",
        (
            "la konga",
            "la k'onga",
            "luck ra",
            "rodrigo",
            "la mona",
            "ulises bueno",
            "q' lokura",
            "q lokura",
            "desakta2",
            "walter olmos",
            "banda xxi",
            "sabroso",
            "trulala",
            "trulalá",
            "la banda de carlitos",
            "eugenia quevedo",
        ),
    ),
    (
        "Bailongo y Fiesta",
        (
            "autenticos decadentes",
            "auténticos decadentes",
            "kapanga",
            "la mosca",
            "vilma palma",
            "chayanne",
            "ricky martin",
            "el simbolo",
            "el símbolo",
            "king africa",
            "proyecto uno",
            "ilegales",
            "pocho la pantera",
        ),
    ),
    (
        "Trap Latino",
        (
            "anuel aa",
            "duki",
            "ysy a",
            "neo pistea",
            "hades66",
            "khea",
            "cazzu",
            "nicki nicole",
            "tiago pzk",
            "trueno",
            "eladio carrion",
            "eladio carrión",
            "bhavi",
            "bzrp",
        ),
    ),
    (
        "Reggaetón Old School",
        (
            "daddy yankee",
            "don omar",
            "tego calderon",
            "tego calderón",
            "wisin & yandel",
            "hector & tito",
            "héctor & tito",
            "el father",
            "plan b",
            "jowell & randy",
            "alexis & fido",
            "zion & lennox",
            "ivy queen",
            "tito el bambino",
            "r.k.m",
            "calle 13",
            "cosculluela",
            "ñengo flow",
            "arcangel",
            "arcángel",
        ),
    ),
    (
        "Reggaetón Moderno y Urbano",
        (
            "bad bunny",
            "omar courtz",
            "feid",
            "karol g",
            "myke towers",
            "ozuna",
            "j balvin",
            "quevedo",
            "cris mj",
            "floyymenor",
            "maria becerra",
            "emilia",
            "jay wheeler",
            "brytiago",
            "ryan castro",
            "maluma",
            "beele",
            "beéle",
        ),
    ),
    (
        "Rock Nacional",
        (
            "soda stereo",
            "gustavo cerati",
            "redonditos de ricota",
            "indio solari",
            "charly garcia",
            "charly garcía",
            "fito paez",
            "fito páez",
            "andres calamaro",
            "andrés calamaro",
            "los rodriguez",
            "los rodríguez",
            "divididos",
            "la renga",
            "los piojos",
            "ciro y los persas",
            "callejeros",
            "intoxicados",
            "viejas locas",
            "babasonicos",
            "babasónicos",
            "bersuit",
            "enanitos verdes",
            "fabulosos cadillacs",
            "las pelotas",
            "sumo",
            "virus",
            "pappo",
            "sui generis",
            "seru giran",
            "serú girán",
            "attaque 77",
            "guasones",
            "airbag",
            "turf",
            "tan bionica",
            "tan biónica",
            "pastillas del abuelo",
            "los pericos",
            "los cafres",
            "nonpalidece",
            "ratones paranoicos",
            "el mato",
            "él mató",
        ),
    ),
    (
        "Pop Latino y Argentino",
        (
            "miranda!",
            "lali",
            "tini",
            "milo j",
            "aitana",
            "danny ocean",
            "rauw alejandro",
            "luis fonsi",
            "abel pintos",
            "diego torres",
            "luciano pereyra",
            "ca7riel",
            "nathy peluso",
        ),
    ),
    (
        "Techno y Melodic",
        (
            "anyma",
            "charlotte de witte",
            "adam beyer",
            "klangkuenstler",
            "rufus du sol",
            "rüfüs du sol",
            "elderbrook",
        ),
    ),
    (
        "Tech House",
        (
            "fisher",
            "dom dolla",
            "john summit",
            "mau p",
            "chris lake",
            "meduza",
            "james hype",
            "acraze",
            "gorgon city",
            "solomun",
            "camelphat",
        ),
    ),
    (
        "House y Deep House",
        (
            "fred again",
            "peggy gou",
            "bicep",
            "disclosure",
            "daft punk",
            "bob sinclar",
            "modjo",
            "stardust",
            "eric prydz",
            "duke dumont",
            "purple disco machine",
            "shouse",
            "lost frequencies",
        ),
    ),
    (
        "Dance y EDM Comercial",
        (
            "avicii",
            "swedish house mafia",
            "alok",
            "tiesto",
            "tiësto",
            "calvin harris",
            "kygo",
            "robin schulz",
            "zedd",
            "pepas",
        ),
    ),
    (
        "Hip-Hop Clásico",
        (
            "2pac",
            "notorious b.i.g",
            "dr. dre",
            "snoop dogg",
            "eminem",
            "50 cent",
            "ice cube",
            "wu-tang",
            "nas",
            "tribe called quest",
            "fugees",
            "lauryn hill",
            "gorillaz",
            "outkast",
        ),
    ),
    (
        "Hip-Hop Moderno y Trap",
        (
            "kendrick lamar",
            "travis scott",
            "tyler, the creator",
            "mac miller",
            "kanye west",
            "drake",
        ),
    ),
    (
        "Funk, Disco y Groove",
        (
            "jamiroquai",
            "anderson .paak",
            "kaytranada",
            "steve lacy",
            "thundercat",
            "parcels",
            "tame impala",
            "earth, wind & fire",
            "stevie wonder",
            "michael jackson",
            "childish gambino",
            "frank ocean",
            "mark ronson",
            "pharrell",
            "silk sonic",
        ),
    ),
]


def suggest_subgenre(artist: str, title: str, fallback: str = "") -> str:
    """Suggest a specific subgenre using artist/title keyword heuristics."""
    haystack = f"{artist} {title}".lower()
    for genre, keywords in _SUBGENRE_KEYWORDS:
        if any(kw in haystack for kw in keywords):
            return genre
    return fallback or "Sin Clasificar"


def scan_library(root_dir: str | Path, min_valid_size_kb: int = 100) -> list[LibraryTrack]:
    """Scan a directory recursively and collect metadata & issue flags for audio files."""
    root = Path(root_dir)
    if not root.exists():
        return []

    ext_set = set(AUDIO_EXTENSIONS)
    min_bytes = max(0, min_valid_size_kb) * 1024
    tracks: list[LibraryTrack] = []

    for dirpath, _, filenames in os.walk(root):
        dp = Path(dirpath)
        folder_genre = "Sin Clasificar" if dp.resolve() == root.resolve() else dp.name
        for name in sorted(filenames):
            ext = os.path.splitext(name)[1].lower()
            if ext not in ext_set:
                continue
            full = dp / name
            try:
                size_bytes = full.stat().st_size
            except OSError:
                continue

            tags = read_audio_tags(full)
            is_corrupt = bool(tags.get("is_corrupt")) or size_bytes < min_bytes or (
                tags.get("duration_sec", 0.0) <= 0.0 and size_bytes < min_bytes * 2
            )

            issues: list[str] = []
            if is_corrupt:
                issues.append("corrupto")
            if not tags.get("genre") or tags.get("genre", "").strip().lower() == "music":
                issues.append("género genérico")
            if not tags.get("artist") or not tags.get("title"):
                issues.append("tags incompletos")
            if not tags.get("has_cover") and ext in (".mp3", ".m4a", ".flac"):
                issues.append("sin carátula")
            raw_title = tags.get("title") or full.stem
            if clean_display_text(raw_title) != raw_title.strip():
                issues.append("título sucio")

            tracks.append(
                LibraryTrack(
                    path=str(full),
                    filename=name,
                    folder_genre=folder_genre,
                    size_bytes=size_bytes,
                    extension=ext,
                    artist=tags.get("artist", ""),
                    title=tags.get("title", ""),
                    genre=tags.get("genre", ""),
                    duration_sec=float(tags.get("duration_sec", 0.0)),
                    bitrate_kbps=int(tags.get("bitrate_kbps", 0)),
                    sample_rate=int(tags.get("sample_rate", 0)),
                    has_cover=bool(tags.get("has_cover", False)),
                    bpm=tags.get("bpm", ""),
                    album=tags.get("album", ""),
                    year=tags.get("year", ""),
                    is_corrupt=is_corrupt,
                    issue_flags=issues,
                )
            )

    return tracks


def find_duplicates(tracks: list[LibraryTrack]) -> list[DuplicateGroup]:
    """Group tracks that normalize to the same artist+title key."""
    buckets: dict[str, list[LibraryTrack]] = defaultdict(list)
    for t in tracks:
        artist = t.artist
        title = t.title
        if not (artist and title):
            fa, ft = split_artist_title(Path(t.filename).stem)
            artist = artist or fa
            title = title or ft
        if artist and title:
            # Canonical sorted key catches 'Artist - Title' vs 'Title - Artist'
            ka = normalize_key(artist)
            kt = normalize_key(title)
            parts = sorted(p for p in (ka, kt) if p)
            key = " :: ".join(parts)
        else:
            key = normalize_key(Path(t.filename).stem)
        if key:
            buckets[key].append(t)

    groups = [
        DuplicateGroup(key=k, tracks=items)
        for k, items in buckets.items()
        if len(items) > 1
    ]
    return sorted(groups, key=lambda g: g.key)


def clean_track_metadata_in_place(track: LibraryTrack) -> tuple[bool, str, str, str]:
    """Clean artist/title/genre of a track from existing tags and filename.

    Returns (updated, new_artist, new_title, new_genre).
    """
    fa, ft = split_artist_title(Path(track.filename).stem)
    artist = clean_display_text(track.artist) or fa
    title = clean_display_text(track.title) or ft
    # Fix case where YouTube wrote 'Artist - Song' inside the Title tag
    if title and " - " in title and (not artist or title.lower().startswith(artist.lower())):
        sa, st = split_artist_title(title)
        if st:
            artist = artist or sa
            title = st

    genre = (track.genre or "").strip()
    if not genre or genre.lower() == "music":
        genre = track.folder_genre if track.folder_genre != "Sin Clasificar" else suggest_subgenre(artist, title)

    ok = write_audio_tags(
        track.path,
        artist=artist,
        title=title,
        genre=genre,
        clean_values=True,
    )
    if ok:
        track.artist = artist
        track.title = title
        track.genre = genre
    return ok, artist, title, genre


def _unique_dest_path(target_dir: Path, filename: str, current_path: Path) -> Path:
    dest = target_dir / filename
    if dest.resolve() == current_path.resolve():
        return dest
    if not dest.exists():
        return dest
    stem = Path(filename).stem
    ext = Path(filename).suffix
    counter = 2
    while True:
        candidate = target_dir / f"{stem} ({counter}){ext}"
        if not candidate.exists():
            return candidate
        counter += 1


def organize_by_genre(
    tracks: list[LibraryTrack],
    root_dir: str | Path,
    *,
    auto_classify_generic: bool = True,
    sync_tags: bool = True,
    remove_empty_dirs: bool = True,
    remove_leftovers: bool = False,
) -> tuple[int, int]:
    """Move tracks into `<root_dir>/<genre>/` folders and sync genre tags.

    Returns (moved_count, error_count).
    """
    root = Path(root_dir)
    root.mkdir(parents=True, exist_ok=True)
    moved = 0
    errors = 0

    for t in tracks:
        src = Path(t.path)
        if not src.exists():
            errors += 1
            continue

        genre = (t.genre or "").strip()
        if (not genre or genre.lower() == "music") and auto_classify_generic:
            fa, ft = split_artist_title(src.stem)
            genre = suggest_subgenre(t.artist or fa, t.title or ft, fallback=t.folder_genre)
        if not genre:
            genre = t.folder_genre or "Sin Clasificar"

        safe_genre = sanitize_filename(genre, max_len=80)
        dest_dir = root / safe_genre
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = _unique_dest_path(dest_dir, src.name, src)

        try:
            if src.resolve() != dest.resolve():
                shutil.move(str(src), str(dest))
                t.path = str(dest)
                t.filename = dest.name
                t.folder_genre = safe_genre
                moved += 1
            if sync_tags:
                write_audio_tags(t.path, genre=genre)
                t.genre = genre
        except Exception:
            errors += 1

    if remove_leftovers:
        cleanup_leftovers(root)
    if remove_empty_dirs:
        cleanup_empty_dirs(root)

    return moved, errors


def cleanup_leftovers(root_dir: str | Path) -> int:
    """Remove leftover thumbnail/temp files (.webp, .jpg, .part, .ytdl, .temp)."""
    root = Path(root_dir)
    removed = 0
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            ext = os.path.splitext(name)[1].lower()
            if ext in _LEFTOVER_EXTENSIONS:
                try:
                    (Path(dirpath) / name).unlink()
                    removed += 1
                except OSError:
                    pass
    return removed


def cleanup_empty_dirs(root_dir: str | Path) -> int:
    """Delete empty subdirectories under root_dir."""
    root = Path(root_dir).resolve()
    removed = 0
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        p = Path(dirpath).resolve()
        if p == root:
            continue
        if not dirnames and not filenames:
            try:
                p.rmdir()
                removed += 1
            except OSError:
                pass
        else:
            try:
                if not any(p.iterdir()):
                    p.rmdir()
                    removed += 1
            except OSError:
                pass
    return removed
