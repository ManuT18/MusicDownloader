# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Paso 3: cola de varias canciones con descarga en paralelo controlada y cancelación."""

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

from downloader import CanceladoError, descargar_cancion

BASE_DIR = Path(__file__).resolve().parent
UI_FILE = BASE_DIR / "ui" / "index.html"
DEFAULT_OUTPUT_DIR = BASE_DIR / "descargas"

MAX_HILOS_RED = 4
MAX_HILOS_FFMPEG = 2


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
    ) -> None:
        self.output_dir = output_dir
        self.max_hilos_red = max(1, max_hilos_red)
        self.max_hilos_ffmpeg = max(1, max_hilos_ffmpeg)
        self._window: webview.Window | None = None
        self._lock = threading.Lock()
        self._js_lock = threading.Lock()
        self._file_lock = threading.Lock()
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

    def add_songs(self, raw_text: str) -> dict:
        """Agrega una o varias canciones (una por línea) a la cola."""
        lines = [line.strip() for line in (raw_text or "").splitlines() if line.strip()]
        if not lines:
            return {"ok": False, "error": "Escribí o pegá al menos una canción."}

        added = []
        with self._lock:
            for query in lines:
                item_id = uuid.uuid4().hex[:10]
                item = {
                    "id": item_id,
                    "query": query,
                    "state": "pending",
                    "status": "En espera",
                    "progress": 0,
                    "channel": "",
                }
                self._items[item_id] = item
                self._order.append(item_id)
                added.append(dict(item))

        self._emit_event({"type": "snapshot", **self._snapshot()})
        return {"ok": True, "added": len(added)}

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
        """Quita de la tabla los temas terminados o cancelados."""
        with self._lock:
            keep = []
            for iid in self._order:
                it = self._items.get(iid)
                if it and it["state"] not in ("done", "cancelled"):
                    keep.append(iid)
                else:
                    self._items.pop(iid, None)
            self._order = keep
        self._emit_event({"type": "snapshot", **self._snapshot()})
        return {"ok": True}

    def start_queue(self, official_only: bool = True) -> dict:
        """Inicia la descarga paralela de los temas pendientes o con error."""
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
            self._cancel_event.clear()
            self._running = True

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

            _update_item(item_id, state="working", status="Buscando...", progress=None)
            source_channel = ""

            def _on_progress(pct: float, status: str) -> None:
                val = None if pct < 5 else round(pct, 1)
                _update_item(item_id, state="working", status=status, progress=val)

            def _on_source(channel: str) -> None:
                nonlocal source_channel
                source_channel = channel
                _update_item(item_id, channel=channel)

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
                )
                status = f"Listo · {source_channel}" if source_channel else f"Listo · {ruta.name}"
                _update_item(item_id, state="done", status=status, progress=100)
                return "done"
            except CanceladoError:
                _update_item(item_id, state="cancelled", status="Cancelado", progress=0)
                return "cancelled"
            except Exception as exc:
                if self._cancel_event.is_set():
                    _update_item(item_id, state="cancelled", status="Cancelado", progress=0)
                    return "cancelled"
                _update_item(item_id, state="error", status=str(exc), progress=0)
                return "error"

        def _batch_worker() -> None:
            summary = {"done": 0, "error": 0, "cancelled": 0}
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
        width=680,
        height=560,
        min_size=(540, 440),
        background_color="#0e1116",
    )
    api.attach_window(window)
    webview.start(debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
