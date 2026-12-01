# -*- coding: utf-8 -*-
"""Patch one-shot su VPS: health-check gate su 127.0.0.1:8503/8504."""
from __future__ import annotations

from pathlib import Path

p = Path(__file__).resolve().parents[1] / "api" / "main.py"
t = p.read_text(encoding="utf-8")
if "def _streamlit_listen_host_port" in t:
    print("ALREADY_OK", p)
    raise SystemExit(0)

old = """def _streamlit_app_ready(app_type: str) -> bool:
    _base, host, port = _app_base_and_port(app_type)
    return _tcp_open(host, port)
"""

new = """def _streamlit_listen_host_port(app_type: str) -> tuple[str, int]:
    import os
    if app_type == "anagrafica":
        host = (os.getenv("ANAGRAFICA_LISTEN_HOST") or "127.0.0.1").strip() or "127.0.0.1"
        raw = (os.getenv("ANAGRAFICA_LISTEN_PORT") or "8504").strip()
        port = int(raw) if str(raw).isdigit() else 8504
    else:
        host = (os.getenv("CLINICA_LISTEN_HOST") or "127.0.0.1").strip() or "127.0.0.1"
        raw = (os.getenv("CLINICA_LISTEN_PORT") or "8503").strip()
        port = int(raw) if str(raw).isdigit() else 8503
    return host, port


def _streamlit_app_ready(app_type: str) -> bool:
    host, port = _streamlit_listen_host_port(app_type)
    return _tcp_open(host, port)
"""

if old not in t:
    print("PATTERN_NOT_FOUND")
    raise SystemExit(1)

t = t.replace(old, new, 1)

old2 = """    base, host, port = _app_base_and_port(app_type)
    ready = _tcp_open(host, port)
    return JSONResponse(
        {
            "app": app_type,
            "ready": ready,
            "base": base,
            "host": host,
            "port": port,
        }
    )
"""

new2 = """    base, _pub_host, _pub_port = _app_base_and_port(app_type)
    host, port = _streamlit_listen_host_port(app_type)
    ready = _tcp_open(host, port)
    return JSONResponse(
        {
            "app": app_type,
            "ready": ready,
            "base": base,
            "host": host,
            "port": port,
        }
    )
"""

if old2 in t:
    t = t.replace(old2, new2, 1)

p.write_text(t, encoding="utf-8")
print("PATCHED_OK", p)
