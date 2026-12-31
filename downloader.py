# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Descargador de una sola canción (MP3 320 kbps) con filtro de versiones oficiales."""

from __future__ import annotations

import argparse
from difflib import SequenceMatcher
from pathlib import Path
import re
import shutil
import tempfile
import threading
from typing import Callable

import yt_dlp

from history import es_url, normalizar_texto as _normalizar

DURACION_MIN_SEG = 30
DURACION_MAX_SEG = 720  # 12 minutos: evita bajar álbumes completos
_INVALID_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')

ProgressCallback = Callable[[float, str], None]
SourceCallback = Callable[[str], None]
DuplicateCallback = Callable[[str, str], str | None]
MetadataCallback = Callable[[dict], None]


class CanceladoError(RuntimeError):
    """Se lanza cuando el usuario cancela una descarga en curso."""


class YaDescargadaError(RuntimeError):
    """Se lanza cuando se detecta que la canción ya existe antes de descargarla."""

    def __init__(self, filename: str) -> None:
        self.filename = filename
        super().__init__(f"Ya descargada: {filename}")


_NON_RETRYABLE_PATTERNS = (
    "ffmpeg no está instalado",
    "no se encontró una versión oficial",
    "no se encontró un resultado válido",
    "video unavailable",
    "this video is unavailable",
    "private video",
    "this video is private",
    "video has been removed",
    "removed by the uploader",
    "copyright",
    "members-only",
    "age-restricted",
    "sign in to confirm your age",
    "not available in your country",
    "has not made this video available",
    "unsupported url",
    "no se descargó el audio",
    "error ffmpeg",
)

_RETRYABLE_PATTERNS = (
    "timed out",
    "timeout",
    "connection",
    "temporarily unavailable",
    "temporary failure",
    "http error 429",
    "http error 500",
    "http error 502",
    "http error 503",
    "http error 504",
    "too many requests",
    "remote end closed",
    "incomplete read",
    "incompleteread",
    "reset by peer",
    "ssl",
    "urlopen error",
    "network is unreachable",
    "broken pipe",
    "eof occurred",
    "fragment",
    "unable to download webpage",
    "unable to extract",
)


def es_error_reintentable(exc: Exception) -> bool:
    """Indica si un error de descarga es temporal y conviene reintentar."""
    if isinstance(exc, (CanceladoError, YaDescargadaError, ValueError)):
        return False
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    msg = str(exc).lower()
    if any(pat in msg for pat in _NON_RETRYABLE_PATTERNS):
        return False
    return any(pat in msg for pat in _RETRYABLE_PATTERNS)

# Grabaciones en vivo (se descartan salvo que el usuario pida una versión en vivo)
_PALABRAS_EN_VIVO = (
    "en vivo",
    "en directo",
    "directo",
    "live",
    "live at",
    "live from",
    "live session",
    "vevo live",
    "sesion en vivo",
    "concierto",
    "concert",
    "recital",
    "unplugged",
    "mtv unplugged",
    "ultimo concierto",
    "me veras volver",
    "luna park",
    "movistar arena",
    "estadio river",
    "obras sanitarias",
    "cosquin",
    "festival",
    "gira",
)

# Se descartan salvo que el usuario haya escrito esa palabra en su búsqueda
_PALABRAS_EXCLUIDAS = (
    "cover",
    "karaoke",
    "instrumental",
    "tributo",
    "tribute",
    "reaccion",
    "reaction",
    "parodia",
    "parody",
    "slowed",
    "sped up",
    "nightcore",
    "8d",
    "bass boosted",
    "tutorial",
    "lesson",
    "mashup",
    "enganchado",
    "full album",
    "album completo",
    "playlist",
    "remix",
    "version cumbia",
    "acustico",
    "acoustic",
    "demo",
    "maqueta",
    "ensayo",
    "rehearsal",
    "teaser",
    "trailer",
)

# No se descartan por completo, pero quedan por debajo de audio/video oficial
_PALABRAS_LETRA = ("letra", "lyrics", "lyric video", "video lyric", "subtitulado", "con letra")

# Nombres típicos de canales de terceros que resuben música
_CANALES_SOSPECHOSOS = (
    "letras",
    "lyrics",
    "exitos",
    "canciones",
    "top music",
    "karaoke",
    "covers",
)

_STOPWORDS = {"de", "la", "el", "los", "las", "del", "en", "y", "a", "un", "una", "the", "of", "in", "to"}


def _contiene_frase(texto_norm: str, frase: str) -> bool:
    return bool(re.search(rf"\b{re.escape(frase)}\b", texto_norm))


