"""Unit tests for musicdownloader.core.csv_io."""

from __future__ import annotations

from pathlib import Path

from musicdownloader.core.csv_io import (
    export_tracks_to_csv,
    parse_text_list,
    read_tracks_from_csv,
)
from musicdownloader.core.models import TrackItem


class TestReadTracksFromCsv:
    def test_missing_or_empty_file_returns_empty_list(self, tmp_path: Path) -> None:
        assert read_tracks_from_csv(tmp_path / "does_not_exist.csv") == []
        empty = tmp_path / "empty.csv"
        empty.write_text("   \n\n", encoding="utf-8")
        assert read_tracks_from_csv(empty) == []

    def test_utf8_sig_spanish_headers(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "mi_lista.csv"
        csv_file.write_text(
            "Artista,Canción,Género,URL\n"
            "Soda Stereo,De Música Ligera,Rock Nacional,\n"
            "Damas Gratis,Laura,Cumbia Villera,https://youtu.be/abc123\n",
            encoding="utf-8-sig",
        )
        tracks = read_tracks_from_csv(csv_file)
        assert len(tracks) == 2
        assert tracks[0].artist == "Soda Stereo"
        assert tracks[0].title == "De Música Ligera"
        assert tracks[0].genre == "Rock Nacional"
        assert tracks[0].url == ""
        assert tracks[1].url == "https://youtu.be/abc123"
        assert tracks[1].genre == "Cumbia Villera"

    def test_semicolon_delimiter_and_english_headers(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "party_set.csv"
        csv_file.write_text(
            "Artist;Title;Folder;Link\n"
            "Fisher;Losing It;Tech House;\n"
            "Bad Bunny;Tití Me Preguntó;;https://youtube.com/watch?v=xyz\n",
            encoding="utf-8",
        )
        tracks = read_tracks_from_csv(csv_file, default_genre="Warmup")
        assert len(tracks) == 2
        assert tracks[0].artist == "Fisher"
        assert tracks[0].title == "Losing It"
        assert tracks[0].genre == "Tech House"
        assert tracks[1].genre == "Warmup"
        assert tracks[1].url == "https://youtube.com/watch?v=xyz"

    def test_fallback_genre_from_filename_stem(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "cumbia_vieja.csv"
        csv_file.write_text(
            "artista,cancion\n"
            "Yerba Brava,La Cumbia de los Trapos\n",
            encoding="utf-8",
        )
        tracks = read_tracks_from_csv(csv_file)
        assert len(tracks) == 1
        assert tracks[0].genre == "cumbia vieja"

    def test_malformed_backslash_escaped_quotes(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "escaped.csv"
        csv_file.write_text(
            "artista,cancion,genero\n"
            '"Héctor \\"El Father\\"",Sola,Reggaetón Old School\n'
            '"Daddy Yankee","Gasolina (\\"Remix\\")",Reggaetón Old School\n',
            encoding="utf-8",
        )
        tracks = read_tracks_from_csv(csv_file)
        assert len(tracks) == 2
        assert tracks[0].artist == 'Héctor "El Father"'
        assert tracks[0].title == "Sola"
        assert tracks[1].title == 'Gasolina ("Remix")'

    def test_single_column_artist_dash_song(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "single.csv"
        csv_file.write_text(
            "track\n"
            "Callejero Fino - Tu Turrito\n"
            "https://youtu.be/onlyurl\n",
            encoding="utf-8",
        )
        tracks = read_tracks_from_csv(csv_file, default_genre="RKT y Turreo")
        assert len(tracks) == 2
        assert tracks[0].artist == "Callejero Fino"
        assert tracks[0].title == "Tu Turrito"
        assert tracks[0].genre == "RKT y Turreo"
        assert tracks[1].artist == ""
        assert tracks[1].title == ""
        assert tracks[1].url == "https://youtu.be/onlyurl"

    def test_unrecognized_headers_fallback(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "weird.csv"
        csv_file.write_text(
            "col_a,col_b,col_c\n"
            "La Konga,Universo Paralelo,Cuarteto\n",
            encoding="utf-8",
        )
        tracks = read_tracks_from_csv(csv_file)
        assert len(tracks) == 1
        assert tracks[0].artist == "La Konga"
        assert tracks[0].title == "Universo Paralelo"
        assert tracks[0].genre == "Cuarteto"

    def test_url_accidentally_in_artist_column(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "url_artist.csv"
        csv_file.write_text(
            "artist,title\n"
            "https://youtu.be/inartist,\n",
            encoding="utf-8",
        )
        tracks = read_tracks_from_csv(csv_file, default_genre="Mix")
        assert len(tracks) == 1
        assert tracks[0].artist == ""
        assert tracks[0].url == "https://youtu.be/inartist"


class TestParseTextList:
    def test_parses_mixed_lines_skips_comments_and_blanks(self) -> None:
        raw = """
        # Comentario ignorado

        Soda Stereo - Persiana Americana
        Damas Gratis - Me Vas a Extrañar | Cumbia Villera
        https://www.youtube.com/watch?v=12345
        Plain Search Term
        """
        items = parse_text_list(raw, default_genre="General")
        assert len(items) == 4
        assert (items[0].artist, items[0].title, items[0].genre) == (
            "Soda Stereo",
            "Persiana Americana",
            "General",
        )
        assert (items[1].artist, items[1].title, items[1].genre) == (
            "Damas Gratis",
            "Me Vas a Extrañar",
            "Cumbia Villera",
        )
        assert (items[2].artist, items[2].title, items[2].url, items[2].genre) == (
            "",
            "",
            "https://www.youtube.com/watch?v=12345",
            "General",
        )
        assert (items[3].artist, items[3].title, items[3].genre) == (
            "",
            "Plain Search Term",
            "General",
        )


class TestExportCsvRoundtrip:
    def test_export_and_reimport_preserves_quotes_accents_and_urls(self, tmp_path: Path) -> None:
        original = [
            TrackItem(
                artist='Héctor "El Father"',
                title="Sola, Remix",
                genre="Reggaetón Old School",
                url="",
            ),
            TrackItem(
                artist="Los Palmeras",
                title="El Bombón Asesino",
                genre="Cumbia Santafesina y Clásica",
                url="https://youtu.be/bombon",
            ),
        ]
        out = tmp_path / "nested" / "export.csv"
        returned = export_tracks_to_csv(original, out)
        assert returned == out
        assert out.exists()
        # Written with UTF-8 BOM for Excel compatibility
        assert out.read_bytes().startswith(b"\xef\xbb\xbf")

        loaded = read_tracks_from_csv(out)
        assert len(loaded) == len(original)
        for src, dst in zip(original, loaded):
            assert dst.artist == src.artist
            assert dst.title == src.title
            assert dst.genre == src.genre
            assert dst.url == src.url
