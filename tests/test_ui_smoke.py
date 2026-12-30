"""Headless PySide6 UI smoke tests for MainWindow and core views."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
import pytest

from musicdownloader.core.config import AppConfig
from musicdownloader.core.models import DependencyStatus, LibraryTrack, TrackItem
from musicdownloader.ui.main_window import MainWindow
from musicdownloader.ui.theme import DARK_STYLESHEET, LIGHT_STYLESHEET, get_stylesheet
from musicdownloader.ui.views.downloads_view import DownloadsView
from musicdownloader.ui.views.library_view import LibraryView
from musicdownloader.ui.views.rekordbox_view import RekordboxView
from musicdownloader.ui.views.settings_view import SettingsView


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
        app.setApplicationName("MusicDownloader")
        app.setStyleSheet(DARK_STYLESHEET)
    return app


class TestAppConfigPersistence:
    def test_save_and_load_roundtrip_with_normalization(self, tmp_path: Path) -> None:
        cfg_path = tmp_path / "cfg" / "settings.json"
        cfg = AppConfig(
            output_dir=str(tmp_path / "music"),
            audio_format="flac",
            audio_quality="320",
            max_download_workers=99,  # clamped to 16
            max_ffmpeg_workers=0,  # clamped to 1
            search_candidates=5,
            min_valid_size_kb=250,
            embed_thumbnail=False,
        )
        saved = cfg.save(cfg_path)
        assert saved == cfg_path
        assert cfg_path.exists()

        loaded = AppConfig.load(cfg_path)
        assert loaded.output_dir == str(tmp_path / "music")
        assert loaded.audio_format == "flac"
        assert loaded.max_download_workers == 16
        assert loaded.max_ffmpeg_workers == 1
        assert loaded.min_valid_size_kb == 250
        assert loaded.embed_thumbnail is False


class TestMainWindowSmoke:
    def test_construct_navigate_tabs_and_close(self, qapp: QApplication, tmp_path: Path) -> None:
        cfg = AppConfig(output_dir=str(tmp_path / "library"))
        # Prevent background dependency check thread from racing window teardown
        with patch.object(SettingsView, "check_dependencies_async", return_value=None):
            win = MainWindow(config=cfg)
            qapp.processEvents()

            assert win.windowTitle() == "MusicDownloader — DJ Studio"
            assert isinstance(win.downloads_view, DownloadsView)
            assert isinstance(win.library_view, LibraryView)
            assert isinstance(win.rekordbox_view, RekordboxView)
            assert isinstance(win.settings_view, SettingsView)
            assert win.stack.count() == 4

            # Switch through all 4 sidebar tabs
            for idx, expected_widget in (
                (MainWindow.PAGE_DOWNLOADS, win.downloads_view),
                (MainWindow.PAGE_LIBRARY, win.library_view),
                (MainWindow.PAGE_REKORDBOX, win.rekordbox_view),
                (MainWindow.PAGE_SETTINGS, win.settings_view),
            ):
                btn = win.nav_group.button(idx)
                assert btn is not None
                btn.click()
                assert win.stack.currentIndex() == idx
                assert win.stack.currentWidget() is expected_widget
                assert btn.isChecked()

            # Warning banner visibility driven by dependencies_checked signal
            missing_ffmpeg = [
                DependencyStatus(name="FFmpeg", required=True, installed=False),
            ]
            win.settings_view.dependencies_checked.emit(missing_ffmpeg)
            assert not win.warning_container.isHidden()
            assert "FFmpeg" in win.warning_label.text()

            all_ok = [
                DependencyStatus(name="FFmpeg", required=True, installed=True, version="7.0"),
            ]
            win.settings_view.dependencies_checked.emit(all_ok)
            assert win.warning_container.isHidden()

            # library_changed -> rekordbox_view.set_tracks wiring (verifies Qt.ItemFlag fix)
            sample_tracks = [
                LibraryTrack(
                    path=str(tmp_path / "library" / "Rock Nacional" / "Soda - Persiana.mp3"),
                    filename="Soda - Persiana.mp3",
                    folder_genre="Rock Nacional",
                    size_bytes=5_000_000,
                    extension=".mp3",
                    artist="Soda Stereo",
                    title="Persiana Americana",
                    genre="Rock Nacional",
                    duration_sec=292.0,
                )
            ]
            win.library_view.library_changed.emit(sample_tracks)
            assert len(win.rekordbox_view.tracks) == 1

            win.close()

    def test_downloads_view_add_tracks_and_autoclassify(
        self, qapp: QApplication, tmp_path: Path
    ) -> None:
        cfg = AppConfig(output_dir=str(tmp_path / "library"))
        view = DownloadsView(cfg)
        items = [
            TrackItem(artist="Callejero Fino", title="Tu Turrito", genre="Sin Clasificar"),
            TrackItem(artist="Fisher", title="Losing It", genre="Sin Clasificar"),
            TrackItem(artist="Soda Stereo", title="De Música Ligera", genre="Rock Nacional"),
        ]
        view.add_tracks(items)
        assert view.table.rowCount() == 3
        assert len(view.tracks) == 3

        view._autoclassify_queue()
        assert view.tracks[0].genre == "RKT y Turreo"
        assert view.tracks[1].genre == "Tech House"
        assert view.tracks[2].genre == "Rock Nacional"
        assert view.table.item(0, DownloadsView.COL_GENRE).text() == "RKT y Turreo"
        assert view.table.item(1, DownloadsView.COL_GENRE).text() == "Tech House"
        view.close()

    def test_theme_switching_and_persistence(self, qapp: QApplication, tmp_path: Path) -> None:
        cfg_path = tmp_path / "settings.json"
        cfg = AppConfig(output_dir=str(tmp_path / "library"), theme="invalid_theme")
        cfg.save(cfg_path)
        reloaded = AppConfig.load(cfg_path)
        assert reloaded.theme == "dark"

        assert get_stylesheet("dark") == DARK_STYLESHEET
        assert get_stylesheet("light") == LIGHT_STYLESHEET

        with patch.object(SettingsView, "check_dependencies_async", return_value=None), patch.object(
            AppConfig, "save", return_value=cfg_path
        ) as mock_save:
            win = MainWindow(config=reloaded)
            assert win.config.theme == "dark"
            assert "Tema claro" in win.btn_theme_toggle.text()

            win.btn_theme_toggle.click()
            assert win.config.theme == "light"
            assert qapp.styleSheet() == LIGHT_STYLESHEET
            assert "Tema oscuro" in win.btn_theme_toggle.text()
            assert win.settings_view.theme_combo.currentData() == "light"
            assert mock_save.call_count == 1

            win.btn_theme_toggle.click()
            assert win.config.theme == "dark"
            assert qapp.styleSheet() == DARK_STYLESHEET
            assert win.settings_view.theme_combo.currentData() == "dark"
            assert mock_save.call_count == 2

            win.close()
