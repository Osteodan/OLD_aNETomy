"""
Gate FastAPI: login con AuthManager (stesso DB e stessa logica di Streamlit),
redirect verso le app con `anetomy_session_token` nella query string.

Clinica / Anagrafica: il token è la sessione già persistita in `sessioni`;
Streamlit esegue `verify_session` come dopo login in-app, quindi consensi,
ruoli e controlli successivi restano quelli dell’app Streamlit.

Streamlit non è invocato come backend: solo redirect HTTP verso CLINICA_APP_URL / ANAGRAFICA_APP_URL.
"""

from __future__ import annotations

import os
import random
import socket
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from core.config import Config
from core.database import DatabaseManager
from core.auth import AuthManager
from core.session_transfer import ANETOMY_SESSION_QUERY_PARAM

from api.v1.router import api_v1_router
from api.smart_ui.router import router as smart_ui_router
from api.smart_ui.static_assets import router as smart_static_router
from api.smart_ui.auth import SmartLoginRequired, login_redirect_response

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_API_DIR = Path(__file__).resolve().parent
# Nomi tipici: root progetto e/o cartella api/ (dove spesso si mette il logo del gate)
# File atteso: logo_anetomy_W.png (stesso nome usato da Streamlit in root)
_LOGO_CANDIDATES = (
    "logo_anetomy_W.png",
    "logo_anatomy_W.png",
    "logo_anetomy.png",
    "Logo_anetomy_W.png",
    "logo_anetomy_w.png",
    "anetomy_logo.png",
    "Anetomy_logo.png",
)
_LOGO_EXT = {".png", ".webp", ".jpg", ".jpeg"}


def _resolve_logo_path() -> Path | None:
    """Risolve il logo: env, poi cartella api/, poi root progetto; infine *anetomy* in api/ e in root."""
    for key in ("GATE_LOGO_FILE", "ANETOMY_LOGO_FILE"):
        raw = (os.getenv(key) or "").strip()
        if not raw:
            continue
        p = Path(raw)
        if not p.is_absolute():
            # es. "api/logo.png" o solo "logo.png" (root)
            p = _PROJECT_ROOT / raw
            if not p.is_file():
                p = _API_DIR / raw
        if p.is_file():
            return p

    # Stessi nomi: prima in api/ (dove hai messo il file), poi in root
    for folder in (_API_DIR, _PROJECT_ROOT):
        for name in _LOGO_CANDIDATES:
            candidate = folder / name
            if candidate.is_file():
                return candidate

    def _scan_folder_for_anetomy(folder: Path) -> list[Path]:
        out: list[Path] = []
        try:
            for p in folder.iterdir():
                if not p.is_file():
                    continue
                if p.suffix.lower() not in _LOGO_EXT:
                    continue
                if "anetomy" in p.name.lower():
                    out.append(p)
        except OSError:
            pass
        return out

    # Qualsiasi *anetomy* in api/, poi in root
    for folder in (_API_DIR, _PROJECT_ROOT):
        matches = _scan_folder_for_anetomy(folder)
        if matches:
            matches.sort(key=lambda x: x.name.lower())
            return matches[0]

    return None


def _logo_media_type(path: Path) -> str:
    return {
        ".png": "image/png",
        ".webp": "image/webp",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }.get(path.suffix.lower(), "application/octet-stream")


# Evita che il browser mostri una vecchia pagina senza grafica/logo dopo un aggiornamento
_HTML_NO_CACHE = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
}


def _login_html_response(request: Request, error: str | None = None, status_code: int = 200) -> HTMLResponse:
    entry_pref = None
    try:
        from api.smart_ui.prefs import get_entry_pref

        entry_pref = get_entry_pref(request)
    except Exception:
        entry_pref = None
    return HTMLResponse(
        _login_page_html(request=request, error=error, entry_pref=entry_pref),
        status_code=status_code,
        headers=_HTML_NO_CACHE,
    )


