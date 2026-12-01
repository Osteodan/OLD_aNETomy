# -*- coding: utf-8 -*-
"""
Branding PDF Report Iter / Report Dettagliato (Clinica).

Riusa il contratto Smart in ``application.smart.soap_pdf``:
- header: logo professionista/studio centrato (in story);
- footer: ``Stampato: dd/mm/yyyy HH:MM`` a sx + logo aNETomy a dx.

Nessun dump tecnico di footer studio / «Documento generato con…» in piè di pagina.

Layout compatto (meta seduta, info paziente, stato clinico): helper condivisi
per Report Dettagliato e Report Iter — griglia orizzontale, meno stack verticale.

UX lettura p1 (Dettagliato): gerarchia tipografica narrativa, quadro in 3 punti,
fattori dual-column; titoli sezione sobri anche su Report Iter.
"""
from __future__ import annotations

import html
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

# Margini allineati a Smart SOAP (logo in story, footer compatto).
REPORT_LEFT_MARGIN_CM = 1.5
REPORT_RIGHT_MARGIN_CM = 1.5
REPORT_TOP_MARGIN_CM = 1.5
REPORT_BOTTOM_MARGIN_CM = 2.2

# Larghezza utile tipica A4 (21 cm) con margini laterali branding.
REPORT_CONTENT_WIDTH_CM = 21.0 - REPORT_LEFT_MARGIN_CM - REPORT_RIGHT_MARGIN_CM  # 18.0


def fix_mojibake_utf8(text: Any) -> str:
    """
    Ripara testo UTF-8 letto come Latin-1/cp1252 (es. «Difficoltà» → «DifficoltÃ»).

    Applica round-trip encode→decode finché migliora; se la stringa è già Unicode
    corretto o non è mojibake, la lascia invariata. Usare su ogni testo clinico
    prima di ``html.escape`` / Paragraph ReportLab.
    """
    if text is None:
        return ""
    s = str(text)
    if not s:
        return ""
    # Marker tipici di UTF-8 mis-decoded (Ã / Â / sequenze «â€…»)
    if "Ã" not in s and "Â" not in s and "â" not in s:
        return s
    fixed = s
    for _ in range(4):
        nxt = None
        for enc in ("latin-1", "cp1252"):
            try:
                nxt = fixed.encode(enc).decode("utf-8")
                break
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
        if nxt is None or nxt == fixed:
            break
        fixed = nxt
    return fixed


# Stenografia ricorrente in lead/HPI/quadro → prosa italiana completa (corpus-general).
_REPORT_STENO_FIXES: Sequence[tuple] = (
    (
        r"(?i)\bdifficolt[aà]\s+a\s+calzini\b",
        "difficoltà a mettersi i calzini",
    ),
    (
        r"(?i)\bdifficolt[aà]\s+calzini\b",
        "difficoltà a mettersi i calzini",
    ),
    (
        r"(?i)\bdifficolt[aà]\s+ad?\s+calzarsi\s+i\s+calzini\b",
        "difficoltà a mettersi i calzini",
    ),
    (
        r"(?i)\bautonomia\s+calzini\b",
        "autonomia nell'indossare i calzini",
    ),
    (
        r"(?i)\baccavallamento\s+gamba\b",
        "accavallamento della gamba",
    ),
    (
        r"(?i)\brip\.?\s*blocco\s+lombare\b",
        "ripresa del blocco lombare",
    ),
)


def normalize_report_italian_prose(text: Any) -> str:
    """
    Espande stenografia tipica del report (lead/HPI/quadro) in frasi italiane complete.

    Non inventa fatti clinici: solo completa complementi evidenti (es. «a calzini»
    → «a mettersi i calzini»). Idempotente su testo già corretto.
    """
    import re

    t = str(text or "")
    if not t.strip():
        return ""
    for pat, repl in _REPORT_STENO_FIXES:
        t = re.sub(pat, repl, t)
    # Lead telegrafico «X; Y e Z» senza verbo → lascia se già narrativo («Viene per…»)
    # Ripara «Ripresa blocco lombare; difficoltà …» → frase con verbo
    t2 = re.sub(
        r"(?i)^Ripresa\s+(?:del\s+)?blocco\s+lombare;\s*"
        r"(difficolt[aà]\s+a\s+mettersi\s+i\s+calzini)\s+e\s+"
        r"(girarsi\s+nel\s+letto)\s*$",
        r"Ripresa del blocco lombare, con \1 e a \2.",
        t.strip(),
    )
    if t2 != t.strip():
        t = t2
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        t = normalize_clinical_italian_orthography(t)
    except Exception:
        pass
    return t


