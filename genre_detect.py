# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Detección automática de género desde biblioteca local, tags externos y reglas."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re
from typing import Iterable

from history import es_url, normalizar_texto
from system_tools import SUPPORTED_AUDIO_SUFFIXES
from tags import extraer_artista_titulo, leer_tags_basicos

DEFAULT_GENRES: tuple[str, ...] = (
    "Bailongo y Fiesta",
    "Cuarteto",
    "Cumbia",
    "EDM y Dance",
    "Funk, Disco y Groove",
    "Hip-Hop",
    "House y Tech House",
    "Pop Latino",
    "RKT y Turreo",
    "Reggaetón Moderno",
    "Reggaetón Old School",
    "Rock Nacional",
    "Techno y Melodic",
    "Trap Latino",
)

IGNORED_LIBRARY_DIRS = frozenset({"rekordbox"})

_COLLAB_SPLIT_RE = re.compile(
    r"\s*(?:,|&|/|;|\bft\.?\b|\bfeat\.?\b|\bfeaturing\b|\bwith\b|\bx\b)\s*",
    re.IGNORECASE,
)

# Ordenadas de más específica a más general.
_KEYWORD_RULES: tuple[tuple[str, str], ...] = (
    ("melodic techno", "Techno y Melodic"),
    ("tech house", "House y Tech House"),
    ("deep house", "House y Tech House"),
    ("rock nacional", "Rock Nacional"),
    ("rock argentino", "Rock Nacional"),
    ("trap latino", "Trap Latino"),
    ("latin trap", "Trap Latino"),
    ("pop latino", "Pop Latino"),
    ("latin pop", "Pop Latino"),
    ("reggaeton old school", "Reggaetón Old School"),
    ("reggaeton clasico", "Reggaetón Old School"),
    ("reggaeton viejo", "Reggaetón Old School"),
    ("reggaeton antiguo", "Reggaetón Old School"),
    ("perreo viejo", "Reggaetón Old School"),
    ("bailongo", "Bailongo y Fiesta"),
    ("cuarteto", "Cuarteto"),
    ("cumbia", "Cumbia"),
    ("rkt", "RKT y Turreo"),
    ("turreo", "RKT y Turreo"),
    ("cachengue", "RKT y Turreo"),
    ("reggaeton", "Reggaetón Moderno"),
    ("urbano", "Reggaetón Moderno"),
    ("trap", "Trap Latino"),
    ("hip hop", "Hip-Hop"),
    ("rap", "Hip-Hop"),
    ("funk", "Funk, Disco y Groove"),
    ("disco", "Funk, Disco y Groove"),
    ("groove", "Funk, Disco y Groove"),
    ("techno", "Techno y Melodic"),
    ("house", "House y Tech House"),
    ("edm", "EDM y Dance"),
    ("dance", "EDM y Dance"),
)

# En títulos/consultas solo se aplican pistas explícitas para evitar falsos positivos.
_TITLE_RULES: tuple[tuple[str, str], ...] = (
    ("melodic techno", "Techno y Melodic"),
    ("tech house", "House y Tech House"),
    ("deep house", "House y Tech House"),
    ("version cumbia", "Cumbia"),
    ("cumbia version", "Cumbia"),
    ("cumbia remix", "Cumbia"),
    ("cuarteto", "Cuarteto"),
    ("rkt", "RKT y Turreo"),
    ("turreo", "RKT y Turreo"),
    ("reggaeton", "Reggaetón Moderno"),
)

_IGNORED_TAGS = frozenset({"music", "musica", "audio", "video", "song", "track", "official"})


def listar_generos(output_dir: str | Path | None) -> list[str]:
    """Devuelve las carpetas de género existentes en ``output_dir`` o los defaults."""
    if not output_dir:
        return list(DEFAULT_GENRES)
    base = Path(output_dir)
    if not base.is_dir():
        return list(DEFAULT_GENRES)
    carpetas = sorted(
        (
            p.name
            for p in base.iterdir()
            if p.is_dir()
            and not p.name.startswith(".")
            and p.name.lower() not in IGNORED_LIBRARY_DIRS
        ),
        key=str.lower,
    )
    return carpetas or list(DEFAULT_GENRES)


def _leer_artista_archivo(ruta: Path) -> str:
    return str(leer_tags_basicos(ruta)["artist"])


def _dividir_artistas(artist: str) -> list[str]:
    partes = [normalizar_texto(p) for p in _COLLAB_SPLIT_RE.split(artist or "")]
    return [p for p in partes if len(p) >= 2]


