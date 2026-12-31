# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Motor de biblioteca local: escaneo, corruptas, duplicados (SHA-256 + metadatos) y acciones."""

from __future__ import annotations

from collections import defaultdict
import contextlib
import hashlib
from pathlib import Path
import shutil
import threading

from mutagen.id3 import ID3, ID3NoHeaderError
from mutagen.mp3 import MP3

from downloader import nombre_seguro
from history import HistorialDescargas, normalizar_texto
from tags import escribir_tags_mp3, limpiar_titulo

MIN_VALID_BYTES = 100 * 1024
DURATION_TOLERANCE_SEC = 3.0
_HASH_CHUNK_BYTES = 64 * 1024


def _resolver_ruta_segura(base: Path, rel_path: str) -> Path:
    """Resuelve ``rel_path`` exigiendo que sea un ``.mp3`` estrictamente dentro de ``base``."""
    base_res = base.resolve()
    raw = str(rel_path or "").strip()
    if not raw:
        raise ValueError("Ruta vacía.")
    candidato = (base_res / raw).resolve()
    if not candidato.is_relative_to(base_res) or candidato == base_res:
        raise ValueError(f"Ruta fuera de la carpeta de descargas: {raw}")
    if candidato.suffix.lower() != ".mp3":
        raise ValueError(f"Solo se permiten archivos .mp3: {raw}")
    return candidato


