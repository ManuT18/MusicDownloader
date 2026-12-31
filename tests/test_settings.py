# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de comportamiento para Paso 7: ajustes, hilos óptimos y herramientas del sistema."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from mutagen.flac import FLAC
from mutagen.mp4 import MP4
from PIL import Image

import app
import downloader
from history import HistorialDescargas
import system_tools


def _crear_audio_silencio(destino: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("FFmpeg no disponible")
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=mono",
        "-t",
        "0.5",
        "-c:a",
        "pcm_s16le",
        str(destino),
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError("No se pudo generar audio de prueba")
    return destino


def _crear_cover_jpeg() -> bytes:
    img = Image.new("RGB", (32, 32), (255, 90, 31))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


class TestSystemTools(unittest.TestCase):
    def test_detectar_hilos_optimos_scales_with_cpu_count(self) -> None:
        self.assertEqual(system_tools.detectar_hilos_optimos(2), (4, 2))
        self.assertEqual(system_tools.detectar_hilos_optimos(8), (8, 4))
        self.assertEqual(system_tools.detectar_hilos_optimos(16), (12, 8))
        self.assertEqual(system_tools.detectar_hilos_optimos(32), (12, 8))

    def test_instalar_herramienta_rejects_unknown_name_and_runs_allowlisted_winget(self) -> None:
        bad = system_tools.instalar_herramienta("powershell; rm -rf /")
        self.assertFalse(bad["ok"])

        class _Proc:
            returncode = 0
            stdout = "ok"
            stderr = ""

        with (
            patch.object(system_tools.shutil, "which", return_value="winget.exe"),
            patch.object(system_tools.subprocess, "run", return_value=_Proc()) as mock_run,
        ):
            res = system_tools.instalar_herramienta("deno")
        self.assertTrue(res["ok"])
        args = mock_run.call_args_list[0].args[0]
        self.assertEqual(args[:3], ["winget", "install", "--id"])
        self.assertIn("DenoLand.Deno", args)


class TestAppSettings(unittest.TestCase):
    def test_audio_format_quality_and_official_only_persist_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            prefs = base / ".prefs.json"
            api = app.Api(base / "descargas", prefs_path=prefs)

            initial = api.get_settings()
            self.assertEqual(initial["audio_format"], "mp3")
            self.assertEqual(initial["audio_quality"], "320")
            self.assertTrue(initial["official_only"])
            self.assertGreaterEqual(initial["max_hilos_red"], 4)
            self.assertGreaterEqual(initial["max_hilos_ffmpeg"], 2)

            self.assertFalse(api.set_audio_format("ogg", "999")["ok"])
            self.assertFalse(api.set_audio_format("mp3", "500")["ok"])

            res = api.set_audio_format("flac", "lossless")
            self.assertTrue(res["ok"])
            self.assertTrue(api.set_official_only(False)["ok"])

            api2 = app.Api(base / "descargas", prefs_path=prefs)
            loaded = api2.get_settings()
            self.assertEqual(loaded["audio_format"], "flac")
            self.assertEqual(loaded["audio_quality"], "lossless")
            self.assertFalse(loaded["official_only"])

    def test_install_tool_rejects_unknown_tool(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            api = app.Api(Path(td))
            self.assertFalse(api.install_tool("desconocida")["ok"])

    def test_resolver_directorios_app_separates_resources_when_frozen(self) -> None:
        res_dir, app_dir = app.resolver_directorios_app(
            frozen=True,
            meipass=r"C:\Temp\_MEI123",
            executable=r"C:\Apps\MusicDownloader\MusicDownloader.exe",
        )
        self.assertEqual(res_dir, Path(r"C:\Temp\_MEI123"))
        self.assertEqual(app_dir, Path(r"C:\Apps\MusicDownloader"))

        src_res, src_app = app.resolver_directorios_app(
            frozen=False,
            module_file=r"C:\Dev\MusicDownloader\app.py",
        )
        self.assertEqual(src_res, Path(r"C:\Dev\MusicDownloader"))
        self.assertEqual(src_app, Path(r"C:\Dev\MusicDownloader"))


class TestMultiFormatPipeline(unittest.TestCase):
    def test_history_detects_flac_m4a_wav_and_youtube_noise_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            (out / "House").mkdir()
            flac_file = out / "House" / "One More Time (Pseudo Video).flac"
            flac_file.write_bytes(b"flac")
            m4a_file = out / "Midnight City (Audio).m4a"
            m4a_file.write_bytes(b"m4a")
            wav_file = out / "Blue Monday.wav"
            wav_file.write_bytes(b"wav")

            h = HistorialDescargas(out)
            self.assertEqual(h.buscar_existente("Daft Punk - One More Time", output_dir=out), "House/One More Time (Pseudo Video).flac")
            self.assertEqual(h.buscar_existente("M83 - Midnight City", output_dir=out), "Midnight City (Audio).m4a")
            self.assertEqual(h.buscar_existente("New Order - Blue Monday", output_dir=out), "Blue Monday.wav")

    def test_convertir_audio_and_tags_m4a_flac_wav(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise unittest.SkipTest("FFmpeg no disponible")
        cover = _crear_cover_jpeg()
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            raw = _crear_audio_silencio(base / "raw.wav")

            for fmt, qual in (("m4a", "192"), ("flac", "lossless"), ("wav", "lossless")):
                out_file = base / f"track.{fmt}"
                downloader._convertir_audio(ffmpeg, raw, out_file, fmt, qual, None, None, lambda: None)
                with patch.object(downloader, "descargar_caratula", return_value=(cover, "image/jpeg")):
                    downloader._aplicar_tags_y_caratula(
                        out_file,
                        {"thumbnail": "https://example.com/c.jpg"},
                        formato=fmt,
                        artist="Daft Punk",
                        title="One More Time",
                        genre="House",
                        incrustar_caratula=True,
                    )
                self.assertTrue(out_file.is_file())
                if fmt == "m4a":
                    tags = MP4(str(out_file))
                    self.assertEqual(tags.get("\xa9ART"), ["Daft Punk"])
                    self.assertEqual(tags.get("\xa9nam"), ["One More Time"])
                    self.assertEqual(tags.get("\xa9gen"), ["House"])
                    self.assertTrue(tags.get("covr"))
                elif fmt == "flac":
                    tags = FLAC(str(out_file))
                    self.assertEqual(tags.get("artist"), ["Daft Punk"])
                    self.assertEqual(tags.get("title"), ["One More Time"])
                    self.assertEqual(tags.get("genre"), ["House"])
                    self.assertEqual(len(tags.pictures), 1)

    def test_aplicar_tags_m4a_does_not_swallow_corrupt_file_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "corrupt.m4a"
            bad.write_bytes(b"not-a-real-mp4")
            with self.assertRaises(Exception):
                downloader._aplicar_tags_y_caratula(
                    bad,
                    {},
                    formato="m4a",
                    artist="Artist",
                    title="Title",
                    genre="Genre",
                    incrustar_caratula=False,
                )


if __name__ == "__main__":
    unittest.main()
