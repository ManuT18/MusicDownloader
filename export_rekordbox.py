# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exportación de biblioteca local a playlists .m3u8 por género y XML de rekordbox."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import quote
import xml.etree.ElementTree as ET

from cue_detect import analizar_biblioteca_cues, librosa_disponible
from downloader import nombre_seguro
from library import escanear_biblioteca

VALID_FORMATS = frozenset({"m3u8", "xml"})
SIN_GENERO_LABEL = "Sin género"
_REKORDBOX_KINDS = {
    ".mp3": "MP3 File",
    ".m4a": "M4A File",
    ".flac": "FLAC File",
    ".wav": "WAV File",
}


def uri_rekordbox(ruta: Path) -> str:
    """Convierte una ruta local al formato ``file://localhost/...`` esperado por rekordbox."""
    posix = ruta.as_posix().lstrip("/")
    return f"file://localhost/{quote(posix, safe='/:')}"


def _genero_de_track(track: dict) -> str:
    genre = str(track.get("genre") or "").strip()
    if genre:
        return genre
    folder = str(track.get("folder") or "").strip()
    if folder:
        return folder.split("/")[0]
    return SIN_GENERO_LABEL


def _agrupar_por_genero(tracks: list[dict]) -> dict[str, list[dict]]:
    grupos: dict[str, list[dict]] = defaultdict(list)
    for track in tracks:
        grupos[_genero_de_track(track)].append(track)
    return {
        genero: sorted(lista, key=lambda t: (t.get("artist", "").lower(), t.get("title", "").lower(), t["path"]))
        for genero, lista in sorted(grupos.items(), key=lambda kv: kv[0].lower())
    }


def _etiqueta_extinf(track: dict) -> str:
    artist = str(track.get("artist") or "").strip()
    title = str(track.get("title") or track.get("filename") or "Track").strip()
    return f"{artist} - {title}" if artist else title


