# -*- mode: python ; coding: utf-8 -*-
# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later

from pathlib import Path

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "ui"), "ui"),
]
if (ROOT / "assets").is_dir():
    datas.append((str(ROOT / "assets"), "assets"))

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "webview",
        "mutagen.id3",
        "mutagen.mp3",
        "mutagen.mp4",
        "mutagen.flac",
        "mutagen.wave",
        "PIL.Image",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "test"],
    noarchive=False,
)

pyz = PYZ(a.pure)

icon_path = ROOT / "assets" / "icon.ico"

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MusicDownloader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_path) if icon_path.is_file() else None,
)
