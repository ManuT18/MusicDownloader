"""Helper script to build MusicDownloader into a Windows/desktop executable using PyInstaller."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ENTRY_POINT = ROOT / "main.py"
SRC_DIR = ROOT / "src"

HIDDEN_IMPORTS: tuple[str, ...] = (
    "yt_dlp",
    "mutagen",
    "mutagen.id3",
    "mutagen.mp4",
    "mutagen.flac",
    "PIL.Image",
)

COLLECT_SUBMODULES: tuple[str, ...] = (
    "musicdownloader",
)


def build_command(
    *,
    onefile: bool = True,
    name: str = "MusicDownloader",
    console: bool = False,
    clean: bool = True,
) -> list[str]:
    """Assemble the PyInstaller CLI invocation."""
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--name",
        name,
        "--paths",
        str(SRC_DIR),
        "--noconfirm",
    ]

    if clean:
        cmd.append("--clean")

    cmd.append("--onefile" if onefile else "--onedir")

    if not console:
        cmd.append("--windowed")  # Sets console=False on Windows/macOS

    for pkg in COLLECT_SUBMODULES:
        cmd.extend(["--collect-submodules", pkg])

    for mod in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", mod])

    cmd.append(str(ENTRY_POINT))
    return cmd


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compila MusicDownloader con PyInstaller (sin ventana de consola por defecto)."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--onefile",
        action="store_true",
        help="Generar un único ejecutable (dist/MusicDownloader.exe). Es el modo por defecto.",
    )
    mode.add_argument(
        "--onedir",
        action="store_true",
        help="Generar una carpeta con el ejecutable y sus dependencias (arranque más rápido).",
    )
    parser.add_argument(
        "--name",
        default="MusicDownloader",
        help="Nombre del ejecutable generado (por defecto: MusicDownloader).",
    )
    parser.add_argument(
        "--console",
        action="store_true",
        help="Mostrar ventana de consola para depuración (por defecto se compila con console=False).",
    )
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="Omitir --clean para reutilizar la caché de compilación de PyInstaller.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Imprimir el comando de PyInstaller sin ejecutarlo.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if not ENTRY_POINT.is_file():
        print(f"Error: no se encontró el punto de entrada: {ENTRY_POINT}", file=sys.stderr)
        return 1

    onefile = not args.onedir
    cmd = build_command(
        onefile=onefile,
        name=args.name,
        console=args.console,
        clean=not args.no_clean,
    )

    print("Comando PyInstaller:")
    print(" ", " ".join(cmd))

    if args.dry_run:
        return 0

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print(
            "Error: PyInstaller no está instalado en este entorno.\n"
            "Instalalo con: pip install -r requirements-dev.txt",
            file=sys.stderr,
        )
        return 1

    if not args.no_clean:
        for folder in (ROOT / "build", ROOT / "dist"):
            if folder.exists():
                shutil.rmtree(folder, ignore_errors=True)

    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode != 0:
        print(f"La compilación falló (código {result.returncode}).", file=sys.stderr)
        return result.returncode

    if onefile:
        exe_name = f"{args.name}.exe" if sys.platform == "win32" else args.name
        output_path = ROOT / "dist" / exe_name
    else:
        output_path = ROOT / "dist" / args.name

    print(f"\nCompilación completada: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
