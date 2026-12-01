"""
Punto di accesso unico (un solo comando, un solo URL nel browser).

Ordine di avvio (cosi' dopo il login le app Streamlit rispondono gia'):
  1. App Anagrafica Streamlit su http://127.0.0.1:8502
  2. App Clinica Streamlit su http://127.0.0.1:8501
  3. Gate FastAPI (login) su http://127.0.0.1:8000

Le app Streamlit non aprono da sole il browser (--server.headless); si apre solo il gate.

Uso (dalla root del progetto):
  python scripts/launcher_unified.py
  oppure:  .\\scripts\\run_gate.ps1

Premi Invio in questa finestra per fermare tutti i servizi.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE_PORT = os.getenv("GATE_PORT", "8000")
CLIN_PORT = os.getenv("CLINICA_STREAMLIT_PORT", "8501")
ANAG_PORT = os.getenv("ANAGRAFICA_STREAMLIT_PORT", "8502")


def _env() -> dict[str, str]:
    e = os.environ.copy()
    e.setdefault("PYTHONIOENCODING", "utf-8")
    e["CLINICA_APP_URL"] = f"http://127.0.0.1:{CLIN_PORT}"
    e["ANAGRAFICA_APP_URL"] = f"http://127.0.0.1:{ANAG_PORT}"
    e["GATE_LOGIN_URL"] = f"http://127.0.0.1:{GATE_PORT}".rstrip("/")
    # Default: nessun redirect al gate sull'Anagrafica (portale paziente su :8502/?portale=&token=).
    # Override: GATE_LOGIN_ANAGRAFICA=1 se si vuole il gate anche lì.
    e.setdefault("GATE_LOGIN_ANAGRAFICA", "0")
    return e


def main() -> None:
    env = _env()
    procs: list[subprocess.Popen] = []

    def start(args: list[str]) -> None:
        procs.append(
            subprocess.Popen(
                args,
                cwd=str(ROOT),
                env=env,
                stdin=subprocess.DEVNULL,
            )
        )

    print("Avvio in corso: 1) Anagrafica  2) Clinica  3) Gate ...")

    # 1) Anagrafica per prima (richiesto per avere gia' la porta 8502 pronta al redirect post-login)
    start(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app_anagrafica.py",
            "--server.port",
            ANAG_PORT,
            "--server.address",
            "127.0.0.1",
            "--browser.serverAddress",
            "localhost",
            "--server.headless",
            "true",
            "--server.fileWatcherType",
            "none",
        ]
    )
    time.sleep(1.2)

    # 2) Clinica
    start(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app.py",
            "--server.port",
            CLIN_PORT,
            "--server.address",
            "127.0.0.1",
            "--browser.serverAddress",
            "localhost",
            "--server.headless",
            "true",
            "--server.fileWatcherType",
            "none",
        ]
    )
    time.sleep(1.2)

    # 3) Gate per ultimo: al login il redirect verso 8501/8502 trova gia' Streamlit in ascolto
    start(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            GATE_PORT,
        ]
    )
    time.sleep(1.2)
    gate_url = f"http://127.0.0.1:{GATE_PORT}"
    print()
    print("=" * 60)
    print("  PUNTO DI ACCESSO UNICO (solo questo URL da usare):")
    print(f"    {gate_url}")
    print("=" * 60)
    print()
    print("Clinica e Anagrafica sono avviate in background; dopo il login")
    print("verrai reindirizzato all'app scelta.")
    print()

    try:
        webbrowser.open(gate_url)
    except Exception:
        pass

    try:
        input("Premi Invio per fermare gate e tutte le app Streamlit...")
    except KeyboardInterrupt:
        print("\nInterruzione...")
    finally:
        for p in procs:
            try:
                p.terminate()
            except Exception:
                pass
        time.sleep(0.3)
        for p in procs:
            try:
                p.wait(timeout=4)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        print("Servizi terminati.")


if __name__ == "__main__":
    os.chdir(ROOT)
    main()
