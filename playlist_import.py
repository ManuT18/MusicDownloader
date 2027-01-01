# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Expansión de links de playlists/álbumes (YouTube, YT Music, SoundCloud, Bandcamp, Deezer y Spotify público)."""

from __future__ import annotations

import json
import re
from typing import Callable
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

import yt_dlp

from history import es_url
from tags import extraer_artista_titulo

MAX_FETCH_BYTES = 5 * 1024 * 1024
MAX_DEEZER_PAGES = 10
SPOTIFY_EMBED_LIMIT = 100
REQUEST_TIMEOUT_SEC = 15.0

_DEEZER_PATH_RE = re.compile(r"^/(?:[a-z]{2}/)?(playlist|album|track)/(\d+)(?:/|$)", re.IGNORECASE)
_SPOTIFY_PATH_RE = re.compile(
    r"^/(?:intl-[a-z-]+/)?(playlist|album|track)/([A-Za-z0-9]+)(?:/|$)",
    re.IGNORECASE,
)
_NEXT_DATA_RE = re.compile(
    r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)
_SKIP_TITLES = frozenset({"[deleted video]", "[private video]", "deleted video", "private video"})

FetchTextFn = Callable[..., str]


def _host_limpio(parsed) -> str:
    return parsed.netloc.lower().removeprefix("www.").removeprefix("m.")


def clasificar_url(texto: str) -> dict | None:
    """Clasifica una URL expandible en ``ytdlp``, ``deezer`` o ``spotify``, o devuelve ``None``."""
    raw = (texto or "").strip()
    if not es_url(raw):
        return None
    parsed = urlparse(raw)
    host = _host_limpio(parsed)
    path = parsed.path or ""
    query = parse_qs(parsed.query)

    # YouTube / YouTube Music: solo /playlist?list= (un video watch?v=...&list= sigue siendo 1 tema)
    if host in ("youtube.com", "music.youtube.com"):
        if path.rstrip("/") == "/playlist" and query.get("list"):
            return {"kind": "ytdlp", "type": "playlist", "id": query["list"][0], "url": raw}
        return None

    # SoundCloud sets y álbumes de Bandcamp
    if host == "soundcloud.com" and "/sets/" in path.lower():
        return {"kind": "ytdlp", "type": "playlist", "id": "", "url": raw}
    if host.endswith(".bandcamp.com") and path.lower().startswith("/album/"):
        return {"kind": "ytdlp", "type": "album", "id": "", "url": raw}

    # Deezer (API pública sin credenciales)
    if host == "deezer.com":
        match = _DEEZER_PATH_RE.match(path)
        if match:
            return {"kind": "deezer", "type": match.group(1).lower(), "id": match.group(2), "url": raw}
        return None

    # Spotify público (metadata del embed oficial sin API key)
    if host == "open.spotify.com":
        match = _SPOTIFY_PATH_RE.match(path)
        if match:
            return {"kind": "spotify", "type": match.group(1).lower(), "id": match.group(2), "url": raw}
        return None

    return None


def es_url_expandible(texto: str) -> bool:
    """Devuelve True si el texto es un link soportado de playlist/álbum/track externo."""
    return clasificar_url(texto) is not None


def _validar_url_permitida(url: str, allowed_hosts: set[str]) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http"):
        raise ValueError(f"Esquema de URL no permitido: {parsed.scheme}")
    host = _host_limpio(parsed)
    if host not in allowed_hosts:
        raise ValueError(f"Host no permitido para lectura automática: {host}")


def _descargar_texto(url: str, *, accept: str = "text/html,application/json", allowed_hosts: set[str]) -> str:
    _validar_url_permitida(url, allowed_hosts)
    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MusicDownloader/1.0",
            "Accept": accept,
        },
    )
    with urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
        raw = resp.read(MAX_FETCH_BYTES + 1)
    if len(raw) > MAX_FETCH_BYTES:
        raise ValueError("La respuesta de la plataforma superó el tamaño máximo permitido.")
    return raw.decode("utf-8", errors="replace")


def _limpiar_espacios(valor: str) -> str:
    return re.sub(r"\s+", " ", (valor or "").replace("\xa0", " ")).strip()


def _formatear_artista_titulo(artista: str, titulo: str) -> str:
    art = _limpiar_espacios(artista)
    tit = _limpiar_espacios(titulo)
    if not tit:
        return ""
    return f"{art} - {tit}" if art else tit