@lru_cache(maxsize=1)
def _auth_manager() -> AuthManager:
    db = DatabaseManager(Config.DB_PATH)
    db.init_all_databases()
    return AuthManager(db)


def _redirect_url_with_session(base_url: str, session_token: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        base = "http://127.0.0.1:8501"
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}{ANETOMY_SESSION_QUERY_PARAM}={quote(session_token, safe='')}"


def _host_port_from_url(url: str, default_port: int) -> tuple[str, int]:
    try:
        p = urlparse((url or "").strip())
        host = p.hostname or "127.0.0.1"
        port = int(p.port) if p.port is not None else default_port
        return host, port
    except Exception:
        return "127.0.0.1", default_port


def _tcp_open(host: str, port: int, *, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _app_base_and_port(app_type: str) -> tuple[str, str, int]:
    if app_type == "anagrafica":
        base = (Config.ANAGRAFICA_APP_URL or "").strip() or "http://127.0.0.1:8502"
        host, port = _host_port_from_url(base, 8502)
    else:
        base = (Config.CLINICA_APP_URL or "").strip() or "http://127.0.0.1:8501"
        host, port = _host_port_from_url(base, 8501)
    return base.rstrip("/"), host, port


def _streamlit_listen_host_port(app_type: str) -> tuple[str, int]:
    """
    Host/porta per health-check TCP.

    In produzione CLINICA/ANAGRAFICA_APP_URL sono spesso HTTPS pubblici (nginx :443).
    Il check non deve usare hostname pubblico:porta-streamlit (firewall → sempre false),
    ma l'ascolto locale di Streamlit (default 127.0.0.1:8501/8502).
    """
    if app_type == "anagrafica":
        host = (os.getenv("ANAGRAFICA_LISTEN_HOST") or "127.0.0.1").strip() or "127.0.0.1"
        raw = (os.getenv("ANAGRAFICA_LISTEN_PORT") or "").strip()
        port = int(raw) if raw.isdigit() else 8502
    else:
        host = (os.getenv("CLINICA_LISTEN_HOST") or "127.0.0.1").strip() or "127.0.0.1"
        raw = (os.getenv("CLINICA_LISTEN_PORT") or "").strip()
        port = int(raw) if raw.isdigit() else 8501
    return host, port


def _streamlit_app_ready(app_type: str) -> bool:
    host, port = _streamlit_listen_host_port(app_type)
    return _tcp_open(host, port)


def _waiting_redirect_html(app_label: str, target_url: str, app_type: str) -> str:
    safe_target = target_url.replace("\\", "\\\\").replace("'", "\\'")
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <link rel="icon" href="/favicon.ico" type="image/png"/>
  <title>aNETomy — Avvio {app_label}</title>
  <style>
    body {{ margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center;
      font-family: Segoe UI, system-ui, sans-serif; background:#0f172a; color:#e2e8f0; }}
    .card {{ max-width:420px; padding:2rem 1.75rem; border-radius:16px;
      background:rgba(30,41,59,.92); border:1px solid rgba(148,163,184,.25); text-align:center; }}
    h1 {{ font-size:1.15rem; margin:0 0 .75rem; font-weight:650; }}
    p {{ margin:0; color:#94a3b8; font-size:.95rem; line-height:1.45; }}
    .spin {{ width:28px; height:28px; margin:1.25rem auto; border-radius:50%;
      border:3px solid rgba(201,162,39,.25); border-top-color:#c9a227; animation:sp .8s linear infinite; }}
    @keyframes sp {{ to {{ transform:rotate(360deg); }} }}
    .hint {{ margin-top:1rem; font-size:.8rem; color:#64748b; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>Avvio {app_label} in corso</h1>
    <div class="spin" aria-hidden="true"></div>
    <p>L'app Streamlit si sta ancora caricando. Tra pochi secondi verrai reindirizzato automaticamente.</p>
    <p class="hint">Non chiudere questa pagina.</p>
  </div>
  <script>
    const target = '{safe_target}';
    const appType = '{app_type}';
    async function tick() {{
      try {{
        const r = await fetch('/api/apps-ready?app=' + encodeURIComponent(appType), {{ cache: 'no-store' }});
        const j = await r.json();
        if (j && j.ready) {{ window.location.replace(target); return; }}
      }} catch (e) {{}}
      setTimeout(tick, 700);
    }}
    setTimeout(tick, 400);
  </script>
</body>
</html>"""


app = FastAPI(
    title="aNETomy HTTP",
    description=(
        "Gate di login e redirect verso le app Streamlit; API REST versionate sotto /api/v1 "
        "(documenti clinici, entitlements, Smart API + shell UI /smart)."
    ),
    version="0.5.0",
)

_origins = [
    o.strip()
    for o in os.getenv(
        "GATE_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_v1_router)
app.include_router(smart_ui_router)
app.include_router(smart_static_router)


@app.exception_handler(SmartLoginRequired)
async def _smart_login_required_handler(request: Request, exc: SmartLoginRequired):
    """Redirect pulito al login Smart (evita 500 da RedirectResponse in Depends)."""
    return RedirectResponse(url="/smart/login", status_code=303)


@lru_cache(maxsize=1)
def _network_graph_svg() -> str:
    """
    Grafo tipo “graph drawing”: nodi sparsi + archi tra i k vicini più prossimi,
    più alcuni link lunghi (stile small-world). Aspetto da rete / graph topology.
    """
    rng = random.Random(42)
    w, h = 1200.0, 800.0
    n = 56
    nodes: list[tuple[float, float]] = []
    for i in range(n):
        row, col = i // 8, i % 8
        x = 70.0 + col * 128.0 + rng.uniform(-28.0, 28.0)
        y = 55.0 + row * 95.0 + rng.uniform(-22.0, 22.0)
        x = max(24.0, min(w - 24.0, x))
        y = max(24.0, min(h - 24.0, y))
        nodes.append((x, y))

    edge_set: set[tuple[int, int]] = set()
    k_neighbors = 3
    for i in range(n):
        dists: list[tuple[float, int]] = []
        xi, yi = nodes[i]
        for j in range(n):
            if i == j:
                continue
            xj, yj = nodes[j]
            d = (xi - xj) ** 2 + (yi - yj) ** 2
            dists.append((d, j))
        dists.sort(key=lambda t: t[0])
        for _, j in dists[:k_neighbors]:
            a, b = (i, j) if i < j else (j, i)
            edge_set.add((a, b))
    # Collegamenti “lunghi” (hub / ponti) per aspetto di rete reale
    for i in range(0, n, 5):
        j = (i + 19) % n
        if i != j:
            a, b = (i, j) if i < j else (j, i)
            edge_set.add((a, b))

    deg = [0] * n
    for a, b in edge_set:
        deg[a] += 1
        deg[b] += 1

    parts: list[str] = [
        '<svg class="network-layer" xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 1200 800" preserveAspectRatio="xMidYMid slice" aria-hidden="true">',
        "<defs>",
        '<linearGradient id="anetEdgeGrad" x1="0%" y1="0%" x2="100%" y2="100%">',
        '<stop offset="0%" stop-color="#334155" stop-opacity="0.55"/>',
        '<stop offset="45%" stop-color="#94a3b8" stop-opacity="0.4"/>',
        '<stop offset="100%" stop-color="#c9a227" stop-opacity="0.35"/>',
        "</linearGradient>",
        "</defs>",
        '<g fill="none" stroke="url(#anetEdgeGrad)" stroke-width="0.75" stroke-linecap="round">',
    ]
    for a, b in edge_set:
        x1, y1 = nodes[a]
        x2, y2 = nodes[b]
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'
        )
    parts.append("</g>")
    parts.append('<g class="net-nodes">')
    for i in range(n):
        x, y = nodes[i]
        d = deg[i]
        r = 3.2 if d <= 3 else (4.4 if d <= 5 else (5.8 if d <= 8 else 7.0))
        if d >= 6:
            fill = "#e2c35c"
        elif d >= 4:
            fill = "#c9a227"
        else:
            fill = "#64748b"
        op = 0.42 + min(0.48, d * 0.06)
        delay = (i % 7) * 0.35
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" opacity="{op:.2f}" '
            f'class="net-pulse" style="animation-delay:{delay:.1f}s"/>'
        )
    parts.append("</g></svg>")
    return "".join(parts)


# Logo vettoriale sempre presente se manca il PNG in repo
_BRAND_SVG = """
<svg class="brand-logo-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 340 88" role="img" aria-label="aNETomy">
  <defs>
    <linearGradient id="anetGold" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#e2c35c"/><stop offset="100%" stop-color="#b8860b"/>
    </linearGradient>
  </defs>
  <g fill="none" stroke="url(#anetGold)" stroke-width="1.4" stroke-linecap="round" opacity="0.85">
    <path d="M8,18 L42,18 L42,34 L76,26 L110,34 L142,22"/>
    <circle cx="42" cy="18" r="4" fill="#c9a227" stroke="none"/>
    <circle cx="110" cy="34" r="4" fill="#94a3b8" stroke="none"/>
    <circle cx="142" cy="22" r="4" fill="#c9a227" stroke="none"/>
  </g>
  <text x="8" y="72" font-family="Segoe UI, system-ui, sans-serif" font-size="34" font-weight="700"><tspan fill="#94a3b8">a</tspan><tspan fill="#ff3b4a">NET</tspan><tspan fill="#94a3b8">omy</tspan></text>
  <text x="258" y="58" fill="#c9a227" font-family="Segoe UI, system-ui, sans-serif" font-size="16" font-weight="600">®</text>
  <text x="8" y="84" fill="#64748b" font-family="Segoe UI, system-ui, sans-serif" font-size="9" letter-spacing="0.12em">THE ANATOMICAL NETWORK</text>
</svg>
"""


def _login_page_html(
    request: Request | None = None,
    error: str | None = None,
    *,
    entry_pref: str | None = None,
) -> str:
    err = (
        f'<div class="alert-error" role="alert">{error}</div>'
        if error
        else ""
    )
    base = str(request.base_url).rstrip("/") if request else ""
    img_src = f"{base}/static/logo-anetomy.png" if base else "/static/logo-anetomy.png"
    png_path = _resolve_logo_path()
    if png_path:
        logo_html = (
            f'<div class="brand-logo-wrap"><img src="{img_src}" class="brand-logo" alt="aNETomy®" '
            f'width="280" height="auto" loading="eager"/></div>'
        )
    else:
        logo_html = f'<div class="brand-logo-wrap">{_BRAND_SVG}</div>'

    pref = (entry_pref or "ask").strip().lower()
    if pref not in ("smart", "clinica", "anagrafica", "ask"):
        pref = "ask"

    def _chk(val: str) -> str:
        chosen = "smart" if pref == "ask" else pref
        return " checked" if chosen == val else ""

    return f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"/>
  <meta name="theme-color" content="#0f172a"/>
  <link rel="icon" href="/favicon.ico" type="image/png"/>
  <title>aNETomy — Accesso alla rete</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; }}
    html {{ height: 100%; -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }}
    body {{
      margin: 0; min-height: 100%; min-height: 100dvh;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      color: #f8fafc;
      background: linear-gradient(145deg, #0a1628 0%, #0f172a 35%, #1e3a5f 55%, #0f172a 100%);
      display: flex; align-items: center; justify-content: center;
      padding:
        max(0.65rem, env(safe-area-inset-top, 0px))
        max(0.75rem, env(safe-area-inset-right, 0px))
        max(0.65rem, env(safe-area-inset-bottom, 0px))
        max(0.75rem, env(safe-area-inset-left, 0px));
      position: relative; overflow-x: clip;
    }}
    body::before {{
      content: ""; position: fixed; inset: 0; z-index: 0; pointer-events: none;
      background:
        radial-gradient(ellipse 90% 70% at 50% 0%, rgba(30, 58, 95, 0.35), transparent 55%),
        radial-gradient(ellipse 70% 50% at 100% 100%, rgba(201, 162, 39, 0.06), transparent 50%),
        radial-gradient(ellipse 60% 45% at 0% 80%, rgba(15, 23, 42, 0.5), transparent 55%);
    }}
    .bg-mesh {{
      position: fixed; inset: 0; pointer-events: none; z-index: 0;
      background:
        radial-gradient(ellipse 80% 50% at 20% 10%, rgba(201, 162, 39, 0.08), transparent 50%),
        radial-gradient(ellipse 60% 40% at 90% 80%, rgba(30, 58, 95, 0.45), transparent 55%),
        radial-gradient(ellipse 50% 35% at 50% 100%, rgba(15, 23, 42, 0.9), transparent 60%);
    }}
    .network-layer {{
      position: fixed; top: 0; left: 50%; transform: translateX(-50%);
      width: min(160vw, 2000px); height: 100vh; height: 100dvh; min-height: 600px;
      opacity: 0.92; pointer-events: none; z-index: 1;
    }}
    @keyframes net-pulse {{
      0%, 100% {{ opacity: 0.55; }}
      50% {{ opacity: 1; }}
    }}
    .net-pulse {{ animation: net-pulse 3.5s ease-in-out infinite; }}
    .wrap {{
      position: relative; z-index: 2; width: min(100%, 480px);
      margin: 0 auto; flex: 0 1 auto;
    }}
    .card {{
      background: rgba(15, 23, 42, 0.82);
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      border: 1px solid rgba(201, 162, 39, 0.28);
      border-radius: 16px;
      padding: 1.35rem 1.45rem 1.2rem;
      text-align: center;
      box-shadow:
        0 4px 24px rgba(0, 0, 0, 0.35),
        0 0 0 1px rgba(148, 163, 184, 0.06) inset,
        0 1px 0 rgba(255, 255, 255, 0.04) inset;
    }}
    .brand-logo-wrap {{ text-align: center; margin-bottom: 0.45rem; }}
    .brand-logo {{ max-width: min(250px, 72vw); height: auto; display: inline-block; vertical-align: middle;
      filter: drop-shadow(0 4px 14px rgba(0,0,0,0.45)); }}
    .brand-logo-svg {{ width: min(260px, 76vw); height: auto; display: block; margin: 0 auto;
      filter: drop-shadow(0 4px 16px rgba(0,0,0,0.4)); }}
    .tagline {{
      text-align: center; font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.2em;
      color: #c9a227; margin: 0 0 0.55rem 0; font-weight: 600;
    }}
    h1 {{
      font-size: 1.15rem; font-weight: 600; margin: 0 0 0.45rem 0;
      color: #f1f5f9;
    }}
    .alert-error {{
      background: rgba(185, 28, 28, 0.15); border: 1px solid rgba(248, 113, 113, 0.35);
      color: #fecaca; padding: 0.55rem 0.75rem; border-radius: 8px; font-size: 0.88rem; margin-bottom: 0.65rem;
    }}
    label.field {{ display: block; font-weight: 600; margin-top: 0.7rem; margin-bottom: 0.28rem; color: #e2e8f0; font-size: 0.9rem; text-align: left; }}
    input[type=text], input[type=password] {{
      width: 100%; padding: 0.55rem 0.75rem; border-radius: 8px;
      border: 1px solid rgba(71, 85, 105, 0.9); background: rgba(0, 0, 0, 0.28); color: #fff;
      font-size: 16px; line-height: 1.3; transition: border-color 0.15s, box-shadow 0.15s;
      -webkit-appearance: none; appearance: none;
    }}
    input:focus {{ outline: none; border-color: rgba(201, 162, 39, 0.55); box-shadow: 0 0 0 3px rgba(201, 162, 39, 0.12); }}
    .pw-wrap {{ position: relative; width: 100%; }}
    .pw-wrap input {{ padding-right: 2.75rem; }}
    .pw-toggle {{
      position: absolute; right: 0.2rem; top: 50%; transform: translateY(-50%);
      width: 2.5rem; height: 2.5rem; padding: 0; margin: 0;
      border: none; border-radius: 8px; background: transparent; color: #94a3b8;
      cursor: pointer; display: inline-flex; align-items: center; justify-content: center;
      transition: color 0.15s, background 0.15s;
      -webkit-tap-highlight-color: transparent;
    }}
    .pw-toggle:hover {{ color: #e2e8f0; background: rgba(148, 163, 184, 0.12); }}
    .pw-toggle:focus-visible {{ outline: 2px solid rgba(201, 162, 39, 0.55); outline-offset: 1px; }}
    .pw-toggle svg {{ width: 1.15rem; height: 1.15rem; display: block; }}
    .dest-label {{
      display: block; text-align: left; font-weight: 600; margin-top: 0.85rem; margin-bottom: 0.4rem;
      color: #e2e8f0; font-size: 0.9rem;
    }}
    .dest-grid {{ display: flex; flex-direction: column; gap: 0.35rem; }}
    .dest-option {{
      display: flex; align-items: center; gap: 0.65rem; margin: 0; padding: 0.65rem 0.75rem;
      min-height: 2.75rem;
      border-radius: 11px; border: 1px solid rgba(71, 85, 105, 0.9); background: rgba(0, 0, 0, 0.28);
      cursor: pointer; text-align: left; transition: border-color 0.15s, background 0.15s;
      -webkit-tap-highlight-color: transparent;
    }}
    .dest-option:has(input:checked) {{
      border-color: rgba(201, 162, 39, 0.55);
      background: rgba(201, 162, 39, 0.1);
      box-shadow: 0 0 0 1px rgba(201, 162, 39, 0.2);
    }}
    .dest-option input {{ width: auto; margin: 0; flex: 0 0 auto; accent-color: #c9a227; }}
    .dest-option strong {{ display: block; color: #f1f5f9; font-size: 0.95rem; margin-bottom: 0; line-height: 1.2; }}
    .dest-option .dest-desc {{ display: block; color: #94a3b8; font-size: 0.75rem; line-height: 1.3; font-weight: 400; margin-top: 0.1rem; }}
    button[type=submit] {{
      margin-top: 0.95rem; width: 100%; min-height: 2.85rem; padding: 0.7rem; border: none; border-radius: 10px;
      background: linear-gradient(180deg, #c9a227 0%, #b8860b 100%);
      color: #fff; font-weight: 600; font-size: 1.02rem; cursor: pointer;
      box-shadow: 0 2px 8px rgba(0, 0, 0, 0.25);
      transition: filter 0.15s, transform 0.1s;
      -webkit-tap-highlight-color: transparent;
    }}
    button[type=submit]:hover {{ filter: brightness(1.06); }}
    button[type=submit]:active {{ transform: scale(0.99); }}
    @media (max-width: 480px) {{
      body {{ align-items: flex-start; padding-top: max(0.75rem, env(safe-area-inset-top, 0px)); }}
      .wrap {{ width: 100%; max-width: none; }}
      .card {{
        padding: 1.1rem 1rem 1rem;
        border-radius: 14px;
      }}
      .brand-logo {{ max-width: min(220px, 70vw); }}
      .brand-logo-svg {{ width: min(230px, 74vw); }}
      .tagline {{ font-size: 0.68rem; letter-spacing: 0.16em; }}
      .dest-option .dest-desc {{ font-size: 0.72rem; }}
    }}
    @media (max-width: 360px) {{
      .card {{ padding: 0.9rem 0.8rem 0.85rem; }}
      .brand-logo {{ max-width: min(190px, 78vw); }}
      .brand-logo-svg {{ width: min(200px, 82vw); }}
      h1 {{ font-size: 1.05rem; }}
      .dest-option {{ padding: 0.55rem 0.6rem; }}
    }}
    @media (max-height: 720px) {{
      .brand-logo {{ max-width: min(200px, 68vw); }}
      .brand-logo-svg {{ width: min(210px, 72vw); }}
      .dest-option .dest-desc {{ display: none; }}
      .card {{ padding: 1rem 1rem 0.9rem; }}
      h1 {{ margin-bottom: 0.25rem; }}
      body {{ align-items: flex-start; }}
    }}
    @media (max-height: 560px) {{
      .brand-logo-wrap {{ margin-bottom: 0.2rem; }}
      .tagline {{ margin-bottom: 0.3rem; }}
      label.field {{ margin-top: 0.45rem; }}
      .dest-label {{ margin-top: 0.55rem; margin-bottom: 0.25rem; }}
      button[type=submit] {{ margin-top: 0.65rem; }}
    }}
  </style>
</head>
<body>
  <div class="bg-mesh" aria-hidden="true"></div>
  {_network_graph_svg()}
  <div class="wrap">
    <div class="card">
      {logo_html}
      <p class="tagline">The Anatomical Network</p>
      <h1>Accedi</h1>
      {err}
      <form method="post" action="/login" autocomplete="username">
        <label class="field" for="username">Utente</label>
        <input type="text" id="username" name="username" required autocomplete="username" />
        <label class="field" for="password">Password</label>
        <div class="pw-wrap">
          <input type="password" id="password" name="password" required autocomplete="current-password" />
          <button type="button" class="pw-toggle" id="pw-toggle" aria-label="Mostra password" aria-pressed="false" title="Mostra password">
            <svg id="pw-icon-show" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/>
              <circle cx="12" cy="12" r="3"/>
            </svg>
            <svg id="pw-icon-hide" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="display:none">
              <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/>
              <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/>
              <path d="M14.12 14.12a3 3 0 1 1-4.24-4.24"/>
              <line x1="1" y1="1" x2="23" y2="23"/>
            </svg>
          </button>
        </div>
        <p class="dest-label" id="dest-legend">Dove vuoi entrare</p>
        <div class="dest-grid" role="radiogroup" aria-labelledby="dest-legend">
          <label class="dest-option">
            <input type="radio" name="next" value="smart"{_chk("smart")}/>
            <span>
              <strong>App Smart</strong>
              <span class="dest-desc">Percorso essenziale su tablet e telefono</span>
            </span>
          </label>
          <label class="dest-option">
            <input type="radio" name="next" value="anagrafica"{_chk("anagrafica")}/>
            <span>
              <strong>App Anagrafica</strong>
              <span class="dest-desc">Identità, consensi e adempimenti</span>
            </span>
          </label>
          <label class="dest-option">
            <input type="radio" name="next" value="clinica"{_chk("clinica")}/>
            <span>
              <strong>App Clinica</strong>
              <span class="dest-desc">Cartella completa su desktop</span>
            </span>
          </label>
        </div>
        <button type="submit">Entra nella rete</button>
      </form>
    </div>
  </div>
  <script>
    (function () {{
      var input = document.getElementById("password");
      var btn = document.getElementById("pw-toggle");
      var iconShow = document.getElementById("pw-icon-show");
      var iconHide = document.getElementById("pw-icon-hide");
      if (!input || !btn) return;
      btn.addEventListener("click", function () {{
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.setAttribute("aria-pressed", show ? "true" : "false");
        btn.setAttribute("aria-label", show ? "Nascondi password" : "Mostra password");
        btn.title = show ? "Nascondi password" : "Mostra password";
        if (iconShow) iconShow.style.display = show ? "none" : "block";
        if (iconHide) iconHide.style.display = show ? "block" : "none";
      }});
    }})();
  </script>
</body>
</html>"""



@app.get("/static/logo-anetomy.png")
def gate_logo():
    """Immagine logo dalla root progetto (nome noto, env, o file *anetomy* in root)."""
    p = _resolve_logo_path()
    if p is not None:
        return FileResponse(p, media_type=_logo_media_type(p))
    raise HTTPException(status_code=404, detail="Logo non trovato")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Evita il 404 rosso in console: i browser chiedono sempre /favicon.ico."""
    p = _resolve_logo_path()
    if p is not None:
        return FileResponse(p, media_type=_logo_media_type(p))
    # PNG 1×1 trasparente (fallback se manca il logo)
    import base64

    tiny = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO5W2fQAAAAASUVORK5CYII="
    )
    return Response(content=tiny, media_type="image/png")


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "anatomy-gate"}


@app.get("/api/apps-ready")
def apps_ready(app: str = "clinica"):
    """True quando la porta Streamlit di Clinica/Anagrafica accetta connessioni."""
    app_type = "anagrafica" if (app or "").strip().lower() == "anagrafica" else "clinica"
    base, _pub_host, _pub_port = _app_base_and_port(app_type)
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


@app.get("/api/gate-status")
def gate_status():
    """Verifica rapida: sei sul gate FastAPI? Il logo è stato trovato? Apri questo URL dopo aver avviato uvicorn."""
    p = _resolve_logo_path()
    clin_ready = _streamlit_app_ready("clinica")
    anag_ready = _streamlit_app_ready("anagrafica")
    return {
        "service": "anatomy-gate",
        "uvicorn": "ok",
        "logo_ok": p is not None,
        "logo_file": p.name if p else None,
        "clinica_ready": clin_ready,
        "anagrafica_ready": anag_ready,
    }


@app.get("/", response_class=HTMLResponse)
def login_page(request: Request):
    return _login_html_response(request)


@app.post("/login")
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form("smart"),
):
    nxt = (next or "smart").strip().lower()
    if nxt == "smart":
        # Shell Smart: login Clinica + cookie sessione → /smart/
        user_data = _auth_manager().login_user(username.strip(), password, app_type="clinica")
        if not user_data:
            return _login_html_response(
                request,
                error="Credenziali non valide, utente disattivato o accesso negato per Clinica/Smart.",
                status_code=401,
            )
        token = user_data.get("session_token")
        if not token:
            return _login_html_response(request, error="Errore interno: sessione non creata.", status_code=500)
        return login_redirect_response(token, "/smart/")

    app_type = "anagrafica" if nxt == "anagrafica" else "clinica"
    user_data = _auth_manager().login_user(username.strip(), password, app_type=app_type)
    if not user_data:
        return _login_html_response(
            request,
            error="Credenziali non valide, utente disattivato o accesso negato per l’app scelta.",
            status_code=401,
        )
    token = user_data.get("session_token")
    if not token:
        return _login_html_response(request, error="Errore interno: sessione non creata.", status_code=500)
    if app_type == "anagrafica":
        base = (Config.ANAGRAFICA_APP_URL or "").strip() or "http://127.0.0.1:8502"
    else:
        base = (Config.CLINICA_APP_URL or "").strip() or "http://127.0.0.1:8501"
    # Variante senza passaggio token: solo redirect alla login Streamlit (stesso DB, ma login manuale in app)
    if app_type == "clinica" and os.getenv("GATE_CLINICA_STREAMLIT_LOGIN_ONLY", "").lower() in (
        "1",
        "true",
        "yes",
    ):
        target = base.rstrip("/")
    else:
        target = _redirect_url_with_session(base, token)

    # Se Streamlit non è ancora in ascolto, evita redirect a pagina morta/lenta:
    # pagina di attesa che fa polling e poi reindirizza.
    if not _streamlit_app_ready(app_type):
        label = "Anagrafica" if app_type == "anagrafica" else "Clinica"
        return HTMLResponse(
            _waiting_redirect_html(label, target, app_type),
            status_code=200,
            headers=_HTML_NO_CACHE,
        )
    return RedirectResponse(url=target, status_code=303)
