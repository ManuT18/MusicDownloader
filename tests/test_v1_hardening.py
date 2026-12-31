# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de cierre v1: dedup 1 palabra por tags, indexación y biblioteca/rekordbox multi-formato."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import downloader
from export_rekordbox import exportar_rekordbox
from history import HistorialDescargas
from library import cambiar_genero_archivos, escanear_biblioteca
from tags import escribir_tags_mp3


def _crear_audio(destino: Path, *, fmt: str, artist: str = "", title: str = "", genre: str = "") -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("FFmpeg no disponible")
    destino.parent.mkdir(parents=True, exist_ok=True)
    raw = destino.with_suffix(".tmp_raw.wav")
    proc = subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "1", "-c:a", "pcm_s16le", str(raw)],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("No se pudo crear WAV base")
    try:
        qual = "192" if fmt in ("mp3", "m4a") else "lossless"
        downloader._convertir_audio(ffmpeg, raw, destino, fmt, qual, None, None, lambda: None)
    finally:
        raw.unlink(missing_ok=True)
    if fmt == "mp3":
        escribir_tags_mp3(destino, artist=artist, title=title, genre=genre)
    elif fmt in ("m4a", "flac"):
        downloader._aplicar_tags_y_caratula(
            destino, {}, formato=fmt, artist=artist, title=title, genre=genre, incrustar_caratula=False
        )
    return destino


class TestV1Hardening(unittest.TestCase):
    def test_one_word_title_matches_by_artist_title_tags_without_false_positive(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            _crear_audio(out / "Rock Nacional" / "Signos.mp3", fmt="mp3", artist="Soda Stereo", title="Signos", genre="Rock Nacional")
            _crear_audio(out / "Trap Latino" / "Givenchy.flac", fmt="flac", artist="Duki", title="Givenchy", genre="Trap Latino")

            h = HistorialDescargas(out)
            self.assertEqual(h.buscar_existente("Soda Stereo - Signos", output_dir=out), "Rock Nacional/Signos.mp3")
            self.assertEqual(h.buscar_existente("Duki - Givenchy", output_dir=out), "Trap Latino/Givenchy.flac")
            self.assertIsNone(h.buscar_existente("Otro Artista - Signos", output_dir=out))

            res1 = h.indexar_carpeta(out)
            self.assertEqual(res1, {"indexed": 2, "skipped": 0, "total": 2})
            # Segunda pasada es idempotente
            res2 = h.indexar_carpeta(out)
            self.assertEqual(res2, {"indexed": 0, "skipped": 2, "total": 2})

    def test_library_and_rekordbox_support_mp3_m4a_flac_wav(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            _crear_audio(out / "Rock" / "One.mp3", fmt="mp3", artist="Artist A", title="One", genre="Rock")
            _crear_audio(out / "Pop" / "Two.m4a", fmt="m4a", artist="Artist B", title="Two", genre="Pop")
            _crear_audio(out / "House" / "Three.flac", fmt="flac", artist="Artist C", title="Three", genre="House")
            _crear_audio(out / "Techno" / "Four.wav", fmt="wav")

            scan = escanear_biblioteca(out, min_valid_bytes=100)
            self.assertEqual(scan["stats"]["total"], 4)
            self.assertEqual(scan["stats"]["corrupt"], 0)

            move_res = cambiar_genero_archivos(out, ["Pop/Two.m4a", "House/Three.flac", "Techno/Four.wav"], "Club")
            self.assertTrue(move_res["ok"], move_res)
            self.assertTrue((out / "Club" / "Two.m4a").is_file())
            self.assertTrue((out / "Club" / "Three.flac").is_file())
            self.assertTrue((out / "Club" / "Four.wav").is_file())

            exp = exportar_rekordbox(out, tracks=escanear_biblioteca(out, min_valid_bytes=100)["tracks"])
            self.assertEqual(exp["track_count"], 4)
            root = ET.parse(exp["xml_path"]).getroot()
            kinds = {el.attrib["Name"]: el.attrib["Kind"] for el in root.findall("./COLLECTION/TRACK")}
            self.assertEqual(kinds["One"], "MP3 File")
            self.assertEqual(kinds["Two"], "M4A File")
            self.assertEqual(kinds["Three"], "FLAC File")
            self.assertEqual(kinds["Four"], "WAV File")


if __name__ == "__main__":
    unittest.main()
