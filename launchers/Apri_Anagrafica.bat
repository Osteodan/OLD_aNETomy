@echo off
REM Avvio App Anagrafica (Streamlit, porta 8502, accesso da cellulare sulla stessa Wi-Fi).
REM Doppio clic da qui o scorciatoia sul Desktop.
title App Anagrafica
pushd "%~dp0.."
if errorlevel 1 (
    echo ERRORE: impossibile aprire la cartella del progetto sopra launchers.
    pause
    exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%CD%\tools\run_anagrafica.ps1"
set "EXITCODE=%ERRORLEVEL%"
popd
if not "%EXITCODE%"=="0" (
    echo.
    echo Avvio fallito. Codice: %EXITCODE%
    echo Suggerimento: attiva il venv e prova:  venv_verifica\Scripts\activate  poi  streamlit run app_anagrafica.py --server.port 8502 --server.address 0.0.0.0
    pause
)
exit /b %EXITCODE%
