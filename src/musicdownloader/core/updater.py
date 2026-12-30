# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Dual auto-updater: GitHub Releases for .exe builds and `git pull` for source checkouts."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from musicdownloader import __version__
from musicdownloader.core.dependencies import is_frozen

GITHUB_REPO = "ManuT18/MusicDownloader"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
USER_AGENT = f"MusicDownloader/{__version__}"


@dataclass
class UpdateInfo:
    """Result of checking for application updates."""

    available: bool
    mode: str  # "release" | "git" | "none"
    current_version: str
    latest_version: str = ""
    download_url: str = ""
    checksum_url: str = ""
    release_url: str = ""
    commits_behind: int = 0
    summary: str = ""
    error: str = ""


def parse_version(tag: str) -> tuple[int, ...]:
    """Parse a tag like 'v1.2.3' into a comparable integer tuple."""
    nums = re.findall(r"\d+", tag or "")
    return tuple(int(n) for n in nums) if nums else (0,)


def _repo_root() -> Path | None:
    """Return repository root if running from a git checkout."""
    if is_frozen():
        return None
    # src/musicdownloader/core/updater.py -> repo root is 3 levels up
    candidate = Path(__file__).resolve().parents[3]
    if (candidate / ".git").exists():
        return candidate
    return None


def _http_get_json(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_download(url: str, dest: Path, timeout: int = 60) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        with dest.open("wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def _parse_expected_sha256(sums_text: str, filename: str) -> str:
    for line in (sums_text or "").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == filename:
            return parts[0].lower()
    return ""


def check_for_updates(current_version: str = __version__) -> UpdateInfo:
    """Check GitHub Releases (when frozen) or `origin/main` (when running from git)."""
    root = _repo_root()
    if root is not None:
        return _check_git_update(root, current_version)
    return _check_release_update(current_version)


def _check_git_update(repo_root: Path, current_version: str) -> UpdateInfo:
    try:
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        fetch = subprocess.run(
            ["git", "fetch", "origin", "main", "--quiet"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=15,
            **kwargs,
        )
        if fetch.returncode != 0:
            return UpdateInfo(
                available=False,
                mode="git",
                current_version=current_version,
                error=(fetch.stderr or "No se pudo consultar GitHub.").strip()[:160],
            )
        count_proc = subprocess.run(
            ["git", "rev-list", "--count", "HEAD..origin/main"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=10,
            **kwargs,
        )
        behind = int((count_proc.stdout or "0").strip() or "0")
        if behind <= 0:
            return UpdateInfo(
                available=False,
                mode="git",
                current_version=current_version,
                summary="Estás usando la última versión del repositorio.",
            )
        log_proc = subprocess.run(
            ["git", "log", "-1", "--format=%s", "origin/main"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=10,
            **kwargs,
        )
        latest_msg = (log_proc.stdout or "").strip()
        label = "1 cambio nuevo" if behind == 1 else f"{behind} cambios nuevos"
        return UpdateInfo(
            available=True,
            mode="git",
            current_version=current_version,
            latest_version=f"+{behind}",
            commits_behind=behind,
            summary=f"Hay {label} en GitHub ({latest_msg})." if latest_msg else f"Hay {label} en GitHub.",
        )
    except Exception as exc:
        return UpdateInfo(
            available=False,
            mode="git",
            current_version=current_version,
            error=str(exc)[:160],
        )


def _check_release_update(current_version: str) -> UpdateInfo:
    try:
        data = _http_get_json(RELEASES_API_URL)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return UpdateInfo(
            available=False,
            mode="release",
            current_version=current_version,
            error=str(exc)[:160],
        )

    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        return UpdateInfo(
            available=False,
            mode="release",
            current_version=current_version,
            summary="No se encontraron releases publicados.",
        )

    if parse_version(tag) <= parse_version(current_version):
        return UpdateInfo(
            available=False,
            mode="release",
            current_version=current_version,
            latest_version=tag,
            release_url=str(data.get("html_url") or ""),
            summary=f"Tenés la última versión ({current_version}).",
        )

    download_url = ""
    checksum_url = ""
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "")
        if name.lower().endswith(".exe"):
            download_url = str(asset.get("browser_download_url") or "")
        elif name.lower() == "sha256sums.txt":
            checksum_url = str(asset.get("browser_download_url") or "")

    return UpdateInfo(
        available=True,
        mode="release",
        current_version=current_version,
        latest_version=tag,
        download_url=download_url,
        checksum_url=checksum_url,
        release_url=str(data.get("html_url") or ""),
        summary=f"Nueva versión disponible: {tag} (actual: v{current_version}).",
    )


def apply_update(info: UpdateInfo) -> tuple[bool, bool, str]:
    """Apply an update.

    Returns (success, needs_restart, message).
    """
    if not info.available:
        return False, False, "No hay actualizaciones disponibles."
    if info.mode == "git":
        root = _repo_root()
        if root is None:
            return False, False, "No se encontró el repositorio git local."
        return _apply_git_update(root)
    if info.mode == "release":
        return _apply_release_update(info)
    return False, False, "Modo de actualización no soportado."


def relaunch_current_process() -> None:
    """Spawn a fresh instance of the current Python script/app so updates apply immediately."""
    if is_frozen():
        # For frozen .exe, the detached .bat script already relaunches after file swap.
        return
    args = [sys.executable, *sys.argv]
    kwargs: dict = {"close_fds": True}
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0)
        )
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(args, **kwargs)


def _apply_git_update(repo_root: Path) -> tuple[bool, bool, str]:
    try:
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["git", "pull", "--ff-only", "origin", "main"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=30,
            **kwargs,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            return (
                False,
                False,
                f"No se pudo actualizar con git pull (¿hay cambios locales sin guardar?).\n{err[:220]}",
            )
        return True, True, "Actualizado. Reiniciando automáticamente..."
    except Exception as exc:
        return False, False, str(exc)


def _apply_release_update(info: UpdateInfo) -> tuple[bool, bool, str]:
    if not info.download_url:
        return False, False, "El release no incluye un archivo .exe descargable."

    tmp_dir = Path(tempfile.mkdtemp(prefix="musicdownloader_upd_"))
    new_exe = tmp_dir / "MusicDownloader_new.exe"
    try:
        _http_download(info.download_url, new_exe, timeout=120)

        if info.checksum_url:
            sums_file = tmp_dir / "SHA256SUMS.txt"
            _http_download(info.checksum_url, sums_file, timeout=15)
            expected = _parse_expected_sha256(
                sums_file.read_text(encoding="utf-8", errors="replace"),
                "MusicDownloader.exe",
            )
            if expected:
                actual = _sha256_file(new_exe)
                if actual != expected:
                    return False, False, "El archivo descargado no pasó la verificación SHA-256."

        if os.name == "nt" and is_frozen():
            current_exe = Path(sys.executable).resolve()
            pid = os.getpid()
            bat_path = tmp_dir / "apply_update.bat"
            bat_content = (
                "@echo off\n"
                ":wait_loop\n"
                f'tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul\n'
                "if not errorlevel 1 (\n"
                "  timeout /t 1 /nobreak >nul\n"
                "  goto wait_loop\n"
                ")\n"
                f'move /y "{new_exe}" "{current_exe}" >nul\n'
                f'start "" "{current_exe}"\n'
                f'rmdir /s /q "{tmp_dir}" >nul 2>&1\n'
            )
            bat_path.write_text(bat_content, encoding="utf-8")
            subprocess.Popen(
                ["cmd.exe", "/c", str(bat_path)],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                close_fds=True,
            )
            return True, True, f"Versión {info.latest_version} lista. Reiniciando automáticamente..."

        return True, False, f"Descargada {info.latest_version} en:\n{new_exe}"
    except Exception as exc:
        return False, False, f"Error al descargar la actualización: {exc}"
