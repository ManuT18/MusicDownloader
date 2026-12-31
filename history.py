# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Historial persistente y detección de canciones repetidas o ya descargadas."""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
import threading
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

DB_FILENAME = ".historial.db"

_TRACKING_PARAMS = {"si", "feature", "pp", "utm_source", "utm_medium", "utm_campaign"}
_COPY_SUFFIX_RE = re.compile(r"\s*\(\d+\)\s*$")
_VERSION_TAG_RE = re.compile(
    r"\s*[\(\[]\s*(?:"
    r"official\s+(?:music\s+)?video|official\s+audio|official\s+lyric\s+video|"
    r"official\s+visualizer|audio\s+oficial|video\s+oficial|videoclip\s+oficial|"
    r"lyric\s+video|lyrics|hd|hq|4k"
    r")\s*[\)\]]\s*",
    re.IGNORECASE,
)


def es_url(texto: str) -> bool:
    """Devuelve True si el texto parece una URL HTTP(S)."""
    t = (texto or "").strip().lower()
    return t.startswith("http://") or t.startswith("https://")


def normalizar_texto(texto: str) -> str:
    """Pasa a minúsculas, quita tildes y signos para comparar."""
    sin_tildes = (
        unicodedata.normalize("NFKD", texto or "")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", sin_tildes)).strip()


def clave_url(url: str) -> str:
    """Normaliza una URL. Para YouTube devuelve ``yt:<video_id>``."""
    raw = (url or "").strip()
    if not es_url(raw):
        return ""

    parsed = urlparse(raw)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]

    path = parsed.path.rstrip("/")
    query_items = parse_qsl(parsed.query, keep_blank_values=False)

    if host in ("youtube.com", "music.youtube.com"):
        if path == "/watch":
            vid = next((v for k, v in query_items if k == "v" and v), "")
            if vid:
                return f"yt:{vid}"
        elif path.startswith("/shorts/") or path.startswith("/embed/") or path.startswith("/live/"):
            parts = path.split("/")
            if len(parts) >= 3 and parts[2]:
                return f"yt:{parts[2]}"
    elif host == "youtu.be":
        vid = path.lstrip("/").split("/")[0]
        if vid:
            return f"yt:{vid}"

    clean_query = urlencode(
        sorted((k, v) for k, v in query_items if k.lower() not in _TRACKING_PARAMS)
    )
    return urlunparse(("https", host, path, "", clean_query, ""))


def clave_consulta(texto: str) -> str:
    """Clave estable para deduplicar una consulta de texto o URL."""
    limpio = (texto or "").strip()
    if es_url(limpio):
        return clave_url(limpio)
    return f"q:{normalizar_texto(limpio)}"


def limpiar_nombre_archivo(stem: str) -> str:
    """Normaliza el nombre base de un MP3 quitando sufijos como ``(2)`` o ``(Official Video)``."""
    texto = stem or ""
    while True:
        nuevo = _COPY_SUFFIX_RE.sub("", texto)
        nuevo = _VERSION_TAG_RE.sub(" ", nuevo)
        nuevo = nuevo.strip()
        if nuevo == texto:
            break
        texto = nuevo
    return normalizar_texto(texto)


def _separar_titulo(query: str) -> str:
    """Si la consulta tiene formato ``Artista - Título``, devuelve solo el título normalizado."""
    partes = re.split(r"\s+-\s+|\s+–\s+|\s+—\s+", (query or "").strip(), maxsplit=1)
    if len(partes) == 2 and partes[1].strip():
        return normalizar_texto(partes[1])
    return ""


