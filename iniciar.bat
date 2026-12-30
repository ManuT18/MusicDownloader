@echo off
cd /d "%~dp0"
echo Buscando cambios en GitHub...
git pull --ff-only origin main
echo Abriendo MusicDownloader...
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" app.py
) else (
    python app.py
)
if errorlevel 1 pause
