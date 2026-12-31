# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Importación tolerante de listas de canciones desde archivos CSV."""

from __future__ import annotations

import csv
from pathlib import Path
import re

from history import es_url, normalizar_texto

# Nombres de columnas reconocidos (normalizados sin tildes ni signos)
_ARTIST_HEADERS = (
    "artist name s",
    "artist names",
    "artist name",
    "artists",
    "artist",
    "artistas",
    "artista",
    "interprete",
    "interpretes",
    "author",
    "autor",
    "banda",
)

_TITLE_HEADERS = (
    "track name",
    "song name",
    "title",
    "titulo",
    "track",
    "song",
    "cancion",
    "tema",
    "name",
    "nombre",
)

_QUERY_HEADERS = (
    "query",
    "busqueda",
    "search",
    "consulta",
)

_URL_HEADERS = (
    "youtube url",
    "youtube",
    "url",
    "link",
    "enlace",
    "uri",
)

_GENRE_HEADERS = (
    "genre",
    "genres",
    "genero",
    "subgenero",
    "style",
    "estilo",
    "mood",
)

_KNOWN_HEADERS = frozenset(_ARTIST_HEADERS + _TITLE_HEADERS + _QUERY_HEADERS + _URL_HEADERS + _GENRE_HEADERS)
_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
_DOWNLOADABLE_HOSTS = (
    "youtube.com",
    "youtu.be",
    "music.youtube.com",
    "soundcloud.com",
    "bandcamp.com",
)


def _es_url_descargable(value: str) -> bool:
    if not es_url(value):
        return False
    texto = value.strip().lower()
    # Ignorar links de Spotify/Apple Music que yt-dlp no puede bajar directo
    return any(host in texto for host in _DOWNLOADABLE_HOSTS)


def _decodificar_bytes_csv(raw: bytes) -> str:
    for enc in _ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _detectar_delimitador(texto: str) -> str:
    muestra = "\n".join(texto.splitlines()[:10])
    if not muestra.strip():
        return ","
    try:
        return csv.Sniffer().sniff(muestra, delimiters=",;\t").delimiter
    except csv.Error:
        primera = muestra.splitlines()[0]
        conteos = {d: primera.count(d) for d in (";", "\t", ",")}
        mejor = max(conteos, key=lambda k: conteos[k])
        return mejor if conteos[mejor] > 0 else ","


def _encontrar_indice(headers_norm: list[str], candidatos: tuple[str, ...]) -> int | None:
    for cand in candidatos:
        for idx, h in enumerate(headers_norm):
            if h == cand:
                return idx
    for cand in candidatos:
        for idx, h in enumerate(headers_norm):
            if h and cand in h.split():
                return idx
    return None


def _limpiar_artistas(valor: str) -> str:
    # Exportify y similares separan múltiples artistas con ";"
    partes = [p.strip() for p in re.split(r"\s*;\s*", valor or "") if p.strip()]
    return re.sub(r"\s{2,}", " ", ", ".join(partes)).strip()


def _combinar_artista_titulo(artista: str, titulo: str) -> str:
    art = _limpiar_artistas(artista)
    tit = re.sub(r"\s{2,}", " ", (titulo or "").strip())
    if not tit:
        return ""
    if not art:
        return tit
    if normalizar_texto(tit).startswith(normalizar_texto(art) + " "):
        return tit
    return f"{art} - {tit}"


