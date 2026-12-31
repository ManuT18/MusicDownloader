# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Limpieza de títulos, extracción de artista/título, carátula y tags ID3v2.3."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
from urllib.request import Request, urlopen

from mutagen import MutagenError
from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TCON, TIT2, TPE1

from history import COPY_SUFFIX_RE, DASH_SPLIT_RE, NOISE_BRACKETS_RE, es_url, normalizar_texto

MAX_COVER_BYTES = 5 * 1024 * 1024
MAX_COVER_PX = 1000

_FULLWIDTH_MAP = str.maketrans(
    {
        "＂": '"',
        "？": "?",
        "⧸": "/",
        "｜": "|",
        "│": "|",
        "：": ":",
        "（": "(",
        "）": ")",
    }
)

_PIPE_NOISE_RE = re.compile(
    r"\s*\|\s*(?:"
    r"(?:video\s+lyric|lyric\s+video|video\s+con\s+letra|video\s+oficial|"
    r"audio\s+oficial(?:\s+con\s+letra)?|videoclip\s+oficial|video\s+clip\s+oficial|"
    r"official\s+(?:music\s+)?video|official\s+audio|pseudo\s+video|visualizer|"
    r"con\s+letra|letra|lyrics|leader\s+music|reggaeton\s+nuevo|cd\s+.+)"
    r"(?:\s+\d{4})?"
    r")\s*$",
    re.IGNORECASE,
)
_TRAILING_NOISE_RE = re.compile(
    r"\s*(?:[-–|,]\s*)?(?:"
    r"official\s+(?:music\s+)?video|official\s+audio|"
    r"audio\s+oficial(?:\s+con\s+letra)?|video\s+oficial|videoclip\s+oficial|video\s+clip\s+oficial|"
    r"video\s+lyric(?:\s+\d{4})?|video\s+con\s+letra|pseudo\s+video|"
    r"hd|4k"
    r")\s*$",
    re.IGNORECASE,
)
_CHANNEL_SUFFIX_RE = re.compile(r"\s*(?:-\s*topic|vevo|official|oficial)\s*$", re.IGNORECASE)


def limpiar_titulo(titulo: str) -> str:
    """Elimina sufijos basura típicos de YouTube y normaliza puntuación fullwidth."""
    texto = (titulo or "").translate(_FULLWIDTH_MAP).strip()
    while True:
        nuevo = NOISE_BRACKETS_RE.sub(" ", texto)
        nuevo = _PIPE_NOISE_RE.sub("", nuevo)
        nuevo = _TRAILING_NOISE_RE.sub("", nuevo)
        nuevo = COPY_SUFFIX_RE.sub("", nuevo)
        nuevo = re.sub(r"\s{2,}", " ", nuevo).strip(" -–—|,")
        if nuevo == texto:
            break
        texto = nuevo
    # Cualquier separador "|" significativo restante (ej. "Un Finde | CROSSOVER #2") pasa a " - "
    texto = re.sub(r"\s*\|\s*", " - ", texto).strip(" -–—|,")
    # Si el título quedó entero envuelto en comillas, quitarlas
    if len(texto) >= 2 and texto[0] == '"' and texto[-1] == '"':
        texto = texto[1:-1].strip()
    return texto or (titulo or "").strip()


def _limpiar_canal(canal: str) -> str:
    texto = (canal or "").strip()
    if not texto:
        return ""
    if texto.lower().endswith(" - topic"):
        return texto[:-8].strip()
    limpio = _CHANNEL_SUFFIX_RE.sub("", texto).strip(" -–—")
    return limpio or texto


def quitar_prefijo_artista(titulo: str, artist: str) -> str:
    """Quita el nombre del artista al inicio del título (con guion o entre comillas)."""
    if not artist or not titulo:
        return titulo
    art_norm = normalizar_texto(artist)
    if not art_norm:
        return titulo
    partes = DASH_SPLIT_RE.split(titulo, maxsplit=1)
    if len(partes) == 2 and normalizar_texto(partes[0]) == art_norm and partes[1].strip():
        return partes[1].strip()
    # Caso sin guion: ej. Ke Personajes "Adiós Amor & Oye Mujer"
    match = re.match(rf"^{re.escape(artist.strip())}\s+(.+)$", titulo.strip(), re.IGNORECASE)
    if match:
        resto = match.group(1).strip()
        if resto and resto[0] in ('"', "'", "“"):
            return resto.strip('"\'“”').strip()
    return titulo