def _calcular_sha256(ruta: Path) -> str:
    digest = hashlib.sha256()
    with ruta.open("rb") as fh:
        while True:
            chunk = fh.read(_HASH_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _leer_texto_frame(tags: ID3 | None, frame_id: str) -> str:
    if tags is None:
        return ""
    frame = tags.get(frame_id)
    if frame is None:
        return ""
    return str(frame).strip()


def _leer_info_mp3(ruta: Path, base: Path, min_valid_bytes: int) -> dict:
    """Lee metadatos, duración, bitrate y estado de integridad de un archivo MP3."""
    rel_path = ruta.relative_to(base).as_posix()
    folder = ruta.parent.relative_to(base).as_posix() if ruta.parent != base else ""
    size_bytes = ruta.stat().st_size

    artist = ""
    title = ruta.stem
    genre = ""
    has_cover = False
    duration = 0.0
    bitrate = 0
    corrupt_reason = ""

    try:
        audio = MP3(str(ruta))
        info = audio.info
        duration = float(getattr(info, "length", 0.0) or 0.0)
        bitrate = int(round((getattr(info, "bitrate", 0) or 0) / 1000))
    except Exception:
        corrupt_reason = "archivo MP3 ilegible"

    try:
        tags = ID3(str(ruta))
        artist = _leer_texto_frame(tags, "TPE1")
        title_tag = _leer_texto_frame(tags, "TIT2")
        if title_tag:
            title = title_tag
        genre = _leer_texto_frame(tags, "TCON")
        has_cover = bool(tags.getall("APIC"))
    except (ID3NoHeaderError, Exception):
        pass

    if not corrupt_reason:
        if size_bytes < min_valid_bytes:
            corrupt_reason = f"tamaño menor a {min_valid_bytes // 1024} KB"
        elif duration <= 0:
            corrupt_reason = "sin duración válida"

    return {
        "path": rel_path,
        "filename": ruta.name,
        "folder": folder,
        "artist": artist,
        "title": title,
        "genre": genre,
        "duration": round(duration, 2),
        "bitrate": bitrate,
        "size_bytes": size_bytes,
        "has_cover": has_cover,
        "corrupt": bool(corrupt_reason),
        "corrupt_reason": corrupt_reason,
        "duplicate_group": "",
        "duplicate_reason": "",
    }


def _clave_metadatos(track: dict) -> tuple[str, str] | None:
    """Clave ``(artista_norm, titulo_norm)`` segura para comparar duplicados ±3s."""
    if track["corrupt"] or track["duration"] <= 0:
        return None
    artist_norm = normalizar_texto(track["artist"])
    title_norm = normalizar_texto(limpiar_titulo(track["title"]))
    if not title_norm:
        return None
    # Sin artista, exigir al menos 2 palabras en el título para evitar falsos positivos
    if not artist_norm and len(title_norm.split()) < 2:
        return None
    return artist_norm, title_norm


def _unir_duplicados_sha256(
    tracks: list[dict],
    base: Path,
    union_fn,
) -> set[int]:
    """Une índices de archivos con tamaño y SHA-256 idénticos."""
    sha_matched: set[int] = set()
    por_tamano: dict[int, list[int]] = defaultdict(list)
    for idx, track in enumerate(tracks):
        por_tamano[track["size_bytes"]].append(idx)

    for indices in por_tamano.values():
        if len(indices) < 2:
            continue
        por_hash: dict[str, list[int]] = defaultdict(list)
        for idx in indices:
            try:
                digest = _calcular_sha256(base / tracks[idx]["path"])
            except OSError:
                continue
            por_hash[digest].append(idx)
        for grupo in por_hash.values():
            if len(grupo) < 2:
                continue
            sha_matched.update(grupo)
            for idx in grupo[1:]:
                union_fn(grupo[0], idx)
    return sha_matched


def _unir_duplicados_metadatos(
    tracks: list[dict],
    union_fn,
) -> set[int]:
    """Une índices que comparten artista+título normalizados y duración ±3s."""
    meta_matched: set[int] = set()
    por_meta: dict[tuple[str, str], list[int]] = defaultdict(list)
    for idx, track in enumerate(tracks):
        clave = _clave_metadatos(track)
        if clave is not None:
            por_meta[clave].append(idx)

    for indices in por_meta.values():
        if len(indices) < 2:
            continue
        ordenados = sorted(indices, key=lambda i: tracks[i]["duration"])
        for prev_i, curr_i in zip(ordenados, ordenados[1:]):
            if abs(tracks[curr_i]["duration"] - tracks[prev_i]["duration"]) <= DURATION_TOLERANCE_SEC:
                union_fn(prev_i, curr_i)
                meta_matched.update((prev_i, curr_i))
    return meta_matched


def _detectar_duplicados(tracks: list[dict], base: Path) -> list[dict]:
    """Agrupa duplicados por SHA-256 (copias exactas) y metadatos (artista+título ±3s)."""
    parent = list(range(len(tracks)))

    def _find(idx: int) -> int:
        while parent[idx] != idx:
            parent[idx] = parent[parent[idx]]
            idx = parent[idx]
        return idx

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    sha_matched = _unir_duplicados_sha256(tracks, base, _union)
    meta_matched = _unir_duplicados_metadatos(tracks, _union)

    clusters: dict[int, list[int]] = defaultdict(list)
    for idx in range(len(tracks)):
        clusters[_find(idx)].append(idx)

    grupos_salida: list[dict] = []
    for miembros in sorted(clusters.values(), key=lambda g: tracks[g[0]]["path"]):
        if len(miembros) < 2:
            continue
        group_id = f"dup-{len(grupos_salida) + 1}"
        tiene_meta = any(i in meta_matched for i in miembros)
        group_reason = "metadatos" if (tiene_meta and not all(i in sha_matched for i in miembros)) else "sha256"
        for idx in miembros:
            tracks[idx]["duplicate_group"] = group_id
            tracks[idx]["duplicate_reason"] = "sha256" if idx in sha_matched else "metadatos"
        grupos_salida.append(
            {
                "id": group_id,
                "reason": group_reason,
                "files": [tracks[i]["path"] for i in miembros],
            }
        )
    return grupos_salida


def escanear_biblioteca(
    output_dir: str | Path,
    *,
    min_valid_bytes: int = MIN_VALID_BYTES,
) -> dict:
    """Escanea recursivamente ``output_dir`` y reporta corruptas y duplicados."""
    base = Path(output_dir)
    if not base.is_dir():
        return {
            "tracks": [],
            "genres": [],
            "duplicate_groups": [],
            "stats": {
                "total": 0,
                "corrupt": 0,
                "duplicate_files": 0,
                "duplicate_groups": 0,
                "total_bytes": 0,
            },
        }

    archivos = sorted(p for p in base.rglob("*.mp3") if p.is_file())
    tracks = [_leer_info_mp3(p, base, min_valid_bytes) for p in archivos]
    duplicate_groups = _detectar_duplicados(tracks, base)
    genres = sorted({t["genre"] for t in tracks if t["genre"]})
    duplicate_files = sum(1 for t in tracks if t["duplicate_group"])

    return {
        "tracks": tracks,
        "genres": genres,
        "duplicate_groups": duplicate_groups,
        "stats": {
            "total": len(tracks),
            "corrupt": sum(1 for t in tracks if t["corrupt"]),
            "duplicate_files": duplicate_files,
            "duplicate_groups": len(duplicate_groups),
            "total_bytes": sum(t["size_bytes"] for t in tracks),
        },
    }


def _limpiar_carpeta_si_vacia(carpeta: Path, raiz: Path) -> None:
    raiz_res = raiz.resolve()
    actual = carpeta.resolve()
    while actual != raiz_res and actual.is_relative_to(raiz_res):
        try:
            if any(actual.iterdir()):
                break
            actual.rmdir()
        except OSError:
            break
        actual = actual.parent


def _destino_sin_colision(carpeta: Path, nombre: str) -> Path:
    destino = carpeta / nombre
    if not destino.exists():
        return destino
    stem = Path(nombre).stem
    ext = Path(nombre).suffix
    contador = 2
    while destino.exists():
        destino = carpeta / f"{stem} ({contador}){ext}"
        contador += 1
    return destino


def cambiar_genero_archivos(
    output_dir: str | Path,
    rel_paths: list[str],
    nuevo_genero: str,
    *,
    history: HistorialDescargas | None = None,
    file_lock: threading.Lock | None = None,
) -> dict:
    """Actualiza el tag ``TCON`` y mueve los MP3 seleccionados a ``<output_dir>/<Género>/``."""
    base = Path(output_dir)
    genero_limpio = str(nuevo_genero or "").strip()[:60]
    carpeta_destino = base / nombre_seguro(genero_limpio, max_len=60) if genero_limpio else base
    lock_ctx = file_lock if file_lock is not None else contextlib.nullcontext()

    updated: list[dict] = []
    errors: list[dict] = []

    with lock_ctx:
        for rel in rel_paths:
            try:
                src = _resolver_ruta_segura(base, rel)
                if not src.is_file():
                    errors.append({"path": rel, "error": "Archivo no encontrado."})
                    continue

                escribir_tags_mp3(src, genre=genero_limpio)

                old_rel = src.relative_to(base.resolve()).as_posix()
                if src.parent.resolve() == carpeta_destino.resolve():
                    new_rel = old_rel
                else:
                    carpeta_destino.mkdir(parents=True, exist_ok=True)
                    dest = _destino_sin_colision(carpeta_destino, src.name)
                    shutil.move(str(src), str(dest))
                    _limpiar_carpeta_si_vacia(src.parent, base)
                    new_rel = dest.relative_to(base.resolve()).as_posix()
                    if history is not None:
                        history.actualizar_ruta(old_rel, new_rel)

                updated.append({"old": old_rel, "new": new_rel, "genre": genero_limpio})
            except Exception as exc:
                errors.append({"path": str(rel), "error": str(exc)})

    return {"ok": len(errors) == 0, "updated": updated, "errors": errors}


def eliminar_archivos(
    output_dir: str | Path,
    rel_paths: list[str],
    *,
    history: HistorialDescargas | None = None,
    file_lock: threading.Lock | None = None,
) -> dict:
    """Elimina de forma segura los MP3 indicados y sincroniza el historial."""
    base = Path(output_dir)
    lock_ctx = file_lock if file_lock is not None else contextlib.nullcontext()

    deleted: list[str] = []
    missing: list[str] = []
    errors: list[dict] = []

    with lock_ctx:
        for rel in rel_paths:
            try:
                target = _resolver_ruta_segura(base, rel)
                norm_rel = target.relative_to(base.resolve()).as_posix()
                if not target.is_file():
                    missing.append(norm_rel)
                    if history is not None:
                        history.eliminar_ruta(norm_rel)
                    continue
                target.unlink()
                _limpiar_carpeta_si_vacia(target.parent, base)
                if history is not None:
                    history.eliminar_ruta(norm_rel)
                deleted.append(norm_rel)
            except Exception as exc:
                errors.append({"path": str(rel), "error": str(exc)})

    return {"ok": len(errors) == 0, "deleted": deleted, "missing": missing, "errors": errors}
