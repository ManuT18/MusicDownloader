"""Unit tests for musicdownloader.core.metadata."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from mutagen.id3 import ID3
from PIL import Image

from musicdownloader.core.metadata import (
    embed_cover_art,
    read_audio_tags,
    write_audio_tags,
)


def _create_dummy_mp3(path: Path, frames: int = 10) -> Path:
    """Write minimal valid MPEG1 Layer III 128kbps 44.1kHz stereo frames."""
    frame_header = bytes([0xFF, 0xFB, 0x90, 0x00])
    frame = frame_header + b"\x00" * (417 - 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(frame * frames)
    return path


def _create_png_image(path: Path) -> Path:
    img = Image.new("RGBA", (32, 32), color=(255, 0, 128, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    path.write_bytes(buf.getvalue())
    return path


class TestReadAudioTags:
    def test_missing_file_flagged_corrupt(self, tmp_path: Path) -> None:
        info = read_audio_tags(tmp_path / "missing.mp3")
        assert info["is_corrupt"] is True

    def test_corrupt_bytes_flagged_corrupt(self, tmp_path: Path) -> None:
        bad = tmp_path / "bad.mp3"
        bad.write_bytes(b"this is definitely not audio data")
        info = read_audio_tags(bad)
        assert info["is_corrupt"] is True

    def test_reads_technical_properties_from_valid_mp3(self, tmp_path: Path) -> None:
        mp3 = _create_dummy_mp3(tmp_path / "valid.mp3", frames=20)
        info = read_audio_tags(mp3)
        assert info["is_corrupt"] is False
        assert info["duration_sec"] > 0.0
        assert info["bitrate_kbps"] == 128
        assert info["sample_rate"] == 44100
        assert info["has_cover"] is False


class TestWriteAudioTags:
    def test_returns_false_for_missing_or_unsupported(self, tmp_path: Path) -> None:
        assert write_audio_tags(tmp_path / "missing.mp3", title="X") is False
        txt = tmp_path / "file.txt"
        txt.write_text("hello", encoding="utf-8")
        assert write_audio_tags(txt, title="X") is False

    def test_writes_id3v23_tags_and_cleans_values(self, tmp_path: Path) -> None:
        mp3 = _create_dummy_mp3(tmp_path / "song.mp3")
        ok = write_audio_tags(
            mp3,
            artist="Soda Stereo (Official Audio)",
            title="De Música Ligera [Video Oficial]",
            genre="Rock Nacional",
            album="Canción Animal (Remastered 2024)",
            year="1990",
            bpm="125",
            clean_values=True,
        )
        assert ok is True

        # Saved explicitly as ID3v2.3 for rekordbox / CDJ compatibility
        id3 = ID3(str(mp3))
        assert id3.version == (2, 3, 0)

        info = read_audio_tags(mp3)
        assert info["is_corrupt"] is False
        assert info["artist"] == "Soda Stereo"
        assert info["title"] == "De Música Ligera"
        assert info["genre"] == "Rock Nacional"
        assert info["album"] == "Canción Animal"
        assert info["year"] == "1990"
        assert info["bpm"] == "125"

    def test_partial_update_preserves_other_tags(self, tmp_path: Path) -> None:
        mp3 = _create_dummy_mp3(tmp_path / "partial.mp3")
        assert write_audio_tags(mp3, artist="Damas Gratis", title="Laura", genre="Music")
        assert write_audio_tags(mp3, genre="Cumbia Villera")

        info = read_audio_tags(mp3)
        assert info["artist"] == "Damas Gratis"
        assert info["title"] == "Laura"
        assert info["genre"] == "Cumbia Villera"


class TestEmbedCoverArt:
    def test_embeds_and_normalizes_png_to_jpeg_in_mp3(self, tmp_path: Path) -> None:
        mp3 = _create_dummy_mp3(tmp_path / "cover.mp3")
        png = _create_png_image(tmp_path / "art.png")

        assert embed_cover_art(mp3, png) is True

        info = read_audio_tags(mp3)
        assert info["has_cover"] is True

        id3 = ID3(str(mp3))
        assert id3.version == (2, 3, 0)
        apics = [frame for key, frame in id3.items() if key.startswith("APIC")]
        assert len(apics) == 1
        assert apics[0].mime == "image/jpeg"
        assert apics[0].type == 3
        assert apics[0].data.startswith(b"\xff\xd8\xff")  # JPEG magic bytes

    def test_missing_or_empty_image_returns_false(self, tmp_path: Path) -> None:
        mp3 = _create_dummy_mp3(tmp_path / "nocover.mp3")
        empty_img = tmp_path / "empty.jpg"
        empty_img.write_bytes(b"")

        assert embed_cover_art(mp3, tmp_path / "missing.jpg") is False
        assert embed_cover_art(tmp_path / "missing.mp3", empty_img) is False
        assert embed_cover_art(mp3, empty_img) is False
