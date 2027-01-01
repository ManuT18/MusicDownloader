# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas del chequeador seguro de actualizaciones contra GitHub Releases."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import updater


class TestUpdater(unittest.TestCase):
    def test_version_comparison_handles_multi_digit_segments(self) -> None:
        self.assertEqual(updater.parsear_version("v1.2.3"), (1, 2, 3))
        self.assertTrue(updater.es_version_mas_nueva("1.2.0", "v1.10.0"))
        self.assertFalse(updater.es_version_mas_nueva("1.2.0", "v1.2.0"))
        self.assertFalse(updater.es_version_mas_nueva("1.2.0", "v1.1.0"))
        self.assertTrue(updater.es_version_mas_nueva("1.2", "1.2.1"))

    def test_evaluar_release_picks_safe_github_assets_and_blocks_other_hosts(self) -> None:
        payload = {
            "tag_name": "v1.3.0",
            "html_url": "https://evil.example/phish",
            "body": "Mejoras y correcciones.",
            "assets": [
                {"name": "MusicDownloader.exe", "browser_download_url": "https://evil.example/bad.exe"},
                {"name": "MusicDownloader-safe.exe", "browser_download_url": "https://github.com/ManuT18/MusicDownloader/releases/download/v1.3.0/MusicDownloader.exe"},
                {"name": "SHA256SUMS.txt", "browser_download_url": "https://github.com/ManuT18/MusicDownloader/releases/download/v1.3.0/SHA256SUMS.txt"},
            ],
        }
        res = updater.evaluar_release(payload, current_version="1.2.0")
        self.assertTrue(res["ok"])
        self.assertTrue(res["has_update"])
        self.assertEqual(res["latest_version"], "1.3.0")
        self.assertEqual(res["release_url"], updater.RELEASES_PAGE_URL)
        self.assertTrue(res["download_url"].startswith("https://github.com/"))
        self.assertTrue(res["sha256_url"].startswith("https://github.com/"))

    def test_verificar_actualizacion_handles_network_error_and_safe_open(self) -> None:
        def boom(url: str, timeout: float) -> dict:
            raise OSError("sin red")

        err = updater.verificar_actualizacion("1.2.0", fetch_json=boom)
        self.assertFalse(err["ok"])

        self.assertFalse(updater.abrir_url_segura("http://github.com/ManuT18/MusicDownloader")["ok"])
        self.assertFalse(updater.abrir_url_segura("https://evil.example/file.exe")["ok"])
        with patch.object(updater.webbrowser, "open", return_value=True) as mock_open:
            ok = updater.abrir_url_segura("https://github.com/ManuT18/MusicDownloader/releases")
            self.assertTrue(ok["ok"])
            mock_open.assert_called_once()

    def test_app_settings_exposes_version_and_check_updates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            api = app.Api(Path(td))
            self.assertEqual(api.get_settings()["version"], updater.APP_VERSION)
            with patch.object(
                app,
                "verificar_actualizacion",
                return_value={"ok": True, "has_update": False, "current_version": updater.APP_VERSION, "latest_version": updater.APP_VERSION},
            ):
                res = api.check_updates()
            self.assertTrue(res["ok"])
            self.assertFalse(res["has_update"])


if __name__ == "__main__":
    unittest.main()
