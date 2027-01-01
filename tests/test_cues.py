# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de detección de Hot Cues, caché persistente e integración con rekordbox.xml."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from cue_detect import analizar_biblioteca_cues, seleccionar_cues_desde_energia
from export_rekordbox import exportar_rekordbox


class TestCueSelection(unittest.TestCase):
    def test_selects_monotonic_intro_drop_break_drop2_outro_snapped_to_phrases(self) -> None:
        # 120 BPM = 0.5s por beat; 16 frases de 32 beats (16s c/u) = 256s
        beat_times = [i * 0.5 for i in range(512)]
        phrase_levels = [
            0.02,  # 0: silencio inicial (saltar)
            0.35,  # 1: Intro
            0.40,  # 2: Intro build
            0.95,  # 3: Drop 1
            0.92,  # 4: Drop 1
            0.88,  # 5: Drop 1
            0.30,  # 6: Break
            0.28,  # 7: Break
            0.98,  # 8: Drop 2
            0.96,  # 9: Drop 2
            0.90,  # 10: Drop 2
            0.85,  # 11: Main
            0.80,  # 12: Main
            0.50,  # 13: Outro
            0.40,  # 14: Outro
            0.25,  # 15: Outro fade
        ]
        beat_energies: list[float] = []
        for level in phrase_levels:
            beat_energies.extend([level] * 32)

        grid, cues = seleccionar_cues_desde_energia(beat_times, beat_energies, 256.0)
        self.assertEqual(grid, 16.0)
        names = [c["name"] for c in cues]
        self.assertEqual(names, ["Intro", "Drop 1", "Break", "Drop 2", "Outro"])
        starts = [c["start"] for c in cues]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual([c["num"] for c in cues], [0, 1, 2, 3, 4])

    def test_silent_or_tiny_track_returns_safe_output(self) -> None:
        grid, cues = seleccionar_cues_desde_energia([], [], 0.5)
        self.assertEqual((grid, cues), (0.0, []))
        grid2, cues2 = seleccionar_cues_desde_energia([0.0, 0.5, 1.0], [0.0, 0.0, 0.0], 10.0)
        self.assertEqual(grid2, 0.0)
        self.assertEqual(len(cues2), 1)
        self.assertEqual(cues2[0]["name"], "Intro")


class TestCueCacheAndRekordboxXml(unittest.TestCase):
    def test_cache_skips_unchanged_tracks_and_xml_includes_tempo_and_hot_cues(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            track_file = base / "House" / "Track.mp3"
            track_file.parent.mkdir(parents=True)
            track_file.write_bytes(b"fake-audio-data")

            calls = 0

            def fake_analyzer(path: Path) -> dict:
                nonlocal calls
                calls += 1
                return {
                    "bpm": 126.0,
                    "beatgrid_start": 0.25,
                    "cues": [
                        {"num": 0, "name": "Intro", "start": 0.25, "red": 40, "green": 226, "blue": 20},
                        {"num": 1, "name": "Drop 1", "start": 30.75, "red": 255, "green": 50, "blue": 30},
                    ],
                }

            tracks = [
                {
                    "path": "House/Track.mp3",
                    "filename": "Track.mp3",
                    "folder": "House",
                    "artist": "DJ Test",
                    "title": "Track",
                    "genre": "House",
                    "duration": 180.0,
                    "bitrate": 320,
                    "size_bytes": track_file.stat().st_size,
                    "corrupt": False,
                }
            ]

            res1, st1 = analizar_biblioteca_cues(base, tracks, analyzer=fake_analyzer)
            self.assertEqual(st1, {"analyzed": 1, "cached": 0, "errors": 0})
            self.assertEqual(calls, 1)
            self.assertEqual(res1["House/Track.mp3"]["bpm"], 126.0)

            res2, st2 = analizar_biblioteca_cues(base, tracks, analyzer=fake_analyzer)
            self.assertEqual(st2, {"analyzed": 0, "cached": 1, "errors": 0})
            self.assertEqual(calls, 1)
            self.assertEqual(res2["House/Track.mp3"]["cues"][1]["name"], "Drop 1")

            exp = exportar_rekordbox(
                base,
                formatos=("xml",),
                tracks=tracks,
                auto_cues=True,
                cue_analyzer=fake_analyzer,
            )
            self.assertEqual(exp["cues_count"], 1)
            self.assertEqual(exp["cue_stats"]["cached"], 1)
            root = ET.parse(exp["xml_path"]).getroot()
            track_el = root.find("./COLLECTION/TRACK")
            self.assertIsNotNone(track_el)
            tempo_el = track_el.find("TEMPO")
            self.assertIsNotNone(tempo_el)
            self.assertEqual(tempo_el.attrib["Bpm"], "126.00")
            self.assertEqual(tempo_el.attrib["Inizio"], "0.250")
            marks = track_el.findall("POSITION_MARK")
            self.assertEqual(len(marks), 2)
            self.assertEqual(marks[0].attrib["Name"], "Intro")
            self.assertEqual(marks[0].attrib["Num"], "0")
            self.assertEqual(marks[1].attrib["Name"], "Drop 1")
            self.assertEqual(marks[1].attrib["Num"], "1")


if __name__ == "__main__":
    unittest.main()
