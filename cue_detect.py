# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Análisis Nivel 2 (librosa): BPM, beatgrid y Hot Cues A–E alineados por frase."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

CACHE_FILENAME = ".hotcues.json"
CACHE_VERSION = 1

# Colores estándar para Hot Cues en rekordbox XML (RGB 0..255).
CUE_SPECS: tuple[tuple[str, int, int, int], ...] = (
    ("Intro", 40, 226, 20),
    ("Drop 1", 255, 50, 30),
    ("Break", 48, 150, 255),
    ("Drop 2", 255, 110, 20),
    ("Outro", 255, 200, 0),
)

MIN_CUE_SEPARATION_SEC = 4.0
DEFAULT_SR = 22050
HOP_LENGTH = 512


def _make_cue(slot: int, start: float) -> dict:
    name, r, g, b = CUE_SPECS[slot]
    return {
        "num": slot,
        "name": name,
        "start": round(max(0.0, float(start)), 3),
        "red": r,
        "green": g,
        "blue": b,
    }


def _percentil(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def _energia_por_frases(beat_times: list[float], beat_energies: list[float], phrase_beats: int) -> list[tuple[float, float]]:
    frases: list[tuple[float, float]] = []
    for i in range(0, len(beat_times), phrase_beats):
        ventana = beat_energies[i : i + phrase_beats]
        if len(ventana) < max(4, phrase_beats // 2):
            break
        frases.append((beat_times[i], sum(ventana) / len(ventana)))
    return frases


def _elegir_drop1(frases: list[tuple[float, float]], umbral_alto: float) -> int | None:
    if len(frases) < 2:
        return None
    limite = max(2, int(len(frases) * 0.55))
    for idx in range(1, limite):
        t_cur, e_cur = frases[idx]
        e_prev = frases[idx - 1][1]
        if e_cur >= umbral_alto and e_cur >= e_prev * 1.12:
            return idx
    candidatos = range(1, limite)
    return max(candidatos, key=lambda i: frases[i][1])


def _elegir_break(frases: list[tuple[float, float]], drop1_idx: int) -> int | None:
    inicio = drop1_idx + 1
    fin = max(inicio, int(len(frases) * 0.85))
    if inicio >= len(frases) or inicio >= fin:
        return None
    return min(range(inicio, fin), key=lambda i: frases[i][1])


def _elegir_drop2(frases: list[tuple[float, float]], break_idx: int, umbral_alto: float) -> int | None:
    inicio = break_idx + 1
    fin = max(inicio, len(frases) - 1)
    if inicio >= fin:
        return None
    for idx in range(inicio, fin):
        if frases[idx][1] >= umbral_alto:
            return idx
    return max(range(inicio, fin), key=lambda i: frases[i][1])


def _elegir_outro(frases: list[tuple[float, float]], last_idx: int, umbral_outro: float) -> int | None:
    if len(frases) < 4 or last_idx >= len(frases) - 1:
        return None
    for idx in range(len(frases) - 1, last_idx, -1):
        if frases[idx][1] < umbral_outro:
            continue
        if idx + 1 < len(frases):
            return idx + 1
    return len(frases) - 1


def seleccionar_cues_desde_energia(
    beat_times: list[float],
    beat_energies: list[float],
    duration: float,
) -> tuple[float, list[dict]]:
    """Selecciona ``(beatgrid_start, cues)`` de forma pura a partir de beats y energía."""
    if not beat_times or not beat_energies or duration <= 2.0:
        return 0.0, []

    n = min(len(beat_times), len(beat_energies))
    beats = [float(t) for t in beat_times[:n]]
    energias = [max(0.0, float(e)) for e in beat_energies[:n]]

    p90 = _percentil(energias, 90.0)
    if p90 <= 1e-6:
        return round(beats[0], 3), [_make_cue(0, beats[0])]

    umbral_intro = p90 * 0.18
    intro_beat_idx = next((i for i, e in enumerate(energias) if e >= umbral_intro), 0)
    beatgrid_start = beats[intro_beat_idx]

    beats_activos = beats[intro_beat_idx:]
    energias_activas = energias[intro_beat_idx:]
    phrase_beats = 32 if duration >= 95.0 else 16
    frases = _energia_por_frases(beats_activos, energias_activas, phrase_beats)
    if len(frases) < 2:
        return round(beatgrid_start, 3), [_make_cue(0, beatgrid_start)]

    energies_f = [e for _, e in frases]
    peak = max(energies_f)
    umbral_alto = peak * 0.72
    umbral_outro = peak * 0.65

    candidatos: list[tuple[int, float]] = [(0, frases[0][0])]
    drop1_idx = _elegir_drop1(frases, umbral_alto)
    last_idx = 0
    if drop1_idx is not None:
        candidatos.append((1, frases[drop1_idx][0]))
        last_idx = drop1_idx

        break_idx = _elegir_break(frases, drop1_idx)
        if break_idx is not None and frases[break_idx][1] < frases[drop1_idx][1] * 0.90:
            candidatos.append((2, frases[break_idx][0]))
            last_idx = break_idx

            drop2_idx = _elegir_drop2(frases, break_idx, umbral_alto)
            if drop2_idx is not None:
                candidatos.append((3, frases[drop2_idx][0]))
                last_idx = drop2_idx

    outro_idx = _elegir_outro(frases, last_idx, umbral_outro)
    if outro_idx is not None:
        candidatos.append((4, frases[outro_idx][0]))

    cues: list[dict] = []
    ultimo_t = -MIN_CUE_SEPARATION_SEC
    for slot, tiempo in candidatos:
        if tiempo < 0.0 or tiempo >= duration - 1.0:
            continue
        if cues and (tiempo - ultimo_t) < MIN_CUE_SEPARATION_SEC:
            continue
        cue = _make_cue(slot, tiempo)
        cue["num"] = len(cues)
        cues.append(cue)
        ultimo_t = tiempo

    return round(beatgrid_start, 3), cues


def librosa_disponible() -> bool:
    """Devuelve True si ``librosa`` y ``numpy`` pueden importarse."""
    import importlib.util

    return bool(importlib.util.find_spec("librosa") and importlib.util.find_spec("numpy"))


def analizar_pista_cues(ruta: str | Path) -> dict:
    """Analiza un archivo de audio con ``librosa`` y devuelve BPM, beatgrid y Hot Cues."""
    import librosa
    import numpy as np

    path = Path(ruta)
    y, sr = librosa.load(str(path), sr=DEFAULT_SR, mono=True)
    duration = float(len(y)) / float(sr) if sr else 0.0
    if duration <= 2.0:
        return {"bpm": 0.0, "beatgrid_start": 0.0, "cues": []}

    tempo_raw, beat_frames = librosa.beat.beat_track(y=y, sr=sr, hop_length=HOP_LENGTH, units="frames")
    bpm = round(float(np.atleast_1d(tempo_raw)[0]), 2)
    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP_LENGTH).tolist()

    rms = librosa.feature.rms(y=y, hop_length=HOP_LENGTH)[0]
    beat_energies = [
        float(rms[min(int(f), len(rms) - 1)]) if len(rms) else 0.0
        for f in beat_frames
    ]
    beatgrid_start, cues = seleccionar_cues_desde_energia(beat_times, beat_energies, duration)
    return {
        "bpm": bpm if bpm > 0 else 0.0,
        "beatgrid_start": beatgrid_start,
        "cues": cues,
    }


def _cargar_cache(cache_path: Path) -> dict:
    if not cache_path.is_file():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("version") == CACHE_VERSION:
            items = data.get("items")
            return items if isinstance(items, dict) else {}
    except (OSError, ValueError):
        return {}
    return {}


def _guardar_cache(cache_path: Path, items: dict) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    payload = {"version": CACHE_VERSION, "items": items}
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cache_path)


