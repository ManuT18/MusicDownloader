"""Top-level entry point for running MusicDownloader and PyInstaller builds."""

import os
import sys

# Ensure src/ is importable when running directly from a source checkout
_ROOT = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_ROOT, "src")
if os.path.isdir(_SRC) and _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from musicdownloader.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
