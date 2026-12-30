"""Unit tests for musicdownloader.core.updater."""

from __future__ import annotations

from unittest.mock import patch

from musicdownloader.core.updater import (
    _check_release_update,
    _parse_expected_sha256,
    parse_version,
)


class TestUpdaterHelpers:
    def test_parse_version(self) -> None:
        assert parse_version("v1.0.0") == (1, 0, 0)
        assert parse_version("v1.2.10") > parse_version("v1.2.2")
        assert parse_version("2.0") > parse_version("1.9.9")
        assert parse_version("") == (0,)

    def test_parse_expected_sha256(self) -> None:
        sums = (
            "abc123def456  MusicDownloader.exe\n"
            "000111222333 *other.zip\n"
        )
        assert _parse_expected_sha256(sums, "MusicDownloader.exe") == "abc123def456"
        assert _parse_expected_sha256(sums, "other.zip") == "000111222333"
        assert _parse_expected_sha256(sums, "missing.exe") == ""

    def test_check_release_update_available(self) -> None:
        fake_payload = {
            "tag_name": "v1.2.0",
            "html_url": "https://github.com/ManuT18/MusicDownloader/releases/tag/v1.2.0",
            "assets": [
                {
                    "name": "MusicDownloader.exe",
                    "browser_download_url": "https://example.com/MusicDownloader.exe",
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": "https://example.com/SHA256SUMS.txt",
                },
            ],
        }
        with patch("musicdownloader.core.updater._http_get_json", return_value=fake_payload):
            info = _check_release_update(current_version="1.0.0")
        assert info.available is True
        assert info.mode == "release"
        assert info.latest_version == "v1.2.0"
        assert info.download_url == "https://example.com/MusicDownloader.exe"
        assert info.checksum_url == "https://example.com/SHA256SUMS.txt"

    def test_check_release_update_up_to_date(self) -> None:
        fake_payload = {"tag_name": "v1.0.0", "assets": []}
        with patch("musicdownloader.core.updater._http_get_json", return_value=fake_payload):
            info = _check_release_update(current_version="1.0.0")
        assert info.available is False
        assert info.latest_version == "v1.0.0"
