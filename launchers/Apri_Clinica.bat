@echo off
REM Avvio App Clinica (Streamlit). Doppio clic da qui o scorciatoia.
REM Usa pushd per risolvere il percorso (evita errori con spazi e .. in alcuni ambienti).
title App Clinica
pushd "%~dp0.."
if errorlevel 1 (
    echo ERRORE: impossibile aprire la cartella del progetto sopra launchers.
    pause
    exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%CD%\tools\run_clinica.ps1"
set "EXITCODE=%ERRORLEVEL%"
popd
if not "%EXITCODE%"=="0" (
    echo.
    echo Avvio fallito. Codice: %EXITCODE%
    echo Suggerimento: attiva il venv e prova:  venv_verifica\Scripts\activate  poi  streamlit run app.py
    pause
)
exit /b %EXITCODE%
