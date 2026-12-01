# -*- coding: utf-8 -*-
"""
Mappa corporea per Cartella SHAPE: estrae sedi da SOAP e disegna
marker grafici sulle viste anteriore / posteriore.
"""

from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# Coordinate normalizzate (0–1) sul ritaglio singola figura.
# Vista ANT: paziente di fronte → DX paziente a sinistra immagine.
# Vista POST: paziente di spalle → DX paziente a destra immagine.
# Senza lateralità (cen) → sempre linea mediana (x=0.50).

# region_id, laterality (dx|sx|bil|cen), label, vas 0–10 | None
RegionHit = Tuple[str, str, str, Optional[float]]

# Fallback mediana (dopo trim / centro di massa)
_MIDLINE_X = 0.50


@dataclass(frozen=True)
class RegionDef:
    id: str
    label: str
    views: Tuple[str, ...]  # "ant", "post"
    # centro (x,y) per lato: cen / dx / sx — coordinate nella rispettiva vista
    ant: Dict[str, Tuple[float, float]]
    post: Dict[str, Tuple[float, float]]
    radius: float = 0.055
    patterns: Tuple[str, ...] = ()


_REGIONS: Tuple[RegionDef, ...] = (
    # Segmenti colonna: solo vista posteriore (la colonna non si marca sull'anteriore).
    RegionDef(
        id="cervicale",
        label="Cervicale",
        views=("post",),
        ant={"cen": (0.50, 0.14), "dx": (0.42, 0.15), "sx": (0.58, 0.15)},
        post={"cen": (0.50, 0.13), "dx": (0.58, 0.14), "sx": (0.42, 0.14)},
        radius=0.048,
        patterns=(r"cervical", r"\bcollo\b", r"\bnuca\b", r"\bc\d\b"),
    ),
    RegionDef(
        id="trapezio",
        label="Trapezio / spalla",
        views=("ant", "post"),
        ant={"cen": (0.50, 0.20), "dx": (0.34, 0.20), "sx": (0.66, 0.20)},
        post={"cen": (0.50, 0.19), "dx": (0.66, 0.19), "sx": (0.34, 0.19)},
        radius=0.052,
        patterns=(r"trapez", r"spalla", r"scapola", r"clavicol"),
    ),
    RegionDef(
        id="dorsale",
        label="Dorsale",
        views=("post",),
        ant={"cen": (0.50, 0.30)},
        post={"cen": (0.50, 0.28), "dx": (0.58, 0.28), "sx": (0.42, 0.28)},
        radius=0.055,
        patterns=(r"dorsal", r"toracic", r"\bt\d\b", r"interscapol"),
    ),
    RegionDef(
        id="lombare",
        label="Lombare",
        views=("post",),
        ant={"cen": (0.50, 0.42), "dx": (0.44, 0.42), "sx": (0.56, 0.42)},
        post={"cen": (0.50, 0.40), "dx": (0.57, 0.40), "sx": (0.43, 0.40)},
        radius=0.06,
        patterns=(
            r"lombar",
            r"lombalgia",
            r"paravertebr",
            r"\bl[1-5]\b",
            r"mal di schiena",
            r"\bschiena\b",
        ),
    ),
    RegionDef(
        id="sacro_gluteo",
        label="Sacro / gluteo",
        views=("post",),
        ant={"cen": (0.50, 0.50)},
        post={"cen": (0.50, 0.50), "dx": (0.60, 0.52), "sx": (0.40, 0.52)},
        radius=0.055,
        patterns=(r"sacroiliac", r"\bsacro\b", r"glute", r"piriform"),
    ),
    RegionDef(
        id="anca",
        label="Anca",
        views=("ant", "post"),
        ant={"cen": (0.50, 0.52), "dx": (0.38, 0.52), "sx": (0.62, 0.52)},
        post={"cen": (0.50, 0.54), "dx": (0.62, 0.54), "sx": (0.38, 0.54)},
        radius=0.05,
        patterns=(r"\banca\b", r"trocanter", r"coxalgia", r"coxartro"),
    ),
    RegionDef(
        id="ginocchio",
        label="Ginocchio",
        views=("ant", "post"),
        ant={"cen": (0.50, 0.70), "dx": (0.40, 0.70), "sx": (0.60, 0.70)},
        post={"cen": (0.50, 0.70), "dx": (0.60, 0.70), "sx": (0.40, 0.70)},
        radius=0.048,
        patterns=(r"ginocchi", r"rotule", r"rotula"),
    ),
    RegionDef(
        id="caviglia",
        label="Caviglia / piede",
        views=("ant", "post"),
        ant={"cen": (0.50, 0.90), "dx": (0.42, 0.90), "sx": (0.58, 0.90)},
        post={"cen": (0.50, 0.90), "dx": (0.58, 0.90), "sx": (0.42, 0.90)},
        radius=0.045,
        patterns=(r"cavigli", r"\bpiede\b", r"tallone", r"achille"),
    ),
    RegionDef(
        id="gomito",
        label="Gomito",
        views=("ant",),
        ant={"cen": (0.50, 0.36), "dx": (0.22, 0.38), "sx": (0.78, 0.38)},
        post={"cen": (0.50, 0.36), "dx": (0.78, 0.38), "sx": (0.22, 0.38)},
        radius=0.04,
        patterns=(r"gomito", r"gomiti"),
    ),
    RegionDef(
        id="polso",
        label="Polso / mano",
        views=("ant",),
        ant={"cen": (0.50, 0.48), "dx": (0.14, 0.50), "sx": (0.86, 0.50)},
        post={"cen": (0.50, 0.48), "dx": (0.86, 0.50), "sx": (0.14, 0.50)},
        radius=0.038,
        patterns=(r"\bpolso\b", r"\bpolsi\b", r"\bmano\b"),
    ),
    RegionDef(
        id="atm",
        label="ATM / cranio",
        views=("ant",),
        ant={"cen": (0.50, 0.07), "dx": (0.40, 0.08), "sx": (0.60, 0.08)},
        post={"cen": (0.50, 0.07)},
        radius=0.04,
        patterns=(r"\batm\b", r"mandibol", r"temporomandib", r"temporo-?mandib"),
    ),
)

