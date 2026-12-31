# MusicDownloader

Aplicación de escritorio para descargar y organizar música (MP3 320 kbps por defecto), construida paso a paso desde cero.

## Estado actual

- [x] **Paso 0:** Repo limpio y base mínima.
- [x] **Paso 1:** Descargar 1 sola canción (motor mínimo por consola).
- [x] **Paso 2:** Primera ventana mínima y moderna (`pywebview`).
- [x] **Paso 3:** Cola de varias canciones con progreso y cancelación.
- [x] **Paso 4:** Importar CSV (botón + drag & drop), evitar repetidos y reintento automático (incluye `HTTP 403`).
- [x] **Paso 5:** Tags limpios ID3v2.3 (`Artist`, `Title`, `Genre`), carátula, nombre de archivo solo título y subcarpetas por género.
- [x] **Paso 6:** Mi Música, detección de duplicados (SHA-256, metadatos ±3s, huella acústica opcional), playlists externas (YouTube / YT Music / SoundCloud / Bandcamp / Deezer / Spotify público) y exportación a rekordbox (`.m3u8` + `XML`).
- [x] **Paso 7:** Ajustes mínimos (carpeta destino, formato/calidad desplegable, hilos auto-detectados, preferencia de oficiales, chequeo e instalación con 1 click de `ffmpeg`/`deno`/`node`, tema claro/oscuro persistente, estética Mix B e icono).
- [x] **Paso 8:** Tests automáticos (`unittest`), `MusicDownloader.spec` (PyInstaller) y workflow de GitHub Actions con checksum SHA-256.

## Cómo probarlo

```powershell
pip install -r requirements.txt
python app.py
```

Para desarrollo con reinicio automático al guardar cambios:

```powershell
python dev.py
```

*(Requiere tener `ffmpeg` instalado: `winget install Gyan.FFmpeg`.)*

## Licencia

Distribuido bajo licencia **[GNU GPL v3.0](./LICENSE)** — Copyright © 2026 ManuT18.
