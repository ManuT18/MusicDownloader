# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Detección de hardware, presets de formato/calidad y herramientas del sistema."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

DEFAULT_AUDIO_FORMAT = "mp3"
DEFAULT_AUDIO_QUALITY = "320"

AUDIO_PRESETS: tuple[dict[str, str], ...] = (
    {"format": "mp3", "quality": "320", "label": "MP3 · 320 kbps"},
    {"format": "mp3", "quality": "256", "label": "MP3 · 256 kbps"},
    {"format": "mp3", "quality": "192", "label": "MP3 · 192 kbps"},
    {"format": "mp3", "quality": "128", "label": "MP3 · 128 kbps"},
    {"format": "m4a", "quality": "256", "label": "M4A · 256 kbps"},
    {"format": "m4a", "quality": "192", "label": "M4A · 192 kbps"},
    {"format": "flac", "quality": "lossless", "label": "FLAC · Lossless"},
    {"format": "wav", "quality": "lossless", "label": "WAV · Sin compresión"},
)

VALID_AUDIO_COMBOS = frozenset((p["format"], p["quality"]) for p in AUDIO_PRESETS)
SUPPORTED_AUDIO_SUFFIXES = frozenset(f".{p['format']}" for p in AUDIO_PRESETS)

_TOOL_SPECS: dict[str, dict] = {
    "ffmpeg": {
        "label": "FFmpeg",
        "binary": "ffmpeg",
        "version_args": ["-version"],
        "winget_id": "Gyan.FFmpeg",
    },
    "deno": {
        "label": "Deno",
        "binary": "deno",
        "version_args": ["--version"],
        "winget_id": "DenoLand.Deno",
    },
    "node": {
        "label": "Node.js",
        "binary": "node",
        "version_args": ["--version"],
        "winget_id": "OpenJS.NodeJS.LTS",
    },
}


def detectar_hilos_optimos(cpu_count: int | None = None) -> tuple[int, int]:
    """Calcula ``(max_hilos_red, max_hilos_ffmpeg)`` máximos seguros para el equipo."""
    cpus = max(1, int(cpu_count if cpu_count is not None else (os.cpu_count() or 4)))
    max_hilos_ffmpeg = max(2, min(8, cpus // 2))
    max_hilos_red = max(4, min(12, cpus))
    return max_hilos_red, max_hilos_ffmpeg


def validar_formato_calidad(audio_format: str, audio_quality: str) -> bool:
    return (str(audio_format or "").strip().lower(), str(audio_quality or "").strip().lower()) in VALID_AUDIO_COMBOS


def _creation_flags() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def _buscar_binario(nombre: str) -> str | None:
    encontrado = shutil.which(nombre)
    if encontrado:
        return encontrado
    # En Windows, tras instalar con winget el PATH del proceso actual puede no actualizarse todavía
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidato = Path(local_app) / "Microsoft" / "WinGet" / "Links" / f"{nombre}.exe"
            if candidato.is_file():
                return str(candidato)
    return None


def _leer_version(binary_path: str, args: list[str]) -> str:
    try:
        proc = subprocess.run(
            [binary_path, *args],
            capture_output=True,
            text=True,
            timeout=3,
            **_creation_flags(),
        )
        primera = (proc.stdout or proc.stderr or "").strip().splitlines()
        return primera[0][:60] if primera else "instalado"
    except Exception:
        return "instalado"


def detectar_entorno() -> dict:
    """Informa si ``ffmpeg``, ``deno`` y ``node`` están disponibles y si se pueden instalar."""
    winget_ok = bool(shutil.which("winget"))
    herramientas: dict[str, dict] = {}
    for key, spec in _TOOL_SPECS.items():
        path = _buscar_binario(spec["binary"])
        herramientas[key] = {
            "id": key,
            "label": spec["label"],
            "installed": bool(path),
            "version": _leer_version(path, spec["version_args"]) if path else "",
            "can_install": winget_ok and os.name == "nt",
        }
    return {
        "cpu_count": os.cpu_count() or 1,
        "tools": herramientas,
        "winget": winget_ok,
    }


def instalar_herramienta(tool_id: str) -> dict:
    """Instala una herramienta permitida usando ``winget`` (lista fija, sin shell)."""
    key = str(tool_id or "").strip().lower()
    spec = _TOOL_SPECS.get(key)
    if spec is None:
        return {"ok": False, "error": f"Herramienta no permitida: {tool_id}"}

    if not shutil.which("winget"):
        return {"ok": False, "error": "winget no está disponible en este sistema."}

    cmd = [
        "winget",
        "install",
        "--id",
        spec["winget_id"],
        "-e",
        "--accept-source-agreements",
        "--accept-package-agreements",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
            **_creation_flags(),
        )
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo instalar {spec['label']}: {exc}"}

    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-2:]
        detalle = " | ".join(tail) or f"código {proc.returncode}"
        return {"ok": False, "error": f"Falló la instalación de {spec['label']}: {detalle}"}

    return {"ok": True, "tool": key, "label": spec["label"], "env": detectar_entorno()}
