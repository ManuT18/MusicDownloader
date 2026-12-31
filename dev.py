# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Watchdog de desarrollo: reinicia MusicDownloader cuando cambian archivos del proyecto."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

BASE_DIR = Path(__file__).resolve().parent
APP_SCRIPT = BASE_DIR / "app.py"
WATCH_EXTENSIONS = frozenset({".py", ".html", ".css", ".js"})
IGNORED_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", "descargas", "tests", "dist", "build"})
IGNORED_FILES = frozenset({"dev.py"})


def escanear_archivos(raiz: Path) -> dict[Path, int]:
    """Devuelve ``{ruta: mtime_ns}`` de archivos fuente observables bajo ``raiz``."""
    snapshot: dict[Path, int] = {}
    if not raiz.is_dir():
        return snapshot

    for dirpath, dirnames, filenames in os.walk(raiz):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        base = Path(dirpath)
        for name in filenames:
            if name in IGNORED_FILES:
                continue
            path = base / name
            if path.suffix.lower() not in WATCH_EXTENSIONS:
                continue
            try:
                snapshot[path] = path.stat().st_mtime_ns
            except OSError:
                continue
    return snapshot


def detectar_cambios(anterior: dict[Path, int], actual: dict[Path, int]) -> list[Path]:
    """Devuelve las rutas agregadas, modificadas o eliminadas entre dos snapshots."""
    todas = set(anterior) | set(actual)
    return sorted(p for p in todas if anterior.get(p) != actual.get(p))


def _iniciar_app(python_exe: str, app_script: Path, raiz: Path) -> subprocess.Popen:
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    return subprocess.Popen([python_exe, str(app_script)], cwd=str(raiz), env=env)


def _detener_app(proc: subprocess.Popen | None, timeout: float = 4.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2.0)


def _esperar_estabilizacion(
    raiz: Path,
    ultimo: dict[Path, int],
    debounce: float,
) -> dict[Path, int]:
    """Espera brevemente para agrupar guardados múltiples en un solo reinicio."""
    deadline = time.monotonic() + debounce
    actual = ultimo
    while time.monotonic() < deadline:
        time.sleep(min(0.1, debounce))
        nuevo = escanear_archivos(raiz)
        if detectar_cambios(actual, nuevo):
            actual = nuevo
            deadline = time.monotonic() + debounce
    return actual


def vigilar(raiz: Path, app_script: Path, *, interval: float = 0.5, debounce: float = 0.4) -> int:
    """Ejecuta ``app_script`` y lo reinicia cada vez que cambia un archivo vigilado."""
    if not app_script.is_file():
        print(f"[dev] No se encontró {app_script}", file=sys.stderr)
        return 1

    print(f"[dev] Vigilando {raiz} (Ctrl+C para salir)...")
    estado = escanear_archivos(raiz)
    proc = _iniciar_app(sys.executable, app_script, raiz)
    esperando_cambio = False

    try:
        while True:
            time.sleep(interval)
            if proc.poll() is not None and not esperando_cambio:
                code = proc.returncode
                print(f"[dev] App finalizada (código {code}). Esperando cambios para relanzar...")
                esperando_cambio = True

            actual = escanear_archivos(raiz)
            cambios = detectar_cambios(estado, actual)
            if not cambios:
                continue

            estado = _esperar_estabilizacion(raiz, actual, debounce)
            nombres = ", ".join(p.relative_to(raiz).as_posix() for p in cambios[:4])
            extra = f" (+{len(cambios) - 4})" if len(cambios) > 4 else ""
            print(f"[dev] Cambio detectado: {nombres}{extra}. Reiniciando...")
            _detener_app(proc)
            proc = _iniciar_app(sys.executable, app_script, raiz)
            esperando_cambio = False
    except KeyboardInterrupt:
        print("\n[dev] Deteniendo MusicDownloader...")
        _detener_app(proc)
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ejecuta MusicDownloader y lo reinicia automáticamente al guardar cambios."
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.5,
        help="Segundos entre chequeos de archivos (por defecto: 0.5)",
    )
    parser.add_argument(
        "--debounce",
        type=float,
        default=0.4,
        help="Segundos de espera para agrupar guardados (por defecto: 0.4)",
    )
    args = parser.parse_args()
    return vigilar(BASE_DIR, APP_SCRIPT, interval=max(0.1, args.interval), debounce=max(0.05, args.debounce))


if __name__ == "__main__":
    raise SystemExit(main())