def _token_parecido(token: str, texto_norm: str, umbral: float = 0.78) -> bool:
    """Devuelve True si ``token`` coincide exacto o de forma aproximada con alguna palabra."""
    if _contiene_frase(texto_norm, token):
        return True
    if len(token) < 4:
        return False
    for palabra in texto_norm.split():
        if len(palabra) < 3 or abs(len(palabra) - len(token)) > 2:
            continue
        if SequenceMatcher(None, token, palabra).ratio() >= umbral:
            return True
    return False


def _tokens_relevantes(texto_norm: str) -> list[str]:
    return [t for t in texto_norm.split() if len(t) > 1 and t not in _STOPWORDS]


def nombre_seguro(texto: str, max_len: int = 150) -> str:
    """Limpia caracteres inválidos para Windows/Linux/macOS."""
    limpio = _INVALID_FILENAME_RE.sub("_", texto.strip())
    limpio = re.sub(r"\s{2,}", " ", limpio).strip(" .")
    return limpio[:max_len].rstrip(" .") or "cancion"


def _canal_de(entry: dict) -> str:
    return str(entry.get("channel") or entry.get("uploader") or "").strip()


def es_version_oficial(entry: dict, consulta_norm: str = "") -> tuple[bool, str]:
    """Determina si un resultado de YouTube proviene de una fuente oficial.

    Devuelve ``(es_oficial, etiqueta_origen)``.
    """
    canal = _canal_de(entry)
    canal_low = canal.lower()
    canal_norm = _normalizar(canal)
    titulo_norm = _normalizar(str(entry.get("title") or ""))
    desc_low = str(entry.get("description") or "").lower()

    if canal_low.endswith(" - topic") or canal_low == "topic":
        return True, "Topic"
    if "provided to youtube by" in desc_low:
        return True, "Sello oficial"
    if "vevo" in canal_low:
        return True, "VEVO"

    if entry.get("channel_is_verified") is True:
        tokens_canal = _tokens_relevantes(canal_norm)
        coincide_artista = any(_token_parecido(tok, consulta_norm) for tok in tokens_canal)
        dice_oficial = "official" in titulo_norm or "oficial" in titulo_norm
        if coincide_artista or dice_oficial:
            return True, "Canal verificado"

    return False, ""


def puntuar_resultado(
    entry: dict,
    consulta: str = "",
    *,
    solo_oficiales: bool = False,
    max_duracion: int = DURACION_MAX_SEG,
) -> tuple[float, str] | None:
    """Puntúa un candidato de YouTube. Devuelve ``(puntaje, etiqueta)`` o ``None`` si se descarta."""
    if not entry:
        return None
    url = entry.get("webpage_url") or entry.get("url")
    if not url or entry.get("is_live") or entry.get("live_status") == "is_live":
        return None

    duracion = entry.get("duration")
    if duracion is not None and (duracion < DURACION_MIN_SEG or duracion > max_duracion):
        return None

    titulo_raw = str(entry.get("title") or "")
    titulo_norm = _normalizar(titulo_raw)
    canal = _canal_de(entry)
    canal_norm = _normalizar(canal)
    consulta_norm = _normalizar(consulta)
    combinado_norm = f"{titulo_norm} {canal_norm}".strip()

    # Descartar grabaciones en vivo salvo que el usuario pida una explícitamente
    bonus_version = 0.0
    pide_vivo = any(_contiene_frase(consulta_norm, p) for p in _PALABRAS_EN_VIVO)
    es_vivo = any(_contiene_frase(titulo_norm, p) for p in _PALABRAS_EN_VIVO)
    if es_vivo and not pide_vivo:
        return None
    if es_vivo and pide_vivo:
        bonus_version = 40.0

    # Descartar covers, karaoke, remixes, etc. si el usuario no los pidió;
    # si el usuario sí los pidió, premiar el candidato que coincide.
    for palabra in _PALABRAS_EXCLUIDAS:
        en_titulo = _contiene_frase(titulo_norm, palabra)
        en_consulta = _contiene_frase(consulta_norm, palabra)
        if en_titulo and not en_consulta:
            return None
        if en_titulo and en_consulta:
            bonus_version = max(bonus_version, 40.0)

    # Exigir coincidencia mínima con tolerancia a errores de ortografía
    tokens = _tokens_relevantes(consulta_norm)
    coincidencias = 0
    if tokens:
        coincidencias = sum(1 for tok in tokens if _token_parecido(tok, combinado_norm))
        if len(tokens) >= 2 and coincidencias / len(tokens) < 0.5:
            return None
        if len(tokens) == 1 and coincidencias == 0:
            return None
        # Palabras que no son del nombre del canal (ej. el nombre de la canción)
        tokens_cancion = [
            tok for tok in tokens
            if not _token_parecido(tok, canal_norm)
            and not (pide_vivo and any(_contiene_frase(p, tok) for p in _PALABRAS_EN_VIVO))
        ]
        if tokens_cancion:
            coincidencias_titulo = sum(1 for tok in tokens_cancion if _token_parecido(tok, titulo_norm))
            if coincidencias_titulo / len(tokens_cancion) < 0.5:
                return None

    oficial, etiqueta = es_version_oficial(entry, consulta_norm)
    if solo_oficiales and not oficial:
        return None

    score = bonus_version
    if tokens:
        score += 30.0 * (coincidencias / len(tokens))

    if etiqueta == "Topic":
        score += 60.0
    elif etiqueta == "Sello oficial":
        score += 55.0
    elif etiqueta == "VEVO":
        score += 45.0
    elif etiqueta == "Canal verificado":
        score += 30.0

    if "official" in canal_norm or "oficial" in canal_norm:
        score += 15.0
    if "official audio" in titulo_norm or "audio oficial" in titulo_norm:
        score += 18.0
    elif "official music video" in titulo_norm or "official video" in titulo_norm or "video oficial" in titulo_norm or "videoclip oficial" in titulo_norm:
        score += 12.0

    if any(_contiene_frase(titulo_norm, p) for p in _PALABRAS_LETRA) and not any(
        _contiene_frase(consulta_norm, p) for p in _PALABRAS_LETRA
    ):
        score -= 25.0

    if not oficial and any(_contiene_frase(canal_norm, p) for p in _CANALES_SOSPECHOSOS):
        score -= 15.0

    return score, (etiqueta or canal)


