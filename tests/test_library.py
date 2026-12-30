"""Unit tests for musicdownloader.core.library."""

from __future__ import annotations

from pathlib import Path

import pytest

from musicdownloader.core.library import (
    clean_track_metadata_in_place,
    cleanup_empty_dirs,
    cleanup_leftovers,
    find_duplicates,
    organize_by_genre,
    scan_library,
    suggest_subgenre,
)
from musicdownloader.core.metadata import read_audio_tags, write_audio_tags
from musicdownloader.core.models import LibraryTrack


def _make_mp3(
    path: Path,
    *,
    artist: str = "",
    title: str = "",
    genre: str = "",
    frames: int = 300,
) -> Path:
    """Create a valid minimal MP3 (~125 KB with 300 frames) with optional ID3v2.3 tags."""
    frame_header = bytes([0xFF, 0xFB, 0x90, 0x00])
    frame = frame_header + b"\x00" * (417 - 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(frame * frames)
    if artist or title or genre:
        write_audio_tags(path, artist=artist, title=title, genre=genre)
    return path


class TestSuggestSubgenre:
    @pytest.mark.parametrize(
        ("artist", "title", "expected"),
        [
            ("Callejero Fino", "Tu Turrito", "RKT y Turreo"),
            ("Damas Gratis", "Laura", "Cumbia Villera"),
            ("Ke Personajes", "Un Finde", "Cumbia Cheta"),
            ("La Konga", "Universo Paralelo", "Cuarteto"),
            ("Soda Stereo", "Persiana Americana", "Rock Nacional"),
            ("Fisher", "Losing It", "Tech House"),
            ("Duki", "Givenchy", "Trap Latino"),
            ("Unknown Indie Artist", "Mystery Track", "Sin Clasificar"),
        ],
    )
    def test_classifies_known_artists_and_fallback(
        self, artist: str, title: str, expected: str
    ) -> None:
        assert suggest_subgenre(artist, title) == expected

    def test_custom_fallback(self) -> None:
        assert suggest_subgenre("Nobody", "Nothing", fallback="Mi Carpeta") == "Mi Carpeta"


class TestScanLibrary:
    def test_missing_directory_returns_empty(self, tmp_path: Path) -> None:
        assert scan_library(tmp_path / "nope") == []

    def test_detects_corrupt_tiny_generic_genre_and_dirty_title(self, tmp_path: Path) -> None:
        # 1. Valid track with generic "Music" genre and dirty YouTube title
        dirty = _make_mp3(
            tmp_path / "Rock Nacional" / "Soda Stereo - De Música Ligera (Video Oficial).mp3",
            artist="Soda Stereo",
            title="De Música Ligera (Video Oficial)",
            genre="Music",
        )
        # 2. Tiny file (< min_valid_size_kb)
        tiny = _make_mp3(
            tmp_path / "tiny.mp3",
            artist="Tiny",
            title="Too Small",
            genre="Cuarteto",
            frames=2,
        )
        # 3. Corrupt non-audio bytes even if > 100 KB
        corrupt = tmp_path / "corrupt.mp3"
        corrupt.write_bytes(b"X" * 120_000)

        tracks = scan_library(tmp_path, min_valid_size_kb=100)
        by_name = {t.filename: t for t in tracks}

        assert dirty.name in by_name
        d_track = by_name[dirty.name]
        assert d_track.is_corrupt is False
        assert d_track.folder_genre == "Rock Nacional"
        assert "género genérico" in d_track.issue_flags
        assert "título sucio" in d_track.issue_flags
        assert "sin carátula" in d_track.issue_flags

        t_track = by_name[tiny.name]
        assert t_track.is_corrupt is True
        assert "corrupto" in t_track.issue_flags

        c_track = by_name[corrupt.name]
        assert c_track.is_corrupt is True
        assert "corrupto" in c_track.issue_flags


class TestFindDuplicates:
    def test_detects_normal_and_inverted_duplicates(self) -> None:
        tracks = [
            LibraryTrack(
                path="/a/1.mp3",
                filename="Soda Stereo - De Música Ligera.mp3",
                folder_genre="Rock",
                size_bytes=500000,
                extension=".mp3",
                artist="Soda Stereo",
                title="De Música Ligera",
            ),
            LibraryTrack(
                path="/b/2.mp3",
                filename="De Musica Ligera - Soda Stereo (HD).mp3",
                folder_genre="Clásicos",
                size_bytes=510000,
                extension=".mp3",
                artist="De Musica Ligera",
                title="Soda Stereo (HD)",
            ),
            LibraryTrack(
                path="/c/3.mp3",
                filename="Duki - Givenchy.mp3",
                folder_genre="Trap",
                size_bytes=500000,
                extension=".mp3",
                artist="Duki",
                title="Givenchy",
            ),
        ]
        groups = find_duplicates(tracks)
        assert len(groups) == 1
        assert len(groups[0].tracks) == 2
        assert {t.path for t in groups[0].tracks} == {"/a/1.mp3", "/b/2.mp3"}

    def test_falls_back_to_filename_when_tags_missing(self) -> None:
        tracks = [
            LibraryTrack(
                path="/a/1.mp3",
                filename="Damas Gratis - Laura.mp3",
                folder_genre="Cumbia",
                size_bytes=500000,
                extension=".mp3",
            ),
            LibraryTrack(
                path="/b/2.mp3",
                filename="Laura - Damas Gratis.mp3",
                folder_genre="Fiesta",
                size_bytes=500000,
                extension=".mp3",
            ),
        ]
        groups = find_duplicates(tracks)
        assert len(groups) == 1
        assert len(groups[0].tracks) == 2


class TestCleanAndOrganize:
    def test_clean_track_metadata_in_place(self, tmp_path: Path) -> None:
        mp3 = _make_mp3(
            tmp_path / "Fisher - Losing It.mp3",
            artist="",
            title="Fisher - Losing It (Official Audio)",
            genre="Music",
        )
        track = LibraryTrack(
            path=str(mp3),
            filename=mp3.name,
            folder_genre="Sin Clasificar",
            size_bytes=mp3.stat().st_size,
            extension=".mp3",
            artist="",
            title="Fisher - Losing It (Official Audio)",
            genre="Music",
        )
        ok, new_artist, new_title, new_genre = clean_track_metadata_in_place(track)
        assert ok is True
        assert new_artist == "Fisher"
        assert new_title == "Losing It"
        assert new_genre == "Tech House"

        tags = read_audio_tags(mp3)
        assert tags["artist"] == "Fisher"
        assert tags["title"] == "Losing It"
        assert tags["genre"] == "Tech House"

    def test_organize_by_genre_moves_files_and_cleans_leftovers_and_empty_dirs(
        self, tmp_path: Path
    ) -> None:
        old_dir = tmp_path / "unsorted"
        mp3 = _make_mp3(
            old_dir / "Callejero Fino - Tu Turrito.mp3",
            artist="Callejero Fino",
            title="Tu Turrito",
            genre="Music",
        )
        # Leftovers and an empty nested directory
        (old_dir / "cover.webp").write_bytes(b"img")
        (old_dir / "partial.part").write_bytes(b"tmp")
        empty_nested = old_dir / "empty_sub"
        empty_nested.mkdir(parents=True, exist_ok=True)

        tracks = scan_library(tmp_path)
        assert len(tracks) == 1

        moved, errors = organize_by_genre(
            tracks,
            tmp_path,
            auto_classify_generic=True,
            sync_tags=True,
            remove_empty_dirs=True,
            remove_leftovers=True,
        )
        assert moved == 1
        assert errors == 0
        expected_dest = tmp_path / "RKT y Turreo" / mp3.name
        assert expected_dest.exists()
        assert not mp3.exists()
        assert not old_dir.exists()
        assert not empty_nested.exists()
        assert read_audio_tags(expected_dest)["genre"] == "RKT y Turreo"

    def test_cleanup_helpers_directly(self, tmp_path: Path) -> None:
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "thumb.jpg").write_bytes(b"x")
        (sub / "dl.ytdl").write_bytes(b"x")
        (sub / "keep.mp3").write_bytes(b"x")
        empty_dir = tmp_path / "empty" / "deep"
        empty_dir.mkdir(parents=True)

        assert cleanup_leftovers(tmp_path) == 2
        assert (sub / "keep.mp3").exists()
        assert not (sub / "thumb.jpg").exists()

        assert cleanup_empty_dirs(tmp_path) == 2
        assert not (tmp_path / "empty").exists()
        assert sub.exists()
