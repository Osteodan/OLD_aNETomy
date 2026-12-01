@echo off
REM Genera la cartella aNETomy_Clinica_e_Anagrafica (tutto per le due app)
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -Command "python tools/crea_cartella_clinica_e_anagrafica.py"
if errorlevel 1 (
  echo.
  echo Premi un tasto sulla TASTIERA in questa finestra ^(non il mouse^) per chiudere.
  pause
)
