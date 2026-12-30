"""Unit tests for musicdownloader.core.rekordbox."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote
import xml.etree.ElementTree as ET

from musicdownloader.core.models import LibraryTrack
from musicdownloader.core.rekordbox import (
    export_m3u8_playlists,
    export_rekordbox_xml,
    path_to_rekordbox_uri,
)


class TestPathToRekordboxUri:
    def test_encodes_spaces_and_accents(self, tmp_path: Path) -> None:
        track = tmp_path / "Reggaetón Old School" / "Héctor - Sola #1.mp3"
        uri = path_to_rekordbox_uri(track)
        assert uri.startswith("file://localhost/")
        assert "%20" in uri
        assert "%23" in uri
        assert " " not in uri
        expected_posix = track.resolve().as_posix()
        if not expected_posix.startswith("/"):
            expected_posix = "/" + expected_posix
        assert unquote(uri.removeprefix("file://localhost")) == expected_posix

    def test_handles_windows_style_drive_path(self) -> None:
        class _FakeWindowsPath:
            def __init__(self, raw: str) -> None:
                self._raw = raw

            def resolve(self) -> "_FakeWindowsPath":
                return self

            def as_posix(self) -> str:
                return self._raw

        with patch(
            "musicdownloader.core.rekordbox.Path",
            return_value=_FakeWindowsPath("C:/Users/DJ/Música Set/Track 1.mp3"),
        ):
            uri = path_to_rekordbox_uri("C:\\Users\\DJ\\Música Set\\Track 1.mp3")

        assert uri.startswith("file://localhost/C:/Users/DJ/")
        assert "C:/" in uri  # Drive colon preserved
        assert "%20" in uri
        assert "%C3%BA" in uri  # ú encoded


class TestExportM3u8Playlists:
    def test_exports_per_genre_and_master_playlist_excluding_corrupt(self, tmp_path: Path) -> None:
        music_dir = tmp_path / "music"
        export_dir = tmp_path / "music" / "playlists"
        tracks = [
            LibraryTrack(
                path=str(music_dir / "Rock" / "Soda Stereo - Persiana Americana.mp3"),
                filename="Soda Stereo - Persiana Americana.mp3",
                folder_genre="Rock",
                size_bytes=5_000_000,
                extension=".mp3",
                artist="Soda Stereo",
                title="Persiana Americana",
                genre="Rock",
                duration_sec=292.4,
            ),
            LibraryTrack(
                path=str(music_dir / "Cuarteto" / "La Konga - Universo Paralelo.mp3"),
                filename="La Konga - Universo Paralelo.mp3",
                folder_genre="Cuarteto",
                size_bytes=4_000_000,
                extension=".mp3",
                artist="La Konga",
                title="Universo Paralelo",
                genre="Cuarteto",
                duration_sec=210.0,
            ),
            LibraryTrack(
                path=str(music_dir / "Rock" / "Broken.mp3"),
                filename="Broken.mp3",
                folder_genre="Rock",
                size_bytes=100,
                extension=".mp3",
                artist="Bad",
                title="File",
                genre="Rock",
                is_corrupt=True,
            ),
        ]

        created = export_m3u8_playlists(
            tracks,
            export_dir,
            include_all_playlist=True,
            use_relative_paths=False,
        )
        names = [p.name for p in created]
        assert names[0] == "00 - Toda la Biblioteca.m3u8"
        assert "Cuarteto.m3u8" in names
        assert "Rock.m3u8" in names

        all_text = (export_dir / "00 - Toda la Biblioteca.m3u8").read_text(encoding="utf-8")
        assert all_text.startswith("#EXTM3U\n")
        assert "#EXTINF:210,La Konga - Universo Paralelo" in all_text
        assert "#EXTINF:292,Soda Stereo - Persiana Americana" in all_text
        assert "Broken.mp3" not in all_text

    def test_relative_paths_option(self, tmp_path: Path) -> None:
        export_dir = tmp_path
        song = tmp_path / "Tech House" / "Fisher - Losing It.mp3"
        tracks = [
            LibraryTrack(
                path=str(song),
                filename=song.name,
                folder_genre="Tech House",
                size_bytes=5_000_000,
                extension=".mp3",
                artist="Fisher",
                title="Losing It",
                genre="Tech House",
                duration_sec=248.0,
            )
        ]
        export_m3u8_playlists(
            tracks,
            export_dir,
            include_all_playlist=False,
            use_relative_paths=True,
        )
        text = (export_dir / "Tech House.m3u8").read_text(encoding="utf-8")
        assert "Tech House/Fisher - Losing It.mp3" in text


class TestExportRekordboxXml:
    def test_valid_dj_playlists_xml_excludes_corrupt_tracks(self, tmp_path: Path) -> None:
        tracks = [
            LibraryTrack(
                path=str(tmp_path / "Tech House" / "Fisher - Losing It.mp3"),
                filename="Fisher - Losing It.mp3",
                folder_genre="Tech House",
                size_bytes=8_000_000,
                extension=".mp3",
                artist="Fisher",
                title="Losing It",
                genre="Tech House",
                duration_sec=248.6,
                bitrate_kbps=320,
                sample_rate=44100,
                album="Losing It - Single",
                year="2018-07-13",
                bpm="125",
            ),
            LibraryTrack(
                path=str(tmp_path / "Rock Nacional" / "Soda Stereo - De Música Ligera.flac"),
                filename="Soda Stereo - De Música Ligera.flac",
                folder_genre="Rock Nacional",
                size_bytes=25_000_000,
                extension=".flac",
                artist="Soda Stereo",
                title="De Música Ligera",
                genre="Rock Nacional",
                duration_sec=212.0,
                bitrate_kbps=1000,
                sample_rate=44100,
                bpm="invalid",
            ),
            LibraryTrack(
                path=str(tmp_path / "Corrupt" / "bad.mp3"),
                filename="bad.mp3",
                folder_genre="Corrupt",
                size_bytes=50,
                extension=".mp3",
                is_corrupt=True,
            ),
        ]
        out_xml = tmp_path / "export" / "rekordbox.xml"
        returned = export_rekordbox_xml(tracks, out_xml, root_folder_name="MiColeccion")
        assert returned == out_xml
        assert out_xml.exists()

        tree = ET.parse(out_xml)
        root = tree.getroot()
        assert root.tag == "DJ_PLAYLISTS"
        assert root.attrib["Version"] == "1.0.0"

        product = root.find("PRODUCT")
        assert product is not None
        assert product.attrib["Name"] == "rekordbox"

        collection = root.find("COLLECTION")
        assert collection is not None
        assert collection.attrib["Entries"] == "2"

        xml_tracks = collection.findall("TRACK")
        assert len(xml_tracks) == 2

        t1 = xml_tracks[0].attrib
        assert t1["TrackID"] == "1"
        assert t1["Name"] == "Losing It"
        assert t1["Artist"] == "Fisher"
        assert t1["Album"] == "Losing It - Single"
        assert t1["Genre"] == "Tech House"
        assert t1["Kind"] == "MP3 File"
        assert t1["Size"] == "8000000"
        assert t1["TotalTime"] == "249"
        assert t1["BitRate"] == "320"
        assert t1["SampleRate"] == "44100"
        assert t1["Year"] == "2018"
        assert t1["AverageBpm"] == "125.00"
        assert t1["Location"].startswith("file://localhost/")

        t2 = xml_tracks[1].attrib
        assert t2["Kind"] == "FLAC File"
        assert "AverageBpm" not in t2  # invalid bpm safely omitted

        playlists = root.find("PLAYLISTS")
        assert playlists is not None
        root_node = playlists.find("NODE")
        assert root_node is not None
        assert root_node.attrib["Name"] == "ROOT"
        assert root_node.attrib["Type"] == "0"

        app_folder = root_node.find("NODE")
        assert app_folder is not None
        assert app_folder.attrib["Name"] == "MiColeccion"
        assert app_folder.attrib["Count"] == "2"

        genre_nodes = app_folder.findall("NODE")
        assert [n.attrib["Name"] for n in genre_nodes] == ["Rock Nacional", "Tech House"]
        assert genre_nodes[0].attrib["Type"] == "1"
        assert genre_nodes[0].attrib["Entries"] == "1"
        assert genre_nodes[0].find("TRACK").attrib["Key"] == "2"
        assert genre_nodes[1].find("TRACK").attrib["Key"] == "1"
