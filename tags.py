# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Limpieza de títulos, extracción de artista/título, carátula y tags ID3v2.3."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
from urllib.request import Request, urlopen

from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TCON, TIT2, TPE1

from history import es_url, normalizar_texto

MAX_COVER_BYTES = 5 * 1024 * 1024
MAX_COVER_PX = 1000

_NOISE_BRACKETS_RE = re.compile(
    r"\s*[\(\[]\s*(?:"
    r"official\s+(?:music\s+|lyric\s+|hd\s+|4k\s+)?(?:video|audio|visualizer)|"
    r"(?:video|audio|videoclip|clip)\s+oficial|"
    r"lyric\s+video|video\s+lyric|lyrics|con\s+letra|letra|subtitulado|"
    r"hd|hq|4k|uhd|1080p|720p|topic|explicit|clean\s+version|original\s+mix"
    r")\s*[\)\]]\s*",
    re.IGNORECASE,
)
_TRAILING_NOISE_RE = re.compile(r"\s*[-–|]\s*(?:official\s+(?:music\s+)?video|official\s+audio|audio\s+oficial|video\s+oficial|hd|4k)\s*$", re.IGNORECASE)
_COPY_SUFFIX_RE = re.compile(r"\s*\(\d+\)\s*$")
_DASH_SPLIT_RE = re.compile(r"\s+[-–—]\s+")
_CHANNEL_SUFFIX_RE = re.compile(r"\s*(?:-\s*topic|vevo|official|oficial)\s*$", re.IGNORECASE)


def limpiar_titulo(titulo: str) -> str:
    """Elimina sufijos basura típicos de YouTube conservando etiquetas musicales reales."""
    texto = (titulo or "").strip()
    while True:
        nuevo = _NOISE_BRACKETS_RE.sub(" ", texto)
        nuevo = _TRAILING_NOISE_RE.sub("", nuevo)
        nuevo = _COPY_SUFFIX_RE.sub("", nuevo)
        nuevo = re.sub(r"\s{2,}", " ", nuevo).strip(" -–—|")
        if nuevo == texto:
            break
        texto = nuevo
    return texto or (titulo or "").strip()


def _limpiar_canal(canal: str) -> str:
    texto = (canal or "").strip()
    if not texto:
        return ""
    if texto.lower().endswith(" - topic"):
        return texto[:-8].strip()
    limpio = _CHANNEL_SUFFIX_RE.sub("", texto).strip(" -–—")
    return limpio or texto


def _quitar_prefijo_artista(titulo: str, artist: str) -> str:
    if not artist or not titulo:
        return titulo
    art_norm = normalizar_texto(artist)
    if not art_norm:
        return titulo
    partes = _DASH_SPLIT_RE.split(titulo, maxsplit=1)
    if len(partes) == 2 and normalizar_texto(partes[0]) == art_norm and partes[1].strip():
        return partes[1].strip()
    return titulo


def extraer_artista_titulo(titulo_yt: str, canal: str = "", consulta: str = "") -> tuple[str, str]:
    """Devuelve ``(artista, titulo_limpio)`` asegurando que el título no repita el artista."""
    titulo_limpio = limpiar_titulo(titulo_yt)
    es_topic = (canal or "").strip().lower().endswith(" - topic")

    # 1. Si el título de YouTube ya trae "Artista - Título", separarlo directamente
    partes_yt = _DASH_SPLIT_RE.split(titulo_limpio, maxsplit=1)
    if len(partes_yt) == 2 and partes_yt[0].strip() and partes_yt[1].strip():
        return partes_yt[0].strip(), limpiar_titulo(partes_yt[1])

    # 2. Canal Topic de YouTube Music: el nombre del canal es el artista exacto
    if es_topic:
        artista = _limpiar_canal(canal)
        return artista, limpiar_titulo(_quitar_prefijo_artista(titulo_limpio, artista))

    # 3. Si la consulta traía "Artista - Título", usar ese artista
    consulta_txt = "" if es_url(consulta) else (consulta or "").strip()
    partes_q = _DASH_SPLIT_RE.split(consulta_txt, maxsplit=1)
    if len(partes_q) == 2 and partes_q[0].strip():
        artista = partes_q[0].strip()
        return artista, limpiar_titulo(_quitar_prefijo_artista(titulo_limpio, artista))

    # 4. Fallback al nombre del canal limpio (si existe)
    artista = _limpiar_canal(canal)
    return artista, limpiar_titulo(_quitar_prefijo_artista(titulo_limpio, artista))


def normalizar_caratula(raw: bytes, mime: str = "") -> tuple[bytes, str] | None:
    """Convierte carátulas WebP/incompatibles a JPEG y limita tamaño para ID3v2.3."""
    if not raw or len(raw) > MAX_COVER_BYTES:
        return None
    mime_low = (mime or "").split(";")[0].strip().lower()
    if mime_low == "image/jpeg" and raw.startswith(b"\xff\xd8"):
        return raw, "image/jpeg"
    if mime_low == "image/png" and raw.startswith(b"\x89PNG"):
        return raw, "image/png"

    try:
        from PIL import Image

        with Image.open(BytesIO(raw)) as img:
            rgb = img.convert("RGB")
            if max(rgb.size) > MAX_COVER_PX:
                rgb.thumbnail((MAX_COVER_PX, MAX_COVER_PX), Image.Resampling.LANCZOS)
            buf = BytesIO()
            rgb.save(buf, format="JPEG", quality=90)
            return buf.getvalue(), "image/jpeg"
    except Exception:
        return None


def descargar_caratula(url: str, *, timeout: float = 10.0) -> tuple[bytes, str] | None:
    """Descarga y normaliza la carátula desde una URL HTTP(S). Nunca lanza excepción."""
    if not es_url(url):
        return None
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read(MAX_COVER_BYTES + 1)
            if len(raw) > MAX_COVER_BYTES:
                return None
            mime = str(resp.headers.get("Content-Type") or "")
        return normalizar_caratula(raw, mime)
    except Exception:
        return None


def escribir_tags_mp3(
    ruta_mp3: str | Path,
    *,
    artist: str = "",
    title: str = "",
    genre: str = "",
    cover_bytes: bytes | None = None,
    cover_mime: str = "image/jpeg",
) -> None:
    """Escribe tags ID3v2.3 limpios (compatibles con rekordbox y Windows Explorer)."""
    ruta = Path(ruta_mp3)
    try:
        tags = ID3(str(ruta))
    except ID3NoHeaderError:
        tags = ID3()

    if title.strip():
        tags.delall("TIT2")
        tags.add(TIT2(encoding=3, text=title.strip()))

    if artist.strip():
        tags.delall("TPE1")
        tags.add(TPE1(encoding=3, text=artist.strip()))

    # Evitar que quede "Music" u otro género viejo cuando no se especificó ninguno
    tags.delall("TCON")
    if genre.strip():
        tags.add(TCON(encoding=3, text=genre.strip()))

    if cover_bytes:
        normalizada = normalizar_caratula(cover_bytes, cover_mime)
        if normalizada is not None:
            data, mime = normalizada
            tags.delall("APIC")
            tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=data))

    tags.save(str(ruta), v2_version=3)
