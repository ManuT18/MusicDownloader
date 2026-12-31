# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de comportamiento para library.py (Paso 6, bloque 1)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from mutagen.id3 import ID3
from PIL import Image

import app
from history import HistorialDescargas
from library import cambiar_genero_archivos, eliminar_archivos, escanear_biblioteca
from tags import escribir_tags_mp3


def _generar_mp3(
    destino: Path,
    *,
    duration_sec: float = 4.0,
    bitrate: str = "256k",
    freq: int = 440,
) -> Path:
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
        f"sine=frequency={freq}:duration={duration_sec}",
        "-c:a",
        "libmp3lame",
        "-b:a",
        bitrate,
        str(destino),
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg falló generando {destino}")
    return destino


def _cover_jpeg() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 64), (255, 90, 31)).save(buf, format="JPEG")
    return buf.getvalue()


class TestLibraryScan(unittest.TestCase):
    def test_scans_subfolders_tags_and_detects_corrupt_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            ok_mp3 = _generar_mp3(out / "House" / "One More Time.mp3", duration_sec=4.0, bitrate="256k")
            escribir_tags_mp3(
                ok_mp3,
                artist="Daft Punk",
                title="One More Time",
                genre="House",
                cover_bytes=_cover_jpeg(),
                cover_mime="image/jpeg",
            )
            # Tiny MP3 (< 100 KB)
            tiny_mp3 = _generar_mp3(out / "Tiny.mp3", duration_sec=0.5, bitrate="64k")
            self.assertLess(tiny_mp3.stat().st_size, 100 * 1024)
            # Unreadable corrupt file
            bad_mp3 = out / "Broken.mp3"
            bad_mp3.write_bytes(b"not an mp3" * 20000)

            res = escanear_biblioteca(out)
            by_path = {t["path"]: t for t in res["tracks"]}

            self.assertEqual(res["stats"]["total"], 3)
            self.assertEqual(res["stats"]["corrupt"], 2)
            self.assertEqual(res["genres"], ["House"])

            track_ok = by_path["House/One More Time.mp3"]
            self.assertFalse(track_ok["corrupt"])
            self.assertEqual(track_ok["artist"], "Daft Punk")
            self.assertEqual(track_ok["title"], "One More Time")
            self.assertEqual(track_ok["genre"], "House")
            self.assertEqual(track_ok["folder"], "House")
            self.assertTrue(track_ok["has_cover"])
            self.assertAlmostEqual(track_ok["duration"], 4.0, delta=0.5)

            self.assertTrue(by_path["Tiny.mp3"]["corrupt"])
            self.assertTrue(by_path["Broken.mp3"]["corrupt"])

    def test_detects_exact_sha256_and_metadata_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            # 1. Exact SHA-256 duplicate pair (different folder & filename)
            a = _generar_mp3(out / "Rock" / "De Música Ligera.mp3", duration_sec=4.0, bitrate="256k")
            b = out / "Otros" / "De Música Ligera (copia).mp3"
            b.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(a, b)

            # 2. Metadata duplicate pair (different bitrate/bytes, duration diff <= 3s)
            m1 = _generar_mp3(out / "Pop" / "Beat It.mp3", duration_sec=4.0, bitrate="256k", freq=440)
            m2 = _generar_mp3(out / "Hits" / "Beat It Alt.mp3", duration_sec=5.5, bitrate="192k", freq=660)
            escribir_tags_mp3(m1, artist="Michael Jackson", title="Beat It", genre="Pop")
            escribir_tags_mp3(m2, artist="michael jackson", title="Beat It (Official Video)", genre="Hits")

            # 3. Extended mix (> 3s difference) must NOT match metadata duplicates
            ext = _generar_mp3(out / "Club" / "Beat It Extended.mp3", duration_sec=10.0, bitrate="256k", freq=520)
            escribir_tags_mp3(ext, artist="Michael Jackson", title="Beat It", genre="Club")

            # 4. Unknown artist + 1-word title must NOT falsely collide
            u1 = _generar_mp3(out / "A" / "Intro.mp3", duration_sec=4.0, bitrate="256k", freq=330)
            u2 = _generar_mp3(out / "B" / "Intro.mp3", duration_sec=4.0, bitrate="192k", freq=770)
            escribir_tags_mp3(u1, artist="", title="Intro")
            escribir_tags_mp3(u2, artist="", title="Intro")

            res = escanear_biblioteca(out)
            by_path = {t["path"]: t for t in res["tracks"]}

            self.assertEqual(by_path["Rock/De Música Ligera.mp3"]["duplicate_reason"], "sha256")
            self.assertEqual(
                by_path["Rock/De Música Ligera.mp3"]["duplicate_group"],
                by_path["Otros/De Música Ligera (copia).mp3"]["duplicate_group"],
            )

            self.assertEqual(by_path["Pop/Beat It.mp3"]["duplicate_reason"], "metadatos")
            self.assertEqual(
                by_path["Pop/Beat It.mp3"]["duplicate_group"],
                by_path["Hits/Beat It Alt.mp3"]["duplicate_group"],
            )

            self.assertEqual(by_path["Club/Beat It Extended.mp3"]["duplicate_group"], "")
            self.assertEqual(by_path["A/Intro.mp3"]["duplicate_group"], "")
            self.assertEqual(by_path["B/Intro.mp3"]["duplicate_group"], "")
            self.assertEqual(res["stats"]["duplicate_groups"], 2)
            self.assertEqual(res["stats"]["duplicate_files"], 4)


