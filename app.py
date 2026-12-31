# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Paso 4: importar CSV, evitar repetidos y reintento automático."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import uuid

import webview

from csv_import import parsear_csv
from downloader import (
    CanceladoError,
    YaDescargadaError,
    descargar_cancion,
    es_error_reintentable,
)
from history import HistorialDescargas, clave_consulta, clave_url

BASE_DIR = Path(__file__).resolve().parent
UI_FILE = BASE_DIR / "ui" / "index.html"
DEFAULT_OUTPUT_DIR = BASE_DIR / "descargas"

MAX_HILOS_RED = 4
MAX_HILOS_FFMPEG = 2
MAX_REINTENTOS = 2
RETRY_DELAYS = (2.0, 5.0)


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
        max_hilos_red: int = MAX_HILOS_RED,
        max_hilos_ffmpeg: int = MAX_HILOS_FFMPEG,
        max_reintentos: int = MAX_REINTENTOS,
        retry_delays: tuple[float, ...] = RETRY_DELAYS,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.max_hilos_red = max(1, max_hilos_red)
        self.max_hilos_ffmpeg = max(1, max_hilos_ffmpeg)
        self.max_reintentos = max(0, max_reintentos)
        self.retry_delays = retry_delays or (1.0,)
        self.history = HistorialDescargas(self.output_dir)
        self._window: webview.Window | None = None
        self._lock = threading.Lock()
        self._js_lock = threading.Lock()
        self._file_lock = threading.Lock()
        self._dedup_lock = threading.Lock()
        self._active_url_keys: set[str] = set()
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

    def get_state(self) -> dict:
        """Devuelve el estado actual de la cola."""
        return self._snapshot()

    def _add_queries(self, queries: list[str], *, source: str = "manual") -> dict:
        """Agrega consultas evitando duplicados en la cola y canciones ya descargadas."""
        added = 0
        duplicates = 0
        already_downloaded = 0

        with self._lock:
            existing_keys = {
                clave_consulta(self._items[iid]["query"])
                for iid in self._order
                if iid in self._items
            }

        seen_batch: set[str] = set()
        new_items: list[dict] = []

        for raw in queries:
            query = (raw or "").strip()
            if not query:
                continue
            key = clave_consulta(query)
            if not key or key == "q:":
                continue
            if key in seen_batch or key in existing_keys:
                duplicates += 1
                continue

            existente = self.history.buscar_existente(query, output_dir=self.output_dir)
            if existente:
                already_downloaded += 1
                continue

            seen_batch.add(key)
            item_id = uuid.uuid4().hex[:10]
            new_items.append(
                {
                    "id": item_id,
                    "query": query,
                    "state": "pending",
                    "status": "En espera",
                    "progress": 0,
                    "channel": "",
                    "retries": 0,
                }
            )

        if new_items:
            with self._lock:
                for item in new_items:
                    # Re-chequeo por si entró otra operación mientras se consultaba el historial
                    key = clave_consulta(item["query"])
                    if any(clave_consulta(it["query"]) == key for it in self._items.values()):
                        duplicates += 1
                        continue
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

    def add_songs(self, raw_text: str) -> dict:
        """Agrega una o varias canciones (una por línea) a la cola."""
        lines = [line.strip() for line in (raw_text or "").splitlines() if line.strip()]
        if not lines:
            return {"ok": False, "error": "Escribí o pegá al menos una canción."}
        return self._add_queries(lines, source="manual")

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

        if not parsed["queries"]:
            return {
                "ok": False,
                "error": f"No se encontraron canciones en {parsed['filename']}.",
            }

        res = self._add_queries(parsed["queries"], source="csv")
        res.update(
            {
                "filename": parsed["filename"],
                "format": parsed["format"],
                "total_rows": parsed["total_rows"],
                "skipped_empty": parsed["skipped_empty"],
            }
        )
        return res

    def remove_song(self, item_id: str) -> dict:
        """Elimina un tema de la cola si no se está descargando."""
        with self._lock:
            item = self._items.get(item_id)
            if not item:
                return {"ok": False, "error": "Canción no encontrada."}
            if self._running and item["state"] in ("pending", "working"):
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
                if it and it["state"] not in ("done", "cancelled", "skipped"):
                    keep.append(iid)
                else:
                    self._items.pop(iid, None)
            self._order = keep
        self._emit_event({"type": "snapshot", **self._snapshot()})
        return {"ok": True}

    def start_queue(self, official_only: bool = True) -> dict:
        """Inicia la descarga paralela con detección de repetidos y reintento automático."""
        with self._lock:
            if self._running:
                return {"ok": False, "error": "Ya hay descargas en curso."}
            pending_ids = [
                iid
                for iid in self._order
                if self._items[iid]["state"] in ("pending", "error", "cancelled")
            ]
            if not pending_ids:
                return {"ok": False, "error": "No hay canciones pendientes para descargar."}
            for iid in pending_ids:
                self._items[iid]["state"] = "pending"
                self._items[iid]["status"] = "En espera"
                self._items[iid]["progress"] = 0
                self._items[iid]["channel"] = ""
                self._items[iid]["retries"] = 0
            self._cancel_event.clear()
            self._running = True

        with self._dedup_lock:
            self._active_url_keys.clear()

        self._emit_event({"type": "snapshot", **self._snapshot()})

        def _update_item(item_id: str, **changes) -> None:
            with self._lock:
                item = self._items.get(item_id)
                if not item:
                    return
                item.update(changes)
                copy_item = dict(item)
            self._emit_event({"type": "item", "item": copy_item})

        def _download_one(item_id: str) -> str:
            with self._lock:
                query = self._items[item_id]["query"]

            if self._cancel_event.is_set():
                _update_item(item_id, state="cancelled", status="Cancelado", progress=0)
                return "cancelled"

            # Verificación rápida antes de salir a red (por si ya existía en disco/historial)
            existente = self.history.buscar_existente(query, output_dir=self.output_dir)
            if existente:
                _update_item(
                    item_id,
                    state="skipped",
                    status=f"Ya descargada · {existente}",
                    progress=100,
                )
                return "skipped"

            for intento in range(self.max_reintentos + 1):
                if self._cancel_event.is_set():
                    _update_item(item_id, state="cancelled", status="Cancelado", progress=0)
                    return "cancelled"

                prefijo = f"Reintento {intento}/{self.max_reintentos} · " if intento > 0 else ""
                _update_item(
                    item_id,
                    state="working",
                    status=f"{prefijo}Buscando...",
                    progress=None,
                    retries=intento,
                )
                source_channel = ""
                meta_box: dict = {}
                claimed_url_key = ""

                def _on_progress(pct: float, status: str) -> None:
                    val = None if pct < 5 else round(pct, 1)
                    _update_item(
                        item_id,
                        state="working",
                        status=f"{prefijo}{status}",
                        progress=val,
                    )

                def _on_source(channel: str) -> None:
                    nonlocal source_channel
                    source_channel = channel
                    _update_item(item_id, channel=channel)

                def _check_duplicate(url: str, title: str) -> str | None:
                    nonlocal claimed_url_key
                    url_key = clave_url(url)
                    with self._dedup_lock:
                        dup = self.history.buscar_existente(
                            query,
                            url=url,
                            title=title,
                            output_dir=self.output_dir,
                        )
                        if dup:
                            return dup
                        if url_key and url_key in self._active_url_keys:
                            return "en descarga en paralelo"
                        if url_key:
                            self._active_url_keys.add(url_key)
                            claimed_url_key = url_key
                    return None

                def _on_metadata(meta: dict) -> None:
                    meta_box.update(meta)

                try:
                    ruta = descargar_cancion(
                        query,
                        carpeta_destino=self.output_dir,
                        calidad_mp3="320",
                        solo_oficiales=bool(official_only),
                        on_progress=_on_progress,
                        on_source=_on_source,
                        cancel_event=self._cancel_event,
                        ffmpeg_semaphore=self._ffmpeg_semaphore,
                        file_lock=self._file_lock,
                        check_duplicate=_check_duplicate,
                        on_metadata=_on_metadata,
                    )
                    self.history.registrar(
                        query,
                        ruta.name,
                        url=str(meta_box.get("url") or ""),
                        title=str(meta_box.get("title") or ""),
                        channel=str(meta_box.get("channel") or source_channel),
                    )
                    sufijo = f" (reintento {intento})" if intento > 0 else ""
                    status = (
                        f"Listo · {source_channel}{sufijo}"
                        if source_channel
                        else f"Listo · {ruta.name}{sufijo}"
                    )
                    _update_item(item_id, state="done", status=status, progress=100)
                    return "done"
                except YaDescargadaError as exc:
                    _update_item(
                        item_id,
                        state="skipped",
                        status=f"Ya descargada · {exc.filename}",
                        progress=100,
                    )
                    return "skipped"
                except CanceladoError:
                    _update_item(item_id, state="cancelled", status="Cancelado", progress=0)
                    return "cancelled"
                except Exception as exc:
                    if self._cancel_event.is_set():
                        _update_item(item_id, state="cancelled", status="Cancelado", progress=0)
                        return "cancelled"
                    if intento < self.max_reintentos and es_error_reintentable(exc):
                        delay = self.retry_delays[min(intento, len(self.retry_delays) - 1)]
                        _update_item(
                            item_id,
                            state="working",
                            status=f"Error temporal · Reintento {intento + 1}/{self.max_reintentos} en {delay:g}s…",
                            progress=None,
                            retries=intento + 1,
                        )
                        if self._cancel_event.wait(delay):
                            _update_item(item_id, state="cancelled", status="Cancelado", progress=0)
                            return "cancelled"
                        continue
                    sufijo = f" (tras {intento + 1} intentos)" if intento > 0 else ""
                    _update_item(item_id, state="error", status=f"{exc}{sufijo}", progress=0)
                    return "error"
                finally:
                    if claimed_url_key:
                        with self._dedup_lock:
                            self._active_url_keys.discard(claimed_url_key)

            return "error"

        def _batch_worker() -> None:
            summary = {"done": 0, "skipped": 0, "error": 0, "cancelled": 0}
            try:
                with ThreadPoolExecutor(max_workers=self.max_hilos_red) as pool:
                    futures = [pool.submit(_download_one, iid) for iid in pending_ids]
                    for fut in as_completed(futures):
                        result = fut.result()
                        if result in summary:
                            summary[result] += 1
            finally:
                with self._lock:
                    self._running = False
                self._emit_event({"type": "finished", "summary": summary, **self._snapshot()})

        threading.Thread(target=_batch_worker, daemon=True).start()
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


def main() -> int:
    api = Api(DEFAULT_OUTPUT_DIR)
    window = webview.create_window(
        title="MusicDownloader",
        url=UI_FILE.as_uri(),
        js_api=api,
        width=760,
        height=620,
        min_size=(340, 420),
        background_color="#0e1116",
    )
    api.attach_window(window)
    webview.start(debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
