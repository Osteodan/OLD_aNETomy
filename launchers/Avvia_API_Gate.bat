@echo off
REM Avvio unificato: Anagrafica (8502) + Clinica (8501) + Gate (8000). Un solo URL: http://127.0.0.1:8000
REM Solo gate senza Streamlit: tools\run_gate_solo.ps1
title aNETomy - Gate e app
pushd "%~dp0.."
if errorlevel 1 (
    echo ERRORE: impossibile aprire la cartella del progetto sopra launchers.
    pause
    exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%CD%\tools\run_gate.ps1"
set "EXITCODE=%ERRORLEVEL%"
popd
if not "%EXITCODE%"=="0" (
    echo.
    echo Avvio fallito. Codice: %EXITCODE%
    echo Suggerimento:  python tools/launcher_unified.py   oppure   tools\run_gate_solo.ps1  (solo API)
    pause
)
exit /b %EXITCODE%
