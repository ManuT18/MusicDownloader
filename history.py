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

from system_tools import SUPPORTED_AUDIO_SUFFIXES

DB_FILENAME = ".historial.db"

_TRACKING_PARAMS = {"si", "feature", "pp", "utm_source", "utm_medium", "utm_campaign"}
COPY_SUFFIX_RE = re.compile(r"\s*\(\d+\)\s*$")
DASH_SPLIT_RE = re.compile(r"\s+[-–—]\s+")
NOISE_BRACKETS_RE = re.compile(
    r"\s*[\(\[]\s*(?:"
    r"official\s+(?:music\s+|lyric\s+|hd\s+|4k\s+)?(?:video|audio|visualizer)|"
    r"(?:video|audio|videoclip|video\s+clip|clip)\s+oficial|"
    r"video\s+(?:lyric|con\s+letra)(?:\s+\d{4})?|"
    r"pseudo\s+video|lyric\s+video|video\s+lyric|lyrics|con\s+letra|letra|subtitulado|"
    r"audio|hd|hq|4k|uhd|1080p|720p|topic|explicit|clean\s+version|original\s+mix"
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


def _extraer_id_youtube(host: str, path: str, query_items: list[tuple[str, str]]) -> str:
    """Devuelve el video ID de YouTube si la URL corresponde a un video, o ``''``."""
    if host in ("youtube.com", "music.youtube.com"):
        if path == "/watch":
            return next((v for k, v in query_items if k == "v" and v), "")
        if path.startswith(("/shorts/", "/embed/", "/live/")):
            parts = path.split("/")
            return parts[2] if len(parts) >= 3 and parts[2] else ""
    if host == "youtu.be":
        return path.lstrip("/").split("/")[0]
    return ""


def clave_url(url: str) -> str:
    """Normaliza una URL. Para YouTube devuelve ``yt:<video_id>``."""
    raw = (url or "").strip()
    if not es_url(raw):
        return ""

    parsed = urlparse(raw)
    host = parsed.netloc.lower().removeprefix("www.").removeprefix("m.")
    path = parsed.path.rstrip("/")
    query_items = parse_qsl(parsed.query, keep_blank_values=False)

    video_id = _extraer_id_youtube(host, path, query_items)
    if video_id:
        return f"yt:{video_id}"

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
        nuevo = COPY_SUFFIX_RE.sub("", texto)
        nuevo = NOISE_BRACKETS_RE.sub(" ", nuevo).strip()
        if nuevo == texto:
            break
        texto = nuevo
    return normalizar_texto(texto)


def _separar_artista_titulo(query: str) -> tuple[str, str]:
    """Si la consulta tiene formato ``Artista - Título``, devuelve ``(artista_norm, titulo_norm)``."""
    partes = DASH_SPLIT_RE.split((query or "").strip(), maxsplit=1)
    if len(partes) == 2 and partes[0].strip() and partes[1].strip():
        return normalizar_texto(partes[0]), normalizar_texto(partes[1])
    return "", ""


def _leer_par_artista_titulo(audio_file: Path) -> tuple[str, str]:
    """Lee ``(artista_norm, titulo_norm)`` desde tags locales sin importar ``tags.py`` al cargar."""
    from tags import leer_tags_basicos

    meta = leer_tags_basicos(audio_file)
    return normalizar_texto(str(meta["artist"])), normalizar_texto(str(meta["title"]))


def _coincide_en_disco(base: Path, referencia: str) -> str | None:
    """Busca un archivo de audio existente por nombre o par ``(artista, título)`` en tags."""
    if not referencia or es_url(referencia) or not base.is_dir():
        return None

    ref_norm = limpiar_nombre_archivo(referencia)
    artist_part, title_part = _separar_artista_titulo(referencia)
    # Solo comparar título suelto cuando tiene >= 2 palabras para evitar falsos positivos
    permitir_title_part = len(title_part.split()) >= 2

    for audio_file in sorted(base.rglob("*")):
        if audio_file.suffix.lower() not in SUPPORTED_AUDIO_SUFFIXES or not audio_file.is_file():
            continue
        stem_norm = limpiar_nombre_archivo(audio_file.stem)
        if stem_norm:
            if ref_norm and stem_norm == ref_norm:
                return audio_file.relative_to(base).as_posix()
            if permitir_title_part and stem_norm == title_part:
                return audio_file.relative_to(base).as_posix()
        if artist_part and title_part:
            tag_artist, tag_title = _leer_par_artista_titulo(audio_file)
            if tag_artist == artist_part and tag_title == title_part:
                return audio_file.relative_to(base).as_posix()
    return None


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

    def _archivo_existe(self, filename: str, base: Path) -> bool:
        return bool(filename) and (base / filename).is_file()

    def _buscar_en_db(
        self,
        *,
        query_norm: str,
        url_key: str,
        title_norm: str,
        base: Path,
    ) -> str | None:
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
        if not conds:
            return None

        with contextlib.closing(self._connect()) as conn:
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
                conn.executemany("DELETE FROM descargas WHERE id = ?", [(oid,) for oid in obsoletos])
                conn.commit()
            return encontrado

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
                encontrado = self._buscar_en_db(
                    query_norm=query_norm,
                    url_key=url_key,
                    title_norm=title_norm,
                    base=base,
                )
                if encontrado:
                    return encontrado

        referencia_disco = title if (not query or es_url(query)) else query
        return _coincide_en_disco(base, referencia_disco)

    def registrar(
        self,
        query: str,
        filename: str,
        *,
        url: str = "",
        title: str = "",
        channel: str = "",
    ) -> None:
        """Guarda una descarga completada en el historial SQLite (idempotente por archivo)."""
        query_norm = "" if es_url(query) else normalizar_texto(query)
        url_key = clave_url(url) or clave_url(query)
        title_norm = limpiar_nombre_archivo(title) if title else ""
        channel_norm = normalizar_texto(channel)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")

        with self._lock:
            with contextlib.closing(self._connect()) as conn:
                conn.execute("DELETE FROM descargas WHERE filename = ?", (filename,))
                conn.execute(
                    """
                    INSERT INTO descargas (
                        query_norm, url_key, title_norm, channel_norm, filename, downloaded_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (query_norm, url_key, title_norm, channel_norm, filename, now),
                )
                conn.commit()

    def actualizar_ruta(self, old_rel: str, new_rel: str) -> None:
        """Actualiza la ruta relativa registrada cuando un MP3 se mueve de carpeta."""
        if not old_rel or not new_rel or old_rel == new_rel:
            return
        with self._lock:
            if not self.db_path.exists():
                return
            with contextlib.closing(self._connect()) as conn:
                conn.execute(
                    "UPDATE descargas SET filename = ? WHERE filename = ?",
                    (new_rel, old_rel),
                )
                conn.commit()

    def eliminar_ruta(self, rel_path: str) -> None:
        """Elimina del historial las filas asociadas a ``rel_path``."""
        if not rel_path:
            return
        with self._lock:
            if not self.db_path.exists():
                return
            with contextlib.closing(self._connect()) as conn:
                conn.execute("DELETE FROM descargas WHERE filename = ?", (rel_path,))
                conn.commit()

    def indexar_carpeta(self, output_dir: Path | None = None) -> dict[str, int]:
        """Registra en SQLite archivos existentes aún no indexados (idempotente por ruta)."""
        from tags import leer_tags_basicos

        base = Path(output_dir) if output_dir is not None else self.output_dir
        if not base.is_dir():
            return {"indexed": 0, "skipped": 0, "total": 0}

        archivos = sorted(
            p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_AUDIO_SUFFIXES
        )
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        indexed = 0
        skipped = 0

        with self._lock:
            with contextlib.closing(self._connect()) as conn:
                existentes = {
                    str(row["filename"])
                    for row in conn.execute("SELECT filename FROM descargas").fetchall()
                }
                nuevas: list[tuple[str, str, str, str, str, str]] = []
                for ruta in archivos:
                    rel = ruta.relative_to(base).as_posix()
                    if rel in existentes:
                        skipped += 1
                        continue
                    meta = leer_tags_basicos(ruta)
                    artist = str(meta["artist"]).strip()
                    title = str(meta["title"]).strip() or ruta.stem
                    query_txt = f"{artist} - {title}" if artist else title
                    nuevas.append(
                        (
                            normalizar_texto(query_txt),
                            "",
                            limpiar_nombre_archivo(title),
                            normalizar_texto(artist),
                            rel,
                            now,
                        )
                    )
                    indexed += 1
                if nuevas:
                    conn.executemany(
                        """
                        INSERT INTO descargas (
                            query_norm, url_key, title_norm, channel_norm, filename, downloaded_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        nuevas,
                    )
                    conn.commit()

        return {"indexed": indexed, "skipped": skipped, "total": len(archivos)}