_REGION_BY_ID = {r.id: r for r in _REGIONS}


def _rx_search(pattern: str, text: str) -> Optional[re.Match[str]]:
    try:
        return re.search(pattern, text or "", re.I)
    except re.error:
        return None


def _as_dict(blob: Any) -> Dict[str, Any]:
    if isinstance(blob, dict):
        return blob
    if isinstance(blob, str) and blob.strip():
        try:
            import json

            d = json.loads(blob)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}
    return {}


def _norm_lat(raw: str) -> str:
    t = (raw or "").strip().lower()
    if not t:
        return "cen"
    if t in ("bil", "bilaterale", "bilateral", "entrambi", "dx/sx", "sx/dx"):
        return "bil"
    if any(x in t for x in ("sinistr", " sx", "sx ", " sn", "sn ", "left")) or t in (
        "sx",
        "sn",
        "s",
    ):
        return "sx"
    if any(x in t for x in ("destr", " dx", "dx ", "right")) or t in ("dx", "d"):
        return "dx"
    return "cen"


def _lat_from_text(text: str) -> str:
    t = (text or "").lower()
    has_sx = bool(re.search(r"\b(?:sinistr\w*|sx|sn)\b", t))
    has_dx = bool(re.search(r"\b(?:destr\w*|dx)\b", t))
    if has_sx and has_dx:
        return "bil"
    if has_sx:
        return "sx"
    if has_dx:
        return "dx"
    if re.search(r"\bbilater\w*\b", t):
        return "bil"
    return "cen"