def pdf_plain(text: Any) -> str:
    """Testo clinico normalizzato (anti-mojibake + prosa completa) per PDF."""
    return normalize_report_italian_prose(fix_mojibake_utf8(text))


def pdf_escape(text: Any, *, br: bool = False) -> str:
    """
    Escape HTML per ReportLab Paragraph, con anti-mojibake UTF-8 e prosa completa.

    ``br=True`` converte newline in ``<br/>`` (prosa multi-riga).
    """
    t = html.escape(pdf_plain(text))
    return t.replace("\n", "<br/>") if br else t


def scale_col_widths_cm(
    widths_cm: Sequence[float],
    *,
    total_width_cm: float = REPORT_CONTENT_WIDTH_CM,
) -> List[float]:
    """Riscala proporzionalmente le colWidths alla larghezza utile (anti colonna stretta)."""
    raw = [max(0.1, float(w)) for w in (widths_cm or [1.0])]
    s = sum(raw) or 1.0
    target = float(total_width_cm)
    return [w / s * target for w in raw]


def _hex_color(value: str, fallback: str = "#1f2937"):
    from reportlab.lib import colors

    raw = (value or "").strip()
    if not raw.startswith("#"):
        raw = f"#{raw}" if raw else fallback
    try:
        return colors.HexColor(raw)
    except Exception:
        return colors.HexColor(fallback)


def _css_hex(color_obj: Any, fallback: str = "#1f2937") -> str:
    """ReportLab Color.hexval() → '#rrggbb' per markup Paragraph."""
    try:
        hv = color_obj.hexval()  # '0xrrggbb'
        if isinstance(hv, str) and hv.startswith("0x") and len(hv) >= 8:
            return f"#{hv[2:]}"
    except Exception:
        pass
    return fallback


def build_meta_seduta_row(
    *,
    data: str,
    paziente: str,
    operatore: str,
    style: Any,
    total_width_cm: float = REPORT_CONTENT_WIDTH_CM,
) -> Any:
    """Meta seduta su una riga: Data | Paziente | Operatore."""
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Table, TableStyle

    def _cell(label: str, value: str) -> Paragraph:
        return Paragraph(
            f"<b>{pdf_escape(label)}:</b> {pdf_escape(str(value or '—'))}",
            style,
        )

    w = float(total_width_cm) / 3.0
    table = Table(
        [[_cell("Data", data), _cell("Paziente", paziente), _cell("Operatore", operatore)]],
        colWidths=[w * 1.05 * cm, w * 1.15 * cm, w * 0.80 * cm],
    )
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]
        )
    )
    return table


def build_paziente_info_grid(
    rows: Sequence[Sequence[str]],
    *,
    style: Any,
    color_primary: Any = None,
    color_text_dark: Any = None,
    color_bg_light: Any = None,
    color_border: Any = None,
    cols_per_row: int = 3,
    total_width_cm: float = REPORT_CONTENT_WIDTH_CM,
) -> Any:
    """
    Griglia compatta label|valore (2–3 campi per riga).

    ``rows``: sequenza di ``[label, value]`` (come le vecchie tabelle 2-col).
    """
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Table, TableStyle

    primary = color_primary or _hex_color("#2563eb")
    text_dark = color_text_dark or _hex_color("#1f2937")
    bg = color_bg_light or _hex_color("#f9fafb")
    border = color_border or _hex_color("#e5e7eb")
    n = max(2, min(int(cols_per_row or 3), 4))
    pairs = [(str(r[0]), str(r[1] if len(r) > 1 else "")) for r in rows if r]

    primary_css = _css_hex(primary, "#2563eb")
    text_css = _css_hex(text_dark, "#1f2937")

    def _cell(label: str, value: str) -> Paragraph:
        return Paragraph(
            f"<font color='{primary_css}'><b>{pdf_escape(label)}</b></font><br/>"
            f"<font color='{text_css}'>{pdf_escape(value)}</font>",
            style,
        )

    grid: List[List[Any]] = []
    for i in range(0, len(pairs), n):
        chunk = pairs[i : i + n]
        cells = [_cell(lab, val) for lab, val in chunk]
        while len(cells) < n:
            cells.append(Paragraph("", style))
        grid.append(cells)

    if not grid:
        grid = [[Paragraph("—", style)] * n]

    col_w = float(total_width_cm) / float(n) * cm
    table = Table(grid, colWidths=[col_w] * n)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("GRID", (0, 0), (-1, -1), 0.5, border),
                ("BOX", (0, 0), (-1, -1), 0.5, border),
            ]
        )
    )
    return table


