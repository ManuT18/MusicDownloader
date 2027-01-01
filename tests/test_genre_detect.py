# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de detección automática de género y lista dinámica de carpetas."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import app
from genre_detect import (
    DEFAULT_GENRES,
    construir_indice_artistas,
    detectar_genero,
    listar_generos,
)
from tags import escribir_tags_mp3


def _crear_mp3(destino: Path, *, artist: str, title: str, genre: str) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("FFmpeg no disponible")
    destino.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
        "-t", "0.5", "-c:a", "libmp3lame", "-b:a", "128k", str(destino),
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError("No se pudo crear MP3 de prueba")
    escribir_tags_mp3(destino, artist=artist, title=title, genre=genre)
    return destino


class TestGenreDetect(unittest.TestCase):
    def test_listar_generos_reads_subfolders_skips_hidden_and_rekordbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(listar_generos(root), list(DEFAULT_GENRES))
            for name in ("Rock Nacional", "Cumbia", "rekordbox", ".oculto"):
                (root / name).mkdir()
            self.assertEqual(listar_generos(root), ["Cumbia", "Rock Nacional"])

    def test_construir_indice_artistas_and_detectar_genero_priority(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _crear_mp3(root / "Rock Nacional" / "De Música Ligera.mp3", artist="Soda Stereo", title="De Música Ligera", genre="Rock Nacional")
            _crear_mp3(root / "Cumbia" / "Un Finde.mp3", artist="Ke Personajes, Big One", title="Un Finde", genre="Cumbia")
            _crear_mp3(root / "House y Tech House" / "Shiver.mp3", artist="John Summit", title="Shiver", genre="House y Tech House")

            idx = construir_indice_artistas(root)
            # 1. Exact artist match from library
            self.assertEqual(detectar_genero(artist="Soda Stereo", indice_artistas=idx), "Rock Nacional")
            # 2. Collaborator fallback from library
            self.assertEqual(detectar_genero(query="Ke Personajes - Ya No Vuelvas", indice_artistas=idx), "Cumbia")
            # 3. External tags mapped through rules, ignoring generic "Music"
            self.assertEqual(
                detectar_genero(artist="Artista Nuevo", tags_externos=["Music", "Melodic Techno"], indice_artistas=idx),
                "Techno y Melodic",
            )
            # 4. Explicit genre keyword in title/query
            self.assertEqual(detectar_genero(query="Tema Nuevo (Versión Cumbia)", indice_artistas=idx), "Cumbia")
            self.assertEqual(detectar_genero(query="Callejero Fino - Tema RKT", indice_artistas=idx), "RKT y Turreo")
            # 5. Unknown stays empty (never guesses blindly)
            self.assertEqual(detectar_genero(query="Artista Desconocido - Sin Datos", indice_artistas=idx), "")
            # 6. Word boundary: "rap" does not falsely match "trap" or "rhapsody"
            self.assertEqual(detectar_genero(tags_externos=["Bohemian Rhapsody"], indice_artistas=idx), "")

    def test_app_auto_detects_genre_on_add_and_respects_manual_override(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _crear_mp3(root / "Cuarteto" / "La Morocha.mp3", artist="Luck Ra", title="La Morocha", genre="Cuarteto")
            api = app.Api(root, max_hilos_red=1)
            self.assertEqual(api.get_genres(), ["Cuarteto"])

            # Empty genre -> auto-detected on add
            res = api.add_songs("Luck Ra - Hola Perdida\nArtista Raro - Tema X")
            self.assertEqual(res["added"], 2)
            items = api.get_state()["items"]
            self.assertEqual(items[0]["genre"], "Cuarteto")
            self.assertEqual(items[1]["genre"], "")

            # Manual genre on add wins over auto-detection
            res2 = api.add_songs("Luck Ra - Otro Tema", genre="Bailongo y Fiesta")
            self.assertEqual(res2["added"], 1)
            self.assertEqual(api.get_state()["items"][2]["genre"], "Bailongo y Fiesta")

            # Explicit clear disables auto-detection fallback at download time
            api.set_item_genre(items[0]["id"], "")
            captured: dict = {}

            def fake_dl(query, carpeta_destino, **kwargs):
                captured["genero"] = kwargs.get("genero")
                captured["has_resolver"] = kwargs.get("resolve_genre") is not None
                dest = Path(carpeta_destino) / "Hola Perdida.mp3"
                dest.write_bytes(b"mp3")
                return dest

            with patch.object(app, "descargar_cancion", side_effect=fake_dl):
                outcome = api._execute_attempt(items[0]["id"], "Luck Ra - Hola Perdida", "", True, 0)
            self.assertEqual(outcome, app.ItemState.DONE)
            self.assertEqual(captured["genero"], "")
            self.assertFalse(captured["has_resolver"])

    def test_playlist_hint_fallback_and_set_missing_genres(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _crear_mp3(root / "Rock Nacional" / "Signos.mp3", artist="Soda Stereo", title="Signos", genre="Rock Nacional")
            api = app.Api(root, max_hilos_red=1)

            fake_playlist = {
                "source": "ytdlp",
                "title": "Tech House 2026 Mix",
                "queries": ["Soda Stereo - De Música Ligera", "Artista Nuevo - Groove X"],
                "tags": [],
                "warning": "",
            }
            with (
                patch.object(app, "es_url_expandible", return_value=True),
                patch.object(app, "resolver_url_playlist", return_value=fake_playlist),
            ):
                res = api.add_songs("https://www.youtube.com/playlist?list=PL123")
            self.assertEqual(res["added"], 2)
            items = api.get_state()["items"]
            # Biblioteca local manda sobre el título de la playlist
            self.assertEqual(items[0]["genre"], "Rock Nacional")
            # Artista nuevo hereda género inferido del título de la playlist
            self.assertEqual(items[1]["genre"], "House y Tech House")

            # Agregar una fila sin pista y probar asignación masiva
            api.add_songs("Otro Nuevo - Sin Genero")
            items = api.get_state()["items"]
            self.assertEqual(items[2]["genre"], "")
            bulk = api.set_missing_genres("Cumbia")
            self.assertEqual(bulk, {"ok": True, "updated": 1, "genre": "Cumbia"})
            self.assertEqual(api.get_state()["items"][0]["genre"], "Rock Nacional")
            self.assertEqual(api.get_state()["items"][2]["genre"], "Cumbia")


if __name__ == "__main__":
    unittest.main()
