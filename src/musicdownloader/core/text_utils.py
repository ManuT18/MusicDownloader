"""Text normalization, tag cleaning, and safe filename helpers."""

from __future__ import annotations

import re
import unicodedata

# Matches common YouTube title noise inside parentheses or brackets
_NOISE_BRACKETS_RE = re.compile(
    r"\s*[\(\[]"
    r"(?:[^()\[\]]*?\b(?:"
    r"video\s*oficial|official\s*(?:music\s*)?video|audio\s*oficial|"
    r"official\s*audio|lyric\s*video|video\s*lyric|official\s*lyric\s*video|"
    r"official\s*lyric\s*visualizer|lyric\s*visualizer|official\s*visualizer|"
    r"visualizer|visualiser|letra(?:\s*/\s*lyrics)?|lyrics?|videoclip\s*oficial|"
    r"video\s*clip\s*oficial|pseudo\s*video|video\s*con\s*letra|audio|"
    r"hd|4k|hq|explicit|radio\s*edit|original\s*version|remastered(?:\s*\d{4})?|"
    r"320\s*kbps|bass\s*boosted|mta|full\s*hd|gallery\s*session"
    r")\b[^()\[\]]*)"
    r"[\)\]]",
    re.IGNORECASE,
)

# Trailing pipe/section clutter often added by labels/channels
_TRAILING_NOISE_RE = re.compile(
    r"\s*(?:\||｜|│)\s*(?:r\.?h\.?l\.?m\.?\s*2?|official\s*video|audio\s*oficial|"
    r"video\s*oficial|leader\s*music|yhlqmdlg|debi\s*tirar\s*mas\s*fotos|"
    r"debí\s*tirar\s*más\s*fotos|el\s*baifo|hopi\s*sendé|odisea|"
    r"the\s*perfect\s*melody|el\s*fenomeno|ministry\s*of\s*sound|kntxt\d*|"
    r"drumcode|ow\d+)\s*$",
    re.IGNORECASE,
)

_LEADING_TRACK_NUM_RE = re.compile(r"^\s*\d{1,2}\s*[.\-]\s+")
_WINDOWS_INVALID_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_FULLWIDTH_REPLACE = str.maketrans({
    "｜": "|",
    "│": "|",
    "⧸": "/",
    "／": "/",
    "＊": "*",
    "？": "?",
    "＂": '"',
    "–": "-",
    "—": "-",
    "‘": "'",
    "’": "'",
    "“": '"',
    "”": '"',
})

_RESERVED_WINDOWS_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def fold_unicode(text: str) -> str:
    """Replace full-width punctuation variants commonly emitted by yt-dlp."""
    return text.translate(_FULLWIDTH_REPLACE)


def clean_display_text(text: str) -> str:
    """Strip YouTube clutter like (Video Oficial), [HD], | Official Audio, etc."""
    if not text:
        return ""
    cleaned = fold_unicode(text)
    cleaned = _LEADING_TRACK_NUM_RE.sub("", cleaned)
    for _ in range(3):
        prev = cleaned
        cleaned = _NOISE_BRACKETS_RE.sub("", cleaned)
        cleaned = _TRAILING_NOISE_RE.sub("", cleaned)
        if cleaned == prev:
            break
    # Remove stray escaped quote artifacts from malformed CSVs
    cleaned = cleaned.replace('\\"', '"')
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(" -|_,")


def normalize_key(text: str) -> str:
    """Normalize text for accent/case/punctuation-insensitive duplicate comparison."""
    if not text:
        return ""
    cleaned = clean_display_text(text)
    # Strip unicode accents/diacritics
    ascii_text = (
        unicodedata.normalize("NFKD", cleaned)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    ascii_text = re.sub(r"\b(?:ft|feat|featuring)\b\.?", " ", ascii_text)
    ascii_text = re.sub(r"[^a-z0-9]+", " ", ascii_text)
    return re.sub(r"\s+", " ", ascii_text).strip()


def split_artist_title(raw_text: str) -> tuple[str, str]:
    """Best-effort split of a filename/title like 'Artist - Title'."""
    cleaned = clean_display_text(raw_text)
    for sep in (" - ", " | "):
        if sep in cleaned:
            left, right = cleaned.split(sep, 1)
            return left.strip(), right.strip()
    if "--" in cleaned:
        left, right = cleaned.split("--", 1)
        return left.strip(), right.strip()
    return "", cleaned


def sanitize_filename(name: str, max_len: int = 160) -> str:
    """Sanitize a filename or folder name to be safe across Windows and POSIX."""
    text = fold_unicode(name or "").strip()
    text = _WINDOWS_INVALID_RE.sub("_", text)
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"_+", "_", text)
    text = text.strip(" .")
    if not text:
        text = "track"
    if text.upper() in _RESERVED_WINDOWS_NAMES:
        text = f"_{text}"
    if len(text) > max_len:
        text = text[:max_len].rstrip(" .")
    return text


def is_url(text: str) -> bool:
    """Return True if text looks like an HTTP(S) URL."""
    t = (text or "").strip().lower()
    return t.startswith("http://") or t.startswith("https://")
