# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Chequeo seguro de actualizaciones contra GitHub Releases (solo lectura)."""

from __future__ import annotations

import json
import re
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import webbrowser

APP_VERSION = "1.2.0"
GITHUB_REPO = "ManuT18/MusicDownloader"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"
_ALLOWED_HOSTS = frozenset({"github.com", "api.github.com"})
_VERSION_RE = re.compile(r"(\d+)")

FetchJsonFn = Callable[[str, float], dict]


def parsear_version(tag: str) -> tuple[int, ...]:
    """Convierte ``'v1.2.3'`` en ``(1, 2, 3)`` para comparación numérica segura."""
    raw = str(tag or "").strip().lstrip("vV")
    nums = [int(n) for n in _VERSION_RE.findall(raw)]
    return tuple(nums) if nums else (0,)


def _normalizar_tupla_version(v: tuple[int, ...], length: int) -> tuple[int, ...]:
    return v + (0,) * (length - len(v))


def es_version_mas_nueva(actual: str, remota: str) -> bool:
    """Devuelve True solo si ``remota`` es estrictamente mayor que ``actual``."""
    v_act = parsear_version(actual)
    v_rem = parsear_version(remota)
    max_len = max(len(v_act), len(v_rem))
    return _normalizar_tupla_version(v_rem, max_len) > _normalizar_tupla_version(v_act, max_len)


def _url_github_segura(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https":
        return ""
    if (parsed.hostname or "").lower() not in _ALLOWED_HOSTS:
        return ""
    return raw


def _elegir_asset_exe(assets: object) -> tuple[str, str]:
    if not isinstance(assets, list):
        return "", ""
    exe_url = ""
    sha_url = ""
    for item in assets:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").lower()
        dl_url = _url_github_segura(str(item.get("browser_download_url") or ""))
        if not dl_url:
            continue
        if name.endswith(".exe") and not exe_url:
            exe_url = dl_url
        elif (name.endswith(".sha256") or "sha256" in name) and not sha_url:
            sha_url = dl_url
    return exe_url, sha_url


def evaluar_release(payload: dict, current_version: str = APP_VERSION) -> dict:
    """Evalúa la respuesta JSON de GitHub Releases sin realizar llamadas de red."""
    if not isinstance(payload, dict):
        return {"ok": False, "error": "Respuesta inválida del servidor de releases."}
    tag = str(payload.get("tag_name") or "").strip()
    if not tag:
        return {"ok": False, "error": "La última release no incluye etiqueta de versión."}

    latest = tag.lstrip("vV")
    has_update = es_version_mas_nueva(current_version, latest)
    release_url = _url_github_segura(str(payload.get("html_url") or "")) or RELEASES_PAGE_URL
    download_url, sha_url = _elegir_asset_exe(payload.get("assets"))
    notes = str(payload.get("body") or "").strip()
    if len(notes) > 400:
        notes = notes[:397].rstrip() + "..."

    return {
        "ok": True,
        "current_version": current_version,
        "latest_version": latest,
        "latest_tag": tag,
        "has_update": has_update,
        "release_url": release_url,
        "download_url": download_url or release_url,
        "sha256_url": sha_url,
        "notes": notes,
    }


def _descargar_json_github(url: str, timeout: float) -> dict:
    req = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"MusicDownloader/{APP_VERSION}",
        },
    )
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace")
    return json.loads(raw)


def verificar_actualizacion(
    current_version: str = APP_VERSION,
    *,
    fetch_json: FetchJsonFn | None = None,
    timeout: float = 6.0,
) -> dict:
    """Consulta la última release publicada en GitHub sin lanzar excepciones."""
    fetcher = fetch_json or _descargar_json_github
    try:
        payload = fetcher(RELEASES_API_URL, timeout)
    except HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "current_version": current_version,
                "latest_version": current_version,
                "latest_tag": f"v{current_version}",
                "has_update": False,
                "release_url": RELEASES_PAGE_URL,
                "download_url": "",
                "sha256_url": "",
                "notes": "",
            }
        return {"ok": False, "error": f"GitHub respondió HTTP {exc.code}."}
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        return {"ok": False, "error": f"No se pudo comprobar actualizaciones: {exc}"}
    return evaluar_release(payload, current_version=current_version)


def abrir_url_segura(url: str) -> dict:
    """Abre solo URLs HTTPS pertenecientes a ``github.com``."""
    safe = _url_github_segura(url)
    if not safe:
        return {"ok": False, "error": "URL no permitida."}
    webbrowser.open(safe)
    return {"ok": True, "url": safe}