def extract_vas_score(soap: Optional[Dict[str, Any]] = None) -> Optional[float]:
    """Estrae VAS/NRS 0–10 da SOAP (campi strutturati o testo)."""
    soap = soap if isinstance(soap, dict) else {}
    sub = _as_dict(soap.get("subjective"))
    ass = _as_dict(soap.get("assessment"))
    obj = _as_dict(soap.get("objective") or soap.get("obiettivo"))

    def _to_vas(val: Any) -> Optional[float]:
        if val in (None, "", []):
            return None
        try:
            f = float(str(val).replace(",", ".").strip())
        except (TypeError, ValueError):
            return None
        if 0 <= f <= 10:
            return f
        if 0 <= f <= 100:
            return round(f / 10.0, 1)
        return None

    for src in (sub, ass, obj):
        for key in (
            "vas",
            "vas_dolore",
            "scala_vas",
            "nrs",
            "intensita_dolore",
            "dolore_vas",
            "pain_vas",
        ):
            v = _to_vas(src.get(key))
            if v is not None:
                return v
    # PHS/VAH a volte usati come proxy 0–10
    for key in ("vah", "phs", "vas_attuale"):
        v = _to_vas(ass.get(key) if key != "vas_attuale" else sub.get(key))
        if v is not None:
            return v

    blob = " ".join(
        str(x)
        for x in (
            sub.get("descrizione_sintomi"),
            sub.get("storia_clinica"),
            ass.get("priorita_clinica"),
        )
        if x
    )
    m = re.search(
        r"\b(?:vas|nrs|scala\s*dolore|intensit[aà]\s*dolore)\s*[=:]?\s*(\d{1,2}(?:[.,]\d)?)",
        blob,
        re.I,
    )
    if m:
        return _to_vas(m.group(1))
    return None


def vas_to_rgb(vas: Optional[float]) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    """
    Scala cromatica VAS 0–10: verde → giallo → arancio → rosso.
    Ritorna (fill, ring).
    """
    if vas is None:
        # neutro (blu navy) se VAS assente
        return (37, 99, 235), (29, 78, 216)
    t = max(0.0, min(10.0, float(vas))) / 10.0
    # 0=verde, 0.35=giallo, 0.65=arancio, 1=rosso
    stops = [
        (0.0, (34, 197, 94)),
        (0.35, (250, 204, 21)),
        (0.65, (249, 115, 22)),
        (1.0, (220, 38, 38)),
    ]
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t <= t1 or i == len(stops) - 2:
            u = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            u = max(0.0, min(1.0, u))
            rgb = tuple(int(c0[j] + (c1[j] - c0[j]) * u) for j in range(3))
            ring = tuple(max(0, int(c * 0.85)) for c in rgb)
            return rgb, ring  # type: ignore[return-value]
    return stops[-1][1], stops[-1][1]