def _celda(row: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(row):
        return ""
    return row[idx].strip()


def _tiene_encabezado(primera_fila: list[str]) -> bool:
    return any(normalizar_texto(c) in _KNOWN_HEADERS for c in primera_fila)


def _resolver_fila_con_encabezado(row: list[str], indices: dict[str, int | None]) -> tuple[str, str]:
    artist_val = _celda(row, indices["artist"])
    title_val = _celda(row, indices["title"])
    query_val = _celda(row, indices["query"])
    url_val = _celda(row, indices["url"])
    genre_val = _celda(row, indices["genre"])

    # Priorizar "Artista - Título" para que el filtro de versiones oficiales funcione bien
    if title_val:
        return _combinar_artista_titulo(artist_val, title_val), genre_val
    if query_val:
        return query_val, genre_val
    if _es_url_descargable(url_val):
        return url_val, genre_val
    if url_val and not url_val.lower().startswith(("http://", "https://", "spotify:")):
        return url_val, genre_val
    return "", ""


def _extraer_con_encabezado(filas: list[list[str]]) -> tuple[list[dict[str, str]], int, int, str]:
    headers_norm = [normalizar_texto(c) for c in filas[0]]
    indices = {
        "artist": _encontrar_indice(headers_norm, _ARTIST_HEADERS),
        "title": _encontrar_indice(headers_norm, _TITLE_HEADERS),
        "query": _encontrar_indice(headers_norm, _QUERY_HEADERS),
        "url": _encontrar_indice(headers_norm, _URL_HEADERS),
        "genre": _encontrar_indice(headers_norm, _GENRE_HEADERS),
    }

    if indices["title"] is not None or indices["artist"] is not None:
        formato = "con encabezado (artista/título)"
    elif indices["url"] is not None:
        formato = "con encabezado (URL)"
    elif indices["query"] is not None:
        formato = "con encabezado (búsqueda)"
    else:
        formato = "con encabezado"

    entries: list[dict[str, str]] = []
    skipped_empty = 0
    datos = filas[1:]
    for row in datos:
        consulta, genero = _resolver_fila_con_encabezado(row, indices)
        if consulta:
            entries.append({"query": consulta, "genre": genero})
        else:
            skipped_empty += 1
    return entries, len(datos), skipped_empty, formato


def _extraer_sin_encabezado(filas: list[list[str]]) -> tuple[list[dict[str, str]], int, int, str]:
    primera_cols = sum(1 for c in filas[0] if c.strip())
    formato = "sin encabezado (2 columnas)" if primera_cols >= 2 else "sin encabezado (1 columna)"
    entries: list[dict[str, str]] = []
    skipped_empty = 0

    for row in filas:
        no_vacias = [c.strip() for c in row if c.strip()]
        if not no_vacias:
            skipped_empty += 1
            continue
        if len(no_vacias) == 1:
            entries.append({"query": no_vacias[0], "genre": ""})
            continue
        url_col = next((c for c in no_vacias if _es_url_descargable(c)), "")
        entries.append({"query": url_col or _combinar_artista_titulo(no_vacias[0], no_vacias[1]), "genre": ""})

    return entries, len(filas), skipped_empty, formato


def parsear_csv_bytes(raw: bytes, filename: str = "archivo.csv", *, path: str = "") -> dict:
    """Parsea bytes crudos de un CSV detectando codificación y separador."""
    texto = _decodificar_bytes_csv(raw)
    delimitador = _detectar_delimitador(texto)
    reader = csv.reader(texto.splitlines(), delimiter=delimitador)
    filas = [fila for fila in reader if any(celda.strip() for celda in fila)]

    if not filas:
        return {
            "path": path,
            "filename": filename,
            "queries": [],
            "entries": [],
            "total_rows": 0,
            "skipped_empty": 0,
            "format": "vacío",
        }

    if _tiene_encabezado(filas[0]):
        entries, total_rows, skipped_empty, formato = _extraer_con_encabezado(filas)
    else:
        entries, total_rows, skipped_empty, formato = _extraer_sin_encabezado(filas)

    return {
        "path": path,
        "filename": filename,
        "queries": [e["query"] for e in entries],
        "entries": entries,
        "total_rows": total_rows,
        "skipped_empty": skipped_empty,
        "format": formato,
    }


def parsear_csv(ruta_csv: str | Path) -> dict:
    """Lee un archivo CSV del disco y devuelve las consultas de canciones encontradas.

    Soporta:
    - CSV exportados de Spotify / Exportify / TuneMyMusic / Soundiiz.
    - Columnas en español o inglés (artista, título, canción, url, query, etc.).
    - CSV simples sin encabezado (1 columna: canción/URL; 2 columnas: artista, canción).
    - Separadores ``,``, ``;`` o tabulación y codificaciones UTF-8 / BOM / CP1252.
    """
    ruta = Path(ruta_csv)
    if not ruta.exists() or not ruta.is_file():
        raise FileNotFoundError(f"No se encontró el archivo CSV: {ruta}")

    return parsear_csv_bytes(ruta.read_bytes(), ruta.name, path=str(ruta))
