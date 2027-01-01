# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""MusicDownloader: aplicación de escritorio con pywebview."""
 
from __future__ import annotations

import base64
import binascii
from concurrent.futures import ThreadPoolExecutor, as_completed
from enum import StrEnum
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import uuid

import webview

from csv_import import parsear_csv, parsear_csv_bytes
from downloader import (
    CanceladoError,
    YaDescargadaError,
    descargar_cancion,
    es_error_reintentable,
)
from export_rekordbox import exportar_rekordbox
from genre_detect import construir_indice_artistas, detectar_genero, listar_generos
from history import HistorialDescargas, clave_consulta, clave_url
from library import cambiar_genero_archivos, eliminar_archivos, escanear_biblioteca
from playlist_import import es_url_expandible, resolver_url_playlist
from system_tools import (
    AUDIO_PRESETS,
    DEFAULT_AUDIO_FORMAT,
    DEFAULT_AUDIO_QUALITY,
    detectar_entorno,
    detectar_hilos_optimos,
    instalar_herramienta,
    validar_formato_calidad,
)
from updater import APP_VERSION, abrir_url_segura, verificar_actualizacion

def resolver_directorios_app(
    *,
    frozen: bool | None = None,
    meipass: str | Path | None = None,
    executable: str | Path | None = None,
    module_file: str | Path | None = None,
) -> tuple[Path, Path]:
    """Devuelve ``(resource_dir, app_dir)`` separando recursos internos de datos persistentes."""
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if is_frozen:
        exe_dir = Path(executable or sys.executable).resolve().parent
        res_dir = Path(meipass or getattr(sys, "_MEIPASS", exe_dir))
        return res_dir, exe_dir
    base = Path(module_file or __file__).resolve().parent
    return base, base


RESOURCE_DIR, BASE_DIR = resolver_directorios_app()
UI_FILE = RESOURCE_DIR / "ui" / "index.html"
ICON_FILE = RESOURCE_DIR / "assets" / "icon.ico"
DEFAULT_OUTPUT_DIR = BASE_DIR / "descargas"

MAX_HILOS_RED, MAX_HILOS_FFMPEG = detectar_hilos_optimos()
MAX_REINTENTOS = 2
RETRY_DELAYS = (2.0, 5.0)
MAX_CSV_BYTES = 10 * 1024 * 1024
_VALID_THEMES = frozenset({"light", "dark", ""})
_THEME_BG = {"light": "#dfd8cb", "dark": "#141311"}
PREFS_FILENAME = ".prefs.json"
APP_PREFS_FILE = BASE_DIR / PREFS_FILENAME
WINDOW_MIN_SIZE = (340, 420)
WINDOW_FALLBACK_SIZE = (1280, 820)