def make_report_narrative_styles(
    parent_styles: Any = None,
    *,
    color_primary: Any = None,
    color_text_dark: Any = None,
    color_text_light: Any = None,
) -> Dict[str, Any]:
    """
    Gerarchia tipografica per sezioni narrative (Report Dettagliato / Iter).

    - ``section``: titoli numerati più sobri (meno blu/gap)
    - ``micro_label``: sottotitoli campo (Sintomi, APR, …) discreti
    - ``lead_sintomi``: motivo/lead più evidente
    - ``hpi_body``: prosa HPI compatta
    - ``apr_bullet``: bullet APR stretti
    - ``body`` / ``compact``: corpo generico
    """
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    base = parent_styles or getSampleStyleSheet()
    primary = color_primary or _hex_color("#2563eb")
    text_dark = color_text_dark or _hex_color("#1f2937")
    text_light = color_text_light or _hex_color("#6b7280")
    # Blu attenuato per titoli sezione (meno «blu grande»)
    section_blue = _hex_color("#3b82f6")

    normal = base["Normal"] if hasattr(base, "__getitem__") else base
    heading2 = base["Heading2"] if hasattr(base, "__getitem__") else base

    return {
        "section": ParagraphStyle(
            "ClinicaReportSectionQuiet",
            parent=heading2,
            fontSize=11,
            textColor=section_blue,
            spaceAfter=3,
            spaceBefore=6,
            fontName="Helvetica-Bold",
            leading=13,
            keepWithNext=1,
        ),
        "micro_label": ParagraphStyle(
            "ClinicaReportMicroLabel",
            parent=normal,
            fontSize=8,
            textColor=text_light,
            spaceAfter=1,
            spaceBefore=3,
            fontName="Helvetica-Bold",
            leading=10,
            keepWithNext=1,
        ),
        "lead_sintomi": ParagraphStyle(
            "ClinicaReportLeadSintomi",
            parent=normal,
            fontSize=10.5,
            textColor=text_dark,
            spaceAfter=3,
            spaceBefore=0,
            fontName="Helvetica-Bold",
            leading=13,
            wordWrap="LTR",
        ),
        "hpi_body": ParagraphStyle(
            "ClinicaReportHpiBody",
            parent=normal,
            fontSize=8.5,
            textColor=text_dark,
            spaceAfter=2,
            spaceBefore=0,
            fontName="Helvetica",
            leading=11,
            wordWrap="LTR",
        ),
        "apr_bullet": ParagraphStyle(
            "ClinicaReportAprBullet",
            parent=normal,
            fontSize=8,
            textColor=text_dark,
            spaceAfter=0,
            spaceBefore=0,
            fontName="Helvetica",
            leading=10,
            leftIndent=8,
            wordWrap="LTR",
        ),
        "body": ParagraphStyle(
            "ClinicaReportNarrBody",
            parent=normal,
            fontSize=9,
            textColor=text_dark,
            spaceAfter=2,
            spaceBefore=0,
            fontName="Helvetica",
            leading=11.5,
            wordWrap="LTR",
        ),
        "compact": ParagraphStyle(
            "ClinicaReportNarrCompact",
            parent=normal,
            fontSize=8.5,
            textColor=text_dark,
            spaceAfter=1,
            spaceBefore=0,
            fontName="Helvetica",
            leading=11,
            wordWrap="LTR",
        ),
        "color_primary": primary,
        "color_text_dark": text_dark,
        "color_text_light": text_light,
    }


