# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de comportamiento para Paso 7: ajustes, hilos óptimos y herramientas del sistema."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import system_tools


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


if __name__ == "__main__":
    unittest.main()
