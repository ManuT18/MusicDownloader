# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de comportamiento del watchdog de desarrollo."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from dev import detectar_cambios, escanear_archivos


class TestDevWatchdog(unittest.TestCase):
    def test_detects_python_and_ui_files_while_ignoring_noise(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "app.py").write_text("print(1)", encoding="utf-8")
            (root / "dev.py").write_text("# ignored self", encoding="utf-8")
            (root / "ui").mkdir()
            (root / "ui" / "index.html").write_text("<html/>", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_x.py").write_text("# ignored test", encoding="utf-8")
            (root / ".venv").mkdir()
            (root / ".venv" / "lib.py").write_text("# ignored venv", encoding="utf-8")
            (root / "descargas").mkdir()
            (root / "descargas" / "song.mp3").write_bytes(b"mp3")

            snap = escanear_archivos(root)
            rel = {p.relative_to(root).as_posix() for p in snap}
            self.assertEqual(rel, {"app.py", "ui/index.html"})

    def test_detectar_cambios_reports_added_modified_and_removed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = root / "a.py"
            b = root / "b.py"
            c = root / "c.py"
            a.write_text("1", encoding="utf-8")
            b.write_text("2", encoding="utf-8")

            antes = escanear_archivos(root)

            # Modify a (bump mtime explicitly to avoid coarse FS clock)
            st = a.stat()
            os.utime(a, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            b.unlink()
            c.write_text("3", encoding="utf-8")

            despues = escanear_archivos(root)
            cambios = detectar_cambios(antes, despues)
            self.assertEqual(sorted(p.name for p in cambios), ["a.py", "b.py", "c.py"])
            self.assertEqual(detectar_cambios(despues, despues), [])


if __name__ == "__main__":
    unittest.main()