class TestLibraryActions(unittest.TestCase):
    def test_cambiar_genero_moves_updates_tags_history_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            src = _generar_mp3(out / "House" / "One More Time.mp3", duration_sec=4.0, bitrate="256k")
            escribir_tags_mp3(
                src,
                artist="Daft Punk",
                title="One More Time",
                genre="House",
                cover_bytes=_cover_jpeg(),
                cover_mime="image/jpeg",
            )
            history = HistorialDescargas(out)
            history.registrar(
                "Daft Punk - One More Time",
                "House/One More Time.mp3",
                url="https://youtu.be/FGBhQbmPwH8",
                title="One More Time",
            )

            res = cambiar_genero_archivos(
                out,
                ["House/One More Time.mp3"],
                "French House",
                history=history,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(res["updated"]), 1)
            self.assertEqual(res["updated"][0]["new"], "French House/One More Time.mp3")
            self.assertFalse((out / "House").exists())  # Carpeta vieja vacía eliminada

            nuevo = out / "French House" / "One More Time.mp3"
            self.assertTrue(nuevo.is_file())
            tags = ID3(str(nuevo))
            self.assertEqual(str(tags.get("TPE1")), "Daft Punk")
            self.assertEqual(str(tags.get("TIT2")), "One More Time")
            self.assertEqual(str(tags.get("TCON")), "French House")
            self.assertEqual(len(tags.getall("APIC")), 1)
            self.assertEqual(
                history.buscar_existente("https://youtu.be/FGBhQbmPwH8", output_dir=out),
                "French House/One More Time.mp3",
            )

            # Idempotencia: aplicar mismo género no debe duplicar ni crear (2).mp3
            res2 = cambiar_genero_archivos(
                out,
                ["French House/One More Time.mp3"],
                "French House",
                history=history,
            )
            self.assertEqual(res2["updated"][0]["new"], "French House/One More Time.mp3")
            self.assertEqual(len(list((out / "French House").glob("*.mp3"))), 1)

            # Seguridad: bloquear path traversal fuera de output_dir
            res_bad = cambiar_genero_archivos(out, ["../secret.mp3"], "Pop", history=history)
            self.assertEqual(len(res_bad["errors"]), 1)

    def test_eliminar_archivos_cleans_empty_folder_history_and_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            outside = out.parent / f"keep_{out.name}.mp3"
            outside.write_bytes(b"keep")
            try:
                mp3 = _generar_mp3(out / "Techno" / "Track.mp3", duration_sec=4.0, bitrate="256k")
                history = HistorialDescargas(out)
                history.registrar("Artist - Track", "Techno/Track.mp3", url="https://youtu.be/abc12345678")

                res = eliminar_archivos(
                    out,
                    ["Techno/Track.mp3", "Techno/NoExiste.mp3", f"../{outside.name}"],
                    history=history,
                )
                self.assertEqual(res["deleted"], ["Techno/Track.mp3"])
                self.assertEqual(res["missing"], ["Techno/NoExiste.mp3"])
                self.assertEqual(len(res["errors"]), 1)
                self.assertFalse(mp3.exists())
                self.assertFalse((out / "Techno").exists())
                self.assertTrue(out.exists())  # Nunca borra la carpeta raíz descargas/
                self.assertTrue(outside.exists())
                self.assertIsNone(history.buscar_existente("https://youtu.be/abc12345678", output_dir=out))
            finally:
                outside.unlink(missing_ok=True)

    def test_app_api_library_and_rekordbox_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            mp3 = _generar_mp3(out / "House" / "One More Time.mp3", duration_sec=4.0, bitrate="256k")
            escribir_tags_mp3(mp3, artist="Daft Punk", title="One More Time", genre="House")
            api = app.Api(out)

            scan = api.scan_library()
            self.assertTrue(scan["ok"])
            self.assertEqual(scan["stats"]["total"], 1)

            upd = api.bulk_set_genre(["House/One More Time.mp3"], "French House")
            self.assertTrue(upd["ok"], upd)
            self.assertEqual(upd["updated"][0]["new"], "French House/One More Time.mp3")

            exp = api.export_to_rekordbox(["m3u8", "xml"])
            self.assertTrue(exp["ok"])
            self.assertEqual(exp["track_count"], 1)
            self.assertTrue(Path(exp["xml_path"]).is_file())

            rem = api.bulk_delete_tracks(["French House/One More Time.mp3"])
            self.assertTrue(rem["ok"])
            self.assertEqual(rem["deleted"], ["French House/One More Time.mp3"])
            self.assertEqual(api.scan_library()["stats"]["total"], 0)


if __name__ == "__main__":
    unittest.main()
