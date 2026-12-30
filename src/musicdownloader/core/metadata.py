"""Audio metadata reading, writing, cover art embedding, and integrity inspection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .text_utils import clean_display_text


def read_audio_tags(path: str | Path) -> dict[str, Any]:
    """Read normalized tags and technical audio properties using mutagen."""
    file_path = Path(path)
    info: dict[str, Any] = {
        "artist": "",
        "title": "",
        "genre": "",
        "album": "",
        "year": "",
        "bpm": "",
        "duration_sec": 0.0,
        "bitrate_kbps": 0,
        "sample_rate": 0,
        "has_cover": False,
        "is_corrupt": False,
    }
    if not file_path.exists():
        info["is_corrupt"] = True
        return info

    try:
        import mutagen
        from mutagen.id3 import ID3
        from mutagen.mp4 import MP4

        audio = mutagen.File(str(file_path))
        if audio is None:
            info["is_corrupt"] = True
            return info

        if getattr(audio, "info", None) is not None:
            info["duration_sec"] = float(getattr(audio.info, "length", 0.0) or 0.0)
            br = getattr(audio.info, "bitrate", 0) or 0
            info["bitrate_kbps"] = int(round(br / 1000)) if br else 0
            info["sample_rate"] = int(getattr(audio.info, "sample_rate", 0) or 0)

        ext = file_path.suffix.lower()
        if ext == ".mp3":
            try:
                id3 = ID3(str(file_path))
                info["artist"] = str(id3.get("TPE1", "")).strip()
                info["title"] = str(id3.get("TIT2", "")).strip()
                info["genre"] = str(id3.get("TCON", "")).strip()
                info["album"] = str(id3.get("TALB", "")).strip()
                info["year"] = str(id3.get("TDRC", id3.get("TYER", ""))).strip()
                info["bpm"] = str(id3.get("TBPM", "")).strip()
                info["has_cover"] = any(k.startswith("APIC") for k in id3.keys())
            except Exception:
                pass
        elif ext in (".m4a", ".mp4", ".aac"):
            if isinstance(audio, MP4):
                tags = audio.tags or {}
                info["artist"] = _first_str(tags.get("\xa9ART"))
                info["title"] = _first_str(tags.get("\xa9nam"))
                info["genre"] = _first_str(tags.get("\xa9gen"))
                info["album"] = _first_str(tags.get("\xa9alb"))
                info["year"] = _first_str(tags.get("\xa9day"))
                bpm_val = tags.get("tmpo")
                if bpm_val:
                    info["bpm"] = str(bpm_val[0])
                info["has_cover"] = bool(tags.get("covr"))
        else:
            tags = getattr(audio, "tags", None) or {}
            if tags:
                info["artist"] = _first_str(tags.get("artist"))
                info["title"] = _first_str(tags.get("title"))
                info["genre"] = _first_str(tags.get("genre"))
                info["album"] = _first_str(tags.get("album"))
                info["year"] = _first_str(tags.get("date"))
                info["bpm"] = _first_str(tags.get("bpm"))
                pics = getattr(audio, "pictures", None)
                info["has_cover"] = bool(pics)
    except Exception:
        info["is_corrupt"] = True

    return info


def _first_str(val: Any) -> str:
    if not val:
        return ""
    if isinstance(val, (list, tuple)):
        return str(val[0]).strip() if val else ""
    return str(val).strip()


def write_audio_tags(
    path: str | Path,
    *,
    artist: str | None = None,
    title: str | None = None,
    genre: str | None = None,
    album: str | None = None,
    year: str | None = None,
    bpm: str | None = None,
    clean_values: bool = False,
) -> bool:
    """Update metadata tags for MP3, M4A, FLAC, OGG, or Opus files.

    Returns True on success, False if format is unsupported or write failed.
    """
    file_path = Path(path)
    if not file_path.exists():
        return False

    def _prep(val: str) -> str:
        return clean_display_text(val) if clean_values else val.strip()

    ext = file_path.suffix.lower()
    try:
        if ext == ".mp3":
            from mutagen.id3 import ID3, ID3NoHeaderError, TALB, TBPM, TCON, TDRC, TIT2, TPE1

            try:
                tags = ID3(str(file_path))
            except ID3NoHeaderError:
                tags = ID3()

            if artist is not None:
                tags.delall("TPE1")
                v = _prep(artist)
                if v:
                    tags.add(TPE1(encoding=3, text=[v]))
            if title is not None:
                tags.delall("TIT2")
                v = _prep(title)
                if v:
                    tags.add(TIT2(encoding=3, text=[v]))
            if genre is not None:
                tags.delall("TCON")
                v = genre.strip()
                if v:
                    tags.add(TCON(encoding=3, text=[v]))
            if album is not None:
                tags.delall("TALB")
                v = _prep(album)
                if v:
                    tags.add(TALB(encoding=3, text=[v]))
            if year is not None:
                tags.delall("TDRC")
                v = year.strip()
                if v:
                    tags.add(TDRC(encoding=3, text=[v]))
            if bpm is not None:
                tags.delall("TBPM")
                v = bpm.strip()
                if v:
                    tags.add(TBPM(encoding=3, text=[v]))

            # Save ID3v2.3 for maximum rekordbox / CDJ compatibility
            tags.save(str(file_path), v2_version=3)
            return True

        if ext in (".m4a", ".mp4"):
            from mutagen.mp4 import MP4

            audio = MP4(str(file_path))
            if audio.tags is None:
                audio.add_tags()
            assert audio.tags is not None
            if artist is not None:
                v = _prep(artist)
                if v:
                    audio.tags["\xa9ART"] = [v]
                else:
                    audio.tags.pop("\xa9ART", None)
            if title is not None:
                v = _prep(title)
                if v:
                    audio.tags["\xa9nam"] = [v]
                else:
                    audio.tags.pop("\xa9nam", None)
            if genre is not None:
                v = genre.strip()
                if v:
                    audio.tags["\xa9gen"] = [v]
                else:
                    audio.tags.pop("\xa9gen", None)
            if album is not None:
                v = _prep(album)
                if v:
                    audio.tags["\xa9alb"] = [v]
                else:
                    audio.tags.pop("\xa9alb", None)
            if year is not None:
                v = year.strip()
                if v:
                    audio.tags["\xa9day"] = [v]
                else:
                    audio.tags.pop("\xa9day", None)
            if bpm is not None:
                v = bpm.strip()
                if v:
                    try:
                        audio.tags["tmpo"] = [int(round(float(v)))]
                    except ValueError:
                        pass
                else:
                    audio.tags.pop("tmpo", None)
            audio.save()
            return True

        if ext in (".flac", ".ogg", ".opus"):
            import mutagen

            audio = mutagen.File(str(file_path))
            if audio is None:
                return False
            if audio.tags is None:
                audio.add_tags()
            mapping = {
                "artist": _prep(artist) if artist is not None else None,
                "title": _prep(title) if title is not None else None,
                "genre": genre.strip() if genre is not None else None,
                "album": _prep(album) if album is not None else None,
                "date": year.strip() if year is not None else None,
                "bpm": bpm.strip() if bpm is not None else None,
            }
            for key, value in mapping.items():
                if value is None:
                    continue
                if value:
                    audio[key] = [value]
                elif key in audio:
                    del audio[key]
            audio.save()
            return True
    except Exception:
        return False

    return False


def embed_cover_art(audio_path: str | Path, image_path: str | Path) -> bool:
    """Embed a JPEG/PNG image as cover art into an MP3, M4A, or FLAC file."""
    target = Path(audio_path)
    img = Path(image_path)
    if not target.exists() or not img.exists():
        return False

    raw = img.read_bytes()
    if not raw:
        return False

    # Normalize to JPEG via Pillow when available for max rekordbox compatibility
    mime = "image/jpeg"
    data = raw
    try:
        from io import BytesIO
        from PIL import Image

        with Image.open(BytesIO(raw)) as pil_img:
            rgb = pil_img.convert("RGB")
            buf = BytesIO()
            rgb.save(buf, format="JPEG", quality=92)
            data = buf.getvalue()
            mime = "image/jpeg"
    except Exception:
        if img.suffix.lower() == ".png":
            mime = "image/png"

    ext = target.suffix.lower()
    try:
        if ext == ".mp3":
            from mutagen.id3 import APIC, ID3, ID3NoHeaderError

            try:
                tags = ID3(str(target))
            except ID3NoHeaderError:
                tags = ID3()
            tags.delall("APIC")
            tags.add(
                APIC(
                    encoding=3,
                    mime=mime,
                    type=3,  # Front cover
                    desc="Cover",
                    data=data,
                )
            )
            tags.save(str(target), v2_version=3)
            return True
        if ext in (".m4a", ".mp4"):
            from mutagen.mp4 import MP4, MP4Cover

            audio = MP4(str(target))
            if audio.tags is None:
                audio.add_tags()
            img_fmt = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
            assert audio.tags is not None
            audio.tags["covr"] = [MP4Cover(data, imageformat=img_fmt)]
            audio.save()
            return True
        if ext == ".flac":
            from mutagen.flac import FLAC, Picture

            audio = FLAC(str(target))
            pic = Picture()
            pic.type = 3
            pic.mime = mime
            pic.desc = "Cover"
            pic.data = data
            audio.clear_pictures()
            audio.add_picture(pic)
            audio.save()
            return True
    except Exception:
        return False

    return False
