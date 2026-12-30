# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Paso 2: ventana mínima y moderna con pywebview para descargar 1 canción."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import threading

import webview

from downloader import descargar_cancion

BASE_DIR = Path(__file__).resolve().parent
UI_FILE = BASE_DIR / "ui" / "index.html"
DEFAULT_OUTPUT_DIR = BASE_DIR / "descargas"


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
    """Puente simple entre la interfaz HTML/JS y downloader.py."""

    def __init__(self, output_dir: Path = DEFAULT_OUTPUT_DIR) -> None:
        self.output_dir = output_dir
        self._window: webview.Window | None = None
        self._busy = False
        self._lock = threading.Lock()

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _emit(self, payload: dict) -> None:
        if self._window is None:
            return
        js = f"window.appUI && window.appUI.onUpdate({json.dumps(payload)})"
        try:
            self._window.evaluate_js(js)
        except Exception:
            pass

    def start_download(self, query: str, official_only: bool = True) -> dict:
        """Inicia la descarga de una canción en un hilo secundario."""
        text = (query or "").strip()
        if not text:
            return {"ok": False, "error": "Escribí el nombre de una canción o pegá un link."}

        with self._lock:
            if self._busy:
                return {"ok": False, "error": "Ya hay una descarga en curso."}
            self._busy = True

        self._emit({
            "state": "working",
            "progress": None,
            "status": "Buscando versión oficial..." if official_only else "Buscando canción...",
        })

        def _worker() -> None:
            source_channel = ""
            try:
                def _on_progress(pct: float, status: str) -> None:
                    val = None if pct < 5 else round(pct, 1)
                    self._emit({"state": "working", "progress": val, "status": status})

                def _on_source(channel: str) -> None:
                    nonlocal source_channel
                    source_channel = channel

                ruta = descargar_cancion(
                    text,
                    carpeta_destino=self.output_dir,
                    calidad_mp3="320",
                    solo_oficiales=bool(official_only),
                    on_progress=_on_progress,
                    on_source=_on_source,
                )
                suffix = f" · {source_channel}" if source_channel else ""
                self._emit({
                    "state": "done",
                    "progress": 100,
                    "status": f"Guardado: {ruta.name}{suffix}",
                })
            except Exception as exc:
                self._emit({
                    "state": "error",
                    "progress": 0,
                    "status": str(exc),
                })
            finally:
                with self._lock:
                    self._busy = False

        threading.Thread(target=_worker, daemon=True).start()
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
        width=540,
        height=440,
        min_size=(460, 380),
        background_color="#0e1116",
    )
    api.attach_window(window)
    webview.start(debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