def construir_indice_artistas(output_dir: str | Path | None) -> dict[str, str]:
    """Construye un mapa ``artista_norm -> género`` a partir de la biblioteca local."""
    if not output_dir:
        return {}
    base = Path(output_dir)
    if not base.is_dir():
        return {}

    exact_counts: dict[str, Counter[str]] = defaultdict(Counter)
    collab_counts: dict[str, Counter[str]] = defaultdict(Counter)

    for carpeta in base.iterdir():
        if not carpeta.is_dir() or carpeta.name.startswith(".") or carpeta.name.lower() in IGNORED_LIBRARY_DIRS:
            continue
        genero = carpeta.name
        for archivo in carpeta.rglob("*"):
            if not archivo.is_file() or archivo.suffix.lower() not in SUPPORTED_AUDIO_SUFFIXES:
                continue
            artista = _leer_artista_archivo(archivo)
            if not artista:
                continue
            art_norm = normalizar_texto(artista)
            if art_norm:
                exact_counts[art_norm][genero] += 1
            for collab in _dividir_artistas(artista):
                collab_counts[collab][genero] += 1

    indice: dict[str, str] = {}
    for art_norm, counter in exact_counts.items():
        top_genre, top_count = counter.most_common(1)[0]
        if top_count / sum(counter.values()) >= 0.6:
            indice[art_norm] = top_genre
    for collab, counter in collab_counts.items():
        if collab in indice:
            continue
        top_genre, top_count = counter.most_common(1)[0]
        if top_count / sum(counter.values()) >= 0.6:
            indice[collab] = top_genre
    return indice


def _coincide_reglas(texto: str, rules: tuple[tuple[str, str], ...]) -> str:
    norm = normalizar_texto(texto)
    if not norm or norm in _IGNORED_TAGS:
        return ""
    for pattern, genre in rules:
        if re.search(rf"(?:^|\s){re.escape(pattern)}(?:$|\s)", norm):
            return genre
    return ""


def _resolver_por_artista(artist: str, indice: dict[str, str]) -> str:
    if not artist or not indice:
        return ""
    art_norm = normalizar_texto(artist)
    if art_norm in indice:
        return indice[art_norm]
    for collab in _dividir_artistas(artist):
        if collab in indice:
            return indice[collab]
    return ""


def inferir_genero_playlist(
    titulo: str = "",
    tags_externos: Iterable[str] = (),
    generos_existentes: Iterable[str] = (),
) -> str:
    """Infiere un género por defecto a partir del nombre o tags de una playlist."""
    existentes_norm = {normalizar_texto(g): g for g in generos_existentes if g}
    for candidate in (*tags_externos, titulo):
        texto = str(candidate or "").strip()
        if not texto:
            continue
        norm = normalizar_texto(texto)
        if norm in _IGNORED_TAGS:
            continue
        if norm in existentes_norm:
            return existentes_norm[norm]
        por_regla = _coincide_reglas(texto, _KEYWORD_RULES)
        if por_regla:
            return por_regla
    return ""


def detectar_genero(
    *,
    artist: str = "",
    title: str = "",
    query: str = "",
    tags_externos: Iterable[str] = (),
    playlist_hint: str = "",
    indice_artistas: dict[str, str] | None = None,
    generos_existentes: Iterable[str] = (),
) -> str:
    """Infiere el género: biblioteca local -> tags track -> reglas título -> hint playlist."""
    indice = indice_artistas or {}
    art_cand = (artist or "").strip()
    tit_cand = (title or "").strip()
    if not art_cand and query and not es_url(query):
        art_cand, extracted_title = extraer_artista_titulo(query)
        tit_cand = tit_cand or extracted_title

    hallado = _resolver_por_artista(art_cand, indice)
    if hallado:
        return hallado

    existentes_norm = {normalizar_texto(g): g for g in generos_existentes if g}
    for raw_tag in tags_externos:
        tag_str = str(raw_tag or "").strip()
        if not tag_str:
            continue
        tag_norm = normalizar_texto(tag_str)
        if tag_norm in _IGNORED_TAGS:
            continue
        if tag_norm in existentes_norm:
            return existentes_norm[tag_norm]
        por_regla = _coincide_reglas(tag_str, _KEYWORD_RULES)
        if por_regla:
            return por_regla

    texto_titulo = " ".join(x for x in (tit_cand, "" if es_url(query) else query) if x)
    por_titulo = _coincide_reglas(texto_titulo, _TITLE_RULES)
    if por_titulo:
        return por_titulo

    if playlist_hint:
        return inferir_genero_playlist(playlist_hint, generos_existentes=generos_existentes)
    return ""
