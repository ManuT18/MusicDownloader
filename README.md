# MusicDownloader — DJ Studio

Aplicación de escritorio en **Python 3.11+ / PySide6** pensada para DJs que necesitan **descargar, limpiar, etiquetar, organizar y exportar** su biblioteca musical lista para **rekordbox**.

---

## ¿Qué hace y qué problemas del script original corrige?

El proyecto reemplaza y corrige los fallos más críticos del flujo original por consola:

- **Sin triple descarga (`ytsearch3:`):** antes se descargaban hasta 3 resultados por canción. Ahora consulta varios candidatos (`search_candidates`, 5 por defecto), puntúa cada uno (descarta directos, duraciones fuera de rango `< 30 s` o `> 12 min`, penaliza covers/karaoke/álbumes completos y prioriza canales *Topic* / *Official Audio*) y descarga **únicamente el mejor candidato**.
- **Concurrencia en dos etapas + semáforo FFmpeg:** separa el pool de descargas de red (`max_download_workers`, 8 por defecto) de un semáforo dedicado para conversiones FFmpeg (`max_ffmpeg_workers`, 4 por defecto), evitando saturar CPU y RAM al bajar lotes grandes.
- **Aislamiento temporal por pista:** cada descarga y conversión ocurre en su propia subcarpeta dentro de `.tmp` y se elimina automáticamente al terminar o fallar, evitando colisiones de `.part` o carátulas mezcladas.
- **Parsing robusto de CSV:** soporta UTF-8 con BOM y fallback de codificación, delimitadores `,` o `;`, encabezados flexibles en español/inglés, listas de una sola columna (`Artista - Canción`), columna de URL y reparación de comillas mal escapadas (`\"`, por ejemplo `Héctor \"El Father\"`).
- **Audio MP3 320 kbps configurable:** formato seleccionable (`mp3`, `m4a`, `opus`, `flac`, `wav`) y bitrate MP3 (`320`, `256`, `192` o `0` VBR mejor calidad), con escritura de tags ID3v2.3 / MP4 y carátulas JPEG normalizadas compatibles con rekordbox.
- **Detección de duplicados y archivos corruptos:** deduplicación insensible a acentos, puntuación y orden invertido (`Artista - Título` ↔ `Título - Artista`) contra `descargados.txt` y los archivos en disco; detección de archivos vacíos/corruptos o por debajo de `min_valid_size_kb` (100 KB por defecto).
- **Control total de la cola:** pausa, reanudación, cancelación segura y pasada automática de reintento para fallos transitorios (ej. HTTP 403).

---

## Estructura del proyecto

```text
MusicDownloader/
├── main.py                                 # Punto de entrada (ejecución local y PyInstaller)
├── build_exe.py                            # Script helper para compilar MusicDownloader.exe
├── pyproject.toml                          # Metadatos del paquete y configuración de pytest
├── requirements.txt                        # Dependencias de ejecución
├── requirements-dev.txt                    # Dependencias de desarrollo (pytest, pyinstaller)
├── presets/
│   └── ejemplo_lista.csv                   # Lista CSV de ejemplo
├── .github/workflows/
│   └── build-windows.yml                   # CI en windows-latest: tests + build + artifact .exe
├── src/musicdownloader/
│   ├── __main__.py                         # Soporte para python -m musicdownloader
│   ├── app.py                              # Arranque de QApplication y tema oscuro
│   ├── core/
│   │   ├── config.py                       # AppConfig persistente (settings.json) y subgéneros
│   │   ├── models.py                       # Modelos TrackItem, LibraryTrack, DuplicateGroup, etc.
│   │   ├── text_utils.py                   # Limpieza, normalización Unicode y nombres seguros
│   │   ├── csv_io.py                       # Lectura/exportación CSV y listas de texto plano
│   │   ├── dedup.py                        # DuplicateTracker (archivo + escaneo de disco)
│   │   ├── metadata.py                     # Lectura/escritura ID3v2.3/MP4/FLAC y carátulas
│   │   ├── downloader.py                   # Motor en dos etapas, ranking, pausa y reintentos
│   │   ├── library.py                      # Escáner, clasificador DJ, duplicados y organización
│   │   ├── rekordbox.py                    # Exportación .m3u8 y XML DJ_PLAYLISTS 1.0.0
│   │   └── dependencies.py                 # Verificación de FFmpeg/FFprobe/Deno/Node/yt-dlp
│   └── ui/
│       ├── main_window.py                  # Ventana principal con barra lateral y avisos
│       ├── theme.py                        # Hoja de estilos oscura
│       ├── workers.py                      # QThread workers para tareas en segundo plano
│       ├── widgets/
│       │   └── stat_card.py                # Tarjetas de estadísticas
│       └── views/
│           ├── downloads_view.py           # Vista: Descargas
│           ├── library_view.py             # Vista: Biblioteca & Tags
│           ├── rekordbox_view.py           # Vista: Exportar rekordbox
│           └── settings_view.py            # Vista: Configuración
└── tests/                                  # Suite de tests unitarios, integración y smoke UI
```

---

## Requisitos e instalación en desarrollo

### Requisitos externos

- **Python 3.11 o superior** (recomendado 3.12).
- **FFmpeg** *(obligatorio)*: necesario para convertir audio a MP3/M4A e incrustar carátulas y metadatos.
- **Deno** *(recomendado; Node.js sirve como alternativa)*: mejora la extracción en YouTube con `yt-dlp` y evita resultados vacíos o formatos faltantes.