def extraer_artista_titulo(titulo_yt: str, canal: str = "", consulta: str = "") -> tuple[str, str]:
    """Devuelve ``(artista, titulo_limpio)`` asegurando que el título no repita el artista."""
    titulo_limpio = limpiar_titulo(titulo_yt)
    es_topic = (canal or "").strip().lower().endswith(" - topic")

    # 1. Canal Topic de YouTube Music: el canal es la fuente oficial del artista
    if es_topic:
        artista = _limpiar_canal(canal)
        return artista, limpiar_titulo(quitar_prefijo_artista(titulo_limpio, artista))

    # 2. Si el título de YouTube trae "Artista - Título", separarlo directamente
    partes_yt = DASH_SPLIT_RE.split(titulo_limpio, maxsplit=1)
    if len(partes_yt) == 2 and partes_yt[0].strip() and partes_yt[1].strip():
        # Solo si no viene de una consulta sin guion idéntica al artista (ej. Ke Personajes "...")
        if not (consulta and not es_url(consulta) and normalizar_texto(consulta) == normalizar_texto(partes_yt[0])):
            return partes_yt[0].strip(), limpiar_titulo(partes_yt[1])

    # 3. Si la consulta traía "Artista - Título", usar ese artista
    consulta_txt = "" if es_url(consulta) else (consulta or "").strip()
    partes_q = DASH_SPLIT_RE.split(consulta_txt, maxsplit=1)
    if len(partes_q) == 2 and partes_q[0].strip():
        artista = partes_q[0].strip()
        return artista, limpiar_titulo(quitar_prefijo_artista(titulo_limpio, artista))

    # 4. Si la consulta es solo el nombre del artista y coincide al inicio del título
    if consulta_txt:
        sin_prefijo = quitar_prefijo_artista(titulo_limpio, consulta_txt)
        if sin_prefijo != titulo_limpio:
            return consulta_txt, limpiar_titulo(sin_prefijo)

    # 5. Fallback al nombre del canal limpio (si existe)
    artista = _limpiar_canal(canal)
    return artista, limpiar_titulo(quitar_prefijo_artista(titulo_limpio, artista))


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


def leer_tags_basicos(ruta: str | Path) -> dict[str, object]:
    """Lee ``artist``, ``title``, ``genre`` y ``has_cover`` de MP3, M4A o FLAC."""
    path = Path(ruta)
    ext = path.suffix.lower()
    info: dict[str, object] = {"artist": "", "title": "", "genre": "", "has_cover": False}
    try:
        if ext == ".mp3":
            tags = ID3(str(path))
            for key, frame_id in (("artist", "TPE1"), ("title", "TIT2"), ("genre", "TCON")):
                frame = tags.get(frame_id)
                if frame is not None:
                    info[key] = str(frame).strip()
            info["has_cover"] = bool(tags.getall("APIC"))
        elif ext == ".m4a":
            from mutagen.mp4 import MP4

            tags = MP4(str(path))
            for key, atom in (("artist", "\xa9ART"), ("title", "\xa9nam"), ("genre", "\xa9gen")):
                vals = tags.get(atom) or []
                if vals:
                    info[key] = str(vals[0]).strip()
            info["has_cover"] = bool(tags.get("covr"))
        elif ext == ".flac":
            from mutagen.flac import FLAC

            audio = FLAC(str(path))
            for key, field in (("artist", "artist"), ("title", "title"), ("genre", "genre")):
                vals = audio.get(field) or []
                if vals:
                    info[key] = str(vals[0]).strip()
            info["has_cover"] = bool(audio.pictures)
    except (ID3NoHeaderError, MutagenError, OSError, ValueError):
        return info
    return info


def escribir_genero_archivo(ruta: str | Path, genre: str) -> None:
    """Actualiza solo el género en MP3 (ID3v2.3), M4A o FLAC. Omite WAV."""
    path = Path(ruta)
    ext = path.suffix.lower()
    genero_limpio = str(genre or "").strip()
    if ext == ".mp3":
        escribir_tags_mp3(path, genre=genero_limpio)
        return
    if ext == ".m4a":
        from mutagen.mp4 import MP4

        tags = MP4(str(path))
        if genero_limpio:
            tags["\xa9gen"] = [genero_limpio]
        elif "\xa9gen" in tags:
            del tags["\xa9gen"]
        tags.save()
        return
    if ext == ".flac":
        from mutagen.flac import FLAC

        audio = FLAC(str(path))
        if genero_limpio:
            audio["genre"] = genero_limpio
        elif "genre" in audio:
            del audio["genre"]
        audio.save()
