# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de comportamiento para exportación a rekordbox (.m3u8 y XML)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

from export_rekordbox import exportar_rekordbox, uri_rekordbox
from tags import escribir_tags_mp3


def _generar_mp3(destino: Path, *, duration_sec: float = 4.0) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("FFmpeg no disponible")
    destino.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration_sec}",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "256k",
        str(destino),
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg falló generando {destino}")
    return destino


class TestRekordboxExport(unittest.TestCase):
    def test_uri_rekordbox_encodes_spaces_and_accents_with_localhost_prefix(self) -> None:
        uri = uri_rekordbox(Path(r"C:\Music\Rock\De Música Ligera.mp3"))
        self.assertTrue(uri.startswith("file://localhost/"))
        self.assertNotIn(" ", uri)
        self.assertIn("De%20M%C3%BAsica%20Ligera.mp3", uri)

    def test_exports_m3u8_per_genre_and_valid_xml_skipping_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            t1 = _generar_mp3(out / "Rock & Pop" / "De Música Ligera.mp3")
            escribir_tags_mp3(t1, artist="Soda Stereo", title="De Música Ligera", genre="Rock & Pop")

            t2 = _generar_mp3(out / "House" / "One More Time.mp3")
            escribir_tags_mp3(t2, artist="Daft Punk", title="One More Time", genre="House")

            t3 = _generar_mp3(out / "Suelto.mp3")
            escribir_tags_mp3(t3, artist="Blur", title="Song 2", genre="")

            bad = out / "Corrupto.mp3"
            bad.write_bytes(b"corrupt")

            res = exportar_rekordbox(out, formatos=("m3u8", "xml"))
            self.assertTrue(res["ok"])
            self.assertEqual(res["track_count"], 3)
            self.assertEqual(res["playlist_count"], 3)
            self.assertEqual(res["skipped_corrupt"], 1)
            self.assertEqual(len(res["m3u8_files"]), 3)

            # Verificar contenido .m3u8
            m3u_rock = next(Path(p) for p in res["m3u8_files"] if "Rock" in Path(p).name)
            text_m3u = m3u_rock.read_text(encoding="utf-8")
            self.assertTrue(text_m3u.startswith("#EXTM3U\n"))
            self.assertIn("Soda Stereo - De Música Ligera", text_m3u)
            self.assertIn(str(t1.resolve()), text_m3u)

            # Verificar estructura XML oficial de rekordbox (DJ_PLAYLISTS)
            xml_path = Path(res["xml_path"])
            tree = ET.parse(str(xml_path))
            root = tree.getroot()
            self.assertEqual(root.tag, "DJ_PLAYLISTS")
            self.assertEqual(root.attrib.get("Version"), "1.0.0")

            collection = root.find("COLLECTION")
            assert collection is not None
            self.assertEqual(collection.attrib.get("Entries"), "3")
            track_nodes = collection.findall("TRACK")
            self.assertEqual(len(track_nodes), 3)
            rock_node = next(n for n in track_nodes if n.attrib.get("Genre") == "Rock & Pop")
            self.assertEqual(rock_node.attrib.get("Artist"), "Soda Stereo")
            self.assertEqual(rock_node.attrib.get("Name"), "De Música Ligera")
            self.assertTrue(rock_node.attrib["Location"].startswith("file://localhost/"))

            playlists_root = root.find("./PLAYLISTS/NODE")
            assert playlists_root is not None
            self.assertEqual(playlists_root.attrib.get("Name"), "ROOT")
            genre_nodes = playlists_root.findall("NODE")
            self.assertEqual(
                {n.attrib["Name"] for n in genre_nodes},
                {"House", "Rock & Pop", "Sin género"},
            )

            # Idempotencia: exportar otra vez produce exactamente los mismos archivos
            res2 = exportar_rekordbox(out, formatos=("m3u8", "xml"))
            self.assertEqual(res2["m3u8_files"], res["m3u8_files"])
            self.assertEqual(res2["track_count"], 3)

    def test_validates_empty_or_invalid_formats(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                exportar_rekordbox(td, formatos=("wav",))


if __name__ == "__main__":
    unittest.main()