def split_sintomi_lead_hpi(descrizione: str) -> tuple:
    """Prima frase/paragrafo = lead motivo; resto = prosa HPI."""
    import re

    raw = str(descrizione or "").strip()
    if not raw:
        return "", ""
    # Preferisci split su doppio a capo (canone lead + decorso)
    parts = re.split(r"\n\s*\n+", raw, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    # Altrimenti: prima frase = lead
    m = re.match(r"^(.+?[.!?])(\s+|$)([\s\S]*)$", raw)
    if m and m.group(3).strip():
        return m.group(1).strip(), m.group(3).strip()
    return raw, ""


_DOMAIN_PATTERNS: Sequence[tuple] = (
    ("lombare", r"\blomb(?:are|algia|ari)\b|\brachide\s+lomb"),
    ("cervicale", r"\bcervic(?:ale|algia|ali)\b|\bcollo\b"),
    ("ginocchio", r"\bginocchi[oi]\b|\bgonalg"),
    ("spalla", r"\bspall[ae]\b"),
    ("mascella", r"\bmascell|\bmasticaz|\bATM\b|\bbrux"),
    ("piede", r"\bpiede\b|\balluce\b|\bcapsulit"),
    ("anca", r"\banca\b|\bcox"),
    ("caviglia", r"\bcavigli"),
    ("gomito", r"\bgomit"),
    ("polso", r"\bpolso\b|\bscafoide"),
    ("torace", r"\btorac|\bcostal"),
)


def extract_domini_sintomatici(text: str, *, max_n: int = 5) -> List[str]:
    """Domini anatomici attestati nel testo (ordine di prima menzione)."""
    import re

    low = str(text or "").lower()
    found: List[tuple] = []
    for label, pat in _DOMAIN_PATTERNS:
        m = re.search(pat, low, flags=re.IGNORECASE)
        if m:
            found.append((m.start(), label.capitalize()))
    found.sort(key=lambda x: x[0])
    out: List[str] = []
    seen = set()
    for _, lab in found:
        if lab.lower() not in seen:
            seen.add(lab.lower())
            out.append(lab)
        if len(out) >= max_n:
            break
    return out


def bullets_from_storia_clinica(storia: str) -> List[str]:
    """Spezza APR/storia in bullet atomici (una riga = un fatto)."""
    import re

    raw = str(storia or "").strip()
    if not raw:
        return []
    lines: List[str] = []
    for chunk in re.split(r"[\n\r]+", raw):
        c = chunk.strip().lstrip("•-–—*· ").strip()
        if not c:
            continue
        # Ulteriore split su starter tipici se mashup su una riga
        parts = re.split(
            r"(?=\b(?:Intervento|Frattura|Trauma|Lesione|Distacco|Terapia|"
            r"RM|RX|Ematoma|PSA|Un incidente|Intorno ai)\b)",
            c,
        )
        for p in parts:
            p = p.strip(" ;,.")
            if p and len(p) > 2:
                lines.append(p)
    # Dedup preservando ordine
    seen = set()
    out: List[str] = []
    for b in lines:
        key = b.lower()
        if key not in seen:
            seen.add(key)
            out.append(b)
    return out


def build_quadro_tre_punti(
    *,
    motivo: str,
    domini: str,
    priorita: str,
    style: Any,
    color_primary: Any = None,
    color_text_dark: Any = None,
    color_bg_light: Any = None,
    color_border: Any = None,
    total_width_cm: float = REPORT_CONTENT_WIDTH_CM,
) -> Any:
    """
    Riga «quadro in 3 punti» per scansione rapida: Motivo · Domini · Priorità.

    Non ripete i chip VAS/PHS: solo sintesi semantica prima della prosa lunga.
    """
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Table, TableStyle

    primary = color_primary or _hex_color("#2563eb")
    text_dark = color_text_dark or _hex_color("#1f2937")
    bg = color_bg_light or _hex_color("#f3f4f6")
    border = color_border or _hex_color("#e5e7eb")
    primary_css = _css_hex(primary, "#2563eb")
    text_css = _css_hex(text_dark, "#1f2937")

    def _cell(label: str, value: str) -> Paragraph:
        v = pdf_escape(str(value or "—").strip() or "—")
        return Paragraph(
            f"<font color='{primary_css}' size='7'><b>{pdf_escape(label)}</b></font><br/>"
            f"<font color='{text_css}' size='8'>{v}</font>",
            style,
        )

    cells = [
        _cell("Motivo", motivo),
        _cell("Domini", domini),
        _cell("Priorità", priorita),
    ]
    w = float(total_width_cm) / 3.0
    # Motivo un po' più largo
    table = Table(
        [cells],
        colWidths=[w * 1.25 * cm, w * 0.95 * cm, w * 0.80 * cm],
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("BOX", (0, 0), (-1, -1), 0.6, border),
                ("LINEAFTER", (0, 0), (0, 0), 0.4, border),
                ("LINEAFTER", (1, 0), (1, 0), 0.4, border),
            ]
        )
    )
    return table


