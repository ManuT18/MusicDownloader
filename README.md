# MusicDownloader

Aplicación de escritorio para descargar y organizar música (MP3 320 kbps por defecto), construida paso a paso desde cero.

## Estado actual

- [x] **Paso 0:** Repo limpio y base mínima.
- [x] **Paso 1:** Descargar 1 sola canción (motor mínimo por consola).
- [x] **Paso 2:** Primera ventana mínima y moderna (`pywebview`).
- [x] **Paso 3:** Cola de varias canciones con progreso y cancelación.
- [x] **Paso 4:** Importar CSV, evitar repetidos y reintento automático.
- [ ] **Paso 5:** Tags limpios, carátula y subgéneros en carpetas.
- [ ] **Paso 6:** Mi Música y exportación a rekordbox.
- [ ] **Paso 7:** Ajustes mínimos y tema oscuro/claro.
- [ ] **Paso 8:** Tests, `.exe` y GitHub Actions.

## Cómo probarlo

```powershell
pip install -r requirements.txt
python app.py
```

*(Requiere tener `ffmpeg` instalado: `winget install Gyan.FFmpeg`.)*

## Licencia

Distribuido bajo licencia **[GNU GPL v3.0](./LICENSE)** — Copyright © 2026 ManuT18.