def elegir_mejor_resultado(
    entries: list[dict],
    consulta: str = "",
    *,
    solo_oficiales: bool = True,
    max_duracion: int = DURACION_MAX_SEG,
) -> dict | None:
    """Elige 1 solo resultado válido priorizando versiones oficiales."""
    candidatos: list[tuple[float, int, dict]] = []
    for idx, entry in enumerate(entries):
        evaluacion = puntuar_resultado(
            entry,
            consulta=consulta,
            solo_oficiales=solo_oficiales,
            max_duracion=max_duracion,
        )
        if evaluacion is None:
            continue
        score, _ = evaluacion
        # Desempate leve por orden original de YouTube
        candidatos.append((score - idx * 0.25, idx, entry))

    if not candidatos:
        return None
    candidatos.sort(key=lambda item: item[0], reverse=True)
    return candidatos[0][2]


def _buscar_candidatos(query: str, cantidad: int = 8) -> list[dict]:
    opciones = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "ignoreerrors": True,
        "socket_timeout": 20,
    }
    with yt_dlp.YoutubeDL(opciones) as ydl:
        info = ydl.extract_info(f"ytsearch{cantidad}:{query}", download=False)
    return list((info or {}).get("entries") or [])


def descargar_cancion(
    consulta_o_url: str,
    carpeta_destino: str | Path = "descargas",
    calidad_mp3: str = "320",
    solo_oficiales: bool = True,
    on_progress: ProgressCallback | None = None,
    on_source: SourceCallback | None = None,
    cancel_event: threading.Event | None = None,
    ffmpeg_semaphore: threading.Semaphore | None = None,
    file_lock: threading.Lock | None = None,
    check_duplicate: DuplicateCallback | None = None,
    on_metadata: MetadataCallback | None = None,
) -> Path:
    """Busca (si no es URL) y descarga 1 sola canción en MP3.

    Separa la descarga de red de la conversión FFmpeg para permitir descargas
    en paralelo controladas con ``ffmpeg_semaphore`` y cancelación con ``cancel_event``.
    """
    import contextlib
    import os
    import subprocess

    def _check_cancel() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise CanceladoError("Cancelado")

    texto = consulta_o_url.strip()
    if not texto:
        raise ValueError("Escribí el nombre de una canción o pegá una URL.")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError(
            "FFmpeg no está instalado o no está en el PATH. "
            "En Windows instalalo con: winget install Gyan.FFmpeg"
        )

    _check_cancel()
    destino = Path(carpeta_destino)
    destino.mkdir(parents=True, exist_ok=True)

    # 1. Resolver 1 única URL (sin descargar todavía)
    canal_fuente = ""
    if es_url(texto):
        url_objetivo = texto
        titulo_sugerido = ""
    else:
        if on_progress:
            on_progress(5.0, "Buscando versión oficial..." if solo_oficiales else "Buscando...")

        entries = _buscar_candidatos(texto, cantidad=8)
        _check_cancel()
        mejor = elegir_mejor_resultado(entries, consulta=texto, solo_oficiales=solo_oficiales)

        # Segundo intento dirigido a canales Topic si el primero no trajo oficial
        if not mejor and solo_oficiales:
            if on_progress:
                on_progress(8.0, "Buscando en canales oficiales...")
            entries_topic = _buscar_candidatos(f"{texto} topic", cantidad=6)
            _check_cancel()
            mejor = elegir_mejor_resultado(entries_topic, consulta=texto, solo_oficiales=True)

        if not mejor:
            if solo_oficiales:
                raise RuntimeError(
                    f"No se encontró una versión oficial para: {texto}. "
                    "Podés desactivar 'Solo versiones oficiales' si querés bajar otra versión."
                )
            raise RuntimeError(f"No se encontró un resultado válido para: {texto}")

        url_objetivo = mejor.get("webpage_url") or mejor["url"]
        titulo_sugerido = str(mejor.get("title") or texto)
        canal_fuente = _canal_de(mejor)
        if on_source and canal_fuente:
            on_source(canal_fuente)

    _check_cancel()

    # Evitar bajar audio si la canción resuelta (URL/ID o título) ya existe
    if check_duplicate is not None:
        existente = check_duplicate(url_objetivo, titulo_sugerido)
        if existente:
            raise YaDescargadaError(existente)

    # 2. Descargar audio crudo en una carpeta temporal aislada (red en paralelo)
    tmp_dir = Path(tempfile.mkdtemp(prefix="md_dl_"))
    try:
        def _hook(data: dict) -> None:
            _check_cancel()
            if not on_progress:
                return
            estado = data.get("status")
            if estado == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                bajado = data.get("downloaded_bytes") or 0
                pct = (bajado / total * 80.0) if total > 0 else 15.0
                on_progress(min(80.0, pct), "Descargando...")
            elif estado == "finished":
                on_progress(82.0, "Esperando conversión...")

        opciones = {
            "format": "bestaudio/best",
            "outtmpl": str(tmp_dir / "audio.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 20,
            "progress_hooks": [_hook],
        }

        with yt_dlp.YoutubeDL(opciones) as ydl:
            info_final = ydl.extract_info(url_objetivo, download=True)

        _check_cancel()

        crudo = next(
            (
                f
                for f in tmp_dir.iterdir()
                if f.is_file() and f.name.startswith("audio.") and f.suffix.lower() not in (".part", ".ytdl", ".temp")
            ),
            None,
        )
        if crudo is None:
            raise RuntimeError("No se descargó el audio.")

        # 3. Convertir a MP3 bajo el semáforo de FFmpeg (CPU controlada)
        mp3_tmp = tmp_dir / "output.mp3"
        sem_ctx = ffmpeg_semaphore if ffmpeg_semaphore is not None else contextlib.nullcontext()
        with sem_ctx:
            _check_cancel()
            if on_progress:
                on_progress(88.0, "Convirtiendo a MP3...")
            cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(crudo),
                "-vn",
                "-c:a",
                "libmp3lame",
                "-b:a",
                f"{calidad_mp3}k",
                str(mp3_tmp),
            ]
            kwargs: dict = {}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, **kwargs)
            if proc.returncode != 0 or not mp3_tmp.exists():
                tail = (proc.stderr or "").strip().splitlines()[-2:]
                raise RuntimeError("Error FFmpeg: " + " | ".join(tail))

        _check_cancel()

        if not canal_fuente and info_final:
            canal_fuente = _canal_de(info_final)
            if on_source and canal_fuente:
                on_source(canal_fuente)

        titulo = titulo_sugerido or str((info_final or {}).get("title") or "cancion")
        nombre_base = nombre_seguro(titulo)

        lock_ctx = file_lock if file_lock is not None else contextlib.nullcontext()
        with lock_ctx:
            ruta_final = destino / f"{nombre_base}.mp3"
            contador = 2
            while ruta_final.exists():
                ruta_final = destino / f"{nombre_base} ({contador}).mp3"
                contador += 1
            shutil.move(str(mp3_tmp), str(ruta_final))

        if on_metadata is not None:
            on_metadata({
                "url": url_objetivo,
                "title": titulo,
                "channel": canal_fuente,
                "filename": ruta_final.name,
            })

        if on_progress:
            on_progress(100.0, "Completado")
        return ruta_final
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Descarga 1 canción desde YouTube en MP3 (320 kbps por defecto)."
    )
    parser.add_argument("cancion", help='Nombre ("Artista - Canción") o URL de YouTube')
    parser.add_argument("-o", "--carpeta", default="descargas", help="Carpeta destino (por defecto: descargas)")
    parser.add_argument(
        "--cualquiera",
        action="store_true",
        help="Permitir versiones no oficiales si no aparece en Topic/VEVO/canal verificado",
    )
    args = parser.parse_args()

    def _imprimir(pct: float, estado: str) -> None:
        print(f"[{pct:5.1f}%] {estado}")

    canal_box: list[str] = []
    ruta = descargar_cancion(
        args.cancion,
        carpeta_destino=args.carpeta,
        solo_oficiales=not args.cualquiera,
        on_progress=_imprimir,
        on_source=lambda c: canal_box.append(c),
    )
    origen = f" ({canal_box[0]})" if canal_box else ""
    print(f"\nListo: {ruta}{origen}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