def parsear_spotify_embed_html(html: str) -> dict:
    """Extrae canciones desde el HTML público de ``open.spotify.com/embed/...``."""
    match = _NEXT_DATA_RE.search(html or "")
    if not match:
        raise ValueError(
            "No se pudo leer la metadata pública de Spotify. "
            "Verificá que sea pública o exportala a CSV con Exportify."
        )
    try:
        data = json.loads(match.group(1))
        entity = data["props"]["pageProps"]["state"]["data"]["entity"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(
            "La playlist de Spotify no está disponible públicamente. "
            "Si es privada, hacela pública o importala por CSV."
        ) from exc

    tipo = str(entity.get("type") or "").lower()
    nombre = _limpiar_espacios(str(entity.get("name") or entity.get("title") or "Spotify"))
    queries: list[str] = []

    if tipo == "track":
        artistas = ", ".join(
            _limpiar_espacios(str(a.get("name") or ""))
            for a in (entity.get("artists") or [])
            if isinstance(a, dict) and a.get("name")
        )
        consulta = _formatear_artista_titulo(artistas, str(entity.get("name") or ""))
        if consulta:
            queries.append(consulta)
    else:
        for item in entity.get("trackList") or []:
            if not isinstance(item, dict):
                continue
            consulta = _formatear_artista_titulo(
                str(item.get("subtitle") or ""),
                str(item.get("title") or ""),
            )
            if consulta:
                queries.append(consulta)

    if not queries:
        raise ValueError(
            "No se encontraron canciones públicas en ese link de Spotify. "
            "Si es privada, exportala a CSV con Exportify."
        )

    warning = ""
    if tipo != "track" and len(queries) >= SPOTIFY_EMBED_LIMIT:
        warning = (
            f"Spotify público devuelve hasta ~{SPOTIFY_EMBED_LIMIT} temas; "
            "para playlists más largas usá CSV de Exportify."
        )

    return {"source": "spotify", "title": nombre, "queries": queries, "warning": warning}


def parsear_deezer_payload(payload: dict, kind_type: str) -> tuple[list[str], str, str]:
    """Devuelve ``(queries, next_url, title)`` desde un JSON de ``api.deezer.com``."""
    if not isinstance(payload, dict) or payload.get("error"):
        msg = (payload.get("error") or {}).get("message") if isinstance(payload, dict) else "Respuesta inválida"
        raise ValueError(f"Deezer rechazó el link: {msg}")

    if kind_type == "track":
        artista = str((payload.get("artist") or {}).get("name") or "")
        titulo = str(payload.get("title") or "")
        consulta = _formatear_artista_titulo(artista, titulo)
        return ([consulta] if consulta else []), "", titulo

    title = _limpiar_espacios(str(payload.get("title") or "Deezer"))
    container = payload.get("tracks") if "tracks" in payload else payload
    raw_items = (container or {}).get("data") or []
    next_url = str((container or {}).get("next") or "")

    queries: list[str] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        artista = str((item.get("artist") or {}).get("name") or "")
        consulta = _formatear_artista_titulo(artista, str(item.get("title") or ""))
        if consulta:
            queries.append(consulta)
    return queries, next_url, title


def _resolver_deezer(info: dict, fetch_text: FetchTextFn) -> dict:
    api_url = f"https://api.deezer.com/{info['type']}/{info['id']}"
    allowed = {"api.deezer.com"}
    queries: list[str] = []
    title = "Deezer"
    playlist_tags: list[str] = []
    current_url = api_url
    pages = 0

    while current_url and pages < MAX_DEEZER_PAGES:
        if _host_limpio(urlparse(current_url)) not in allowed:
            break
        raw = fetch_text(current_url, accept="application/json")
        payload = json.loads(raw)
        if pages == 0 and isinstance(payload, dict):
            raw_genres = (payload.get("genres") or {}).get("data") or []
            playlist_tags = [
                _limpiar_espacios(str(g.get("name") or ""))
                for g in raw_genres
                if isinstance(g, dict) and g.get("name")
            ]
        page_queries, next_url, page_title = parsear_deezer_payload(payload, info["type"] if pages == 0 else "page")
        if pages == 0 and page_title:
            title = page_title
        queries.extend(page_queries)
        pages += 1
        current_url = next_url

    if not queries:
        raise ValueError("No se encontraron canciones en ese link de Deezer.")
    return {"source": "deezer", "title": title, "queries": queries, "tags": playlist_tags, "warning": ""}


def _resolver_spotify(info: dict, fetch_text: FetchTextFn) -> dict:
    embed_url = f"https://open.spotify.com/embed/{info['type']}/{info['id']}"
    html = fetch_text(embed_url, accept="text/html")
    return parsear_spotify_embed_html(html)


def _extraer_flat_ytdlp(url: str) -> dict:
    opciones = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": True,
        "ignoreerrors": True,
        "socket_timeout": 20,
    }
    with yt_dlp.YoutubeDL(opciones) as ydl:
        return ydl.extract_info(url, download=False) or {}


def _resolver_ytdlp(info: dict) -> dict:
    raw_info = _extraer_flat_ytdlp(info["url"])
    entries = list(raw_info.get("entries") or [])
    host = _host_limpio(urlparse(info["url"]))
    usar_url_directa = host == "soundcloud.com" or host.endswith(".bandcamp.com")

    queries: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        titulo = _limpiar_espacios(str(entry.get("title") or ""))
        if titulo.lower() in _SKIP_TITLES:
            continue
        entry_url = str(entry.get("url") or entry.get("webpage_url") or "").strip()
        if usar_url_directa and es_url(entry_url):
            queries.append(entry_url)
            continue
        if not titulo:
            continue
        canal = str(entry.get("artist") or entry.get("channel") or entry.get("uploader") or "").strip()
        artista, tit_limpio = extraer_artista_titulo(titulo, canal=canal)
        queries.append(_formatear_artista_titulo(artista, tit_limpio) or titulo)

    if not queries:
        raise ValueError("No se encontraron canciones en esa playlist.")
    return {
        "source": "ytdlp",
        "title": _limpiar_espacios(str(raw_info.get("title") or "Playlist")),
        "queries": queries,
        "warning": "",
    }


def resolver_url_playlist(
    url: str,
    *,
    fetch_text: FetchTextFn | None = None,
) -> dict:
    """Expande una URL de playlist/álbum/track externo a una lista de consultas descargables."""
    info = clasificar_url(url)
    if info is None:
        raise ValueError(f"URL de playlist no soportada: {url}")

    if info["kind"] == "ytdlp":
        return _resolver_ytdlp(info)

    if info["kind"] == "deezer":
        fetcher = fetch_text or (lambda u, accept="application/json": _descargar_texto(u, accept=accept, allowed_hosts={"api.deezer.com"}))
        return _resolver_deezer(info, fetcher)

    if info["kind"] == "spotify":
        fetcher = fetch_text or (lambda u, accept="text/html": _descargar_texto(u, accept=accept, allowed_hosts={"open.spotify.com"}))
        return _resolver_spotify(info, fetcher)

    raise ValueError(f"Plataforma no soportada: {info['kind']}")