### Windows (PowerShell)

```powershell
# 1. Instalar FFmpeg y Deno (opcional pero recomendado)
winget install Gyan.FFmpeg
winget install DenoLand.Deno

# 2. Clonar / ubicarse en el repo y crear el entorno virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Instalar dependencias
python -m pip install --upgrade pip
pip install -r requirements-dev.txt

# 4. Ejecutar la aplicación
python main.py
```

### Linux / macOS

```bash
# 1. Instalar FFmpeg y Deno (opcional pero recomendado)
# Ubuntu/Debian:
sudo apt-get update && sudo apt-get install -y ffmpeg
# macOS (Homebrew):
# brew install ffmpeg deno
# Deno en Linux:
curl -fsSL https://deno.land/install.sh | sh

# 2. Crear entorno virtual e instalar dependencias
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt

# 3. Ejecutar la aplicación
python main.py
```

### Ejecutar tests

```bash
QT_QPA_PLATFORM=offscreen pytest -v
```

*(En Windows PowerShell: `$env:QT_QPA_PLATFORM="offscreen"; pytest -v`)*

---

## Guía rápida de uso

### 1. Descargas (Cola de descargas)
- Arrastrá uno o varios archivos `.csv` sobre la tabla o usá **Importar CSV(s)** (podés probar con `presets/ejemplo_lista.csv`).
- Usá **Pegar lista** para ingresar líneas con formato `Artista - Título`, `Artista - Título | Género` o URLs directas.
- Pegá una URL de video o playlist de YouTube y presioná **Agregar URL / Playlist**.
- Pulsá **Auto-clasificar géneros** para asignar subgéneros DJ automáticamente.
- Controlá la ejecución con **Iniciar descargas**, **Pausar**, **Cancelar** y **Reintentar fallidas** (además del reintento automático configurable).

### 2. Biblioteca & Tags
- Elegí tu carpeta de música y pulsá **Escanear biblioteca** para detectar pistas, tags genéricos (`Music`), títulos sucios de YouTube, duplicados (incluyendo orden invertido) y archivos corruptos o demasiado pequeños.
- Aplicá acciones en lote sobre la selección o toda la lista: **Asignar género**, **Limpiar tags**, **Auto-clasificar**, **Incrustar carátula**, **Organizar en carpetas** (agrupa por subgénero y limpia temporales/carpetas vacías), **Eliminar corruptas** o **Borrar sel.**

### 3. Exportar rekordbox
- Pulsá **Actualizar desde biblioteca** para cargar las pistas válidas (los archivos corruptos se excluyen automáticamente).
- **Exportar playlists .m3u8:** genera una playlist por subgénero y una playlist maestra.
- **Exportar colección XML (rekordbox):** genera un XML estándar `DJ_PLAYLISTS` 1.0.0 con `Artist`, `Title`, `Genre` y playlists listas para importar desde rekordbox (*File → Preferences → Advanced → Database → rekordbox xml*).

### 4. Configuración
- Configurá carpeta de salida, ruta de `descargados.txt` y ubicación opcional de FFmpeg.
- Ajustá formato de audio, calidad MP3 (`320` kbps por defecto), workers simultáneos de red y de FFmpeg, duración máxima, cantidad de candidatos de búsqueda, tamaño mínimo válido, política de reintentos y lista de subgéneros.
- Comprobá el estado de **FFmpeg**, **FFprobe**, **Deno/Node** y paquetes Python con **Comprobar ahora**, o actualizá `yt-dlp` con **Actualizar yt-dlp** (solo desde código fuente).
- Recordá pulsar **Guardar configuración** para persistir los cambios en `settings.json` (`%APPDATA%\MusicDownloader\` en Windows o `~/.config/musicdownloader/` en Linux/macOS).

---

## Compilar el ejecutable (`.exe`)

### Opción A: Compilar localmente con PyInstaller

Con el entorno virtual activado y `requirements-dev.txt` instalado:

```powershell
# Ejecutable único (por defecto): genera dist/MusicDownloader.exe
python build_exe.py

# Equivalente explícito:
python build_exe.py --onefile

# Carpeta con dependencias (arranque más rápido): genera dist/MusicDownloader/
python build_exe.py --onedir

# Con consola visible (solo para depuración):
python build_exe.py --console
```

> **Nota:** en el `.exe` compilado, FFmpeg (y Deno si querés usarlo) siguen buscándose en el `PATH` del sistema o en la ruta configurada en **Configuración**. Para actualizar `yt-dlp` en la versión compilada, descargá un build más reciente.

### Opción B: Descargar desde GitHub Actions

El workflow [`.github/workflows/build-windows.yml`](.github/workflows/build-windows.yml) se ejecuta automáticamente en `windows-latest` al hacer `push` a `main` o a tags `v*`, en *pull requests* hacia `main` y manualmente desde la pestaña **Actions** (`workflow_dispatch`):

1. Abrí la pestaña **Actions** del repositorio en GitHub.
2. Seleccioná una ejecución exitosa de **Build Windows Executable**.
3. Descargá el artefacto **`MusicDownloader-Windows`**, que contiene `MusicDownloader.exe`.