def analizar_biblioteca_cues(
    base_dir: Path,
    tracks: list[dict],
    *,
    analyzer: Callable[[Path], dict] | None = None,
    cache_path: Path | None = None,
) -> tuple[dict[str, dict], dict[str, int]]:
    """Analiza pistas usando caché ``.hotcues.json`` por ``(path, size, mtime_ns)``."""
    fn = analyzer or analizar_pista_cues
    cpath = cache_path or (base_dir / CACHE_FILENAME)
    cache = _cargar_cache(cpath)
    resultados: dict[str, dict] = {}
    stats = {"analyzed": 0, "cached": 0, "errors": 0}
    dirty = False

    for track in tracks:
        rel = track["path"]
        abs_path = base_dir / rel
        if not abs_path.is_file():
            stats["errors"] += 1
            continue
        st = abs_path.stat()
        prev = cache.get(rel)
        if (
            isinstance(prev, dict)
            and prev.get("size") == st.st_size
            and prev.get("mtime_ns") == st.st_mtime_ns
            and isinstance(prev.get("data"), dict)
        ):
            resultados[rel] = prev["data"]
            stats["cached"] += 1
            continue
        try:
            data = fn(abs_path)
            resultados[rel] = data
            cache[rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "data": data}
            stats["analyzed"] += 1
            dirty = True
        except Exception:
            stats["errors"] += 1

    if dirty:
        _guardar_cache(cpath, cache)
    return resultados, stats