def _leer_prefs_archivo(prefs_path: Path) -> dict:
    if not prefs_path.is_file():
        return {}
    try:
        data = json.loads(prefs_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def cargar_output_dir_preferida(prefs_path: Path, fallback: Path) -> Path:
    """Devuelve la carpeta destino guardada si es válida, o ``fallback``."""
    raw = str(_leer_prefs_archivo(prefs_path).get("output_dir") or "").strip()
    if not raw:
        return fallback
    candidato = Path(raw).expanduser()
    if candidato.exists() and not candidato.is_dir():
        return fallback
    return candidato


def calcular_geometria_inicial(
    screen_width: int,
    screen_height: int,
    *,
    screen_x: int = 0,
    screen_y: int = 0,
    min_size: tuple[int, int] = WINDOW_MIN_SIZE,
) -> tuple[int, int, int, int]:
    """Calcula ``(width, height, x, y)`` grande y centrado sin desbordar la pantalla."""
    min_w, min_h = min_size
    max_w = max(min_w, screen_width - 40)
    max_h = max(min_h, screen_height - 60)
    width = max(min_w, min(int(screen_width * 0.80), 1360, max_w))
    height = max(min_h, min(int(screen_height * 0.82), 920, max_h))
    x = screen_x + max(0, (screen_width - width) // 2)
    y = screen_y + max(0, (screen_height - height) // 2)
    return width, height, x, y


def _geometria_pantalla_principal() -> tuple[int, int, int | None, int | None]:
    try:
        screens = webview.screens
        if screens:
            s = screens[0]
            return calcular_geometria_inicial(
                int(s.width),
                int(s.height),
                screen_x=int(getattr(s, "x", 0)),
                screen_y=int(getattr(s, "y", 0)),
            )
    except Exception:
        pass
    return WINDOW_FALLBACK_SIZE[0], WINDOW_FALLBACK_SIZE[1], None, None


class ItemState(StrEnum):
    """Estados válidos de un tema en la cola."""

    PENDING = "pending"
    WORKING = "working"
    DONE = "done"
    SKIPPED = "skipped"
    ERROR = "error"
    CANCELLED = "cancelled"


_RUNNABLE_STATES = frozenset({ItemState.PENDING, ItemState.ERROR, ItemState.CANCELLED})
_CLEARABLE_STATES = frozenset({ItemState.DONE, ItemState.SKIPPED, ItemState.CANCELLED})
_ACTIVE_STATES = frozenset({ItemState.PENDING, ItemState.WORKING})


def _open_directory(path: Path) -> None:
    """Abre una carpeta en el explorador del sistema operativo."""
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class Api:
    """Puente entre la interfaz HTML/JS y la cola paralela de descargas."""

    def __init__(
        self,
        output_dir: Path = DEFAULT_OUTPUT_DIR,
        *,
        prefs_path: Path | None = None,
        default_output_dir: Path | None = None,
        max_hilos_red: int | None = None,
        max_hilos_ffmpeg: int | None = None,
        max_reintentos: int = MAX_REINTENTOS,
        retry_delays: tuple[float, ...] = RETRY_DELAYS,
    ) -> None:
        auto_red, auto_ffmpeg = detectar_hilos_optimos()
        self.output_dir = Path(output_dir)
        self._default_output_dir = Path(default_output_dir) if default_output_dir is not None else self.output_dir
        self.max_hilos_red = max(1, max_hilos_red if max_hilos_red is not None else auto_red)
        self.max_hilos_ffmpeg = max(1, max_hilos_ffmpeg if max_hilos_ffmpeg is not None else auto_ffmpeg)
        self.max_reintentos = max(0, max_reintentos)
        self.retry_delays = retry_delays or (1.0,)
        self.history = HistorialDescargas(self.output_dir)
        self._prefs_path = Path(prefs_path) if prefs_path is not None else self.output_dir / PREFS_FILENAME
        self._window: webview.Window | None = None
        self._lock = threading.Lock()
        self._js_lock = threading.Lock()
        self._file_lock = threading.Lock()
        self._dedup_lock = threading.Lock()
        self._active_url_keys: set[str] = set()
        self._artist_index: dict[str, str] | None = None
        self._artist_index_dir: Path | None = None
        self._ffmpeg_semaphore = threading.Semaphore(self.max_hilos_ffmpeg)
        self._items: dict[str, dict] = {}
        self._order: list[str] = []
        self._running = False
        self._cancel_event = threading.Event()

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _emit_event(self, payload: dict) -> None:
        if self._window is None:
            return
        js = f"window.appUI && window.appUI.onEvent({json.dumps(payload)})"
        with self._js_lock:
            try:
                self._window.evaluate_js(js)
            except Exception:
                pass

    def _snapshot(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "items": [dict(self._items[iid]) for iid in self._order if iid in self._items],
            }

    def _update_item(self, item_id: str, **changes) -> None:
        with self._lock:
            item = self._items.get(item_id)
            if not item:
                return
            item.update(changes)
            copy_item = dict(item)
        self._emit_event({"type": "item", "item": copy_item})

    def _claim_url_key(self, query: str, url: str, title: str) -> tuple[str | None, str]:
        """Verifica duplicados y reserva ``url_key`` en vuelo de forma atómica."""
        url_key = clave_url(url)
        with self._dedup_lock:
            dup = self.history.buscar_existente(
                query,
                url=url,
                title=title,
                output_dir=self.output_dir,
            )
            if dup:
                return dup, ""
            if url_key and url_key in self._active_url_keys:
                return "en descarga en paralelo", ""
            if url_key:
                self._active_url_keys.add(url_key)
                return None, url_key
        return None, ""

    def _release_url_key(self, url_key: str) -> None:
        if not url_key:
            return
        with self._dedup_lock:
            self._active_url_keys.discard(url_key)

    def get_state(self) -> dict:
        """Devuelve el estado actual de la cola."""
        return self._snapshot()

    def _invalidate_artist_index(self) -> None:
        self._artist_index = None
        self._artist_index_dir = None

    def _get_artist_index(self) -> dict[str, str]:
        with self._file_lock:
            if self._artist_index is None or self._artist_index_dir != self.output_dir:
                self._artist_index = construir_indice_artistas(self.output_dir)
                self._artist_index_dir = self.output_dir
            return dict(self._artist_index)

    def get_genres(self) -> list[str]:
        """Devuelve las carpetas de género disponibles (o los 14 géneros por defecto)."""
        return listar_generos(self.output_dir)

    def _deduplicar_entradas(
        self,
        entries: list[dict],
        existing_keys: set[str],
    ) -> tuple[list[tuple[str, dict]], int, int]:
        seen_batch: set[str] = set()
        new_items: list[tuple[str, dict]] = []
        duplicates = 0
        already_downloaded = 0
        necesita_auto = any(not str(e.get("genre") or "").strip() for e in entries)
        artist_index = self._get_artist_index() if necesita_auto else {}
        generos_existentes = listar_generos(self.output_dir) if necesita_auto else []

        for entry in entries:
            query = str(entry.get("query") or "").strip()
            genre = str(entry.get("genre") or "").strip()
            genre_manual = bool(genre)
            if not genre:
                genre = detectar_genero(
                    query=query,
                    tags_externos=entry.get("tags") or (),
                    playlist_hint=str(entry.get("playlist_hint") or ""),
                    indice_artistas=artist_index,
                    generos_existentes=generos_existentes,
                )
            key = clave_consulta(query) if query else ""
            if not key or key == "q:":
                continue
            if key in seen_batch or key in existing_keys:
                duplicates += 1
                continue
            if self.history.buscar_existente(query, output_dir=self.output_dir):
                already_downloaded += 1
                continue
            seen_batch.add(key)
            new_items.append(
                (
                    key,
                    {
                        "id": uuid.uuid4().hex[:10],
                        "query": query,
                        "genre": genre,
                        "genre_manual": genre_manual,
                        "state": ItemState.PENDING,
                        "status": "En espera",
                        "progress": 0,
                        "channel": "",
                        "retries": 0,
                    },
                )
            )
        return new_items, duplicates, already_downloaded

    def _add_entries(self, entries: list[dict], *, source: str = "manual") -> dict:
        """Agrega entradas ``{query, genre}`` evitando duplicados y ya descargadas."""
        with self._lock:
            existing_keys = {
                clave_consulta(self._items[iid]["query"])
                for iid in self._order
                if iid in self._items
            }

        new_items, duplicates, already_downloaded = self._deduplicar_entradas(entries, existing_keys)
        added = 0
        if new_items:
            with self._lock:
                current_keys = {clave_consulta(it["query"]) for it in self._items.values()}
                for key, item in new_items:
                    if key in current_keys:
                        duplicates += 1
                        continue
                    current_keys.add(key)
                    self._items[item["id"]] = item
                    self._order.append(item["id"])
                    added += 1

        self._emit_event({"type": "snapshot", **self._snapshot()})
        return {
            "ok": True,
            "source": source,
            "added": added,
            "duplicates": duplicates,
            "already_downloaded": already_downloaded,
        }

    def _expandir_lineas(
        self,
        lines: list[str],
        clean_genre: str,
    ) -> tuple[list[dict], list[str], list[str]]:
        entries: list[dict] = []
        warnings: list[str] = []
        playlist_errors: list[str] = []
        for line in lines:
            if not es_url_expandible(line):
                entries.append({"query": line, "genre": clean_genre})
                continue
            try:
                resolved = resolver_url_playlist(line)
                pl_hint = "" if clean_genre else str(resolved.get("title") or "")
                pl_tags = () if clean_genre else tuple(resolved.get("tags") or ())
                for q in resolved.get("queries") or []:
                    entries.append({
                        "query": q,
                        "genre": clean_genre,
                        "playlist_hint": pl_hint,
                        "tags": pl_tags,
                    })
                if resolved.get("warning"):
                    warnings.append(str(resolved["warning"]))
            except Exception as exc:
                playlist_errors.append(str(exc))
        return entries, warnings, playlist_errors

    def add_songs(self, raw_text: str, genre: str = "") -> dict:
        """Agrega canciones, URLs directas o playlists (YT/YT Music/SC/Bandcamp/Deezer/Spotify)."""
        lines = [line.strip() for line in (raw_text or "").splitlines() if line.strip()]
        if not lines:
            return {"ok": False, "error": "Escribí o pegá al menos una canción."}

        entries, warnings, playlist_errors = self._expandir_lineas(lines, str(genre or "").strip())
        if not entries:
            msg = playlist_errors[0] if playlist_errors else "No se encontraron canciones para agregar."
            return {"ok": False, "error": msg, "playlist_errors": playlist_errors}

        res = self._add_entries(entries, source="manual")
        if warnings:
            res["warnings"] = warnings
        if playlist_errors:
            res["playlist_errors"] = playlist_errors
        return res

    def set_item_genre(self, item_id: str, genre: str) -> dict:
        """Actualiza el género de una canción editable (pendiente, error o cancelada)."""
        clean_genre = str(genre or "").strip()[:60]
        with self._lock:
            item = self._items.get(item_id)
            if not item:
                return {"ok": False, "error": "Canción no encontrada."}
            if item["state"] not in _RUNNABLE_STATES:
                return {"ok": False, "error": "Solo podés cambiar el género antes de descargar."}
            item["genre"] = clean_genre
            item["genre_manual"] = True
            copy_item = dict(item)
        self._emit_event({"type": "item", "item": copy_item})
        return {"ok": True, "genre": clean_genre}

    def set_missing_genres(self, genre: str) -> dict:
        """Asigna un género a todas las filas editables que están sin género."""
        clean_genre = str(genre or "").strip()[:60]
        if not clean_genre:
            return {"ok": False, "error": "Elegí o escribí un género para aplicar."}
        updated = 0
        with self._lock:
            for item in self._items.values():
                if item["state"] in _RUNNABLE_STATES and not str(item.get("genre") or "").strip():
                    item["genre"] = clean_genre
                    item["genre_manual"] = True
                    updated += 1
        self._emit_event({"type": "snapshot", **self._snapshot()})
        return {"ok": True, "updated": updated, "genre": clean_genre}

    def _agregar_resultado_csv(self, parsed: dict) -> dict:
        entries = parsed.get("entries") or [{"query": q, "genre": ""} for q in parsed.get("queries", [])]
        if not entries:
            return {
                "ok": False,
                "error": f"No se encontraron canciones en {parsed['filename']}.",
            }
        res = self._add_entries(entries, source="csv")
        res.update(
            {
                "filename": parsed["filename"],
                "format": parsed["format"],
                "total_rows": parsed["total_rows"],
                "skipped_empty": parsed["skipped_empty"],
            }
        )
        return res

    def import_csv(self, csv_path: str | None = None) -> dict:
        """Abre un selector de archivo CSV (o lee ``csv_path``) y agrega sus canciones."""
        ruta_csv = csv_path
        if not ruta_csv:
            if self._window is None:
                return {"ok": False, "error": "La ventana no está disponible para elegir archivos."}
            dialog_type = (
                webview.FileDialog.OPEN
                if hasattr(webview, "FileDialog")
                else webview.OPEN_DIALOG
            )
            selection = self._window.create_file_dialog(
                dialog_type,
                allow_multiple=False,
                file_types=("Archivos CSV (*.csv)", "Todos los archivos (*.*)"),
            )
            if not selection:
                return {"ok": False, "cancelled": True}
            ruta_csv = selection[0] if isinstance(selection, (list, tuple)) else str(selection)

        try:
            parsed = parsear_csv(ruta_csv)
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo leer el CSV: {exc}"}
        return self._agregar_resultado_csv(parsed)

    def import_csv_bytes(self, filename: str, content_b64: str) -> dict:
        """Importa un CSV recibido por drag & drop como base64."""
        nombre = Path(str(filename or "")).name or "archivo.csv"
        if not nombre.lower().endswith(".csv"):
            return {"ok": False, "error": "Solo se admiten archivos .csv."}
        try:
            raw = base64.b64decode(content_b64 or "", validate=True)
        except (binascii.Error, ValueError):
            return {"ok": False, "error": "No se pudo leer el contenido del archivo CSV."}
        if len(raw) > MAX_CSV_BYTES:
            return {"ok": False, "error": "El archivo CSV supera el límite de 10 MB."}
        try:
            parsed = parsear_csv_bytes(raw, nombre)
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo leer el CSV: {exc}"}
        return self._agregar_resultado_csv(parsed)

    def remove_song(self, item_id: str) -> dict:
        """Elimina un tema de la cola si no se está descargando."""
        with self._lock:
            item = self._items.get(item_id)
            if not item:
                return {"ok": False, "error": "Canción no encontrada."}
            if self._running and item["state"] in _ACTIVE_STATES:
                return {"ok": False, "error": "No se puede quitar mientras se está descargando."}
            self._items.pop(item_id, None)
            self._order = [i for i in self._order if i != item_id]
        self._emit_event({"type": "snapshot", **self._snapshot()})
        return {"ok": True}

    def clear_finished(self) -> dict:
        """Quita de la tabla los temas terminados, omitidos o cancelados."""
        with self._lock:
            keep = []
            for iid in self._order:
                it = self._items.get(iid)
                if it and it["state"] not in _CLEARABLE_STATES:
                    keep.append(iid)
                else:
                    self._items.pop(iid, None)
            self._order = keep
        self._emit_event({"type": "snapshot", **self._snapshot()})
        return {"ok": True}

    def _execute_attempt(
        self,
        item_id: str,
        query: str,
        genre: str,
        official_only: bool,
        intento: int,
    ) -> ItemState | Exception:
        """Ejecuta un intento de descarga y devuelve estado terminal o la excepción ocurrida."""
        prefijo = f"Reintento {intento}/{self.max_reintentos} · " if intento > 0 else ""
        self._update_item(
            item_id,
            state=ItemState.WORKING,
            status=f"{prefijo}Buscando...",
            progress=None,
            retries=intento,
        )
        source_channel = ""
        meta_box: dict = {}
        claimed_url_key = ""

        def _on_progress(pct: float, status: str) -> None:
            val = None if pct < 5 else round(pct, 1)
            self._update_item(item_id, state=ItemState.WORKING, status=f"{prefijo}{status}", progress=val)

        def _on_source(channel: str) -> None:
            nonlocal source_channel
            source_channel = channel
            self._update_item(item_id, channel=channel)

        def _check_duplicate(url: str, title: str) -> str | None:
            nonlocal claimed_url_key
            dup, claimed_url_key = self._claim_url_key(query, url, title)
            return dup

        def _resolve_genre(artist: str, title: str, ext_tags: list[str]) -> str:
            detectado = detectar_genero(
                artist=artist,
                title=title,
                query=query,
                tags_externos=ext_tags,
                indice_artistas=self._get_artist_index(),
                generos_existentes=listar_generos(self.output_dir),
            )
            if detectado:
                self._update_item(item_id, genre=detectado)
            return detectado

        with self._lock:
            genre_manual = bool(self._items.get(item_id, {}).get("genre_manual"))

        try:
            audio_format, audio_quality = self._get_audio_combo()
            ruta = descargar_cancion(
                query,
                carpeta_destino=self.output_dir,
                calidad_mp3=audio_quality,
                formato=audio_format,
                solo_oficiales=official_only,
                genero=genre,
                on_progress=_on_progress,
                on_source=_on_source,
                cancel_event=self._cancel_event,
                ffmpeg_semaphore=self._ffmpeg_semaphore,
                file_lock=self._file_lock,
                check_duplicate=_check_duplicate,
                on_metadata=meta_box.update,
                resolve_genre=None if (genre or genre_manual) else _resolve_genre,
            )
            rel_name = str(meta_box.get("filename") or ruta.name)
            self.history.registrar(
                query,
                rel_name,
                url=str(meta_box.get("url") or ""),
                title=str(meta_box.get("title") or ""),
                channel=str(meta_box.get("channel") or source_channel),
            )
            sufijo = f" (reintento {intento})" if intento > 0 else ""
            etiqueta = source_channel or ruta.name
            self._update_item(item_id, state=ItemState.DONE, status=f"Listo · {etiqueta}{sufijo}", progress=100)
            return ItemState.DONE
        except YaDescargadaError as exc:
            self._update_item(
                item_id,
                state=ItemState.SKIPPED,
                status=f"Ya descargada · {exc.filename}",
                progress=100,
            )
            return ItemState.SKIPPED
        except CanceladoError:
            self._update_item(item_id, state=ItemState.CANCELLED, status="Cancelado", progress=0)
            return ItemState.CANCELLED
        except Exception as exc:
            return exc
        finally:
            self._release_url_key(claimed_url_key)

    def _cancel_item(self, item_id: str) -> ItemState:
        self._update_item(item_id, state=ItemState.CANCELLED, status="Cancelado", progress=0)
        return ItemState.CANCELLED

    def _download_one(self, item_id: str, official_only: bool) -> ItemState:
        with self._lock:
            query = self._items[item_id]["query"]
            genre = str(self._items[item_id].get("genre") or "")

        if self._cancel_event.is_set():
            return self._cancel_item(item_id)

        existente = self.history.buscar_existente(query, output_dir=self.output_dir)
        if existente:
            self._update_item(
                item_id,
                state=ItemState.SKIPPED,
                status=f"Ya descargada · {existente}",
                progress=100,
            )
            return ItemState.SKIPPED

        for intento in range(self.max_reintentos + 1):
            if self._cancel_event.is_set():
                return self._cancel_item(item_id)

            outcome = self._execute_attempt(item_id, query, genre, official_only, intento)
            if isinstance(outcome, ItemState):
                return outcome

            if self._cancel_event.is_set():
                return self._cancel_item(item_id)

            if intento < self.max_reintentos and es_error_reintentable(outcome):
                delay = self.retry_delays[min(intento, len(self.retry_delays) - 1)]
                self._update_item(
                    item_id,
                    state=ItemState.WORKING,
                    status=f"Error temporal · Reintento {intento + 1}/{self.max_reintentos} en {delay:g}s…",
                    progress=None,
                    retries=intento + 1,
                )
                if self._cancel_event.wait(delay):
                    return self._cancel_item(item_id)
                continue

            sufijo = f" (tras {intento + 1} intentos)" if intento > 0 else ""
            self._update_item(item_id, state=ItemState.ERROR, status=f"{outcome}{sufijo}", progress=0)
            return ItemState.ERROR

        return ItemState.ERROR

    def _run_batch(self, pending_ids: list[str], official_only: bool) -> None:
        summary = {
            ItemState.DONE.value: 0,
            ItemState.SKIPPED.value: 0,
            ItemState.ERROR.value: 0,
            ItemState.CANCELLED.value: 0,
        }
        try:
            with ThreadPoolExecutor(max_workers=self.max_hilos_red) as pool:
                futures = [pool.submit(self._download_one, iid, official_only) for iid in pending_ids]
                for fut in as_completed(futures):
                    result = fut.result()
                    if result.value in summary:
                        summary[result.value] += 1
        finally:
            with self._lock:
                self._running = False
            self._emit_event({"type": "finished", "summary": summary, **self._snapshot()})

    def start_queue(self, official_only: bool = True) -> dict:
        """Inicia la descarga paralela con detección de repetidos y reintento automático."""
        with self._lock:
            if self._running:
                return {"ok": False, "error": "Ya hay descargas en curso."}
            pending_ids = [
                iid
                for iid in self._order
                if self._items[iid]["state"] in _RUNNABLE_STATES
            ]
            if not pending_ids:
                return {"ok": False, "error": "No hay canciones pendientes para descargar."}
            for iid in pending_ids:
                self._items[iid].update(
                    state=ItemState.PENDING,
                    status="En espera",
                    progress=0,
                    channel="",
                    retries=0,
                )
            self._cancel_event.clear()
            self._running = True

        with self._dedup_lock:
            self._active_url_keys.clear()

        self._emit_event({"type": "snapshot", **self._snapshot()})
        threading.Thread(
            target=self._run_batch,
            args=(pending_ids, bool(official_only)),
            daemon=True,
        ).start()
        return {"ok": True}

    def cancel_queue(self) -> dict:
        """Cancela las descargas activas y pendientes."""
        with self._lock:
            if not self._running:
                return {"ok": False, "error": "No hay descargas activas."}
            self._cancel_event.set()
        self._emit_event({"type": "cancelling"})
        return {"ok": True}

    def open_folder(self) -> dict:
        """Abre la carpeta de descargas en el explorador."""
        try:
            _open_directory(self.output_dir)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def scan_library(self) -> dict:
        """Escanea la carpeta de descargas y devuelve pistas, corruptas y duplicados."""
        try:
            self._invalidate_artist_index()
            data = escanear_biblioteca(self.output_dir)
            return {"ok": True, **data}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def bulk_set_genre(self, paths: list[str], genre: str) -> dict:
        """Cambia el género ID3v2.3 y mueve a subcarpeta los MP3 seleccionados."""
        if not isinstance(paths, list) or not paths:
            return {"ok": False, "error": "Seleccioná al menos una canción."}
        try:
            res = cambiar_genero_archivos(
                self.output_dir,
                [str(p) for p in paths],
                str(genre or ""),
                history=self.history,
                file_lock=self._file_lock,
            )
            self._invalidate_artist_index()
            return res
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def bulk_delete_tracks(self, paths: list[str]) -> dict:
        """Elimina de forma segura los MP3 seleccionados y limpia el historial."""
        if not isinstance(paths, list) or not paths:
            return {"ok": False, "error": "Seleccioná al menos una canción."}
        try:
            res = eliminar_archivos(
                self.output_dir,
                [str(p) for p in paths],
                history=self.history,
                file_lock=self._file_lock,
            )
            self._invalidate_artist_index()
            return res
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def export_to_rekordbox(self, formatos: list[str] | None = None, auto_cues: bool = False) -> dict:
        """Exporta playlists ``.m3u8`` por género y/o ``rekordbox.xml`` (opcional Hot Cues)."""
        try:
            elegidos = formatos if isinstance(formatos, list) and formatos else ("m3u8", "xml")
            return exportar_rekordbox(self.output_dir, formatos=elegidos, auto_cues=bool(auto_cues))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _read_prefs(self) -> dict:
        return _leer_prefs_archivo(self._prefs_path)

    def _write_prefs(self, prefs: dict) -> None:
        self._prefs_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._prefs_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(prefs, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._prefs_path)

    def get_output_dir(self) -> str:
        """Devuelve la carpeta destino actual de las descargas."""
        return str(self.output_dir)

    def set_output_dir(self, path_str: str) -> dict:
        """Valida, crea y persiste una nueva carpeta destino para descargas y biblioteca."""
        with self._lock:
            if self._running:
                return {"ok": False, "error": "Esperá a que terminen las descargas o cancelalas antes de cambiar la carpeta."}
        raw = str(path_str or "").strip()
        if not raw:
            return {"ok": False, "error": "Indicá una ruta de carpeta válida."}
        target = Path(raw).expanduser()
        if target.exists() and not target.is_dir():
            return {"ok": False, "error": "La ruta indicada es un archivo, no una carpeta."}
        try:
            target.mkdir(parents=True, exist_ok=True)
            resolved = target.resolve()
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo usar esa carpeta: {exc}"}

        with self._file_lock:
            self.output_dir = resolved
            self.history = HistorialDescargas(self.output_dir)
            self._artist_index = None
            self._artist_index_dir = None
            prefs = self._read_prefs()
            prefs["output_dir"] = str(self.output_dir)
            self._write_prefs(prefs)
        return {"ok": True, "output_dir": str(self.output_dir)}

    def choose_output_dir(self) -> dict:
        """Abre el selector nativo de Windows para elegir la carpeta destino."""
        if self._window is None:
            return {"ok": False, "error": "La ventana no está disponible para elegir carpetas."}
        dialog_type = (
            webview.FileDialog.FOLDER
            if hasattr(webview, "FileDialog")
            else webview.FOLDER_DIALOG
        )
        selection = self._window.create_file_dialog(
            dialog_type,
            directory=str(self.output_dir),
        )
        if not selection:
            return {"ok": False, "cancelled": True}
        chosen = selection[0] if isinstance(selection, (list, tuple)) else str(selection)
        return self.set_output_dir(chosen)

    def reset_output_dir(self) -> dict:
        """Restablece la carpeta destino a la carpeta por defecto (``descargas/``)."""
        return self.set_output_dir(str(self._default_output_dir))

    def _update_prefs(self, **changes) -> None:
        with self._file_lock:
            prefs = self._read_prefs()
            prefs.update(changes)
            self._write_prefs(prefs)

    def _audio_combo_from(self, prefs: dict) -> tuple[str, str]:
        fmt = str(prefs.get("audio_format") or DEFAULT_AUDIO_FORMAT).strip().lower()
        qual = str(prefs.get("audio_quality") or DEFAULT_AUDIO_QUALITY).strip().lower()
        if validar_formato_calidad(fmt, qual):
            return fmt, qual
        return DEFAULT_AUDIO_FORMAT, DEFAULT_AUDIO_QUALITY

    def _get_audio_combo(self) -> tuple[str, str]:
        return self._audio_combo_from(self._read_prefs())

    def get_settings(self) -> dict:
        """Devuelve todas las preferencias persistidas, hilos óptimos y presets."""
        prefs = self._read_prefs()
        fmt, qual = self._audio_combo_from(prefs)
        theme_val = str(prefs.get("theme") or "").strip().lower()
        official = prefs.get("official_only")
        official_bool = True if official is None else bool(official)
        return {
            "output_dir": str(self.output_dir),
            "theme": theme_val if theme_val in _VALID_THEMES else "",
            "audio_format": fmt,
            "audio_quality": qual,
            "official_only": official_bool,
            "max_hilos_red": self.max_hilos_red,
            "max_hilos_ffmpeg": self.max_hilos_ffmpeg,
            "cpu_count": os.cpu_count() or 1,
            "presets": list(AUDIO_PRESETS),
            "version": APP_VERSION,
        }

    def set_audio_format(self, audio_format: str, audio_quality: str) -> dict:
        """Guarda el formato y calidad de salida si pertenece a los presets válidos."""
        fmt = str(audio_format or "").strip().lower()
        qual = str(audio_quality or "").strip().lower()
        if not validar_formato_calidad(fmt, qual):
            return {"ok": False, "error": "Combinación de formato y calidad no válida."}
        self._update_prefs(audio_format=fmt, audio_quality=qual)
        return {"ok": True, "audio_format": fmt, "audio_quality": qual}

    def set_official_only(self, enabled: bool) -> dict:
        """Guarda la preferencia 'Solo versiones oficiales' en disco."""
        val = bool(enabled)
        self._update_prefs(official_only=val)
        return {"ok": True, "official_only": val}

    def get_system_env(self) -> dict:
        """Comprueba si ``ffmpeg``, ``deno`` y ``node`` están instalados."""
        try:
            return {"ok": True, **detectar_entorno()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def install_tool(self, tool_id: str) -> dict:
        """Instala ``ffmpeg``, ``deno`` o ``node`` mediante ``winget`` (lista fija)."""
        return instalar_herramienta(tool_id)

    def check_updates(self) -> dict:
        """Consulta GitHub Releases para verificar si existe una versión más nueva."""
        return verificar_actualizacion(APP_VERSION)

    def open_release_url(self, url: str) -> dict:
        """Abre la página de release en GitHub validando HTTPS y host."""
        return abrir_url_segura(url)

    def get_theme(self) -> str:
        """Devuelve el tema guardado: ``'light'``, ``'dark'`` o ``''`` (según el sistema)."""
        value = str(self._read_prefs().get("theme") or "").strip().lower()
        return value if value in _VALID_THEMES else ""

    def set_theme(self, theme: str) -> dict:
        """Guarda la preferencia de tema claro/oscuro en disco."""
        value = str(theme or "").strip().lower()
        if value not in _VALID_THEMES:
            return {"ok": False, "error": "Tema inválido. Usá 'light', 'dark' o ''."}
        self._update_prefs(theme=value)
        return {"ok": True, "theme": value}


def main() -> int:
    initial_output = cargar_output_dir_preferida(APP_PREFS_FILE, DEFAULT_OUTPUT_DIR)
    api = Api(
        initial_output,
        prefs_path=APP_PREFS_FILE,
        default_output_dir=DEFAULT_OUTPUT_DIR,
    )
    initial_bg = _THEME_BG.get(api.get_theme(), "#141311")
    width, height, x, y = _geometria_pantalla_principal()
    window = webview.create_window(
        title="MusicDownloader",
        url=UI_FILE.as_uri(),
        js_api=api,
        width=width,
        height=height,
        x=x,
        y=y,
        min_size=WINDOW_MIN_SIZE,
        background_color=initial_bg,
    )
    api.attach_window(window)
    icon_arg = str(ICON_FILE) if ICON_FILE.is_file() else None
    webview.start(debug=False, icon=icon_arg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