def extract_body_hits(
    soap: Optional[Dict[str, Any]] = None,
    cartella_ofi: Optional[Dict[str, Any]] = None,
) -> List[RegionHit]:
    """
    Ritorna lista (region_id, laterality, label, vas) deduplicata.
    Fonte: disfunzioni_somatiche, testi SOAP, cartella_ofi arto_*.
    """
    soap = soap if isinstance(soap, dict) else {}
    ofi = cartella_ofi if isinstance(cartella_ofi, dict) else {}
    obj = _as_dict(soap.get("objective") or soap.get("obiettivo"))
    sub = _as_dict(soap.get("subjective"))
    ass = _as_dict(soap.get("assessment"))
    vas_global = extract_vas_score(soap)

    blobs: List[str] = []
    hits: List[RegionHit] = []
    seen: Set[Tuple[str, str]] = set()

    def _add(region_id: str, lat: str, label: str = "", vas: Optional[float] = None) -> None:
        lat = _norm_lat(lat)
        if lat == "bil":
            _add(region_id, "dx", label, vas)
            _add(region_id, "sx", label, vas)
            return
        key = (region_id, lat)
        if key in seen:
            return
        if region_id not in _REGION_BY_ID:
            return
        seen.add(key)
        lab = label or _REGION_BY_ID[region_id].label
        hits.append((region_id, lat, lab, vas if vas is not None else vas_global))

    # 1) Disfunzioni somatiche strutturate
    for d in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(d, dict):
            continue
        chunk = " ".join(
            str(d.get(k) or "")
            for k in (
                "nodo_specifico",
                "nodo",
                "regione",
                "regione_anatomica",
                "modulo",
                "descrizione",
                "nota",
            )
        )
        # Solo lateralità strutturata (campo dedicato): niente inferenza dal testo libero.
        lat = _norm_lat(str(d.get("lateralita") or d.get("lato") or ""))
        for reg in _REGIONS:
            if any(_rx_search(p, chunk) for p in reg.patterns):
                _add(reg.id, lat, reg.label, vas_global)

    # 2) Testi liberi
    for val in (
        sub.get("descrizione_sintomi"),
        sub.get("storia_clinica"),
        obj.get("limitazioni_funzionali"),
        obj.get("osservazioni_esame"),
        ofi.get("arto_note"),
        ofi.get("diagnosi_valutazione"),
        ofi.get("contesto_clinico"),
    ):
        if isinstance(val, list):
            blobs.extend(str(x) for x in val if x)
        elif val:
            blobs.append(str(val))
    for p in ass.get("problemi_clinici") or []:
        if isinstance(p, dict):
            blobs.append(str(p.get("descrizione") or p.get("problema") or ""))
        elif p:
            blobs.append(str(p))

    corpus = "\n".join(blobs)
    # checkbox SHAPE: usate solo se c'è un'unica sede (evita SX su tutte le regioni)
    ofi_lat = "cen"
    _dx = str(ofi.get("arto_dx") or "").strip().lower() in (
        "1",
        "true",
        "si",
        "sì",
        "x",
        "yes",
    )
    _sx = str(ofi.get("arto_sx") or "").strip().lower() in (
        "1",
        "true",
        "si",
        "sì",
        "x",
        "yes",
    )
    if _dx and _sx:
        ofi_lat = "bil"
    elif _dx:
        ofi_lat = "dx"
    elif _sx:
        ofi_lat = "sx"

    # Testo libero: solo sede anatomica; lateralità solo da checkbox arto / campi strutturati.
    pending: List[Tuple[str, str, str]] = []
    for reg in _REGIONS:
        if not any(_rx_search(p, corpus) for p in reg.patterns):
            continue
        pending.append((reg.id, "cen", reg.label))

    if len(pending) == 1 and ofi_lat != "cen":
        pending = [(pending[0][0], ofi_lat, pending[0][2])]
    for rid, lat, lab in pending:
        _add(rid, lat, lab, vas_global)

    if not hits and ofi_lat != "cen":
        _add("lombare", ofi_lat, "Lombare", vas_global)

    return hits


