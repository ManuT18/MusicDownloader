# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de comportamiento para importación CSV, historial, filtro, cola y reintentos."""

from __future__ import annotations

import base64
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import app
from csv_import import parsear_csv
import downloader
from downloader import YaDescargadaError, elegir_mejor_resultado, es_error_reintentable, puntuar_resultado
from history import HistorialDescargas, clave_consulta, clave_url


class TestCsvImport(unittest.TestCase):
    def test_exportify_bom_ignores_spotify_uri(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "exportify.csv"
            csv_path.write_bytes(
                (
                    "\ufeffTrack URI,Track Name,Artist Name(s),Album Name\n"
                    "spotify:track:111,De Música Ligera,Soda Stereo,Canción Animal\n"
                    "spotify:track:222,One More Time,Daft Punk;Romanthony,Discovery\n"
                    "spotify:track:333,Soda Stereo - Canción Animal,Soda Stereo,Canción Animal\n"
                    "spotify:track:444,,Artista Sin Titulo,Album\n"
                ).encode("utf-8")
            )
            res = parsear_csv(csv_path)
            self.assertEqual(
                res["queries"],
                [
                    "Soda Stereo - De Música Ligera",
                    "Daft Punk, Romanthony - One More Time",
                    "Soda Stereo - Canción Animal",
                ],
            )
            self.assertEqual(res["total_rows"], 4)
            self.assertEqual(res["skipped_empty"], 1)

    def test_spanish_semicolon_cp1252_and_youtube_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "espanol.csv"
            csv_path.write_bytes(
                "Artista;Canción;URL\n"
                "Charly García;Nos Siguen Pegando Abajo;https://open.spotify.com/track/xyz\n"
                "Los Redondos;Jijiji;\n"
                ";;https://www.youtube.com/watch?v=dQw4w9WgXcQ\n"
                ";;https://open.spotify.com/track/onlyspotify\n".encode("cp1252")
            )
            res = parsear_csv(csv_path)
            self.assertEqual(
                res["queries"],
                [
                    "Charly García - Nos Siguen Pegando Abajo",
                    "Los Redondos - Jijiji",
                    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                ],
            )
            self.assertEqual(res["skipped_empty"], 1)

    def test_headerless_and_empty_csv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            two_col = base / "two.csv"
            two_col.write_text("Queen,Bohemian Rhapsody\nBlur,Song 2\n", encoding="utf-8")
            self.assertEqual(parsear_csv(two_col)["queries"], ["Queen - Bohemian Rhapsody", "Blur - Song 2"])

            one_col = base / "one.csv"
            one_col.write_text("Nirvana - Come As You Are\n\nhttps://youtu.be/abc12345678\n", encoding="utf-8")
            self.assertEqual(
                parsear_csv(one_col)["queries"],
                ["Nirvana - Come As You Are", "https://youtu.be/abc12345678"],
            )

            empty = base / "empty.csv"
            empty.write_text("  \n\n", encoding="utf-8")
            self.assertEqual(parsear_csv(empty)["queries"], [])


class TestHistory(unittest.TestCase):
    def test_youtube_url_keys_match_across_hosts(self) -> None:
        urls = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=abc&feature=share",
            "https://youtu.be/dQw4w9WgXcQ?si=xyz",
            "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://m.youtube.com/embed/dQw4w9WgXcQ",
        ]
        self.assertEqual({clave_url(u) for u in urls}, {"yt:dQw4w9WgXcQ"})
        self.assertEqual(
            clave_consulta("Soda Stereo - De Música Ligera"),
            clave_consulta("  soda stereo - de musica ligera  "),
        )

    def test_persistence_prunes_deleted_and_avoids_one_word_collision(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            h = HistorialDescargas(out)
            f1 = out / "One More Time.mp3"
            f1.write_bytes(b"mp3")
            h.registrar(
                "Daft Punk - One More Time",
                f1.name,
                url="https://www.youtube.com/watch?v=FGBhQbmPwH8",
                title="One More Time",
                channel="Daft Punk - Topic",
            )
            self.assertEqual(h.buscar_existente("daft punk - one more time"), f1.name)
            self.assertEqual(h.buscar_existente("https://youtu.be/FGBhQbmPwH8?si=1"), f1.name)
            self.assertEqual(h.buscar_existente("Otro", title="One More Time (Official Video)"), f1.name)

            f1.unlink()
            h2 = HistorialDescargas(out)
            self.assertIsNone(h2.buscar_existente("Daft Punk - One More Time"))

            f2 = out / "Hello.mp3"
            f2.write_bytes(b"mp3")
            h2.registrar("Adele - Hello", f2.name, url="https://youtu.be/YQHsXMglC9A", title="Hello")
            self.assertIsNone(
                h2.buscar_existente("Lionel Richie - Hello", url="https://youtu.be/mHONNcZbwDY", title="Hello")
            )
            self.assertEqual(h2.buscar_existente("Adele - Hello"), f2.name)

    def test_url_query_still_matches_existing_mp3_on_disk_by_title(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            mp3 = out / "Soda Stereo - De Música Ligera.mp3"
            mp3.write_bytes(b"mp3")
            h = HistorialDescargas(out)
            found = h.buscar_existente(
                "https://youtu.be/no_en_db_123",
                title="Soda Stereo - De Musica Ligera (Official Video)",
            )
            self.assertEqual(found, mp3.name)

    def test_registrar_is_idempotent_for_same_filename(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            mp3 = out / "Track.mp3"
            mp3.write_bytes(b"mp3")
            h = HistorialDescargas(out)
            h.registrar("Artist - Track", mp3.name, url="https://youtu.be/abc12345678", title="Track")
            h.registrar("Artist - Track", mp3.name, url="https://youtu.be/abc12345678", title="Track")
            conn = sqlite3.connect(str(h.db_path))
            try:
                count = conn.execute("SELECT COUNT(*) FROM descargas WHERE filename = ?", (mp3.name,)).fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(count, 1)


class TestDownloaderSelection(unittest.TestCase):
    def test_prefers_official_studio_over_live_cover_and_lyric(self) -> None:
        entries = [
            {
                "webpage_url": "https://youtu.be/live0000001",
                "title": "Soda Stereo - De Música Ligera (En Vivo)",
                "channel": "Soda Stereo - Topic",
                "duration": 250,
            },
            {
                "webpage_url": "https://youtu.be/cover000001",
                "title": "De Música Ligera (Cover Acústico)",
                "channel": "Random Covers",
                "duration": 210,
            },
            {
                "webpage_url": "https://youtu.be/lyric000001",
                "title": "Soda Stereo - De Música Ligera (Letra)",
                "channel": "Letras Top",
                "duration": 210,
            },
            {
                "webpage_url": "https://youtu.be/topic000001",
                "title": "De Música Ligera",
                "channel": "Soda Stereo - Topic",
                "duration": 212,
            },
        ]
        mejor = elegir_mejor_resultado(entries, consulta="Soda Stereo - De Musca Ligera", solo_oficiales=True)
        self.assertIsNotNone(mejor)
        self.assertEqual(mejor["webpage_url"], "https://youtu.be/topic000001")

    def test_allows_live_when_explicitly_requested(self) -> None:
        entry = {
            "webpage_url": "https://youtu.be/live0000001",
            "title": "Soda Stereo - De Música Ligera (En Vivo)",
            "channel": "Soda Stereo - Topic",
            "duration": 250,
        }
        self.assertIsNotNone(puntuar_resultado(entry, "Soda Stereo De Musica Ligera en vivo", solo_oficiales=True))
        self.assertIsNone(puntuar_resultado(entry, "Soda Stereo De Musica Ligera", solo_oficiales=True))

    def test_rejects_out_of_range_duration(self) -> None:
        short = {"webpage_url": "https://youtu.be/s", "title": "Song", "channel": "A - Topic", "duration": 10}
        long_mix = {"webpage_url": "https://youtu.be/l", "title": "Song", "channel": "A - Topic", "duration": 900}
        self.assertIsNone(puntuar_resultado(short, "Song", solo_oficiales=True))
        self.assertIsNone(puntuar_resultado(long_mix, "Song", solo_oficiales=True))

    def test_retry_classification(self) -> None:
        self.assertTrue(es_error_reintentable(TimeoutError("read timed out")))
        self.assertTrue(es_error_reintentable(ConnectionError("reset")))
        self.assertTrue(es_error_reintentable(RuntimeError("HTTP Error 429: Too Many Requests")))
        self.assertTrue(es_error_reintentable(RuntimeError("HTTP Error 403: Forbidden")))
        self.assertTrue(es_error_reintentable(RuntimeError("IncompleteRead(0 bytes read)")))

        self.assertFalse(es_error_reintentable(downloader.CanceladoError("Cancelado")))
        self.assertFalse(es_error_reintentable(YaDescargadaError("a.mp3")))
        self.assertFalse(es_error_reintentable(ValueError("vacío")))
        self.assertFalse(es_error_reintentable(RuntimeError("FFmpeg no está instalado")))
        self.assertFalse(es_error_reintentable(RuntimeError("No se encontró una versión oficial para: X")))
        self.assertFalse(es_error_reintentable(RuntimeError("Private video")))

    def test_duplicate_callback_stops_before_tempdir_download(self) -> None:
        fake_entry = {
            "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk",
            "title": "Song Title",
            "channel": "Artist - Topic",
            "duration": 200,
        }
        with tempfile.TemporaryDirectory() as td:
            with (
                patch.object(downloader, "_buscar_candidatos", return_value=[fake_entry]),
                patch.object(downloader.shutil, "which", return_value="ffmpeg"),
                patch.object(downloader.tempfile, "mkdtemp", side_effect=AssertionError("Should not download")),
            ):
                with self.assertRaises(YaDescargadaError) as ctx:
                    downloader.descargar_cancion(
                        "Artist - Song Title",
                        carpeta_destino=td,
                        check_duplicate=lambda url, title: "Song Title.mp3",
                    )
            self.assertEqual(ctx.exception.filename, "Song Title.mp3")


class TestQueueApi(unittest.TestCase):
    def test_dedup_csv_retry_parallel_url_guard_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            out = base / "out"
            out.mkdir()
            (out / "Soda Stereo - De Música Ligera.mp3").write_bytes(b"mp3")

            api = app.Api(out, max_hilos_red=3, max_reintentos=2, retry_delays=(0.02, 0.02))
            res = api.add_songs(
                "Soda Stereo - De Musica Ligera\n"
                "Artista Retry - Tema Ok\n"
                "artista retry - tema ok\n"
                "Artista Permanente - Error\n"
                "Artista A - Mismo Video\n"
                "Artista B - Mismo Video\n"
            )
            self.assertEqual(
                res,
                {"ok": True, "source": "manual", "added": 4, "duplicates": 1, "already_downloaded": 1},
            )

            csv_file = base / "lista.csv"
            csv_file.write_text(
                "Artist,Track Name\n"
                "Artista Retry,Tema Ok\n"
                "Soda Stereo,De Música Ligera\n"
                "Nuevo Artista,Nuevo Tema\n",
                encoding="utf-8",
            )
            res_csv = api.import_csv(str(csv_file))
            self.assertTrue(res_csv["ok"])
            self.assertEqual((res_csv["added"], res_csv["duplicates"], res_csv["already_downloaded"]), (1, 1, 1))

            attempts: dict[str, int] = {}
            barrier = threading.Barrier(2, timeout=2.0)

            def fake_download(query, carpeta_destino, **kwargs):
                attempts[query] = attempts.get(query, 0) + 1
                check_dup = kwargs["check_duplicate"]
                on_meta = kwargs["on_metadata"]

                if query == "Artista Retry - Tema Ok":
                    if attempts[query] == 1:
                        raise RuntimeError("HTTP Error 503: Service Unavailable")
                    dest = Path(carpeta_destino) / "Tema Ok.mp3"
                    dest.write_bytes(b"ok")
                    on_meta({"url": "https://youtu.be/retry000001", "title": "Tema Ok", "channel": "Retry - Topic"})
                    return dest

                if query == "Artista Permanente - Error":
                    raise RuntimeError("No se encontró una versión oficial para: Artista Permanente - Error")

                if query in ("Artista A - Mismo Video", "Artista B - Mismo Video"):
                    dup = check_dup("https://www.youtube.com/watch?v=samevid1234", "Mismo Video")
                    if dup:
                        raise YaDescargadaError(dup)
                    try:
                        barrier.wait()
                    except threading.BrokenBarrierError:
                        pass
                    time.sleep(0.03)
                    dest = Path(carpeta_destino) / "Mismo Video.mp3"
                    dest.write_bytes(b"ok")
                    on_meta({"url": "https://youtu.be/samevid1234", "title": "Mismo Video", "channel": "Canal"})
                    return dest

                dest = Path(carpeta_destino) / "Nuevo Tema.mp3"
                dest.write_bytes(b"ok")
                on_meta({"url": "https://youtu.be/nuevo000001", "title": "Nuevo Tema", "channel": "Nuevo - Topic"})
                return dest

            with patch.object(app, "descargar_cancion", side_effect=fake_download):
                api.start_queue(official_only=True)
                deadline = time.time() + 5.0
                while api.get_state()["running"] and time.time() < deadline:
                    time.sleep(0.02)

            by_query = {it["query"]: it for it in api.get_state()["items"]}
            self.assertEqual(by_query["Artista Retry - Tema Ok"]["state"], "done")
            self.assertEqual(attempts["Artista Retry - Tema Ok"], 2)
            self.assertEqual(by_query["Artista Permanente - Error"]["state"], "error")
            self.assertEqual(attempts["Artista Permanente - Error"], 1)
            self.assertEqual(
                sorted([by_query["Artista A - Mismo Video"]["state"], by_query["Artista B - Mismo Video"]["state"]]),
                ["done", "skipped"],
            )
            self.assertEqual(by_query["Nuevo Artista - Nuevo Tema"]["state"], "done")

            api.clear_finished()
            self.assertEqual([it["query"] for it in api.get_state()["items"]], ["Artista Permanente - Error"])

            res_url = api.add_songs("https://youtu.be/retry000001")
            self.assertEqual((res_url["added"], res_url["already_downloaded"]), (0, 1))

    def test_import_csv_bytes_for_drag_and_drop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            api = app.Api(Path(td))
            raw = "Artista;Canción\nCharly García;Demoliendo Hoteles\n".encode("cp1252")
            b64 = base64.b64encode(raw).decode("ascii")

            res = api.import_csv_bytes("drop.csv", b64)
            self.assertTrue(res["ok"])
            self.assertEqual(res["added"], 1)
            self.assertEqual(res["filename"], "drop.csv")
            self.assertEqual(api.get_state()["items"][0]["query"], "Charly García - Demoliendo Hoteles")

            bad_ext = api.import_csv_bytes("foto.png", b64)
            self.assertFalse(bad_ext["ok"])

            bad_b64 = api.import_csv_bytes("drop.csv", "%%%no-es-base64%%%")
            self.assertFalse(bad_b64["ok"])

    def test_cancel_interrupts_retry_backoff_immediately(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            api = app.Api(Path(td), max_hilos_red=1, max_reintentos=3, retry_delays=(10.0,))
            api.add_songs("Cancel During Retry")

            with patch.object(app, "descargar_cancion", side_effect=RuntimeError("timed out")):
                t0 = time.time()
                api.start_queue()
                time.sleep(0.1)
                api.cancel_queue()
                deadline = time.time() + 2.0
                while api.get_state()["running"] and time.time() < deadline:
                    time.sleep(0.02)
                elapsed = time.time() - t0

            self.assertLess(elapsed, 1.5)
            self.assertEqual(api.get_state()["items"][0]["state"], "cancelled")

    def test_theme_persists_and_rejects_invalid_values(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            api = app.Api(out)
            self.assertEqual(api.get_theme(), "")

            res_bad = api.set_theme("neon")
            self.assertFalse(res_bad["ok"])
            self.assertEqual(api.get_theme(), "")

            self.assertTrue(api.set_theme("light")["ok"])
            api_reloaded = app.Api(out)
            self.assertEqual(api_reloaded.get_theme(), "light")

            self.assertTrue(api_reloaded.set_theme("dark")["ok"])
            self.assertEqual(app.Api(out).get_theme(), "dark")

    def test_calcular_geometria_inicial_sizes_and_centers(self) -> None:
        w, h, x, y = app.calcular_geometria_inicial(1920, 1200)
        self.assertGreaterEqual(w, 1200)
        self.assertGreaterEqual(h, 800)
        self.assertLessEqual(w, 1920)
        self.assertLessEqual(h, 1200)
        self.assertEqual(x, (1920 - w) // 2)
        self.assertEqual(y, (1200 - h) // 2)

        # Pantalla chica: no debe desbordar ni quedar mal centrada con offset de monitor
        sw, sh, sx, sy = app.calcular_geometria_inicial(1280, 720, screen_x=100, screen_y=50)
        self.assertLess(sw, 1280)
        self.assertLess(sh, 720)
        self.assertEqual(sx, 100 + (1280 - sw) // 2)
        self.assertEqual(sy, 50 + (720 - sh) // 2)

    def test_output_dir_persists_rebinds_history_and_blocks_invalid_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            default_dir = base / "descargas"
            custom_dir = base / "mi_musica_dj"
            prefs_file = base / ".prefs.json"

            api = app.Api(default_dir, prefs_path=prefs_file)
            self.assertEqual(api.get_output_dir(), str(default_dir))

            # Ruta vacía o apuntando a un archivo existente -> error controlado
            self.assertFalse(api.set_output_dir("   ")["ok"])
            archivo = base / "no_es_carpeta.txt"
            archivo.write_text("x", encoding="utf-8")
            self.assertFalse(api.set_output_dir(str(archivo))["ok"])

            # Ruta válida -> crea carpeta, re-enlaza historial y persiste en prefs_file
            res = api.set_output_dir(str(custom_dir))
            self.assertTrue(res["ok"])
            self.assertTrue(custom_dir.is_dir())
            self.assertEqual(api.get_output_dir(), str(custom_dir.resolve()))
            self.assertEqual(api.history.output_dir.resolve(), custom_dir.resolve())

            # Nueva instancia leyendo prefs_file carga la carpeta guardada
            saved = app.cargar_output_dir_preferida(prefs_file, default_dir)
            self.assertEqual(saved.resolve(), custom_dir.resolve())

            # Bloqueo mientras hay descargas activas
            with api._lock:
                api._running = True
            self.assertFalse(api.set_output_dir(str(default_dir))["ok"])
            with api._lock:
                api._running = False

            # Restablecer a default
            res_reset = api.reset_output_dir()
            self.assertTrue(res_reset["ok"])
            self.assertEqual(Path(api.get_output_dir()).resolve(), default_dir.resolve())


if __name__ == "__main__":
    unittest.main()
