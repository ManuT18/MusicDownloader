# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Paso 1: descargador mínimo de una sola canción (MP3 320 kbps)."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import shutil
import tempfile
from typing import Callable

import yt_dlp

DURACION_MIN_SEG = 30
DURACION_MAX_SEG = 720  # 12 minutos: evita bajar álbumes completos
_INVALID_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')

ProgressCallback = Callable[[float, str], None]


def es_url(texto: str) -> bool:
    """Devuelve True si el texto parece una URL HTTP(S)."""
    t = texto.strip().lower()
    return t.startswith("http://") or t.startswith("https://")


def nombre_seguro(texto: str, max_len: int = 150) -> str:
    """Limpia caracteres inválidos para Windows/Linux/macOS."""
    limpio = _INVALID_FILENAME_RE.sub("_", texto.strip())
    limpio = re.sub(r"\s{2,}", " ", limpio).strip(" .")
    return (limpio[:max_len].rstrip(" .") or "cancion")


def elegir_mejor_resultado(entries: list[dict], max_duracion: int = DURACION_MAX_SEG) -> dict | None:
    """Elige 1 solo resultado válido descartando directos, cortos y videos muy largos."""
    for entry in entries:
        if not entry:
            continue
        url = entry.get("webpage_url") or entry.get("url")
        if not url or entry.get("is_live"):
            continue
        duracion = entry.get("duration")
        if duracion is not None and (duracion < DURACION_MIN_SEG or duracion > max_duracion):
            continue
        return entry
    return None


def descargar_cancion(
    consulta_o_url: str,
    carpeta_destino: str | Path = "descargas",
    calidad_mp3: str = "320",
    on_progress: ProgressCallback | None = None,
) -> Path:
    """Busca (si no es URL) y descarga 1 sola canción en MP3.

    Devuelve la ruta final del archivo `.mp3` descargado.
    """
    texto = consulta_o_url.strip()
    if not texto:
        raise ValueError("Escribí el nombre de una canción o pegá una URL.")

    if not shutil.which("ffmpeg"):
        raise RuntimeError(
            "FFmpeg no está instalado o no está en el PATH. "
            "En Windows instalalo con: winget install Gyan.FFmpeg"
        )

    destino = Path(carpeta_destino)
    destino.mkdir(parents=True, exist_ok=True)

    # 1. Resolver 1 única URL (sin descargar todavía)
    if es_url(texto):
        url_objetivo = texto
        titulo_sugerido = ""
    else:
        if on_progress:
            on_progress(5.0, "Buscando...")
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(f"ytsearch5:{texto} audio", download=False)
        entries = (info or {}).get("entries") or []
        mejor = elegir_mejor_resultado(entries)
        if not mejor:
            raise RuntimeError(f"No se encontró un resultado válido para: {texto}")
        url_objetivo = mejor.get("webpage_url") or mejor["url"]
        titulo_sugerido = str(mejor.get("title") or texto)

    # 2. Descargar y convertir dentro de una carpeta temporal aislada
    tmp_dir = Path(tempfile.mkdtemp(prefix="md_step1_"))
    try:
        def _hook(data: dict) -> None:
            if not on_progress:
                return
            estado = data.get("status")
            if estado == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                bajado = data.get("downloaded_bytes") or 0
                pct = (bajado / total * 85.0) if total > 0 else 15.0
                on_progress(min(85.0, pct), "Descargando...")
            elif estado == "finished":
                on_progress(90.0, "Convirtiendo a MP3...")

        opciones = {
            "format": "bestaudio/best",
            "outtmpl": str(tmp_dir / "audio.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "retries": 3,
            "progress_hooks": [_hook],
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": calidad_mp3,
                }
            ],
        }

        with yt_dlp.YoutubeDL(opciones) as ydl:
            info_final = ydl.extract_info(url_objetivo, download=True)

        mp3_tmp = tmp_dir / "audio.mp3"
        if not mp3_tmp.exists():
            raise RuntimeError("No se generó el archivo MP3.")

        titulo = titulo_sugerido or str((info_final or {}).get("title") or "cancion")
        ruta_final = destino / f"{nombre_seguro(titulo)}.mp3"
        contador = 2
        while ruta_final.exists():
            ruta_final = destino / f"{nombre_seguro(titulo)} ({contador}).mp3"
            contador += 1

        shutil.move(str(mp3_tmp), str(ruta_final))
        if on_progress:
            on_progress(100.0, "Completado")
        return ruta_final
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Descarga 1 canción desde YouTube en MP3 (320 kbps por defecto)."
    )
    parser.add_argument("cancion", help='Nombre ("Artista - Canción") o URL de YouTube')
    parser.add_argument("-o", "--carpeta", default="descargas", help="Carpeta destino (por defecto: descargas)")
    args = parser.parse_args()

    def _imprimir(pct: float, estado: str) -> None:
        print(f"[{pct:5.1f}%] {estado}")

    ruta = descargar_cancion(args.cancion, carpeta_destino=args.carpeta, on_progress=_imprimir)
    print(f"\nListo: {ruta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
