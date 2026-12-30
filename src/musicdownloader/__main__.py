"""Allow launching via `python -m musicdownloader`."""

from musicdownloader.app import main

if __name__ == "__main__":
    raise SystemExit(main())
