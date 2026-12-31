# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de comportamiento para Paso 5: tags limpios, artista en metadatos, carátula y géneros."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from mutagen.id3 import ID3
from PIL import Image

import app
from csv_import import parsear_csv_bytes
import downloader
from history import HistorialDescargas
from tags import escribir_tags_mp3, extraer_artista_titulo, limpiar_titulo


def _crear_mp3_silencio(destino: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("FFmpeg no disponible")
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=mono",
        "-t",
        "1",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "128k",
        str(destino),
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError("No se pudo generar MP3 de prueba")
    return destino


def _crear_imagen_bytes(fmt: str = "WEBP") -> bytes:
    img = Image.new("RGB", (64, 64), (251, 191, 36))
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class TestTags(unittest.TestCase):
    def test_limpiar_titulo_strips_youtube_noise_keeps_real_tags(self) -> None:
        self.assertEqual(limpiar_titulo("De Música Ligera (Official Video) [HD]"), "De Música Ligera")
        self.assertEqual(limpiar_titulo("One More Time (Audio Oficial)"), "One More Time")
        self.assertEqual(limpiar_titulo("Song Name [Official Music Video] (4K)"), "Song Name")
        self.assertEqual(limpiar_titulo("Track (Lyrics) (Official Visualizer)"), "Track")
        self.assertEqual(limpiar_titulo("Track (Club Remix)"), "Track (Club Remix)")
        self.assertEqual(limpiar_titulo("Amor clasificado │ Video Lyric"), "Amor clasificado")
        self.assertEqual(limpiar_titulo("Lo mejor del amor │ Video Lyric 2020"), "Lo mejor del amor")
        self.assertEqual(limpiar_titulo("Un dia sin ti │ Cd Una guitarra y una muchacha"), "Un dia sin ti")
        self.assertEqual(limpiar_titulo("Jurabas Tu ｜ Video con Letra"), "Jurabas Tu")
        self.assertEqual(limpiar_titulo("Se Parece mas a Ti [Video Lyric]"), "Se Parece mas a Ti")
        self.assertEqual(limpiar_titulo("Persiana Americana (Pseudo Video)"), "Persiana Americana")
        self.assertEqual(limpiar_titulo("Laura se te ve la tanga │ Video Clip Oficial"), "Laura se te ve la tanga")
        self.assertEqual(limpiar_titulo("Soy Sabalero ｜ Leader Music"), "Soy Sabalero")
        self.assertEqual(limpiar_titulo("Pepas (Audio)"), "Pepas")
        self.assertEqual(
            limpiar_titulo("Travesuras ｜ Audio Oficial Con Letra ｜ Reggaeton Nuevo 2014"),
            "Travesuras",
        )
        self.assertEqual(
            limpiar_titulo("Cuando No Era Cantante Remix , Official video"),
            "Cuando No Era Cantante Remix",
        )
        self.assertEqual(limpiar_titulo("¿Quién Se Tomó Todo El Vino？ (Live)"), "¿Quién Se Tomó Todo El Vino? (Live)")
        self.assertEqual(limpiar_titulo("La Carretera ⧸ Quien Dice"), "La Carretera / Quien Dice")
        self.assertEqual(limpiar_titulo("Un Finde ｜ CROSSOVER #2"), "Un Finde - CROSSOVER #2")
        self.assertEqual(
            extraer_artista_titulo(
                "Ke Personajes ＂Adiós Amor & Oye Mujer＂ Videoclip Oficial",
                consulta="Ke Personajes",
            ),
            ("Ke Personajes", "Adiós Amor & Oye Mujer"),
        )

    def test_extraer_artista_titulo_prefers_clean_title_and_artist(self) -> None:
        self.assertEqual(
            extraer_artista_titulo("Soda Stereo - De Música Ligera (Official Video)", canal="SodaStereoVEVO"),
            ("Soda Stereo", "De Música Ligera"),
        )
        self.assertEqual(
            extraer_artista_titulo("One More Time", canal="Daft Punk - Topic", consulta="Daft Punk - One More Time"),
            ("Daft Punk", "One More Time"),
        )
        self.assertEqual(
            extraer_artista_titulo("Beat It", canal="Michael Jackson", consulta="Michael Jackson - Beat It"),
            ("Michael Jackson", "Beat It"),
        )
        self.assertEqual(
            extraer_artista_titulo("Solo Titulo [HD]", canal="", consulta=""),
            ("", "Solo Titulo"),
        )
        # Canal Topic: el canal es la fuente exacta del artista aunque el título tenga " - "
        self.assertEqual(
            extraer_artista_titulo("Song - Part 1", canal="Real Artist - Topic", consulta="Real Artist - Song"),
            ("Real Artist", "Song - Part 1"),
        )

    def test_escribir_tags_id3v23_and_convert_webp_cover(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mp3 = _crear_mp3_silencio(Path(td) / "De Música Ligera.mp3")
            escribir_tags_mp3(
                mp3,
                artist="Soda Stereo",
                title="De Música Ligera",
                genre="Rock",
                cover_bytes=_crear_imagen_bytes("WEBP"),
                cover_mime="image/webp",
            )
            tags = ID3(str(mp3))
            self.assertEqual(tags.version[:2], (2, 3))
            self.assertEqual(str(tags.get("TPE1")), "Soda Stereo")
            self.assertEqual(str(tags.get("TIT2")), "De Música Ligera")
            self.assertEqual(str(tags.get("TCON")), "Rock")
            apics = tags.getall("APIC")
            self.assertEqual(len(apics), 1)
            self.assertEqual(apics[0].mime, "image/jpeg")

            # Sin género: no debe dejar "Music" ni el género anterior
            escribir_tags_mp3(mp3, artist="Soda Stereo", title="De Música Ligera", genre="")
            tags2 = ID3(str(mp3))
            self.assertNotIn("TCON", tags2)


class TestGenreAndSubfolders(unittest.TestCase):
    def test_csv_extracts_optional_genre_column(self) -> None:
        raw = (
            "Artist,Track Name,Genre\n"
            "Soda Stereo,De Música Ligera,Rock Nacional\n"
            "Daft Punk,One More Time,\n"
        ).encode("utf-8")
        res = parsear_csv_bytes(raw, "playlist.csv")
        self.assertEqual(res["queries"], ["Soda Stereo - De Música Ligera", "Daft Punk - One More Time"])
        self.assertEqual(
            res["entries"],
            [
                {"query": "Soda Stereo - De Música Ligera", "genre": "Rock Nacional"},
                {"query": "Daft Punk - One More Time", "genre": ""},
            ],
        )

    def test_history_detects_mp3_inside_genre_subfolders(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            rock_dir = out / "Rock"
            rock_dir.mkdir()
            mp3 = rock_dir / "De Música Ligera.mp3"
            mp3.write_bytes(b"mp3")

            h = HistorialDescargas(out)
            self.assertEqual(
                h.buscar_existente("Soda Stereo - De Musica Ligera", output_dir=out),
                "Rock/De Música Ligera.mp3",
            )
            h.registrar(
                "Soda Stereo - De Música Ligera",
                "Rock/De Música Ligera.mp3",
                url="https://youtu.be/abc12345678",
                title="De Música Ligera",
            )
            self.assertEqual(
                h.buscar_existente("https://youtu.be/abc12345678", output_dir=out),
                "Rock/De Música Ligera.mp3",
            )
            mp3.unlink()
            self.assertIsNone(h.buscar_existente("https://youtu.be/abc12345678", output_dir=out))

    def test_app_passes_genre_and_allows_editing_before_download(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            api = app.Api(out, max_hilos_red=1)
            res = api.add_songs("Daft Punk - One More Time", genre="House")
            self.assertEqual(res["added"], 1)
            item = api.get_state()["items"][0]
            self.assertEqual(item["genre"], "House")

            edit_res = api.set_item_genre(item["id"], "French House")
            self.assertTrue(edit_res["ok"])
            self.assertEqual(api.get_state()["items"][0]["genre"], "French House")

            captured: dict = {}

            def fake_download(query, carpeta_destino, **kwargs):
                captured["genero"] = kwargs.get("genero")
                sub = Path(carpeta_destino) / "French House"
                sub.mkdir(parents=True, exist_ok=True)
                dest = sub / "One More Time.mp3"
                dest.write_bytes(b"mp3")
                kwargs["on_metadata"]({
                    "url": "https://youtu.be/FGBhQbmPwH8",
                    "title": "One More Time",
                    "artist": "Daft Punk",
                    "genre": "French House",
                    "channel": "Daft Punk - Topic",
                    "filename": "French House/One More Time.mp3",
                })
                return dest

            with patch.object(app, "descargar_cancion", side_effect=fake_download):
                api.start_queue()
                deadline = time.time() + 3.0
                while api.get_state()["running"] and time.time() < deadline:
                    time.sleep(0.02)

            self.assertEqual(captured["genero"], "French House")
            self.assertEqual(
                api.history.buscar_existente("https://youtu.be/FGBhQbmPwH8", output_dir=out),
                "French House/One More Time.mp3",
            )
            # Una vez terminada, no debe permitir cambiar el género (consistente con la UI)
            self.assertFalse(api.set_item_genre(item["id"], "Techno")["ok"])

    def test_duplicate_download_does_not_create_empty_genre_folder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            fake_entry = {
                "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk",
                "title": "Song Title",
                "channel": "Artist - Topic",
                "duration": 200,
            }
            with (
                patch.object(downloader, "_buscar_candidatos", return_value=[fake_entry]),
                patch.object(downloader.shutil, "which", return_value="ffmpeg"),
            ):
                with self.assertRaises(downloader.YaDescargadaError):
                    downloader.descargar_cancion(
                        "Artist - Song Title",
                        carpeta_destino=out,
                        genero="Fantasma",
                        check_duplicate=lambda url, title: "Fantasma/Song Title.mp3",
                    )
            self.assertFalse((out / "Fantasma").exists())

    def test_descargar_cancion_saves_title_only_in_genre_folder_with_artist_tag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            fake_entry = {
                "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk",
                "title": "Soda Stereo - De Música Ligera (Official Video)",
                "channel": "SodaStereoVEVO",
                "duration": 210,
            }

            def fake_raw(url, tmp_dir, on_progress, check_cancel):
                raw = Path(tmp_dir) / "audio.webm"
                raw.write_bytes(b"raw")
                return raw, {"title": fake_entry["title"], "channel": fake_entry["channel"], "thumbnail": ""}

            def fake_convert(ffmpeg_bin, crudo, salida_tmp, formato, calidad, sem, on_progress, check_cancel):
                _crear_mp3_silencio(salida_tmp)

            meta: dict = {}
            with (
                patch.object(downloader, "_buscar_candidatos", return_value=[fake_entry]),
                patch.object(downloader.shutil, "which", return_value="ffmpeg"),
                patch.object(downloader, "_descargar_audio_crudo", side_effect=fake_raw),
                patch.object(downloader, "_convertir_audio", side_effect=fake_convert),
            ):
                ruta = downloader.descargar_cancion(
                    "Soda Stereo - De Música Ligera",
                    carpeta_destino=out,
                    genero="Rock Nacional",
                    solo_oficiales=True,
                    on_metadata=meta.update,
                )

            self.assertEqual(ruta, out / "Rock Nacional" / "De Música Ligera.mp3")
            self.assertTrue(ruta.is_file())
            self.assertEqual(meta["filename"], "Rock Nacional/De Música Ligera.mp3")
            self.assertEqual(meta["artist"], "Soda Stereo")
            self.assertEqual(meta["title"], "De Música Ligera")
            tags = ID3(str(ruta))
            self.assertEqual(str(tags.get("TPE1")), "Soda Stereo")
            self.assertEqual(str(tags.get("TIT2")), "De Música Ligera")
            self.assertEqual(str(tags.get("TCON")), "Rock Nacional")


if __name__ == "__main__":
    unittest.main()
