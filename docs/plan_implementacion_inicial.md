# Plan de implementación inicial — MusicDownloader

La idea es **arrancar limpio** y construir la app **por capas chiquitas**: al terminar cada paso tenés algo que **funciona y podés probar**, y recién cuando te convenza cómo se siente y cómo se ve pasamos al siguiente.

---

## Decisiones iniciales elegidas

1. **Reinicio del repo:** Opción B (limpiar todo y reiniciar `main` conservando `LICENSE`, `.gitignore` y un `README.md` mínimo; mantener releases anteriores `v1.0.0` y `v1.1.0`).
2. **Tecnología de la ventana de escritorio:** `pywebview` con HTML/CSS/JS moderno (adaptable a tema claro/oscuro).
3. **Formato de audio por defecto:** MP3 `320` kbps.

---

## Hoja de ruta paso a paso

```mermaid
flowchart LR
    P0["Paso 0\nLimpieza base"] --> P1["Paso 1\nMotor CLI mínimo\n(1 tema)"]
    P1 --> P2["Paso 2\nVentana mínima\n(1 input + 1 botón)"]
    P2 --> P3["Paso 3\nCola de temas\n+ progreso"]
    P3 --> P4["Paso 4\nImportar CSV\n+ repetidos"]
    P4 --> P5["Paso 5\nGéneros, tags\ny carpetas"]
    P5 --> P6["Paso 6\nBiblioteca local\ny rekordbox"]
    P6 --> P7["Paso 7\nPulido visual\ny ajustes"]
    P7 --> P8["Paso 8\n.exe y CI\n(opcional)"]
```

### Paso 0 — Limpieza y esqueleto mínimo
- Borrar la implementación actual.
- Dejar solo estructura base (`requirements.txt`, `.gitignore`, `LICENSE`, `README.md` corto).
- **Qué probás:** repo limpio y ordenado, listo para sumar piezas sin ruido.

### Paso 1 — Descargar **1 sola canción** (motor mínimo, sin UI)
- Un único módulo chico con `yt-dlp` + `ffmpeg` que:
  - Recibe un texto (`Artista - Canción`) o una URL de YouTube.
  - Busca y elige **1 solo resultado** (descartando videos largos/vivos).
  - Descarga a la carpeta elegida en MP3 y borra archivos temporales.
- Sin hilos complejos, sin tags avanzados, sin GUI todavía.
- **Qué probás:** corrés un comando simple y ves bajar 1 tema limpio y reproducible.

### Paso 2 — Primera ventana mínima (MVP visual)
- **Una sola ventana**, nada de barras laterales ni pestañas:
  - Campo de texto (`Artista - Canción` o link).
  - Botón **Descargar**.
  - Barra de progreso / texto de estado.
  - Botón **Abrir carpeta**.
- **Qué probás:** abrir la app, pegar un tema, apretar un botón y escuchar el MP3. Ahí validamos si te gusta el estilo visual antes de sumar nada más.

### Paso 3 — Lista / cola de varias canciones
- Agregar **múltiples temas** (varias líneas pegadas o ir sumando de a uno).
- Tabla mínima con solo 3 columnas: **Canción**, **Estado**, **Progreso**.
- Descarga en paralelo controlada (red por un lado, semáforo FFmpeg por otro) + botón **Cancelar**.
- **Qué probás:** pegar 5–10 temas, ver cómo bajan varios a la vez sin colgar la PC y poder cancelar.

### Paso 4 — Importar CSV + evitar repetidos
- Botón **Importar CSV** (y arrastrar archivo `.csv` a la ventana).
- Soporte flexible de columnas (`artista,cancion` o una sola columna) y comillas.
- Detección simple de **duplicados** (por `descargados.txt` y archivos que ya están en la carpeta) para no bajar dos veces el mismo tema.
- Reintento simple para las canciones que den error (ej. `HTTP 403`).
- **Qué probás:** cargar uno de tus CSV reales, ver cuáles saltea por repetidas y cuáles descarga.

### Paso 5 — Tags limpios, carátula y subgéneros en carpetas
- Limpiar títulos sucios de YouTube (`(Video Oficial)`, `[HD]`, etc.) y escribir `Artist`, `Title`, `Genre` (ID3v2.3) + carátula.
- Columna opcional **Género** en la cola (desde el CSV o elegido antes de bajar).
- Guardar cada canción directo en `descargas/<Género>/`.
- **Qué probás:** arrastrar un MP3 recién bajado a rekordbox y verificar que se vea limpio (sin `"Music"` en género).

### Paso 6 — Pestaña simple de "Mi Música" + rekordbox
- Recién acá aparece una segunda pestaña/vista (sin recargar):
  - Escanear la carpeta de descargas.
  - Detectar **corruptas** (< 100 KB / sin duración) y **duplicados** en 3 niveles:
    - **SHA-256**: copias bit-a-bit idénticas (mismo archivo duplicado o renombrado).
    - **Metadatos sin deps extra (recomendado)**: `artista + título` normalizados + duración similar (`±3s`).
    - **Opcional — huella acústica (`Chromaprint` / `fpcalc`)**: reconoce la misma canción por audio real aunque cambie canal o bitrate.
  - Cambiar género o limpiar tags de varias canciones juntas y ordenar en carpetas.
  - Exportar a **rekordbox** (`.m3u8` por género o `XML`).
- **Qué probás:** ordenar toda tu carpeta actual y abrir las playlists directamente en rekordbox.

### Paso 7 — Ajustes mínimos y pulido
- Ventana/sección simple con solo lo que realmente uses:
  - Carpeta de descargas, formato/calidad, cantidad de hilos.
  - Tema oscuro / claro (si lo querés desde el principio o al final).
  - Chequeo simple de si `ffmpeg` y `deno` están instalados.
- **Qué probás:** que la app quede cómoda para usar todos los días sin botones de más.

### Paso 8 — Empaquetado (`.exe`), tests y actualización (si los querés)
- Tests automáticos para cada pieza que ya probaste.
- Workflow de GitHub Actions (con el fix SHA-256 ya conocido) para generar `MusicDownloader.exe`.
- Opcional: actualizador automático al final, cuando la app ya esté estable.

---

## Cómo vamos a trabajar en cada paso
1. Armamos **solo** el paso actual (código mínimo y claro).
2. Te explico en 3 líneas cómo probarlo.
3. Me decís *"va bien"* o *"cambiá esto"*.
4. Recién cuando quede como te gusta, **commiteamos en español** y pasamos al paso siguiente.