def _figure_bbox(gray: Any, *, pad: int = 6) -> Optional[Tuple[int, int, int, int]]:
    w, h = gray.size
    px = gray.load()
    min_x, min_y, max_x, max_y = w, h, 0, 0
    found = False
    step = max(1, min(w, h) // 220)
    for y in range(0, h, step):
        for x in range(0, w, step):
            if px[x, y] < 245:
                found = True
                if x < min_x:
                    min_x = x
                if y < min_y:
                    min_y = y
                if x > max_x:
                    max_x = x
                if y > max_y:
                    max_y = y
    if not found:
        return None
    min_x = max(0, min_x - pad)
    min_y = max(0, min_y - pad)
    max_x = min(w, max_x + pad)
    max_y = min(h, max_y + pad)
    if max_x - min_x < w * 0.35 or max_y - min_y < h * 0.35:
        return None
    return min_x, min_y, max_x, max_y


def _spine_midline_x(gray: Any) -> float:
    """
    Stima la linea mediana anatomica (colonna) come centro di massa
    dei pixel scuri nella fascia centrale verticale (tronco).
    Le braccia allargano il bbox: x=0.50 del ritaglio non è sempre la spina.
    """
    try:
        w, h = gray.size
        px = gray.load()
        y0, y1 = int(h * 0.18), int(h * 0.72)
        step = max(1, min(w, h) // 180)
        acc = 0.0
        weight = 0.0
        for y in range(y0, y1, step):
            for x in range(0, w, step):
                v = px[x, y]
                if v >= 245:
                    continue
                # più scuro → più peso (muscolatura/ombra del tronco)
                wgt = float(255 - v)
                acc += x * wgt
                weight += wgt
        if weight <= 0:
            return _MIDLINE_X
        mx = acc / weight
        # clamp: resta nella metà centrale dell'immagine
        return max(0.42, min(0.58, mx / max(1, w - 1)))
    except Exception:
        return _MIDLINE_X


def _trim_figure(im: Any, pad: int = 6) -> Tuple[Any, float]:
    """Ritaglia al bounding-box della figura; ritorna (immagine, midline_x)."""
    try:
        gray = im.convert("L")
        box = _figure_bbox(gray, pad=pad)
        if not box:
            return im, _spine_midline_x(gray)
        cropped = im.crop(box)
        return cropped, _spine_midline_x(cropped.convert("L"))
    except Exception:
        return im, _MIDLINE_X


def _crop_views(im: Any) -> Dict[str, Tuple[Any, float]]:
    """Ritaglia ant/post e stima midline anatomica per vista."""
    w, h = im.size
    third = w // 3
    pad = int(third * 0.02)
    ant_im, ant_mid = _trim_figure(im.crop((pad, 0, third - pad, h)))
    post_im, post_mid = _trim_figure(im.crop((third + pad, 0, 2 * third - pad, h)))
    return {"ant": (ant_im, ant_mid), "post": (post_im, post_mid)}


def _draw_soft_marker(
    draw: Any,
    cx: float,
    cy: float,
    r: float,
    *,
    fill_rgba: Tuple[int, int, int, int],
    ring_rgb: Tuple[int, int, int],
) -> None:
    """Alone + anello + nucleo bianco (colore = intensità VAS)."""
    for i, alpha in ((2.6, 95), (1.8, 160), (1.25, 210)):
        rr = r * i
        draw.ellipse(
            (cx - rr, cy - rr, cx + rr, cy + rr),
            fill=(fill_rgba[0], fill_rgba[1], fill_rgba[2], alpha),
        )
    outer = r * 1.08
    draw.ellipse(
        (cx - outer, cy - outer, cx + outer, cy + outer),
        outline=(15, 23, 42, 255),
        width=max(3, int(r * 0.22)),
    )
    draw.ellipse(
        (cx - r, cy - r, cx + r, cy + r),
        outline=ring_rgb + (255,),
        width=max(3, int(r * 0.28)),
    )
    cr = r * 0.45
    draw.ellipse(
        (cx - cr, cy - cr, cx + cr, cy + cr),
        fill=(255, 255, 255, 245),
        outline=(15, 23, 42, 255),
        width=max(2, int(r * 0.12)),
    )
    pr = max(2.0, r * 0.18)
    draw.ellipse(
        (cx - pr, cy - pr, cx + pr, cy + pr),
        fill=(ring_rgb[0], ring_rgb[1], ring_rgb[2], 255),
    )


def _draw_vas_scale(
    draw: Any,
    *,
    x: int,
    y: int,
    w: int,
    h: int,
    vas: Optional[float],
    font_small: Any,
    font_tiny: Any,
) -> None:
    """Barra verticale scala VAS 0–10 (verde→rosso) + cursore valore."""
    draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255), outline=(100, 116, 139, 255))
    draw.text((x, y - 18), "VAS", fill=(10, 61, 107, 255), font=font_small)
    inner_x = x + 8
    inner_w = max(10, w - 28)
    inner_y = y + 10
    inner_h = h - 28
    steps = 40
    for i in range(steps):
        # alto = VAS 10 (rosso), basso = 0 (verde)
        t = 1.0 - (i + 0.5) / steps
        rgb, _ = vas_to_rgb(t * 10.0)
        y0 = inner_y + int(i * inner_h / steps)
        y1 = inner_y + int((i + 1) * inner_h / steps)
        draw.rectangle((inner_x, y0, inner_x + inner_w, y1), fill=rgb + (255,))
    draw.rectangle(
        (inner_x, inner_y, inner_x + inner_w, inner_y + inner_h),
        outline=(15, 23, 42, 255),
        width=1,
    )
    draw.text((inner_x + inner_w + 3, inner_y - 2), "10", fill=(15, 23, 42, 255), font=font_tiny)
    draw.text(
        (inner_x + inner_w + 3, inner_y + inner_h - 10),
        "0",
        fill=(15, 23, 42, 255),
        font=font_tiny,
    )
    if vas is not None:
        t = max(0.0, min(10.0, float(vas))) / 10.0
        cy = inner_y + int((1.0 - t) * inner_h)
        draw.polygon(
            [
                (inner_x - 5, cy),
                (inner_x + 2, cy - 5),
                (inner_x + 2, cy + 5),
            ],
            fill=(15, 23, 42, 255),
        )
        draw.text(
            (x, y + h - 14),
            f"VAS {vas:g}",
            fill=(15, 23, 42, 255),
            font=font_tiny,
        )
    else:
        draw.text((x, y + h - 14), "VAS n/d", fill=(100, 116, 139, 255), font=font_tiny)


