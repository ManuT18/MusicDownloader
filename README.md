<div align="center">

# 🎧 MusicDownloader — DJ Studio

**Aplicación de escritorio en Python + PySide6 para descargar, limpiar, etiquetar, organizar y exportar tu biblioteca musical lista para rekordbox.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/UI-PySide6%20(Qt6)-41CD52?logo=qt&logoColor=white)](https://doc.qt.io/qtforpython-6/)
[![yt-dlp](https://img.shields.io/badge/Engine-yt--dlp-FF0000?logo=youtube&logoColor=white)](https://github.com/yt-dlp/yt-dlp)
[![Tests](https://img.shields.io/badge/pytest-110%20passed-10B981?logo=pytest&logoColor=white)](./tests)
[![Build Windows Executable](https://github.com/ManuT18/MusicDownloader/actions/workflows/build-windows.yml/badge.svg)](https://github.com/ManuT18/MusicDownloader/actions/workflows/build-windows.yml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-0EA5E9)](#instalación-rápida)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](./LICENSE)

[Características](#-características-principales) ·
[Arquitectura](#-arquitectura-del-flujo) ·
[Instalación](#-instalación-rápida) ·
[Uso](#-guía-de-uso) ·
[rekordbox](#-flujo-con-rekordbox) ·
[Ejecutable .exe](#-compilar-o-descargar-el-exe) ·
[FAQ](#-solución-de-problemas) ·
[Licencia](#-licencia)

</div>

---

## ✨ ¿Por qué MusicDownloader?

Nació para reemplazar una colección de scripts sueltos de PowerShell/Python por una **herramienta visual oscura, rápida y pensada para DJs**: bajás listas enteras desde CSV o YouTube, evitás duplicados y archivos rotos, y dejás todos los tags **ID3v2.3 / MP4** listos para **rekordbox** sin editar una sola canción a mano.

### Script original vs. MusicDownloader — DJ Studio

| Aspecto | Script original (CLI) | MusicDownloader — DJ Studio |
| :--- | :--- | :--- |
| **Búsqueda (`ytsearch3:`)** | Descargaba hasta 3 videos por canción y los sobrescribía | Evalúa `N` candidatos sin bajar, puntúa y descarga **solo el mejor** |
| **Concurrencia y CPU** | 16 FFmpeg simultáneos saturaban CPU y disco | **2 etapas**: pool de red (`8` por defecto, hasta `16`) + **semáforo FFmpeg** (`4`) |
| **Aislamiento de archivos** | Temporales `.webp`/`.part` mezclados con tus MP3 | Carpeta `.tmp/<id>/` aislada por pista, validada antes de mover |
| **Parsing de CSV** | Fallaba con comillas `\"` (ej. `Héctor \"El Father\"`) | Soporta `,` `;` `\t` `\|`, UTF-8/BOM/Latin-1, drag-and-drop y reparación de `\"` |
| **Duplicados** | Solo comparaba texto exacto en `descargados.txt` | Normaliza acentos/símbolos, revisa archivo, nombres **y tags ID3**, e invierte `Artista ↔ Título` |
| **Tags y rekordbox** | `Genre = "Music"` y títulos sucios `(Video Oficial)` | Limpieza automática, **ID3v2.3**, carátula JPEG y exportación **XML / `.m3u8`** |
| **Control de errores** | Un `HTTP 403` obligaba a relanzar todo a mano | **Pausa / reanudar / cancelar** + **segunda pasada automática** para fallidas |
| **Interfaz y empaquetado** | Comandos largos de PowerShell | App Qt oscura + compilador a **`MusicDownloader.exe`** y CI en GitHub Actions |

---

## 🧠 Arquitectura del flujo

```mermaid
flowchart LR
    A["CSV / Texto / URL / Playlist"] --> B["Deduplicador\n(descargados.txt + disco + tags)"]
    B --> C["Ranking de candidatos\n(yt-dlp extract_info)"]
    C -->|"1 mejor URL\n(sin vivos / shorts / álbumes)"| D["Pool de descarga (Red)\n1–16 hilos"]
    D --> E["Semáforo FFmpeg (CPU)\n1–16 conversiones"]
    E --> F["Tags limpios + Carátula\n(ID3v2.3 / MP4)"]
    F --> G["Biblioteca por subgénero\n(descargas/&lt;genero&gt;/)"]
    G --> H["Exportar a rekordbox\nXML / .m3u8"]
```

---

## 🚀 Características principales

- **Interfaz limpia en 3 vistas:**
  - **Descargar** (flujo guiado 1 → 2 → 3 con registro técnico ocultable), **Mi Música** (biblioteca + exportar a rekordbox en un clic) y **Ajustes** (esenciales visibles + **Opciones avanzadas** plegadas).
- **Actualización automática sin cerrar a mano:**
  - Si usás el **`.exe`**, detecta nuevos *GitHub Releases*, verifica `SHA-256`, descarga, reemplaza y **se reinicia sola**.
  - Si corrés desde código (`git clone`), ejecuta `git pull --ff-only origin main` y **se reinicia sola**.
- **Tema oscuro y claro:**
  - Cambiá al instante entre **Tema oscuro (DJ Studio)** y **Tema claro (Daylight)** desde el botón inferior de la barra lateral o desde **Ajustes → Esenciales** (se guarda en `settings.json`).
- **Cola de descargas visual:**
  - Drag-and-drop de múltiples `.csv`, pegado de listas de texto (`Artista - Título | Género`) y expansión de videos o playlists completas de YouTube.
  - Edición inline de **Artista**, **Canción** y **Subgénero** antes de iniciar.
  - Barra de progreso, velocidad y ETA por pista, tarjetas de resumen y consola de logs integrada.
  - Controles de **Iniciar**, **Pausar / Reanudar**, **Cancelar** y **Reintentar fallidas**.
- **Biblioteca & Tags para DJ:**
  - Escáner recursivo con filtros por subgénero, búsqueda instantánea y alertas (`género genérico / Music`, `tags incompletos`, `sin carátula`, `título sucio`, `duplicados`, `corruptas`).
  - Edición inline y en lote: asignar género, limpiar ruido de YouTube, incrustar carátula (normalizada a JPEG con Pillow), reorganizar en subcarpetas por género y borrar restos/carpetas vacías o corruptas.
- **Audio configurable:**
  - **MP3 320 kbps por defecto** (también `256`, `192` o `VBR 0`), más `M4A` (copia directa rápida cuando el stream ya viene en AAC), `Opus`, `FLAC` y `WAV`.
- **Exportación directa a rekordbox:**
  - Playlists `.m3u8` por subgénero + playlist maestra `00 - Toda la Biblioteca.m3u8` (rutas absolutas o relativas).
  - Colección estándar **`DJ_PLAYLISTS` XML v1.0.0** con URIs `file://localhost/...` correctamente codificadas.
- **Diagnóstico integrado de dependencias:**
  - Verifica `FFmpeg`, `FFprobe`, `Deno / Node.js`, `yt-dlp`, `mutagen`, `PySide6` y `Pillow` con banner de aviso y botón **Actualizar yt-dlp**.

<details>
<summary><b>Ver los 19 subgéneros incluidos por defecto (editables desde la app)</b></summary>

| Escena | Subgéneros |
| :--- | :--- |
| **Argentina / Fiesta** | `RKT y Turreo`, `Cumbia Villera`, `Cumbia Santafesina y Clásica`, `Cumbia Cheta`, `Cuarteto`, `Bailongo y Fiesta` |
| **Urbano / Latino** | `Reggaetón Old School`, `Reggaetón Moderno y Urbano`, `Trap Latino`, `Pop Latino y Argentino` |
| **Rock** | `Rock Nacional` |
| **Electrónica / Club** | `House y Deep House`, `Tech House`, `Techno y Melodic`, `Dance y EDM Comercial` |
| **Hip-Hop / Groove** | `Hip-Hop Clásico`, `Hip-Hop Moderno y Trap`, `Funk, Disco y Groove` |
| **Otros** | `Sin Clasificar` |

Podés agregar, quitar o restaurar esta lista en cualquier momento desde **Configuración → Subgéneros personalizados**.

</details>

---

## 💻 Instalación rápida

### Requisitos previos

| Dependencia | Requerida | Para qué se usa |
| :--- | :---: | :--- |
| **Python 3.11+** *(rec. 3.12)* | ✅ | Ejecutar la app desde código fuente |
| **FFmpeg** | ✅ | Conversión a MP3/M4A, metadatos y carátulas |
| **Deno** *(o Node.js)* | ⭐ Recomendada | Mejora la extracción de YouTube en `yt-dlp` y evita resultados vacíos |

### Windows (PowerShell)

```powershell
# 1. Instalar FFmpeg y Deno
winget install Gyan.FFmpeg
winget install DenoLand.Deno

# 2. Clonar el repo y crear entorno virtual
git clone https://github.com/ManuT18/MusicDownloader.git
cd MusicDownloader
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Instalar dependencias y abrir la app
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python main.py
```

### Linux / macOS

```bash
# 1. Instalar FFmpeg y Deno
# Ubuntu / Debian:
sudo apt-get update && sudo apt-get install -y ffmpeg
curl -fsSL https://deno.land/install.sh | sh
# macOS (Homebrew):
# brew install ffmpeg deno

# 2. Clonar, instalar dependencias y ejecutar
git clone https://github.com/ManuT18/MusicDownloader.git
cd MusicDownloader
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python main.py
```

> **Tip:** si acabás de instalar `FFmpeg` o `Deno` en Windows, **cerrá y volvé a abrir PowerShell** para que tome el nuevo `PATH`.

---

## 📖 Guía de uso

### 1. Descargas (Cola de descargas)
- **Arrastrá** uno o varios `.csv` directamente sobre la ventana o usá **Importar CSV(s)** (hay un ejemplo listo en [`presets/ejemplo_lista.csv`](./presets/ejemplo_lista.csv)).
- También podés usar **Pegar lista** (`Artista - Canción` o `Artista - Canción | Subgénero`) o pegar una **URL de video / playlist de YouTube**.
- Revisá/editá columnas o pulsá **Auto-clasificar géneros**, y arrancá con **Iniciar descargas**.

#### Ejemplo de CSV soportado
```csv
artista,cancion,genero
Soda Stereo,De Música Ligera,Rock Nacional
Daft Punk,One More Time,House y Deep House
FISHER,Losing It,Tech House
Callejero Fino,Tu Turrito,RKT y Turreo
```
*(También acepta una sola columna, delimitadores `;` / `\t` / `\|`, columna `url`, y encabezados en inglés o español.)*

### 2. Biblioteca & Tags
- Elegí tu carpeta de música (por defecto `~/Music/MusicDownloader`) y pulsá **Escanear biblioteca**.
- Filtrá por texto, subgénero o tipo de alerta (*Duplicados*, *Corruptas*, *Género genérico / Music*, *Título sucio*, *Sin carátula*).
- Editá cualquier celda inline o seleccioná múltiples filas para aplicar acciones en lote (**Asignar género**, **Limpiar tags**, **Auto-clasificar**, **Incrustar carátula**, **Organizar en carpetas**, **Eliminar corruptas**).

### 3. Exportar rekordbox

1. Pulsá **Exportar colección XML (rekordbox)** (recomendado) o **Exportar playlists .m3u8**.
2. En **rekordbox**:
   - **Opción XML:** *Preferencias → Avanzado → Base de datos → rekordbox xml → Imported Library* → elegí `rekordbox_collection.xml`. Luego abrí el panel **rekordbox xml** a la izquierda, clic derecho en la carpeta → **Import Playlist**.
   - **Opción M3U8:** arrastrá los `.m3u8` generados al árbol de playlists de rekordbox.
3. Si actualizaste tags de pistas que ya estaban importadas: seleccionalas → clic derecho → **Reload Tags**.

### 4. Configuración
- Ajustá rutas, formato de salida (`mp3`, `m4a`, `opus`, `flac`, `wav`), calidad, **hilos de descarga (red)**, **semáforo FFmpeg (CPU)**, duración máxima por tema (default `12 min`), tamaño mínimo válido (`100 KB`), política de reintentos y lista de subgéneros.
- Usá **Comprobar ahora** para auditar tus dependencias o **Actualizar yt-dlp** con un clic.
- La configuración se guarda en:
  - **Windows:** `%APPDATA%\MusicDownloader\settings.json`
  - **Linux / macOS:** `~/.config/musicdownloader/settings.json`

---

## 📦 Compilar o descargar el `.exe`

### Opción A — Descargarlo desde GitHub Actions (sin instalar Python)
El workflow [`.github/workflows/build-windows.yml`](./.github/workflows/build-windows.yml) corre automáticamente en `windows-latest` en cada `push` a `main`, *tag* `v*`, *pull request* o ejecución manual:

1. Abrí la pestaña **Actions** del repositorio.
2. Entrá a la última corrida en verde de **Build Windows Executable**.
3. Descargá el artifact **`MusicDownloader-Windows`** (`MusicDownloader.exe`).

### Opción B — Compilar localmente con PyInstaller

```powershell
# Ejecutable único (por defecto): dist/MusicDownloader.exe
python build_exe.py

# Carpeta con dependencias (arranque más rápido): dist/MusicDownloader/
python build_exe.py --onedir

# Con consola visible (para depuración)
python build_exe.py --console
```

> **Nota:** el `.exe` sigue usando `FFmpeg` (y `Deno` si está disponible) desde el `PATH` del sistema o la ruta indicada en **Configuración**.

---

## 🗂️ Estructura del repositorio

```text
MusicDownloader/
├── main.py                                 # Entry point (source & PyInstaller)
├── build_exe.py                            # Helper de compilación Windows (.exe)
├── pyproject.toml                          # Configuración del paquete y pytest
├── requirements.txt / requirements-dev.txt # Dependencias runtime y desarrollo
├── presets/ejemplo_lista.csv               # CSV de ejemplo
├── .github/workflows/build-windows.yml     # CI: tests + build Windows + artifact
├── src/musicdownloader/
│   ├── app.py                              # Arranque QApplication y tema oscuro
│   ├── core/                               # Lógica desacoplada de la UI
│   │   ├── config.py                       # AppConfig persistente (settings.json)
│   │   ├── models.py                       # Dataclasses y enums
│   │   ├── text_utils.py                   # Limpieza, normalización y nombres seguros
│   │   ├── csv_io.py                       # Importación/exportación CSV y texto plano
│   │   ├── dedup.py                        # Deduplicación (archivo + disco + tags)
│   │   ├── metadata.py                     # Tags ID3v2.3/MP4/FLAC y carátulas
│   │   ├── downloader.py                   # Motor en 2 etapas + semáforo FFmpeg
│   │   ├── library.py                      # Escáner, clasificador DJ y organizador
│   │   ├── rekordbox.py                    # Exportador .m3u8 y XML DJ_PLAYLISTS
│   │   └── dependencies.py                 # Chequeo de FFmpeg/Deno/yt-dlp + updater
│   └── ui/                                 # Interfaz gráfica PySide6
│       ├── main_window.py                  # Sidebar, vistas y banner de dependencias
│       ├── theme.py                        # Tema oscuro DJ studio (QSS)
│       ├── workers.py                      # QThread workers asíncronos
│       ├── widgets/stat_card.py            # Tarjetas de métricas
│       └── views/                          # Descargas, Biblioteca, rekordbox, Config
└── tests/                                  # 110 tests (core + updater + motor + UI)
```

---

## 🧪 Tests

Con el entorno virtual activado:

```bash
# Linux / macOS
QT_QPA_PLATFORM=offscreen pytest -v

# Windows (PowerShell)
$env:QT_QPA_PLATFORM="offscreen"; pytest -v
```

---

## 🛠️ Solución de problemas

- **Error `FFmpeg not found`:** instalá FFmpeg (`winget install Gyan.FFmpeg` en Windows), reiniciá la terminal o elegí el ejecutable manualmente en **Configuración → Ruta de FFmpeg**.
- **Algunos temas devuelven 0 resultados en YouTube:** instalá Deno (`winget install DenoLand.Deno`) y actualizá `yt-dlp` desde **Configuración → Actualizar yt-dlp**.
- **Aparecen errores `HTTP Error 403`:** bajá los **Hilos de descarga (red)** a `6`–`8` (la segunda pasada automática suele recuperar los temas que fallen temporalmente).
- **En rekordbox siguen apareciendo con género `Music`:** asegurate de hacer clic derecho → **Reload Tags** o importar el XML generado en **Exportar rekordbox**.
- **La CPU se dispara al descargar MP3 320 kbps:** reducí el **Semáforo FFmpeg (CPU)** a `2`–`4`, o cambiá el formato de salida a `m4a` para evitar recodificación cuando sea posible.

---

## 📄 Licencia

Distribuido bajo la licencia **[GNU General Public License v3.0 (GPL-3.0-or-later)](./LICENSE)** — Copyright © 2026 **ManuT18**.

- ✅ **Libre de usar, estudiar, modificar y aportar.**
- ✅ **Copyleft fuerte:** si alguien redistribuye el código o versiones modificadas, debe **compartir el código fuente bajo la misma licencia GPL-3.0** y **conservar el aviso de autoría y licencia**.
- ✅ **Compatible con las dependencias principales:** `mutagen` (`GPL-2.0-or-later`), `PySide6` (`LGPL-3.0-only` / `GPL-3.0-only`), `yt-dlp` (`Unlicense`) y `Pillow` (`MIT-CMU`).

---

<div align="center">

<sub><b>Aviso legal:</b> asegurate de contar con los derechos o permisos correspondientes sobre el contenido que descargues, respetando los términos de servicio de cada plataforma y la legislación vigente de propiedad intelectual.</sub>

</div>
