"""Unit tests for musicdownloader.core.text_utils."""

from __future__ import annotations

import pytest

from musicdownloader.core.text_utils import (
    clean_display_text,
    fold_unicode,
    is_url,
    normalize_key,
    sanitize_filename,
    split_artist_title,
)


class TestFoldUnicode:
    def test_replaces_fullwidth_punctuation(self) -> None:
        raw = "Artist ｜ Song ⧸ Edit ／ Mix ＊ ？ ＂Title＂ – — ‘a’ “b”"
        assert fold_unicode(raw) == "Artist | Song / Edit / Mix * ? \"Title\" - - 'a' \"b\""

    def test_preserves_regular_text_and_accents(self) -> None:
        raw = "Héctor El Father - Sola (Canción)"
        assert fold_unicode(raw) == raw


class TestCleanDisplayText:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Song Name (Video Oficial)", "Song Name"),
            ("Song Name [Official Music Video]", "Song Name"),
            ("Song Name (Official Audio) [HD]", "Song Name"),
            ("Song Name (Audio Oficial) (4K)", "Song Name"),
            ("Song Name [Lyric Video]", "Song Name"),
            ("Song Name (Letra / Lyrics)", "Song Name"),
            ("Song Name (Official Lyric Visualizer)", "Song Name"),
            ("Song Name (Remastered 2024)", "Song Name"),
            ("Song Name [320 kbps] [HQ]", "Song Name"),
            ("Song Name (Radio Edit) (Explicit)", "Song Name"),
            ("Song Name (Video Oficial) | Leader Music", "Song Name"),
            ("Song Name | Official Video", "Song Name"),
            ("Song Name｜Audio Oficial", "Song Name"),
            ("Song Name │ YHLQMDLG", "Song Name"),
            ("Song Name | Debí Tirar Más Fotos", "Song Name"),
            ("Song Name | R.H.L.M. 2", "Song Name"),
            ("01. First Track (Audio)", "First Track"),
            ("12 - Twelfth Track [HD]", "Twelfth Track"),
            ('Héctor \\"El Father\\" - Sola', 'Héctor "El Father" - Sola'),
        ],
    )
    def test_strips_youtube_noise(self, raw: str, expected: str) -> None:
        assert clean_display_text(raw) == expected

    def test_empty_string(self) -> None:
        assert clean_display_text("") == ""

    def test_nested_and_repeated_noise_tags(self) -> None:
        raw = "03. Mi Tema (Video Oficial) [HD] [Lyrics] | Official Video"
        assert clean_display_text(raw) == "Mi Tema"


class TestNormalizeKey:
    def test_ignores_accents_case_and_punctuation(self) -> None:
        k1 = normalize_key("Héctor & Tito - Báilame (Video Oficial)")
        k2 = normalize_key("hector tito bailame")
        assert k1 == k2

    def test_strips_featuring_tokens(self) -> None:
        k1 = normalize_key("Bad Bunny ft. Feid - Perro Negro")
        k2 = normalize_key("Bad Bunny feat. Feid - Perro Negro")
        k3 = normalize_key("Bad Bunny featuring Feid - Perro Negro")
        k4 = normalize_key("Bad Bunny Feid - Perro Negro")
        assert k1 == k2 == k3 == k4

    def test_empty_returns_empty(self) -> None:
        assert normalize_key("") == ""


class TestSplitArtistTitle:
    def test_splits_hyphen_separator(self) -> None:
        assert split_artist_title("Soda Stereo - De Música Ligera (Video Oficial)") == (
            "Soda Stereo",
            "De Música Ligera",
        )

    def test_splits_pipe_separator(self) -> None:
        assert split_artist_title("Duki | Givenchy [HD]") == ("Duki", "Givenchy")

    def test_splits_double_dash_separator(self) -> None:
        assert split_artist_title("Bizarrap--Quevedo") == ("Bizarrap", "Quevedo")

    def test_fullwidth_dash_and_pipe_folded(self) -> None:
        assert split_artist_title("Artist – Title") == ("Artist", "Title")
        assert split_artist_title("Artist ｜ Title") == ("Artist", "Title")

    def test_no_separator_returns_empty_artist(self) -> None:
        assert split_artist_title("Solo Title (Official Audio)") == ("", "Solo Title")


class TestSanitizeFilename:
    @pytest.mark.parametrize("reserved", ["CON", "prn", "Aux", "NUL", "COM1", "com9", "LPT1", "lpt9"])
    def test_prefixes_windows_reserved_names(self, reserved: str) -> None:
        result = sanitize_filename(reserved)
        assert result == f"_{reserved}"

    def test_replaces_invalid_chars_and_collapses_underscores(self) -> None:
        result = sanitize_filename('Bad: Name*?<>|"\\/Here\x00Now')
        assert result == "Bad_ Name_Here_Now"
        for ch in '\\/:*?"<>|\x00':
            assert ch not in result

    def test_respects_max_len_and_strips_trailing_dots_spaces(self) -> None:
        long_name = "a" * 50 + "   " + "b" * 20
        result = sanitize_filename(long_name, max_len=52)
        assert len(result) <= 52
        assert not result.endswith((" ", "."))

    def test_empty_or_dots_falls_back_to_track(self) -> None:
        assert sanitize_filename("") == "track"
        assert sanitize_filename(" ... ") == "track"

    def test_fullwidth_slash_becomes_underscore(self) -> None:
        assert sanitize_filename("AC⧸DC - Thunderstruck") == "AC_DC - Thunderstruck"


class TestIsUrl:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("https://www.youtube.com/watch?v=abc", True),
            ("  HTTP://youtu.be/xyz  ", True),
            ("www.youtube.com/watch?v=abc", False),
            ("Soda Stereo - Persiana Americana", False),
            ("ftp://example.com/song.mp3", False),
            ("", False),
        ],
    )
    def test_is_url(self, text: str, expected: bool) -> None:
        assert is_url(text) is expected