def render_marked_body_map(
    *,
    hits: Sequence[RegionHit],
    source_path: Optional[str] = None,
    vas: Optional[float] = None,
    width_px: int = 1180,
    height_px: int = 640,
) -> Optional[bytes]:
    """
    Genera PNG (bytes) con due pannelli Ant/Post, marker VAS e scala colori.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None

    path = source_path or os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "CORPO_UMANO.jpg")
    )
    if not path or not os.path.isfile(path):
        alt = "CORPO_UMANO.jpg"
        if os.path.isfile(alt):
            path = alt
        else:
            return None

    try:
        base = Image.open(path).convert("RGBA")
    except Exception:
        return None

    # normalizza hit legacy (3-tuple) → 4-tuple
    norm_hits: List[RegionHit] = []
    for h in hits:
        if len(h) >= 4:
            norm_hits.append((h[0], h[1], h[2], h[3]))  # type: ignore[misc]
        else:
            norm_hits.append((h[0], h[1], h[2], vas))  # type: ignore[misc]

    if vas is None:
        for h in norm_hits:
            if h[3] is not None:
                vas = h[3]
                break

    views = _crop_views(base)
    out = Image.new("RGBA", (width_px, height_px), (248, 250, 252, 255))
    draw = ImageDraw.Draw(out, "RGBA")

    panel_gap = 14
    scale_w = 72
    header_h = 36
    footer_h = 36
    usable_w = width_px - panel_gap * 3 - scale_w
    panel_w = usable_w // 2
    panel_h = height_px - header_h - footer_h - 16
    panels = {
        "ant": (panel_gap, header_h + 8),
        "post": (panel_gap * 2 + panel_w, header_h + 8),
    }
    scale_x = panel_gap * 2 + panel_w * 2 + 8

    try:
        font_title = ImageFont.truetype("arial.ttf", 18)
        font_small = ImageFont.truetype("arial.ttf", 12)
        font_tiny = ImageFont.truetype("arial.ttf", 11)
    except Exception:
        font_title = ImageFont.load_default()
        font_small = font_title
        font_tiny = font_title

    draw.text((panel_gap, 10), "Vista anteriore", fill=(10, 61, 107, 255), font=font_title)
    draw.text(
        (panels["post"][0], 10),
        "Vista posteriore",
        fill=(10, 61, 107, 255),
        font=font_title,
    )

    # placed[view] = (fig, bx, by, nw, nh, midline_x)
    placed: Dict[str, Tuple[Any, int, int, int, int, float]] = {}
    midlines: Dict[str, float] = {}
    for key, (px, py) in panels.items():
        fig, mid_x = views[key]
        midlines[key] = mid_x
        fw, fh = fig.size
        scale = min(panel_w / fw, panel_h / fh)
        nw, nh = int(fw * scale), int(fh * scale)
        try:
            _resample = Image.Resampling.LANCZOS
        except AttributeError:
            _resample = Image.LANCZOS  # type: ignore[attr-defined]
        fig_r = fig.resize((nw, nh), _resample)
        card = Image.new("RGBA", (panel_w, panel_h), (255, 255, 255, 255))
        cd = ImageDraw.Draw(card)
        try:
            cd.rounded_rectangle(
                (0, 0, panel_w - 1, panel_h - 1),
                radius=14,
                outline=(148, 163, 184, 255),
                width=2,
                fill=(255, 255, 255, 255),
            )
        except Exception:
            cd.rectangle(
                (0, 0, panel_w - 1, panel_h - 1),
                outline=(148, 163, 184, 255),
                width=2,
                fill=(255, 255, 255, 255),
            )
        ox = (panel_w - nw) // 2
        oy = (panel_h - nh) // 2
        card.paste(fig_r, (ox, oy), fig_r if fig_r.mode == "RGBA" else None)
        out.paste(card, (px, py), card)
        placed[key] = (fig_r, px + ox, py + oy, nw, nh, mid_x)

    _draw_vas_scale(
        draw,
        x=scale_x,
        y=header_h + 8,
        w=scale_w - 8,
        h=panel_h,
        vas=vas,
        font_small=font_small,
        font_tiny=font_tiny,
    )

    overlay = Image.new("RGBA", out.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay, "RGBA")

    legend_parts: List[str] = []
    for rid, lat, label, hit_vas in norm_hits:
        reg = _REGION_BY_ID.get(rid)
        if not reg:
            continue
        fill_c, ring_c = vas_to_rgb(hit_vas if hit_vas is not None else vas)
        fill_rgba = (fill_c[0], fill_c[1], fill_c[2], 215)
        lat_key = lat if lat in ("dx", "sx", "cen") else "cen"
        side_txt = {"dx": "DX", "sx": "SX", "cen": ""}.get(lat_key, "")
        vas_txt = f" VAS {hit_vas:g}" if hit_vas is not None else ""
        legend_parts.append(
            f"● {label}" + (f" {side_txt}" if side_txt else "") + vas_txt
        )

        for view in reg.views:
            if view not in placed:
                continue
            coords = reg.ant if view == "ant" else reg.post
            _, bx, by, nw, nh, mid_x = placed[view]
            if lat_key == "cen":
                # senza lateralità → mediana anatomica (colonna), non il centro del bbox
                y = (coords.get("cen") or (mid_x, 0.5))[1]
                xy = (mid_x, y)
            else:
                xy = coords.get(lat_key) or coords.get("cen")
            if not xy:
                continue
            cx = bx + xy[0] * nw
            cy = by + xy[1] * nh
            r = max(11.0, reg.radius * min(nw, nh) * 1.08)
            _draw_soft_marker(odraw, cx, cy, r, fill_rgba=fill_rgba, ring_rgb=ring_c)
            tag = (side_txt or label[:3]).upper()
            tx, ty = cx + r * 0.75, cy - r * 1.05
            for ddx, ddy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1)):
                odraw.text((tx + ddx, ty + ddy), tag, fill=(0, 0, 0, 255), font=font_tiny)
            odraw.text((tx, ty), tag, fill=(255, 255, 255, 255), font=font_tiny)

    out = Image.alpha_composite(out, overlay)
    draw = ImageDraw.Draw(out, "RGBA")

    legend = "Sedi (colore = VAS): " + (
        " · ".join(legend_parts) if legend_parts else "nessuna sede strutturata"
    )
    draw.text(
        (panel_gap, height_px - footer_h + 6),
        legend[:160],
        fill=(51, 65, 85, 255),
        font=font_small,
    )
    draw.text(
        (panel_gap, height_px - 16),
        "Scala VAS 0–10: verde (lieve) → giallo → arancio → rosso (severo)",
        fill=(100, 116, 139, 255),
        font=font_tiny,
    )

    buf = io.BytesIO()
    out.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def body_map_flowable_for_soap(
    soap: Optional[Dict[str, Any]],
    cartella_ofi: Optional[Dict[str, Any]] = None,
    *,
    width_cm: float = 16.5,
    height_cm: float = 9.2,
) -> Tuple[Optional[Any], List[RegionHit]]:
    """Restituisce (ReportLab Image flowable | None, hits)."""
    hits = extract_body_hits(soap, cartella_ofi)
    vas = extract_vas_score(soap)
    png = render_marked_body_map(hits=hits, vas=vas)
    if not png:
        return None, hits
    try:
        from reportlab.lib.units import cm
        from reportlab.platypus import Image as RLImage

        bio = io.BytesIO(png)
        img = RLImage(bio, width=width_cm * cm, height=height_cm * cm)
        img.hAlign = "CENTER"
        return img, hits
    except Exception:
        return None, hits