def build_fattori_dual_column(
    *,
    aggravanti: str,
    allevianti: str,
    label_style: Any,
    body_style: Any,
    color_bg_light: Any = None,
    color_border: Any = None,
    total_width_cm: float = REPORT_CONTENT_WIDTH_CM,
) -> Any:
    """
    Fattori aggravanti | allevianti come due card separate.

    Header colorati distinti, fill leggero, bordo proprio e gap tra colonne
    (non una sola griglia con sola LINEAFTER).
    """
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Table, TableStyle

    border = color_border or _hex_color("#e5e7eb")
    # Palette distinta: aggravanti (ambra/rosso soft) vs allevianti (verde soft)
    agg_header_bg = _hex_color("#fff7ed")  # orange-50
    agg_body_bg = _hex_color("#fffbeb")  # amber-50
    agg_border = _hex_color("#fdba74")  # orange-300
    agg_title = _hex_color("#9a3412")  # orange-800
    all_header_bg = _hex_color("#f0fdf4")  # green-50
    all_body_bg = _hex_color("#ecfdf5")  # emerald-50
    all_border = _hex_color("#86efac")  # green-300
    all_title = _hex_color("#166534")  # green-800
    # fallback se chiamante passa bg generico (non usato come unico fill)
    _ = color_bg_light

    gap_cm = 0.35
    card_w = (float(total_width_cm) - gap_cm) / 2.0

    def _card(
        title: str,
        text: str,
        *,
        header_bg: Any,
        body_bg: Any,
        card_border: Any,
        title_color: Any,
    ) -> Any:
        title_css = _css_hex(title_color, "#1f2937")
        body = pdf_escape(str(text or "").strip() or "—", br=True)
        inner = Table(
            [
                [
                    Paragraph(
                        f"<font color='{title_css}'><b>{pdf_escape(title)}</b></font>",
                        label_style,
                    )
                ],
                [Paragraph(body, body_style)],
            ],
            colWidths=[card_w * cm],
        )
        inner.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, 0), header_bg),
                    ("BACKGROUND", (0, 1), (0, 1), body_bg),
                    ("BOX", (0, 0), (-1, -1), 0.8, card_border),
                    ("LINEBELOW", (0, 0), (0, 0), 0.5, card_border),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (0, 0), 4),
                    ("BOTTOMPADDING", (0, 0), (0, 0), 3),
                    ("TOPPADDING", (0, 1), (0, 1), 4),
                    ("BOTTOMPADDING", (0, 1), (0, 1), 5),
                ]
            )
        )
        return inner

    left = _card(
        "Aggravanti",
        aggravanti,
        header_bg=agg_header_bg,
        body_bg=agg_body_bg,
        card_border=agg_border,
        title_color=agg_title,
    )
    right = _card(
        "Allevianti",
        allevianti,
        header_bg=all_header_bg,
        body_bg=all_body_bg,
        card_border=all_border,
        title_color=all_title,
    )
    # Colonna gap vuota tra le due card
    outer = Table(
        [[left, "", right]],
        colWidths=[card_w * cm, gap_cm * cm, card_w * cm],
    )
    outer.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return outer


def append_apr_bullets(story: List[Any], bullets: Sequence[str], style: Any) -> None:
    """Aggiunge bullet APR stretti (• testo)."""
    from reportlab.platypus import Paragraph

    for b in bullets:
        t = pdf_plain(b).strip()
        if not t:
            continue
        story.append(Paragraph(f"• {pdf_escape(t)}", style))


