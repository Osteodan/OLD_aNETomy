"""
Punto di accesso unico (un solo comando, un solo URL nel browser).

Avvio in parallelo:
  - Gate FastAPI (login) su http://127.0.0.1:8000  → apre il browser appena pronto
  - App Anagrafica Streamlit su http://127.0.0.1:8502
  - App Clinica Streamlit su http://127.0.0.1:8501

Le app Streamlit non aprono da sole il browser (--server.headless); si apre solo il gate.
Se al login Streamlit non è ancora pronto, il gate mostra una pagina di attesa e poi reindirizza.

Uso (dalla root del progetto):
  python tools/launcher_unified.py
  oppure:  .\\tools\\start_unified.ps1
  oppure:  .\\tools\\run_gate.ps1

Porte già occupate: cleanup automatico silenzioso (termina i PID su 8000/8501/8502 e riparte).
Non serve --kill-stale. Opt-out raro: --no-kill-stale o ANETOMY_KILL_STALE_PORTS=0.

Premi Invio in questa finestra per fermare tutti i servizi.
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
GATE_PORT = os.getenv("GATE_PORT", "8000")
CLIN_PORT = os.getenv("CLINICA_STREAMLIT_PORT", "8501")
ANAG_PORT = os.getenv("ANAGRAFICA_STREAMLIT_PORT", "8502")

_PORT_LABELS = {
    str(GATE_PORT): "Gate (uvicorn/FastAPI)",
    str(CLIN_PORT): "Clinica (Streamlit)",
    str(ANAG_PORT): "Anagrafica (Streamlit)",
}


def _load_dotenv_into(env: dict[str, str]) -> None:
    """Merge project ``.env`` into the child process env (do not override existing)."""
    dotenv_path = ROOT / ".env"
    if not dotenv_path.is_file():
        return
    try:
        for raw in dotenv_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            if not key or key in env:
                continue
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            env[key] = val
    except OSError:
        pass


def _env() -> dict[str, str]:
    e = os.environ.copy()
    _load_dotenv_into(e)
    e.setdefault("PYTHONIOENCODING", "utf-8")
    e["CLINICA_APP_URL"] = f"http://127.0.0.1:{CLIN_PORT}"
    e["ANAGRAFICA_APP_URL"] = f"http://127.0.0.1:{ANAG_PORT}"
    e["GATE_LOGIN_URL"] = f"http://127.0.0.1:{GATE_PORT}".rstrip("/")
    # Default: nessun redirect al gate sull'Anagrafica (portale paziente su :8502/?portale=&token=).
    e.setdefault("GATE_LOGIN_ANAGRAFICA", "0")
    # Log analisi (Step1/SOAP) visibili sulla console Streamlit Clinica
    e.setdefault("ANETOMY_ANALYSIS_CONSOLE_LOG", "1")
    # Copia locale: sezione Audio→ASR visibile in Clinica + Smart (spegni con =0)
    e.setdefault("ANETOMY_COLLOQUIO_ASR", "1")
    return e


def _tcp_open(host: str, port: int, *, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _http_ok(url: str, *, timeout: float = 0.8) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= int(getattr(resp, "status", 200)) < 500
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def _wait_until(predicate, *, label: str, timeout_s: float = 90.0, interval_s: float = 0.4) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            print(f"  ✓ {label}")
            return True
        time.sleep(interval_s)
    print(f"  ✗ {label} (timeout {timeout_s:.0f}s)")
    return False


def _pids_on_port(port: int) -> List[int]:
    """PID in ascolto su TCP port (Windows netstat; fallback vuoto)."""
    pids: List[int] = []
    port_i = int(port)
    try:
        if sys.platform.startswith("win"):
            out = subprocess.check_output(
                ["netstat", "-ano", "-p", "tcp"],
                text=True,
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            for line in out.splitlines():
                if "LISTEN" not in line.upper():
                    continue
                parts = line.split()
                if len(parts) < 5:
                    continue
                local = parts[1]
                # local address ends with :PORT (IPv4) or ]:PORT (IPv6)
                if not (
                    local.endswith(f":{port_i}")
                    or local.endswith(f"]:{port_i}")
                ):
                    continue
                try:
                    pid = int(parts[-1])
                except ValueError:
                    continue
                if pid > 0 and pid not in pids:
                    pids.append(pid)
        else:
            out = subprocess.check_output(
                ["lsof", "-ti", f"tcp:{port_i}"],
                text=True,
                errors="replace",
            )
            for tok in out.split():
                try:
                    pid = int(tok)
                except ValueError:
                    continue
                if pid > 0 and pid not in pids:
                    pids.append(pid)
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        pass
    return pids


def _scan_busy_ports(ports: Sequence[str]) -> Dict[str, List[int]]:
    busy: Dict[str, List[int]] = {}
    for p in ports:
        try:
            port_i = int(p)
        except ValueError:
            continue
        if _tcp_open("127.0.0.1", port_i):
            busy[str(port_i)] = _pids_on_port(port_i)
    return busy


def _kill_pids(pids: Sequence[int]) -> None:
    seen = set()
    for pid in pids:
        if pid in seen or pid <= 0:
            continue
        seen.add(pid)
        try:
            if sys.platform.startswith("win"):
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/F", "/T"],
                    check=False,
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                subprocess.run(["kill", "-TERM", str(pid)], check=False, capture_output=True)
        except OSError as e:
            print(f"  ! Impossibile terminare PID {pid}: {e}")


def _print_busy_brief(busy: Dict[str, List[int]], *, after_kill: bool = False) -> None:
    """Messaggio breve (niente banner / niente 'premi un tasto')."""
    if after_kill:
        print("  Cleanup porte non riuscito — processi ancora in ascolto:")
    else:
        print("  Porte occupate e --no-kill-stale attivo — avvio saltato:")
    for port, pids in busy.items():
        label = _PORT_LABELS.get(port, "servizio")
        pid_s = ", ".join(str(p) for p in pids) if pids else "(PID non rilevato)"
        print(f"    :{port}  {label}  — PID {pid_s}")
    if after_kill:
        ports_csv = ", ".join(busy.keys())
        print(
            f"  Chiudi manualmente i PID sopra (porte {ports_csv}) e rilancia."
        )
    else:
        print("  Rilancia senza --no-kill-stale per cleanup automatico.")


def _ensure_ports_free(*, kill_stale: bool) -> bool:
    ports = (GATE_PORT, CLIN_PORT, ANAG_PORT)
    busy = _scan_busy_ports(ports)
    if not busy:
        return True
    all_pids: List[int] = []
    for pids in busy.values():
        all_pids.extend(pids)
    unique_pids = sorted({p for p in all_pids if p > 0})
    if not kill_stale:
        _print_busy_brief(busy, after_kill=False)
        return False
    # Default: cleanup silenzioso, poi riparti (niente refuse hard / niente pause).
    if unique_pids:
        print(
            "  Porte occupate → cleanup automatico "
            f"(PID: {', '.join(str(p) for p in unique_pids)})…"
        )
    else:
        print("  Porte occupate → cleanup automatico…")
    _kill_pids(all_pids)
    time.sleep(0.8)
    still = _scan_busy_ports(ports)
    if still:
        # Secondo tentativo breve (race Windows / TIME_WAIT + LISTEN residuo)
        retry_pids: List[int] = []
        for pids in still.values():
            retry_pids.extend(pids)
        _kill_pids(retry_pids)
        time.sleep(0.6)
        still = _scan_busy_ports(ports)
    if still:
        _print_busy_brief(still, after_kill=True)
        return False
    print("  ✓ Porte liberate.")
    return True


def _streamlit_cmd(script: str, port: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        script,
        "--server.port",
        port,
        "--server.address",
        "127.0.0.1",
        "--browser.serverAddress",
        "localhost",
        "--server.headless",
        "true",
        "--server.fileWatcherType",
        "none",
        "--logger.level",
        "info",
    ]


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Avvio unificato Gate + Clinica + Anagrafica")
    g = p.add_mutually_exclusive_group()
    g.add_argument(
        "--kill-stale",
        action="store_true",
        help="Legacy: cleanup automatico già attivo di default (no-op esplicito)",
    )
    g.add_argument(
        "--no-kill-stale",
        action="store_true",
        help="Opt-out raro: non terminare i PID se le porte sono occupate",
    )
    return p.parse_args(argv)


def _resolve_kill_stale(args: argparse.Namespace) -> bool:
    """Default True; --no-kill-stale o ANETOMY_KILL_STALE_PORTS=0/false disattiva."""
    if bool(getattr(args, "no_kill_stale", False)):
        return False
    if bool(getattr(args, "kill_stale", False)):
        return True
    env_raw = str(os.getenv("ANETOMY_KILL_STALE_PORTS", "") or "").strip().lower()
    if env_raw in ("0", "false", "no", "off"):
        return False
    if env_raw in ("1", "true", "yes", "on"):
        return True
    return True  # default: auto-cleanup


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    kill_stale = _resolve_kill_stale(args)

    env = _env()
    procs: list[subprocess.Popen] = []

    print("Controllo porte 8000 / 8501 / 8502 …")
    if not _ensure_ports_free(kill_stale=kill_stale):
        # Uscita immediata: niente "premi un tasto" / pause che blocca l'accesso.
        return 2

    def start(args_cmd: list[str]) -> subprocess.Popen:
        p = subprocess.Popen(
            args_cmd,
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
        )
        procs.append(p)
        return p

    print("Avvio in parallelo: Gate + Anagrafica + Clinica ...")
    t0 = time.perf_counter()

    # Tutti insieme: il gate risponde in pochi secondi; Streamlit continua a scaldarsi.
    start(_streamlit_cmd("app_anagrafica.py", ANAG_PORT))
    start(_streamlit_cmd("app.py", CLIN_PORT))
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

    gate_url = f"http://127.0.0.1:{GATE_PORT}"
    print("Attendo il gate (login)...")
    gate_ready = _wait_until(
        lambda: _http_ok(f"{gate_url}/api/health"),
        label=f"Gate pronto su {gate_url}",
        timeout_s=45.0,
        interval_s=0.25,
    )
    gate_elapsed = time.perf_counter() - t0

    print()
    print("=" * 60)
    print("  PUNTO DI ACCESSO UNICO (solo questo URL da usare):")
    print(f"    {gate_url}")
    print("=" * 60)
    print()
    if gate_ready:
        # 0.0s = sospetto (processo già in ascolto / health immediato anomalo)
        if gate_elapsed < 0.35:
            print(
                f"Gate risposto in {gate_elapsed:.1f}s (molto rapido) — "
                "verifica che non sia un processo precedente."
            )
        else:
            print(f"Gate online in {gate_elapsed:.1f}s — apro il browser.")
        print("Clinica/Anagrafica si stanno avviando in background;")
        print("dopo il login, se non sono ancora pronte vedrai una breve attesa.")
        print("Log analisi (Step1/SOAP INFO) → console della Clinica (porta 8501).")
        try:
            webbrowser.open(gate_url)
        except Exception:
            pass
    else:
        print("Gate non raggiungibile: controlla la console uvicorn sopra.")
        print("Se vedi Errno 10048 / address already in use: chiudi i processi sulle porte")
        print("o rilancia (cleanup automatico di default).")

    # Stato Streamlit in parallelo (non blocca il browser già aperto)
    print()
    print("Stato app Streamlit:")

    def _ready_anag() -> bool:
        return _http_ok(f"http://127.0.0.1:{ANAG_PORT}/_stcore/health") or _tcp_open(
            "127.0.0.1", int(ANAG_PORT)
        )

    def _ready_clin() -> bool:
        return _http_ok(f"http://127.0.0.1:{CLIN_PORT}/_stcore/health") or _tcp_open(
            "127.0.0.1", int(CLIN_PORT)
        )

    deadline = time.monotonic() + 120.0
    anag_ok = clin_ok = False
    while time.monotonic() < deadline and not (anag_ok and clin_ok):
        if not anag_ok and _ready_anag():
            anag_ok = True
            print(f"  ✓ Anagrafica :{ANAG_PORT}")
        if not clin_ok and _ready_clin():
            clin_ok = True
            print(f"  ✓ Clinica :{CLIN_PORT}")
        if anag_ok and clin_ok:
            break
        time.sleep(0.45)
    if not anag_ok:
        print(f"  ✗ Anagrafica :{ANAG_PORT} (timeout)")
        print("    Se «Port already in use»: chiudi lo Streamlit stale e rilancia.")
    if not clin_ok:
        print(f"  ✗ Clinica :{CLIN_PORT} (timeout)")
        print("    Se «Port already in use»: chiudi lo Streamlit stale e rilancia.")
    print(
        f"Avvio completo in {time.perf_counter() - t0:.1f}s "
        f"(gate={'ok' if gate_ready else 'no'}, "
        f"anagrafica={'ok' if anag_ok else 'no'}, "
        f"clinica={'ok' if clin_ok else 'no'})."
    )
    print()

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
    return 0 if gate_ready and anag_ok and clin_ok else 1


if __name__ == "__main__":
    os.chdir(ROOT)
    raise SystemExit(main())
