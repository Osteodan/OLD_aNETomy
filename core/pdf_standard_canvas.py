"""
Callback ReportLab uniformi per documenti scaricabili:
- Testata: logo utente (centrato), linea separatrice
- Piè: righe opzionali a sinistra (footer_report o Dr. Nome), linea, a destra data/ora stampa + logo aNETomy
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import Image as RLImage

ANETOMY_LOGO_PATHS = (
    "logo_anetomy_W.png",
    "ui/logo_anetomy_W.png",
)


def load_anetomy_logo_flowable(
    width: float = 1.2 * cm,
    height: float = 0.6 * cm,
) -> Optional[RLImage]:
    for path in ANETOMY_LOGO_PATHS:
        if path and os.path.exists(path):
            try:
                return RLImage(path, width=width, height=height)
            except Exception:
                continue
    return None


def load_user_logo_flowable(
    path: Optional[str],
    max_height: float = 1.5 * cm,
    max_width: float = 3 * cm,
) -> Tuple[Optional[RLImage], float, float]:
    """Carica logo professionista con proporzioni corrette (come copia consensi)."""
    if not path or not str(path).strip() or not os.path.exists(path):
        return None, 0.0, 0.0
    try:
        from reportlab.lib.utils import ImageReader

        img_reader = ImageReader(path)
        iw, ih = img_reader.getSize()
        if not iw or not ih:
            return None, 0.0, 0.0
        scale = min(1.0, max_height / ih, max_width / iw)
        w, h = iw * scale, ih * scale
        return RLImage(path, width=w, height=h), w, h
    except Exception:
        return None, 0.0, 0.0


def footer_left_lines_from_user_data(user_data: Optional[Dict[str, Any]]) -> List[str]:
    if not user_data:
        return []
    fr = (user_data.get("footer_report") or "").strip()
    if fr:
        lines = [ln.strip() for ln in fr.split("\n") if ln.strip()]
    else:
        nome = (user_data.get("nome") or "").strip()
        cognome = (user_data.get("cognome") or "").strip()
        nc = f"{nome} {cognome}".strip()
        if nc:
            lines = [f"Dr. {nc}"]
        else:
            un = (user_data.get("username") or "").strip()
            lines = [f"Dr. {un}"] if un else []
    struttura = (user_data.get("struttura") or "").strip()
    if struttura and not any(struttura in ln for ln in lines):
        lines.append(struttura)
    return lines


def make_standard_pdf_canvas_callback(
    *,
    left_margin_cm: float = 2.0,
    right_margin_cm: float = 2.0,
    branding_user_data: Optional[Dict[str, Any]] = None,
    y_footer_line_cm: float = 3.5,
) -> Callable[[Any, Any], None]:
    """
    Restituisce callback per doc.onFirstPage / onLaterPages.
    branding_user_data: logo_personalizzato, footer_report, nome, cognome, username
    """
    lm = left_margin_cm * cm
    rm = right_margin_cm * cm
    y_foot = y_footer_line_cm * cm

    logo_path = None
    if branding_user_data:
        logo_path = (branding_user_data.get("logo_personalizzato") or "").strip() or None
    logo_u, lw, lh = load_user_logo_flowable(logo_path)
    logo_a = load_anetomy_logo_flowable()
    footer_left = footer_left_lines_from_user_data(branding_user_data)

    def _cb(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        pw, ph = A4[0], A4[1]

        y_line_header = None
        if logo_u and lw and lh:
            try:
                x_c = (pw - lw) / 2
                y_top = ph - 1 * cm - lh
                logo_u.drawOn(canvas, x_c, y_top)
                y_line_header = y_top - 0.5 * cm
            except Exception:
                pass
        if y_line_header is None:
            y_line_header = ph - 2 * cm
        canvas.setStrokeColor(colors.black)
        canvas.setLineWidth(0.5)
        canvas.line(lm, y_line_header, pw - rm, y_line_header)

        canvas.line(lm, y_foot, pw - rm, y_foot)

        y_footer_start = y_foot - 0.8 * cm
        footer_font_size = 9
        canvas.setFillColor(colors.HexColor("#1f2937"))
        for i, line in enumerate(footer_left):
            y_pos = y_footer_start - (i * 0.4 * cm)
            canvas.setFont("Helvetica-Bold" if i == 0 else "Helvetica", footer_font_size)
            canvas.drawString(lm, y_pos, line)

        stamp = datetime.now().strftime("%d/%m/%Y %H:%M")
        canvas.setFont("Helvetica-Oblique", 8)
        canvas.setFillColor(colors.HexColor("#6b7280"))
        logo_w = 1.2 * cm
        logo_h = 0.6 * cm
        bottom_y = 1.5 * cm - 0.3 * cm
        text_w = canvas.stringWidth(stamp, "Helvetica-Oblique", 8)
        if logo_a:
            try:
                x_text = pw - rm - text_w - logo_w - 0.2 * cm
                y_text = bottom_y + (logo_h / 2) - 0.1 * cm
                canvas.drawString(x_text, y_text, stamp)
                logo_a.drawOn(canvas, x_text + text_w + 0.2 * cm, bottom_y)
            except Exception:
                x_text = pw - rm - text_w
                canvas.drawString(x_text, bottom_y, stamp)
        else:
            x_text = pw - rm - text_w
            canvas.drawString(x_text, bottom_y, stamp)

        canvas.restoreState()

    return _cb


def suggested_top_margin_cm(has_user_logo: bool) -> float:
    return 3.5 if has_user_logo else 2.0


def suggested_bottom_margin_cm(
    *,
    y_footer_line_cm: float = 3.5,
    footer_lines: int = 0,
) -> float:
    """
    Margine inferiore del flusso Platypus: deve restare *sopra* la linea footer
    disegnata sul canvas (default 3.5 cm), altrimenti il testo si sovrappone.
    """
    # Gap di sicurezza tra ultimo contenuto e linea separatrice del footer.
    base = float(y_footer_line_cm) + 0.85
    # Footer molto lunghi non riducono lo spazio contenuto (stanno sotto la linea),
    # ma aumentiamo leggermente il gap se ci sono molte righe di branding.
    extra = 0.15 * max(0, int(footer_lines) - 4)
    return max(4.2, base + extra)