def exportar_m3u8(
    base_dir: Path,
    grupos: dict[str, list[dict]],
    dest_dir: Path,
) -> list[Path]:
    """Genera un archivo ``.m3u8`` UTF-8 por género dentro de ``dest_dir``."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    generados: list[Path] = []
    for genero, tracks in grupos.items():
        nombre = nombre_seguro(genero, max_len=80)
        ruta_m3u = dest_dir / f"{nombre}.m3u8"
        lineas = ["#EXTM3U"]
        for track in tracks:
            abs_path = (base_dir / track["path"]).resolve()
            dur = int(round(float(track.get("duration") or 0)))
            lineas.append(f"#EXTINF:{dur},{_etiqueta_extinf(track)}")
            lineas.append(str(abs_path))
        ruta_m3u.write_text("\n".join(lineas) + "\n", encoding="utf-8")
        generados.append(ruta_m3u)
    return generados


def _adjuntar_tempo_y_cues(track_el: ET.Element, cue_data: dict | None) -> None:
    if not cue_data:
        return
    bpm = float(cue_data.get("bpm") or 0.0)
    if bpm > 0:
        grid_start = max(0.0, float(cue_data.get("beatgrid_start") or 0.0))
        ET.SubElement(
            track_el,
            "TEMPO",
            {
                "Inizio": f"{grid_start:.3f}",
                "Bpm": f"{bpm:.2f}",
                "Metro": "4/4",
                "Battito": "1",
            },
        )
    for cue in cue_data.get("cues") or []:
        ET.SubElement(
            track_el,
            "POSITION_MARK",
            {
                "Name": str(cue.get("name") or ""),
                "Type": "0",
                "Start": f"{max(0.0, float(cue.get('start') or 0.0)):.3f}",
                "Num": str(int(cue.get("num", 0))),
                "Red": str(int(cue.get("red", 255))),
                "Green": str(int(cue.get("green", 255))),
                "Blue": str(int(cue.get("blue", 255))),
            },
        )


def exportar_rekordbox_xml(
    base_dir: Path,
    tracks: list[dict],
    grupos: dict[str, list[dict]],
    xml_path: Path,
    *,
    cues_by_path: dict[str, dict] | None = None,
) -> Path:
    """Genera ``rekordbox.xml`` (formato oficial ``DJ_PLAYLISTS`` v1.0.0)."""
    xml_path.parent.mkdir(parents=True, exist_ok=True)

    root = ET.Element("DJ_PLAYLISTS", {"Version": "1.0.0"})
    ET.SubElement(
        root,
        "PRODUCT",
        {"Name": "MusicDownloader", "Version": "1.0.0", "Company": "ManuT18"},
    )

    collection = ET.SubElement(root, "COLLECTION", {"Entries": str(len(tracks))})
    id_por_path: dict[str, str] = {}
    for idx, track in enumerate(tracks, start=1):
        tid = str(idx)
        id_por_path[track["path"]] = tid
        abs_path = (base_dir / track["path"]).resolve()
        kind = _REKORDBOX_KINDS.get(abs_path.suffix.lower(), "Audio File")
        track_el = ET.SubElement(
            collection,
            "TRACK",
            {
                "TrackID": tid,
                "Name": str(track.get("title") or track.get("filename") or ""),
                "Artist": str(track.get("artist") or ""),
                "Genre": str(track.get("genre") or ""),
                "Kind": kind,
                "Size": str(int(track.get("size_bytes") or 0)),
                "TotalTime": str(int(round(float(track.get("duration") or 0)))),
                "BitRate": str(int(track.get("bitrate") or 0)),
                "Location": uri_rekordbox(abs_path),
            },
        )
        if cues_by_path:
            _adjuntar_tempo_y_cues(track_el, cues_by_path.get(track["path"]))

    playlists = ET.SubElement(root, "PLAYLISTS")
    node_root = ET.SubElement(
        playlists,
        "NODE",
        {"Type": "0", "Name": "ROOT", "Count": str(len(grupos))},
    )
    for genero, items in grupos.items():
        node_genre = ET.SubElement(
            node_root,
            "NODE",
            {"Name": genero, "Type": "1", "KeyType": "0", "Entries": str(len(items))},
        )
        for track in items:
            ET.SubElement(node_genre, "TRACK", {"Key": id_por_path[track["path"]]})

    ET.indent(root, space="  ")
    ET.ElementTree(root).write(str(xml_path), encoding="utf-8", xml_declaration=True)
    return xml_path


def exportar_rekordbox(
    output_dir: str | Path,
    *,
    dest_dir: str | Path | None = None,
    formatos: Iterable[str] = ("m3u8", "xml"),
    tracks: list[dict] | None = None,
    incluir_corruptas: bool = False,
    auto_cues: bool = False,
    cue_analyzer: Callable[[Path], dict] | None = None,
) -> dict:
    """Exporta la biblioteca local a ``.m3u8`` por género y/o ``rekordbox.xml``."""
    elegidos = {str(f).strip().lower() for f in formatos if str(f).strip()}
    invalidos = elegidos - VALID_FORMATS
    if not elegidos or invalidos:
        raise ValueError(f"Formatos inválidos: {sorted(invalidos) or 'ninguno'}. Usá 'm3u8' y/o 'xml'.")

    base = Path(output_dir)
    target = Path(dest_dir) if dest_dir is not None else base / "rekordbox"
    lista = tracks if tracks is not None else escanear_biblioteca(base)["tracks"]

    validas = [t for t in lista if incluir_corruptas or not t.get("corrupt")]
    skipped_corrupt = len(lista) - len(validas)
    validas_ordenadas = sorted(validas, key=lambda t: t["path"])
    grupos = _agrupar_por_genero(validas_ordenadas)

    cues_by_path: dict[str, dict] = {}
    cue_stats = {"analyzed": 0, "cached": 0, "errors": 0}
    if auto_cues and "xml" in elegidos and validas_ordenadas:
        if cue_analyzer is None and not librosa_disponible():
            raise RuntimeError("Para generar Hot Cues automáticos instalá librosa (pip install librosa).")
        cues_by_path, cue_stats = analizar_biblioteca_cues(base, validas_ordenadas, analyzer=cue_analyzer)

    m3u8_files: list[str] = []
    xml_path_str = ""
    if validas_ordenadas:
        if "m3u8" in elegidos:
            m3u8_files = [str(p) for p in exportar_m3u8(base, grupos, target)]
        if "xml" in elegidos:
            xml_path_str = str(
                exportar_rekordbox_xml(
                    base,
                    validas_ordenadas,
                    grupos,
                    target / "rekordbox.xml",
                    cues_by_path=cues_by_path or None,
                )
            )

    return {
        "ok": True,
        "dest_dir": str(target),
        "xml_path": xml_path_str,
        "m3u8_files": m3u8_files,
        "track_count": len(validas_ordenadas),
        "playlist_count": len(grupos),
        "skipped_corrupt": skipped_corrupt,
        "cues_count": sum(1 for v in cues_by_path.values() if v.get("cues")),
        "cue_stats": cue_stats,
    }
