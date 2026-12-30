"""Unit tests for musicdownloader.core.dedup."""

from __future__ import annotations

from pathlib import Path

from mutagen.id3 import ID3, TIT2, TPE1

from musicdownloader.core.dedup import DuplicateTracker, track_keys
from musicdownloader.core.models import TrackItem


def _make_minimal_mp3(path: Path, *, artist: str = "", title: str = "") -> Path:
    """Create a tiny valid MPEG1 Layer III file with optional ID3v2.3 tags."""
    frame_header = bytes([0xFF, 0xFB, 0x90, 0x00])
    mp3_frame = frame_header + b"\x00" * (417 - 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(mp3_frame * 3)
    if artist or title:
        tags = ID3()
        if artist:
            tags.add(TPE1(encoding=3, text=[artist]))
        if title:
            tags.add(TIT2(encoding=3, text=[title]))
        tags.save(str(path), v2_version=3)
    return path


class TestTrackKeys:
    def test_generates_normal_and_inverted_keys(self) -> None:
        keys = track_keys("Héctor & Tito", "Báilame", "https://YOUTU.BE/ABC")
        assert "url:https://youtu.be/abc" in keys
        assert "hector tito bailame" in keys
        assert "bailame hector tito" in keys

    def test_single_field_or_empty(self) -> None:
        assert track_keys("", "Solo Song") == {"solo song"}
        assert track_keys("", "", "") == set()


class TestDuplicateTracker:
    def test_load_archive_handles_tracks_and_urls(self, tmp_path: Path) -> None:
        archive = tmp_path / "descargados.txt"
        archive.write_text(
            "Soda Stereo - De Música Ligera\n"
            "\n"
            "url:https://YouTube.com/watch?v=ABC123\n"
            "Bad Bunny - Tití Me Preguntó (Video Oficial)\n",
            encoding="utf-8",
        )
        tracker = DuplicateTracker(archive)
        assert tracker.load_archive() == 3

        assert tracker.is_duplicate(TrackItem(artist="soda stereo", title="de musica ligera"))
        # Inverted order still matches
        assert tracker.is_duplicate(TrackItem(artist="De Musica Ligera", title="Soda Stereo"))
        # Punctuation and accents ignored
        assert tracker.is_duplicate(TrackItem(artist="Bad Bunny!", title="Titi Me Pregunto"))
        # URL matching is case-insensitive
        assert tracker.is_duplicate(
            TrackItem(artist="", title="", url="https://youtube.com/watch?v=abc123")
        )
        assert not tracker.is_duplicate(TrackItem(artist="Duki", title="Givenchy"))

    def test_load_archive_missing_file_returns_zero(self, tmp_path: Path) -> None:
        tracker = DuplicateTracker(tmp_path / "missing.txt")
        assert tracker.load_archive() == 0

    def test_load_library_dir_scans_filenames_and_tags(self, tmp_path: Path) -> None:
        genre_dir = tmp_path / "Rock Nacional"
        _make_minimal_mp3(
            genre_dir / "Soda Stereo - Persiana Americana.mp3",
            artist="Soda Stereo",
            title="Persiana Americana",
        )
        _make_minimal_mp3(
            genre_dir / "track_01.mp3",
            artist="Charly García",
            title="Rezo por Vos",
        )
        # Non-audio file ignored
        (genre_dir / "notes.txt").write_text("ignore me", encoding="utf-8")

        tracker = DuplicateTracker()
        added = tracker.load_library_dir(tmp_path, read_tags=True)
        assert added == 2

        # Filename match + inverted
        assert tracker.is_duplicate(TrackItem(artist="Persiana Americana", title="Soda Stereo"))
        # Tag match even though filename was generic
        assert tracker.is_duplicate(TrackItem(artist="Charly Garcia", title="Rezo por Vos"))
        assert not tracker.is_duplicate(TrackItem(artist="Fito Paez", title="El Amor Después del Amor"))

    def test_mark_seen_and_record_completed_persist_to_archive(self, tmp_path: Path) -> None:
        archive = tmp_path / "sub" / "descargados.txt"
        tracker = DuplicateTracker(archive)

        queued = TrackItem(artist="La Konga", title="Universo Paralelo")
        assert not tracker.is_duplicate(queued)
        tracker.mark_seen(queued)
        assert tracker.is_duplicate(TrackItem(artist="universo paralelo", title="la konga"))
        assert not archive.exists()

        done_track = TrackItem(artist="Fisher", title="Losing It")
        done_url = TrackItem(artist="", title="", url="https://youtu.be/onlyurl")
        tracker.record_completed(done_track)
        tracker.record_completed(done_url)

        lines = archive.read_text(encoding="utf-8").splitlines()
        assert lines == ["Fisher - Losing It", "url:https://youtu.be/onlyurl"]

        reloaded = DuplicateTracker(archive)
        assert reloaded.load_archive() == 2
        assert reloaded.is_duplicate(TrackItem(artist="fisher", title="losing it"))
        assert reloaded.is_duplicate(TrackItem(artist="", title="", url="https://youtu.be/ONLYURL"))
