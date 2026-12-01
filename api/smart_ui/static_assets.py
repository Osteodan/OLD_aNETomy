# -*- coding: utf-8 -*-
"""Asset statici Smart (font Opificio, loghi partner)."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(prefix="/smart/static", tags=["smart-static"])

_ROOT = Path(__file__).resolve().parents[2]  # .../aNETomy


def partner_logo_path() -> Path | None:
    # Preferisci i due loghi separati (evita la strip compressa con gap nullo).
    if partner_logo_side_path("left") and partner_logo_side_path("right"):
        return partner_logo_side_path("left")
    for name in ("Loghi_partner_strip.png", "Loghi_partner.png", "Loghi_partner_new.png"):
        p = _ROOT / name
        if p.is_file():
            return p
    return None


def partner_logo_side_path(side: str) -> Path | None:
    """Loghi partner separati (sinistra / destra) per layout affiancato al testo."""
    names = {
        "left": ("Loghi_partner_left.png",),
        "right": ("Loghi_partner_right.png",),
    }.get(side, ())
    for name in names:
        p = _ROOT / name
        if p.is_file():
            return p
    return None


def font_path(filename: str) -> Path | None:
    safe = Path(filename).name
    if not safe.lower().endswith((".woff2", ".woff", ".ttf", ".otf")):
        return None
    if not safe.lower().startswith("opificio"):
        return None
    candidates = (
        _ROOT / "static" / "fonts" / safe,
        _ROOT / "api" / "smart_ui" / "static" / "fonts" / safe,
    )
    for p in candidates:
        if p.is_file():
            return p
    # Alias: Opificio-Bold.woff2 → Opificio.woff2 se manca il bold dedicato
    if safe.lower() == "opificio-bold.woff2":
        for p in (
            _ROOT / "static" / "fonts" / "Opificio.woff2",
            _ROOT / "static" / "fonts" / "opificio.woff2",
        ):
            if p.is_file():
                return p
    return None


@router.get("/loghi-partner.png")
def smart_loghi_partner():
    p = partner_logo_path()
    if not p:
        raise HTTPException(status_code=404, detail="Loghi partner non trovati")
    return FileResponse(p, media_type="image/png")


@router.get("/loghi-partner-left.png")
def smart_loghi_partner_left():
    # Mai fare fallback alla strip (loghi attaccati nel PNG).
    p = partner_logo_side_path("left")
    if not p:
        raise HTTPException(status_code=404, detail="Logo partner sinistro non trovato")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/loghi-partner-right.png")
def smart_loghi_partner_right():
    p = partner_logo_side_path("right")
    if not p:
        raise HTTPException(status_code=404, detail="Logo partner destro non trovato")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/fonts/{filename}")
def smart_font(filename: str):
    p = font_path(filename)
    if not p:
        raise HTTPException(status_code=404, detail="Font non trovato")
    suffix = p.suffix.lower()
    media = {
        ".woff2": "font/woff2",
        ".woff": "font/woff",
        ".ttf": "font/ttf",
        ".otf": "font/otf",
    }.get(suffix, "application/octet-stream")
    return FileResponse(p, media_type=media)


def js_path(filename: str) -> Path | None:
    """Serve solo JS noti sotto api/smart_ui/static/js (no path traversal)."""
    safe = Path(filename).name
    if not safe.lower().endswith(".js"):
        return None
    allowed = {"dictation_toolbar.js"}
    if safe not in allowed:
        return None
    p = Path(__file__).resolve().parent / "static" / "js" / safe
    return p if p.is_file() else None


@router.get("/js/{filename}")
def smart_js(filename: str):
    p = js_path(filename)
    if not p:
        raise HTTPException(status_code=404, detail="Script non trovato")
    return FileResponse(
        p,
        media_type="application/javascript; charset=utf-8",
        # Short cache: toolbar JS is iterated often; templates also pass ?v=.
        headers={"Cache-Control": "public, max-age=60"},
    )