class HistorialDescargas:
    """Registro SQLite de canciones ya descargadas vinculado a la carpeta destino."""

    def __init__(self, output_dir: str | Path, db_path: str | Path | None = None) -> None:
        self.output_dir = Path(output_dir)
        self.db_path = Path(db_path) if db_path is not None else self.output_dir / DB_FILENAME
        self._lock = threading.Lock()
        self._initialized = False

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        if not self._initialized:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS descargas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query_norm TEXT NOT NULL DEFAULT '',
                    url_key TEXT NOT NULL DEFAULT '',
                    title_norm TEXT NOT NULL DEFAULT '',
                    channel_norm TEXT NOT NULL DEFAULT '',
                    filename TEXT NOT NULL,
                    downloaded_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_descargas_query ON descargas(query_norm)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_descargas_url ON descargas(url_key)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_descargas_title ON descargas(title_norm)")
            conn.commit()
            self._initialized = True
        return conn

    def _archivo_existe(self, filename: str, output_dir: Path | None = None) -> bool:
        base = output_dir if output_dir is not None else self.output_dir
        if not filename:
            return False
        return (base / filename).is_file()

    def _buscar_en_disco(self, query: str, output_dir: Path | None = None) -> str | None:
        """Detecta archivos MP3 ya existentes en la carpeta (incluso previos al historial)."""
        if not query or es_url(query):
            return None
        base = output_dir if output_dir is not None else self.output_dir
        if not base.is_dir():
            return None

        query_norm = normalizar_texto(query)
        title_part = _separar_titulo(query)
        # Solo permitir coincidencia por título suelto cuando tiene >= 2 palabras para evitar falsos positivos
        permitir_title_part = len(title_part.split()) >= 2

        for mp3 in sorted(base.glob("*.mp3")):
            stem_norm = limpiar_nombre_archivo(mp3.stem)
            if not stem_norm:
                continue
            if query_norm and stem_norm == query_norm:
                return mp3.name
            if permitir_title_part and stem_norm == title_part:
                return mp3.name
        return None

    def buscar_existente(
        self,
        query: str,
        *,
        url: str = "",
        title: str = "",
        output_dir: Path | None = None,
    ) -> str | None:
        """Devuelve el nombre del MP3 existente si la canción ya fue descargada, o ``None``."""
        base = output_dir if output_dir is not None else self.output_dir
        query_norm = "" if es_url(query) else normalizar_texto(query)
        url_key = clave_url(url) or clave_url(query)
        title_norm = limpiar_nombre_archivo(title) if title else ""

        with self._lock:
            if self.db_path.exists():
                with contextlib.closing(self._connect()) as conn:
                    conds: list[str] = []
                    params: list[str] = []
                    if url_key:
                        conds.append("url_key = ?")
                        params.append(url_key)
                    if query_norm:
                        conds.append("query_norm = ?")
                        params.append(query_norm)
                    if title_norm and len(title_norm.split()) >= 2:
                        conds.append("title_norm = ?")
                        params.append(title_norm)

                    if conds:
                        rows = conn.execute(
                            f"SELECT id, filename FROM descargas WHERE {' OR '.join(conds)} ORDER BY id DESC",
                            params,
                        ).fetchall()
                        obsoletos: list[int] = []
                        encontrado: str | None = None
                        for row in rows:
                            fname = str(row["filename"])
                            if self._archivo_existe(fname, base):
                                encontrado = fname
                                break
                            obsoletos.append(int(row["id"]))
                        if obsoletos:
                            conn.executemany(
                                "DELETE FROM descargas WHERE id = ?",
                                [(oid,) for oid in obsoletos],
                            )
                            conn.commit()
                        if encontrado:
                            return encontrado

        return self._buscar_en_disco(query or title, base)

    def registrar(
        self,
        query: str,
        filename: str,
        *,
        url: str = "",
        title: str = "",
        channel: str = "",
    ) -> None:
        """Guarda una descarga completada en el historial SQLite."""
        query_norm = "" if es_url(query) else normalizar_texto(query)
        url_key = clave_url(url) or clave_url(query)
        title_norm = limpiar_nombre_archivo(title) if title else ""
        channel_norm = normalizar_texto(channel)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")

        with self._lock:
            with contextlib.closing(self._connect()) as conn:
                conn.execute(
                    """
                    INSERT INTO descargas (
                        query_norm, url_key, title_norm, channel_norm, filename, downloaded_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (query_norm, url_key, title_norm, channel_norm, filename, now),
                )
                conn.commit()
