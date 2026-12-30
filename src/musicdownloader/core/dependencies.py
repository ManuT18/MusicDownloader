"""Dependency detection and yt-dlp updater helpers."""

from __future__ import annotations

import importlib.metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .models import DependencyStatus


def _run_version(cmd: list[str]) -> str:
    try:
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=5,
            **kwargs,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        if not output:
            return ""
        return output.splitlines()[0].strip()[:80]
    except Exception:
        return ""


def find_ffmpeg(custom_location: str = "") -> str | None:
    """Locate ffmpeg executable respecting optional custom directory/path."""
    if custom_location:
        p = Path(custom_location)
        if p.is_file():
            return str(p)
        if p.is_dir():
            for candidate in ("ffmpeg.exe", "ffmpeg"):
                c = p / candidate
                if c.is_file():
                    return str(c)
    return shutil.which("ffmpeg")


def find_js_runtime(preferred: str = "") -> tuple[str, str] | None:
    """Locate a JavaScript runtime supported by yt-dlp (deno preferred, node fallback)."""
    order = [preferred] if preferred else []
    order.extend(["deno", "node"])
    seen: set[str] = set()
    for name in order:
        if not name or name in seen:
            continue
        seen.add(name)
        path = shutil.which(name)
        if path:
            return name, path
    return None


def check_dependencies(ffmpeg_location: str = "", js_runtime_pref: str = "") -> list[DependencyStatus]:
    """Return status reports for external binaries and key Python packages."""
    results: list[DependencyStatus] = []

    # 1. FFmpeg
    ffmpeg_path = find_ffmpeg(ffmpeg_location)
    ffmpeg_hint = (
        "winget install Gyan.FFmpeg"
        if os.name == "nt"
        else "sudo apt-get install ffmpeg"
    )
    results.append(
        DependencyStatus(
            name="FFmpeg",
            required=True,
            installed=bool(ffmpeg_path),
            version=_run_version([ffmpeg_path, "-version"]) if ffmpeg_path else "",
            path=ffmpeg_path or "",
            install_hint=ffmpeg_hint,
            purpose="Convertir audio a MP3/M4A, incrustar carátulas y metadatos.",
        )
    )

    # 2. FFprobe
    ffprobe_path = None
    if ffmpeg_path:
        sibling = Path(ffmpeg_path).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if sibling.is_file():
            ffprobe_path = str(sibling)
    ffprobe_path = ffprobe_path or shutil.which("ffprobe")
    results.append(
        DependencyStatus(
            name="FFprobe",
            required=False,
            installed=bool(ffprobe_path),
            version=_run_version([ffprobe_path, "-version"]) if ffprobe_path else "",
            path=ffprobe_path or "",
            install_hint=ffmpeg_hint,
            purpose="Inspección técnica avanzada (viene incluido junto con FFmpeg).",
        )
    )

    # 3. JS Runtime (Deno or Node)
    js_found = find_js_runtime(js_runtime_pref)
    js_hint = (
        "winget install DenoLand.Deno"
        if os.name == "nt"
        else "curl -fsSL https://deno.land/install.sh | sh"
    )
    results.append(
        DependencyStatus(
            name="JS Runtime (Deno/Node)",
            required=False,
            installed=bool(js_found),
            version=_run_version([js_found[1], "--version"]) if js_found else "",
            path=js_found[1] if js_found else "",
            install_hint=js_hint,
            purpose="Mejora la extracción de YouTube y evita búsquedas vacías o formatos faltantes.",
        )
    )

    # 4. Python packages
    for pkg, req, purpose in (
        ("yt-dlp", True, "Motor de búsqueda y descarga de YouTube."),
        ("mutagen", True, "Lectura y escritura de tags ID3/MP4 y carátulas."),
        ("PySide6", True, "Interfaz gráfica de escritorio."),
        ("Pillow", False, "Normalización de carátulas a JPEG compatible con rekordbox."),
    ):
        try:
            ver = importlib.metadata.version(pkg)
            installed = True
        except importlib.metadata.PackageNotFoundError:
            ver = ""
            installed = False
        results.append(
            DependencyStatus(
                name=pkg,
                required=req,
                installed=installed,
                version=ver,
                path="",
                install_hint=f'pip install -U "{pkg}"',
                purpose=purpose,
            )
        )

    return results


def is_frozen() -> bool:
    """Return True when running from a PyInstaller frozen executable."""
    return bool(getattr(sys, "frozen", False))


def update_yt_dlp() -> tuple[bool, str]:
    """Update yt-dlp via pip when running from source. Returns (success, message)."""
    if is_frozen():
        return (
            False,
            "Estás usando el ejecutable compilado (.exe). Descargá la última versión del release para actualizar yt-dlp.",
        )
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"],
            capture_output=True,
            text=True,
            timeout=180,
        )
        output = (proc.stdout + "\n" + proc.stderr).strip()
        if proc.returncode == 0:
            try:
                ver = importlib.metadata.version("yt-dlp")
            except importlib.metadata.PackageNotFoundError:
                ver = "actualizada"
            return True, f"yt-dlp actualizado correctamente ({ver}). Reiniciá la app para aplicar cambios."
        return False, output[-800:] or f"Error al actualizar (código {proc.returncode})."
    except Exception as exc:
        return False, str(exc)