def build_stato_clinico_chips(
    metrics: Sequence[Mapping[str, Any]],
    *,
    style: Any,
    color_bg_light: Any = None,
    color_border: Any = None,
    total_width_cm: float = REPORT_CONTENT_WIDTH_CM,
) -> Any:
    """
    Metriche cliniche affiancate (chip): es. VAS | Priorità | PHS.

    Ogni elemento: ``{"label": str, "value": str, "value_color": optional #hex}``.
    Il valore può già contenere markup ReportLab (font/b) se ``raw_html=True``.
    """
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Table, TableStyle

    bg = color_bg_light or _hex_color("#f9fafb")
    border = color_border or _hex_color("#e5e7eb")
    items = [m for m in metrics if isinstance(m, Mapping) and m.get("label")]
    if not items:
        items = [{"label": "—", "value": "—"}]

    cells: List[Any] = []
    for m in items:
        label = pdf_escape(str(m.get("label") or ""))
        raw = bool(m.get("raw_html"))
        val = str(m.get("value") or "—")
        if not raw:
            val = pdf_escape(val)
            vc = (m.get("value_color") or "").strip()
            if vc:
                if not vc.startswith("#"):
                    vc = f"#{vc}"
                val = f"<font color='{vc}'><b>{val}</b></font>"
            else:
                val = f"<b>{val}</b>"
        else:
            val = pdf_plain(val)
        cells.append(Paragraph(f"<b>{label}</b><br/>{val}", style))

    n = len(cells)
    col_w = float(total_width_cm) / float(n)
    # Priorità spesso più lunga: se 3 chip, allarga il centro
    if n == 3:
        widths = [col_w * 0.75 * cm, col_w * 1.45 * cm, col_w * 0.80 * cm]
    else:
        widths = [col_w * cm] * n

    table = Table([cells], colWidths=widths)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("GRID", (0, 0), (-1, -1), 0.5, border),
                ("BOX", (0, 0), (-1, -1), 0.5, border),
            ]
        )
    )
    return table


def resolve_professionista_for_pdf(
    *,
    logo_personalizzato: Optional[str] = None,
    user_row: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Dizionario minimo per ``_append_studio_logo_header`` / ``_resolve_studio_logo_path``."""
    out: Dict[str, Any] = {}
    raw = logo_personalizzato
    if raw is None and isinstance(user_row, Mapping):
        raw = (
            user_row.get("logo_personalizzato")
            or user_row.get("logo_path")
            or user_row.get("logo_studio")
        )
    if raw:
        out["logo_personalizzato"] = str(raw).strip()
    return out


def append_studio_logo_header(
    story: List[Any],
    professionista: Optional[Mapping[str, Any]],
) -> None:
    from application.smart.soap_pdf import _append_studio_logo_header

    _append_studio_logo_header(story, professionista)


def make_report_footer_callback(
    *,
    data_stampa: Optional[str] = None,
) -> Callable:
    """Footer ogni pagina: Stampato + logo aNETomy (contratto Smart)."""
    from application.smart.soap_pdf import (
        _make_anetomy_footer_callback,
        _smart_pdf_footer_callback,
    )

    if data_stampa and str(data_stampa).strip():
        return _make_anetomy_footer_callback(data_stampa=str(data_stampa).strip())
    return _smart_pdf_footer_callback()


def apply_report_branding(
    doc: Any,
    story: List[Any],
    professionista: Optional[Mapping[str, Any]] = None,
    *,
    data_stampa: Optional[str] = None,
) -> Callable:
    """
    Applica header (story) + footer (canvas) e li registra su ``doc``.

    Ritorna il callback footer (utile per ``doc.build(..., onFirstPage=..., onLaterPages=...)``).
    """
    append_studio_logo_header(story, professionista)
    footer_cb = make_report_footer_callback(data_stampa=data_stampa)
    doc.onFirstPage = footer_cb
    doc.onLaterPages = footer_cb
    return footer_cb


def build_branded_sample_pdf(
    *,
    title: str = "REPORT DI PROVA",
    subtitle: str = "Layout branding Clinica",
    professionista: Optional[Mapping[str, Any]] = None,
    data_stampa: Optional[str] = None,
) -> bytes:
    """PDF minimo con branding allineato (per test / smoke)."""
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=REPORT_LEFT_MARGIN_CM * cm,
        rightMargin=REPORT_RIGHT_MARGIN_CM * cm,
        topMargin=REPORT_TOP_MARGIN_CM * cm,
        bottomMargin=REPORT_BOTTOM_MARGIN_CM * cm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ClinicaReportTitle",
        parent=styles["Heading1"],
        fontSize=16,
        spaceAfter=6,
    )
    body = ParagraphStyle(
        "ClinicaReportBody",
        parent=styles["Normal"],
        fontSize=10,
        leading=13,
    )
    story: List[Any] = []
    footer_cb = apply_report_branding(
        doc, story, professionista, data_stampa=data_stampa
    )
    story.append(Paragraph(title, title_style))
    story.append(Paragraph(subtitle, body))
    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("Sezione 1. Contenuto clinico di esempio.", body))
    doc.build(story, onFirstPage=footer_cb, onLaterPages=footer_cb)
    return buf.getvalue()
