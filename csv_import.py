# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Importación tolerante de listas de canciones desde archivos CSV."""

from __future__ import annotations

import csv
from pathlib import Path
import re
import unicodedata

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

_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
_DOWNLOADABLE_HOSTS = (
    "youtube.com",
    "youtu.be",
    "music.youtube.com",
    "soundcloud.com",
    "bandcamp.com",
)


def _norm_header(value: str) -> str:
    sin_tildes = (
        unicodedata.normalize("NFKD", value or "")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", sin_tildes)).strip()


def _es_url_descargable(value: str) -> bool:
    texto = (value or "").strip().lower()
    if not (texto.startswith("http://") or texto.startswith("https://")):
        return False
    # Ignorar links de Spotify/Apple Music que yt-dlp no puede bajar directo
    return any(host in texto for host in _DOWNLOADABLE_HOSTS)


def _leer_texto_csv(ruta: Path) -> str:
    raw = ruta.read_bytes()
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
        dialect = csv.Sniffer().sniff(muestra, delimiters=",;\t")
        return dialect.delimiter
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
    texto = ", ".join(partes)
    return re.sub(r"\s{2,}", " ", texto).strip()


def _combinar_artista_titulo(artista: str, titulo: str) -> str:
    art = _limpiar_artistas(artista)
    tit = re.sub(r"\s{2,}", " ", (titulo or "").strip())
    if not tit:
        return ""
    if not art:
        return tit
    if _norm_header(tit).startswith(_norm_header(art) + " "):
        return tit
    return f"{art} - {tit}"


def _tiene_encabezado(primera_fila: list[str]) -> bool:
    headers_norm = [_norm_header(c) for c in primera_fila]
    conocidos = set(_ARTIST_HEADERS) | set(_TITLE_HEADERS) | set(_QUERY_HEADERS) | set(_URL_HEADERS)
    return any(h in conocidos for h in headers_norm)


def parsear_csv(ruta_csv: str | Path) -> dict:
    """Lee un CSV y devuelve las consultas de canciones encontradas.

    Soporta:
    - CSV exportados de Spotify / Exportify / TuneMyMusic / Soundiiz.
    - Columnas en español o inglés (artista, título, canción, url, query, etc.).
    - CSV simples sin encabezado (1 columna: canción/URL; 2 columnas: artista, canción).
    - Separadores ``,``, ``;`` o tabulación y codificaciones UTF-8 / BOM / CP1252.
    """
    ruta = Path(ruta_csv)
    if not ruta.exists() or not ruta.is_file():
        raise FileNotFoundError(f"No se encontró el archivo CSV: {ruta}")

    texto = _leer_texto_csv(ruta)
    delimitador = _detectar_delimitador(texto)
    reader = csv.reader(texto.splitlines(), delimiter=delimitador)
    filas = [fila for fila in reader if any(celda.strip() for celda in fila)]

    if not filas:
        return {
            "path": str(ruta),
            "filename": ruta.name,
            "queries": [],
            "total_rows": 0,
            "skipped_empty": 0,
            "format": "vacío",
        }

    primera = filas[0]
    queries: list[str] = []
    skipped_empty = 0

    if _tiene_encabezado(primera):
        headers_norm = [_norm_header(c) for c in primera]
        idx_artist = _encontrar_indice(headers_norm, _ARTIST_HEADERS)
        idx_title = _encontrar_indice(headers_norm, _TITLE_HEADERS)
        idx_query = _encontrar_indice(headers_norm, _QUERY_HEADERS)
        idx_url = _encontrar_indice(headers_norm, _URL_HEADERS)
        datos = filas[1:]

        if idx_title is not None or idx_artist is not None:
            formato = "con encabezado (artista/título)"
        elif idx_url is not None:
            formato = "con encabezado (URL)"
        elif idx_query is not None:
            formato = "con encabezado (búsqueda)"
        else:
            formato = "con encabezado"

        for row in datos:
            def _col(idx: int | None) -> str:
                if idx is None or idx >= len(row):
                    return ""
                return row[idx].strip()

            consulta = ""
            url_val = _col(idx_url)
            title_val = _col(idx_title)
            artist_val = _col(idx_artist)
            query_val = _col(idx_query)

            # Priorizar "Artista - Título" para que el filtro de versiones oficiales funcione bien
            if title_val:
                consulta = _combinar_artista_titulo(artist_val, title_val)
            elif query_val:
                consulta = query_val
            elif _es_url_descargable(url_val):
                consulta = url_val
            elif url_val and not url_val.lower().startswith(("http://", "https://", "spotify:")):
                consulta = url_val

            if consulta:
                queries.append(consulta)
            else:
                skipped_empty += 1

        total_rows = len(datos)
    else:
        total_rows = len(filas)
        primera_cols = len([c for c in primera if c.strip()])
        formato = "sin encabezado (2 columnas)" if primera_cols >= 2 else "sin encabezado (1 columna)"

        for row in filas:
            cols = [c.strip() for c in row]
            no_vacias = [c for c in cols if c]
            if not no_vacias:
                skipped_empty += 1
                continue
            if len(no_vacias) == 1:
                queries.append(no_vacias[0])
            else:
                # Si alguna columna es una URL descargable, usarla; si no, combinar artista - título
                url_col = next((c for c in no_vacias if _es_url_descargable(c)), "")
                if url_col:
                    queries.append(url_col)
                else:
                    queries.append(_combinar_artista_titulo(no_vacias[0], no_vacias[1]))

    return {
        "path": str(ruta),
        "filename": ruta.name,
        "queries": queries,
        "total_rows": total_rows,
        "skipped_empty": skipped_empty,
        "format": formato,
    }
