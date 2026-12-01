# -*- coding: utf-8 -*-
"""
PDF «Cartella SHAPE» — evoluzione unica di tre modalità:

1. Scheda SportHealth (brand, SI PRESCRIVE, test/esami/arto, centri)
2. Facsimile OFI Lazio (obiettivi, follow-up, firma, completezza cartella)
3. Standard aNETomy (sintesi SOAP + indicazioni operative da Piano P)

Principio: niente doppioni — un solo blocco per concetto clinico.
"""

from __future__ import annotations

import html
import os
import re
from datetime import datetime
from io import BytesIO
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from core.pdf_keep import append_kept_chapter, ensure_keep_with_next, keep_chapter_start
from core.prescrizione_fisioterapica import (
    compone_indicazioni_per_terapista,
    normalizza_voci_prescrizione,
    numero_sedute_globale_da_voci,
)
from core.shape_body_map import (
    body_map_flowable_for_soap,
    extract_body_hits,
    extract_vas_score,
)
from core.sporthealth_centro import (
    etiketta_terapia_facsimile,
    load_config_sporthealth,
    logo_sporthealth_path,
    match_terapia_selezionata,
)

CARTELLA_ANETOMY_NOME = "Cartella SHAPE"
CARTELLA_ANETOMY_SOTTOTITOLO = (
    "SportHealth × aNETomy × OFI — Assessment · Plan · Evolution"
)
CARTELLA_ANETOMY_FILENAME_PREFIX = "Cartella_SHAPE"

# Set unico campi (senza doppioni). Legacy letti solo come fallback in lettura.
CARTELLA_OFI_KEYS: Tuple[str, ...] = (
    "iscrizione_ordine",
    "diagnosi_valutazione",
    "contesto_clinico",
    "medico_referente",
    "data_inizio_trattamento",
    "data_fine_trattamento",
    "obiettivi",
    "indicazioni_strategie",
    "test_movimento",
    "esami_consigliati",
    "arto_note",
    "arto_dx",
    "arto_sx",
    "diario",
    "valutazione_finale",
    # legacy (solo fallback lettura)
    "patologie_associate",
    "diagnosi_medica",
    "valutazione_fisioterapica",
    "anamnesi",
    "mmg_riferimento",
    "esiti_strategie",
    "indicazioni_osservazioni",
    "documentazione_esaminata",
)

_NAVY = colors.HexColor("#0a3d6b")
_BLUE = colors.HexColor("#1a5f9e")
_LINE = colors.HexColor("#1e3a5f")
_SOFT = colors.HexColor("#f0f6fb")
_RULE = colors.HexColor("#94a3b8")
# ASCII: Helvetica non ha i glyph ☑/☐ → in stampa risultavano tutti vuoti.
_OK = "[X]"
_NO = "[ ]"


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


def _norm_text(text: Any) -> str:
    return " ".join(str(text or "").replace("\r", "\n").split())


def _lista_str(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        if "," in raw and "\n" not in raw:
            return [p.strip() for p in raw.split(",") if p.strip()]
        return [ln.strip() for ln in raw.splitlines() if ln.strip()]
    return []


def cartella_ofi_from_plan(plan: Any) -> Dict[str, str]:
    src = _as_dict((_as_dict(plan) or {}).get("cartella_ofi"))
    out: Dict[str, str] = {}
    for k in CARTELLA_OFI_KEYS:
        v = src.get(k)
        if isinstance(v, list):
            out[k] = ", ".join(str(x).strip() for x in v if str(x).strip())
        elif v is None:
            out[k] = ""
        else:
            out[k] = str(v).strip()
    return out


def _branding_from_db(db_manager: Any, user_id: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not db_manager or not user_id:
        return out
    try:
        with db_manager.get_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT logo_personalizzato, nome, cognome, username, struttura, "
                    "titolo_professionale, ordine_professionale, numero_iscrizione_ordine "
                    "FROM utenti WHERE id = ?",
                    (user_id,),
                )
                row = cur.fetchone()
                if not row:
                    return out
                out["logo_personalizzato"] = row[0]
                out["nome"] = row[1]
                out["cognome"] = row[2]
                out["username"] = row[3]
                out["struttura"] = row[4]
                out["titolo_professionale"] = row[5]
                out["ordine_professionale"] = row[6]
                out["numero_iscrizione_ordine"] = row[7]
            except Exception:
                cur.execute(
                    "SELECT logo_personalizzato, nome, cognome, username, struttura "
                    "FROM utenti WHERE id = ?",
                    (user_id,),
                )
                row = cur.fetchone()
                if not row:
                    return out
                out["logo_personalizzato"] = row[0]
                out["nome"] = row[1]
                out["cognome"] = row[2]
                out["username"] = row[3]
                out["struttura"] = row[4]
    except Exception:
        return out
    return out


def _sintesi_clinica_blocks(soap: Dict[str, Any]) -> List[Dict[str, str]]:
    """Sintesi aNETomy (usata anche dai test)."""
    sub = _as_dict(soap.get("subjective"))
    obj = _as_dict(soap.get("objective") or soap.get("obiettivo"))
    ass = _as_dict(soap.get("assessment"))
    blocks: List[Dict[str, str]] = []
    sint = _norm_text(sub.get("descrizione_sintomi") or sub.get("storia_clinica"))
    if sint:
        blocks.append({"titolo": "Quadro riferito", "testo": sint})
    lim = _norm_text(obj.get("limitazioni_funzionali"))
    if lim:
        blocks.append({"titolo": "Limitazioni funzionali", "testo": lim})
    oss = _lista_str(obj.get("osservazioni_esame"))
    if oss:
        blocks.append(
            {"titolo": "Note d'esame", "testo": " · ".join(_norm_text(x) for x in oss)}
        )
    problemi = ass.get("problemi_clinici") or []
    attuali = []
    if isinstance(problemi, list):
        for p in problemi:
            if not isinstance(p, dict):
                continue
            desc = _norm_text(p.get("descrizione") or p.get("problema") or "")
            if desc:
                attuali.append(desc)
    if attuali:
        blocks.append({"titolo": "Problemi clinici", "testo": " · ".join(attuali)})
    priorita = str(ass.get("priorita_clinica") or "").strip()
    phs = ass.get("vah") or ass.get("phs")
    bits = []
    if priorita:
        bits.append(f"Priorità: {priorita}")
    if phs not in (None, "", []):
        bits.append(f"PHS/VAH: {phs}")
    if bits:
        blocks.append({"titolo": "Carico clinico", "testo": " · ".join(bits)})
    return blocks


def _first_nonempty(*vals: str) -> str:
    for v in vals:
        if (v or "").strip():
            return (v or "").strip()
    return ""


def _auto_diagnosi_valutazione(
    soap: Dict[str, Any],
    ofi: Dict[str, str],
    codici_icd: Optional[List[Any]] = None,
) -> str:
    """Un solo blocco: diagnosi/valutazione (SportHealth + OFI; senza codici clinici)."""
    _ = codici_icd  # compat API; non in nota interna Prescrizione
    manual = _first_nonempty(
        ofi.get("diagnosi_valutazione") or "",
        ofi.get("diagnosi_medica") or "",
        ofi.get("valutazione_fisioterapica") or "",
    )
    if manual:
        return manual
    parts: List[str] = []
    for blk in _sintesi_clinica_blocks(soap):
        if blk["titolo"] in ("Problemi clinici", "Limitazioni funzionali", "Carico clinico"):
            parts.append(f"{blk['titolo']}: {blk['testo']}")
    return "\n".join(parts)


def _auto_contesto_clinico(soap: Dict[str, Any], ofi: Dict[str, str]) -> str:
    """Un solo blocco: anamnesi / patologie / quadro (niente doppioni con diagnosi)."""
    manual = _first_nonempty(
        ofi.get("contesto_clinico") or "",
        ofi.get("patologie_associate") or "",
        ofi.get("anamnesi") or "",
    )
    if manual:
        return manual
    parts: List[str] = []
    for blk in _sintesi_clinica_blocks(soap):
        if blk["titolo"] in ("Quadro riferito", "Note d'esame"):
            parts.append(f"{blk['titolo']}: {blk['testo']}")
    sub = _as_dict(soap.get("subjective"))
    for key in ("storia_clinica", "anamnesi", "patologie_associate"):
        t = _norm_text(sub.get(key))
        if t and t not in " ".join(parts):
            parts.append(t)
    return "\n".join(parts)


def _auto_indicazioni(
    plan: Dict[str, Any],
    ofi: Dict[str, str],
    *,
    include_proposte_ai: bool = False,
) -> str:
    """Un solo blocco: indicazioni aNETomy + strategie OFI (senza AI di default)."""
    manual = _first_nonempty(
        ofi.get("indicazioni_strategie") or "",
        ofi.get("esiti_strategie") or "",
        ofi.get("indicazioni_osservazioni") or "",
    )
    if manual:
        return manual
    return (
        compone_indicazioni_per_terapista(
            plan, include_proposte_ai=bool(include_proposte_ai)
        )
        or ""
    ).strip()


def _selected_terapie_map(
    voci: Sequence[Dict[str, Any]], catalogo: Sequence[str]
) -> Dict[str, Optional[int]]:
    """Mappa chiave catalogo normalizzata → numero sedute (se noto)."""
    selected: Dict[str, Optional[int]] = {}
    for v in voci:
        nome = str(v.get("nome") or "").strip()
        if not nome:
            continue
        matched = match_terapia_selezionata(nome, catalogo)
        if matched:
            key = _norm_key(matched)
            n = v.get("numero_sedute")
            try:
                n_int = int(n) if n not in (None, "", 0, "0") else None
            except (TypeError, ValueError):
                n_int = None
            # se duplicati, tieni il max sedute
            prev = selected.get(key)
            if prev is None or (n_int is not None and n_int > (prev or 0)):
                selected[key] = n_int
    return selected


def _selected_terapie_set(voci: Sequence[Dict[str, Any]], catalogo: Sequence[str]) -> Set[str]:
    return set(_selected_terapie_map(voci, catalogo).keys())


def _norm_key(s: str) -> str:
    return " ".join((s or "").strip().lower().replace("’", "'").split())


def _checkbox_line(
    label: str,
    checked: bool,
    style,
    *,
    sedute: Optional[int] = None,
) -> Paragraph:
    mark = _OK if checked else _NO
    extra = ""
    if checked and sedute:
        extra = f" — {int(sedute)} sed."
    return Paragraph(f"{mark} {html.escape(label)}{html.escape(extra)}", style)


def _section_text(title: str, text: str, h2, body, small, min_lines: int = 2) -> List[Any]:
    """Sottosezione: titolo tenuto col primo blocco di corpo (no titolo orfano)."""
    heading = Paragraph(html.escape(title), h2)
    bits: List[Any] = []
    t = (text or "").strip()
    if t:
        bits.append(Paragraph(html.escape(t).replace("\n", "<br/>"), body))
        bits.append(Spacer(1, 3))
        rem = max(0, min_lines - max(1, t.count("\n") + 1))
        for _ in range(rem):
            bits.append(Paragraph("_" * 92, small))
            bits.append(Spacer(1, 2))
    else:
        for _ in range(max(min_lines, 1)):
            bits.append(Paragraph("_" * 92, small))
            bits.append(Spacer(1, 2))
    bits.append(Spacer(1, 8))
    return keep_chapter_start(heading, *bits)


def _styles():
    """Tipografia ariosa: priorità leggibilità su densità (2–3 pagine OK)."""
    styles = getSampleStyleSheet()
    brand = ParagraphStyle(
        "ShBrand",
        parent=styles["Heading1"],
        fontSize=16,
        textColor=_NAVY,
        alignment=TA_CENTER,
        spaceAfter=3,
        leading=20,
        fontName="Helvetica-Bold",
    )
    sub = ParagraphStyle(
        "ShSub",
        parent=styles["Normal"],
        fontSize=9,
        textColor=_BLUE,
        alignment=TA_CENTER,
        spaceAfter=8,
        leading=12,
    )
    h2 = ensure_keep_with_next(
        ParagraphStyle(
            "ShH2",
            parent=styles["Heading2"],
            fontSize=11,
            textColor=_NAVY,
            spaceBefore=10,
            spaceAfter=5,
            leading=14,
            fontName="Helvetica-Bold",
        )
    )
    body = ParagraphStyle(
        "ShBody",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#1f2937"),
        leading=13,
        alignment=TA_LEFT,
        spaceAfter=2,
    )
    small = ParagraphStyle(
        "ShSmall",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.HexColor("#64748b"),
        leading=10,
    )
    chk = ParagraphStyle(
        "ShChk",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#1e293b"),
        leading=12,
    )
    meta = ParagraphStyle(
        "ShMeta",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#334155"),
        leading=12,
    )
    foot = ParagraphStyle(
        "ShFoot",
        parent=styles["Normal"],
        fontSize=7,
        textColor=_NAVY,
        leading=9,
        alignment=TA_CENTER,
    )
    return brand, sub, h2, body, small, chk, meta, foot


def _wrap_canvas_text(
    canvas: Any, text: str, x: float, y: float, max_w: float, font: str, size: float, leading: float
) -> float:
    """Disegna testo wrappato; ritorna y finale (sotto l'ultima riga)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    words = (text or "").split()
    if not words:
        return y
    lines: List[str] = []
    cur = ""
    for w in words:
        trial = (cur + " " + w).strip()
        if stringWidth(trial, font, size) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    canvas.setFont(font, size)
    yy = y
    for ln in lines:
        canvas.drawString(x, yy, ln)
        yy -= leading
    return yy


def make_shape_page_callback(
    *,
    logo_path: Optional[str],
    nome_centro: str,
    sottotitolo: str,
    centri: Sequence[Dict[str, Any]],
    left_margin_cm: float = 1.5,
    right_margin_cm: float = 1.5,
) -> Callable[[Any, Any], None]:
    """
    Intestazione: logo SportHealth (ogni pagina).
    Piè: «I NOSTRI CENTRI» + disclaimer (ogni pagina).
    """
    lm = left_margin_cm * cm
    rm = right_margin_cm * cm
    nome = (nome_centro or "SPORT HEALTH").upper()
    sotto = (sottotitolo or "CENTRI DI FISIOTERAPIA").upper()
    centri_list = [c for c in (centri or []) if isinstance(c, dict)]

    def _cb(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        pw, ph = A4[0], A4[1]

        # ----- Header: logo + brand -----
        y_line = ph - 1.1 * cm
        if logo_path and os.path.isfile(str(logo_path)):
            try:
                ir = ImageReader(str(logo_path))
                iw, ih = ir.getSize()
                max_w, max_h = 5.2 * cm, 1.55 * cm
                scale = min(max_w / float(iw), max_h / float(ih)) if iw and ih else 1.0
                dw, dh = iw * scale, ih * scale
                x_logo = (pw - dw) / 2
                y_logo = ph - 0.55 * cm - dh
                canvas.drawImage(
                    str(logo_path),
                    x_logo,
                    y_logo,
                    width=dw,
                    height=dh,
                    mask="auto",
                    preserveAspectRatio=True,
                )
                y_line = y_logo - 0.28 * cm
            except Exception:
                canvas.setFillColor(_NAVY)
                canvas.setFont("Helvetica-Bold", 14)
                canvas.drawCentredString(pw / 2, ph - 1.1 * cm, f"{nome}®")
                canvas.setFont("Helvetica", 8)
                canvas.setFillColor(_BLUE)
                canvas.drawCentredString(pw / 2, ph - 1.45 * cm, sotto)
                y_line = ph - 1.7 * cm
        else:
            canvas.setFillColor(_NAVY)
            canvas.setFont("Helvetica-Bold", 14)
            canvas.drawCentredString(pw / 2, ph - 1.1 * cm, f"{nome}®")
            canvas.setFont("Helvetica", 8)
            canvas.setFillColor(_BLUE)
            canvas.drawCentredString(pw / 2, ph - 1.45 * cm, sotto)
            y_line = ph - 1.7 * cm

        canvas.setStrokeColor(_LINE)
        canvas.setLineWidth(0.7)
        canvas.line(lm, y_line, pw - rm, y_line)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.setFont("Helvetica", 7)
        canvas.drawCentredString(
            pw / 2,
            y_line - 0.35 * cm,
            f"{CARTELLA_ANETOMY_NOME} · {CARTELLA_ANETOMY_SOTTOTITOLO}",
        )

        # ----- Footer compatto: I NOSTRI CENTRI -----
        usable_w = pw - lm - rm

        def _short(s: str, n: int = 48) -> str:
            t = " ".join((s or "").replace(" — ", ", ").replace(" - ", ", ").split())
            return t if len(t) <= n else (t[: n - 1] + "…")

        # Area totale ~3.5 cm (prima era ~5.5+)
        y_top_foot = 3.55 * cm
        canvas.setStrokeColor(_LINE)
        canvas.setLineWidth(0.5)
        canvas.line(lm, y_top_foot, pw - rm, y_top_foot)

        canvas.setFillColor(_NAVY)
        canvas.setFont("Helvetica-Bold", 6.5)
        canvas.drawString(lm, y_top_foot - 0.22 * cm, "I NOSTRI CENTRI")
        canvas.setFont("Helvetica", 5.5)
        canvas.setFillColor(colors.HexColor("#94a3b8"))
        canvas.drawRightString(pw - rm, y_top_foot - 0.22 * cm, f"p. {doc.page}")

        cols, rows = 4, 2
        grid_top = y_top_foot - 0.32 * cm
        grid_h = 2.35 * cm
        cell_w = usable_w / cols
        cell_h = grid_h / rows
        canvas.setStrokeColor(_RULE)
        canvas.setLineWidth(0.25)
        canvas.setFillColor(_SOFT)
        canvas.rect(lm, grid_top - grid_h, usable_w, grid_h, stroke=1, fill=1)
        for c in range(1, cols):
            x = lm + c * cell_w
            canvas.line(x, grid_top - grid_h, x, grid_top)
        canvas.line(lm, grid_top - cell_h, pw - rm, grid_top - cell_h)

        for i, centro in enumerate(centri_list[:8]):
            r = i // cols
            c = i % cols
            x0 = lm + c * cell_w + 0.08 * cm
            y0 = grid_top - r * cell_h - 0.18 * cm
            max_tw = cell_w - 0.16 * cm
            num = centro.get("numero") or (i + 1)
            ind = _short(str(centro.get("indirizzo") or ""), 44)
            tel = _short(str(centro.get("telefono") or ""), 36)
            em = _short(str(centro.get("email") or ""), 36)
            canvas.setFillColor(_NAVY)
            yy = _wrap_canvas_text(
                canvas,
                f"{num}. {ind}",
                x0,
                y0,
                max_tw,
                "Helvetica-Bold",
                4.6,
                5.2,
            )
            canvas.setFillColor(colors.HexColor("#475569"))
            contact = " · ".join(x for x in (tel, em) if x)
            if contact:
                _wrap_canvas_text(
                    canvas, contact, x0, yy - 0.3, max_tw, "Helvetica", 4.3, 5.0
                )

        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.setFont("Helvetica", 5.5)
        canvas.drawCentredString(
            pw / 2,
            0.28 * cm,
            f"{CARTELLA_ANETOMY_NOME} · SportHealth × aNETomy × OFI · campi vuoti compilabili a mano",
        )

        canvas.restoreState()

    return _cb


def genera_pdf_prescrizione(
    *,
    soap_data: Dict[str, Any],
    paziente_id: str,
    analisi_id: Any = None,
    data_documento: Optional[str] = None,
    branding_user_data: Optional[Dict[str, Any]] = None,
    db_manager: Any = None,
    user_id: Any = None,
    codici_icd: Optional[List[Any]] = None,
    anagrafica_paziente: Optional[Dict[str, Any]] = None,
    include_proposte_ai: bool = False,
) -> Optional[bytes]:
    """
    Cartella SHAPE condensata:

    Header canvas: logo SportHealth (ogni pagina)
    Footer canvas: I NOSTRI CENTRI + disclaimer (ogni pagina)
    Corpo: identificazione → inquadramento → SI PRESCRIVE → piano →
           approfondimenti → follow-up → firma

    Default ``include_proposte_ai=False`` (niente proposte AI non validate).
    """
    try:
        cfg = load_config_sporthealth(db_manager)
        soap = dict(soap_data) if isinstance(soap_data, dict) else {}
        plan = _as_dict(soap.get("plan"))
        ofi = cartella_ofi_from_plan(plan)
        _include_ai = bool(include_proposte_ai)
        voci = normalizza_voci_prescrizione(
            plan.get("terapie_prescritte") or [], plan.get("numero_sedute")
        )
        _sedute_nums = [
            int(v["numero_sedute"])
            for v in voci
            if v.get("numero_sedute") not in (None, "", 0, "0")
        ]
        try:
            _sedute_nums = [int(x) for x in _sedute_nums if int(x) > 0]
        except (TypeError, ValueError):
            _sedute_nums = []
        if _sedute_nums:
            if len(set(_sedute_nums)) == 1:
                n_sedute = str(_sedute_nums[0])
            else:
                n_sedute = f"{min(_sedute_nums)}–{max(_sedute_nums)}"
        else:
            n_sedute = numero_sedute_globale_da_voci(voci) or plan.get("numero_sedute") or ""

        branding = dict(branding_user_data or {})
        if not branding and db_manager and user_id:
            branding = _branding_from_db(db_manager, user_id)

        # Logo brand SportHealth per intestazione (non logo utente)
        logo_path = cfg.get("logo_path") or ""
        if not (logo_path and os.path.isfile(str(logo_path))):
            logo_path = logo_sporthealth_path() or ""

        nome_centro = str(cfg.get("nome_centro") or "SPORT HEALTH").upper()
        sottotitolo = str(cfg.get("sottotitolo") or "CENTRI DI FISIOTERAPIA").upper()
        centri = cfg.get("centri_info") or []

        # Margini: header logo + footer centri compatto
        top_m = 3.35 * cm
        bot_m = 3.85 * cm
        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=1.5 * cm,
            rightMargin=1.5 * cm,
            topMargin=top_m,
            bottomMargin=bot_m,
        )
        page_cb = make_shape_page_callback(
            logo_path=str(logo_path) if logo_path else None,
            nome_centro=nome_centro,
            sottotitolo=sottotitolo,
            centri=centri if isinstance(centri, list) else [],
            left_margin_cm=1.5,
            right_margin_cm=1.5,
        )
        doc.onFirstPage = page_cb
        doc.onLaterPages = page_cb

        brand, sub, h2, body, small, chk, meta, foot = _styles()
        story: List[Any] = []

        # ----- B. Professionista + paziente (blocco compatto) -----
        _titolo = str(branding.get("titolo_professionale") or "").strip()
        _nome = str(branding.get("nome") or "").strip()
        _cognome = str(branding.get("cognome") or "").strip()
        nome_p = " ".join(x for x in (_titolo, _nome, _cognome) if x) or str(
            branding.get("username") or ""
        ).strip()
        _ord_nome = str(branding.get("ordine_professionale") or "").strip()
        _ord_n = _first_nonempty(
            str(branding.get("numero_iscrizione_ordine") or "").strip(),
            (ofi.get("iscrizione_ordine") or "").strip(),
        )
        # Iscrizione: nome ordine + n° (etichetta esplicita nel PDF)
        if _ord_nome and _ord_n:
            ordine = f"{_ord_nome} · n. {_ord_n}"
        else:
            ordine = _ord_nome or (f"n. {_ord_n}" if _ord_n else "")
        # Anonimato: solo codice P- (niente nome / nascita / CF)
        codice_paz = str(paziente_id or "").strip()
        data_valutazione = data_documento or datetime.now().strftime("%d/%m/%Y")
        referente = _first_nonempty(
            ofi.get("medico_referente") or "",
            ofi.get("mmg_riferimento") or "",
            ofi.get("terapista_referente") or "",
        )
        data_inizio = (ofi.get("data_inizio_trattamento") or "").strip()
        data_fine = (ofi.get("data_fine_trattamento") or "").strip()

        id_rows = [
            [
                Paragraph("<b>Professionista</b>", meta),
                Paragraph(html.escape(nome_p or "________________"), meta),
                Paragraph("<b>Iscritta/o all'ordine</b>", meta),
                Paragraph(html.escape(ordine or "________"), meta),
            ],
            [
                Paragraph("<b>Codice paziente</b>", meta),
                Paragraph(html.escape(codice_paz or "________________"), meta),
                Paragraph("<b>Data valutazione</b>", meta),
                Paragraph(
                    html.escape(
                        " · ".join(
                            x
                            for x in (
                                str(data_valutazione),
                                (f"sed. {n_sedute}" if n_sedute else ""),
                            )
                            if x
                        )
                    ),
                    meta,
                ),
            ],
            [
                Paragraph("<b>Contatto di riferimento</b>", meta),
                Paragraph(html.escape(referente or "________"), meta),
                "",
                "",
            ],
            [
                Paragraph("<b>Data inizio trattamento</b>", meta),
                Paragraph(html.escape(data_inizio or "________"), meta),
                Paragraph("<b>Data fine trattamento</b>", meta),
                Paragraph(html.escape(data_fine or "________"), meta),
            ],
        ]
        t_id = Table(id_rows, colWidths=[3.6 * cm, 4.8 * cm, 3.6 * cm, 4.5 * cm])
        t_id.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.55, _LINE),
                    ("INNERGRID", (0, 0), (-1, -1), 0.25, _RULE),
                    ("SPAN", (1, 2), (3, 2)),
                    ("BACKGROUND", (0, 0), (0, -1), _SOFT),
                    ("BACKGROUND", (2, 0), (2, 1), _SOFT),
                    ("BACKGROUND", (2, 3), (2, 3), _SOFT),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        append_kept_chapter(
            story, Paragraph("1. IDENTIFICAZIONE", h2), t_id, Spacer(1, 3)
        )

        # ----- C. Inquadramento (2 soli campi) -----
        inq_bits: List[Any] = []
        inq_bits.extend(
            _section_text(
                "Diagnosi / valutazione",
                _auto_diagnosi_valutazione(soap, ofi, codici_icd),
                h2,
                body,
                small,
                min_lines=3,
            )
        )
        inq_bits.extend(
            _section_text(
                "Contesto clinico (anamnesi · patologie · quadro rilevante)",
                _auto_contesto_clinico(soap, ofi),
                h2,
                body,
                small,
                min_lines=3,
            )
        )
        append_kept_chapter(
            story, Paragraph("2. INQUADRAMENTO CLINICO", h2), *inq_bits
        )

        # ----- D. SI PRESCRIVE: solo terapie scelte + indicazioni (niente modulo catalogo) -----
        presc_bits: List[Any] = [
            Paragraph("<b>Terapie prescritte</b>", body),
            Spacer(1, 3),
        ]
        if voci:
            rows_ter: List[List[Any]] = []
            for v in voci:
                nome = str(v.get("nome") or "").strip()
                if not nome:
                    continue
                lab = etiketta_terapia_facsimile(nome)
                ns = v.get("numero_sedute")
                try:
                    ns_i = int(ns) if ns not in (None, "", 0, "0") else None
                except (TypeError, ValueError):
                    ns_i = None
                sed_txt = f"{ns_i} sed." if ns_i else "—"
                rows_ter.append(
                    [
                        Paragraph(html.escape(lab), body),
                        Paragraph(html.escape(sed_txt), meta),
                    ]
                )
            if rows_ter:
                t_ter = Table(rows_ter, colWidths=[13.0 * cm, 3.5 * cm])
                t_ter.setStyle(
                    TableStyle(
                        [
                            ("BOX", (0, 0), (-1, -1), 0.5, _LINE),
                            ("INNERGRID", (0, 0), (-1, -1), 0.2, _RULE),
                            ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 6),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                        ]
                    )
                )
                presc_bits.append(t_ter)
            else:
                presc_bits.append(Paragraph("Nessuna terapia prescritta.", small))
        else:
            presc_bits.append(Paragraph("Nessuna terapia prescritta.", small))
        presc_bits.append(Spacer(1, 8))
        ind_heading = Paragraph("<b>Indicazioni di trattamento</b>", body)
        ind_bits: List[Any] = [Spacer(1, 3)]
        ind = _auto_indicazioni(plan, ofi, include_proposte_ai=_include_ai)
        if ind:
            pending_sub: Optional[Any] = None
            for ln in ind.splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                if ln.endswith(":") and not ln.lstrip().startswith(("•", "-", "*")):
                    if pending_sub is not None:
                        ind_bits.append(pending_sub)
                        ind_bits.append(Spacer(1, 2))
                    pending_sub = Paragraph(f"<b>{html.escape(ln)}</b>", body)
                    continue
                clean = re.sub(r"^[\s•\-–—*]+", "", ln).strip() or ln
                bullet = Paragraph(f"• {html.escape(clean)}", body)
                if pending_sub is not None:
                    ind_bits.extend(keep_chapter_start(pending_sub, bullet))
                    ind_bits.append(Spacer(1, 2))
                    pending_sub = None
                else:
                    ind_bits.append(bullet)
                    ind_bits.append(Spacer(1, 2))
            if pending_sub is not None:
                ind_bits.append(pending_sub)
                ind_bits.append(Spacer(1, 2))
        else:
            for _ in range(3):
                ind_bits.append(Paragraph("_" * 92, small))
                ind_bits.append(Spacer(1, 3))
        presc_bits.extend(keep_chapter_start(ind_heading, *ind_bits))
        presc_bits.append(Spacer(1, 8))
        append_kept_chapter(
            story, Paragraph("3. SI PRESCRIVE", h2), *presc_bits
        )

        # ----- E. Piano: obiettivi -----
        piano_bits = _section_text(
            "Obiettivi del programma",
            ofi.get("obiettivi") or "",
            h2,
            body,
            small,
            min_lines=3,
        )
        append_kept_chapter(
            story, Paragraph("4. PIANO DI TRATTAMENTO", h2), *piano_bits
        )

        # ----- G. Sede corporea (marker) + Test / Esami -----
        sede_bits: List[Any] = []
        arto_dx = str(ofi.get("arto_dx") or "").strip().lower() in (
            "1",
            "true",
            "si",
            "sì",
            "x",
            "yes",
        )
        arto_sx = str(ofi.get("arto_sx") or "").strip().lower() in (
            "1",
            "true",
            "si",
            "sì",
            "x",
            "yes",
        )
        arto_note = (ofi.get("arto_note") or "").strip()
        # auto-check DX/SX dai hit se non impostati manualmente
        _hits_preview = extract_body_hits(soap, ofi)
        if not arto_dx and any(h[1] == "dx" for h in _hits_preview):
            arto_dx = True
        if not arto_sx and any(h[1] == "sx" for h in _hits_preview):
            arto_sx = True

        body_img, body_hits = body_map_flowable_for_soap(
            soap, ofi, width_cm=16.5, height_cm=9.0
        )
        if body_img is not None:
            sede_bits.append(body_img)
            sede_bits.append(Spacer(1, 4))
        vas_val = extract_vas_score(soap)
        lat_line = (
            f"Lateralità: {_OK if arto_dx else _NO} DX &nbsp;&nbsp; "
            f"{_OK if arto_sx else _NO} SX"
        )
        if vas_val is not None:
            lat_line += f" &nbsp;&nbsp;·&nbsp;&nbsp; VAS {html.escape(f'{vas_val:g}')}/10"
        if body_hits:
            lat_line += " &nbsp;&nbsp;·&nbsp;&nbsp; " + html.escape(
                " · ".join(
                    f"{lab}" + (f" {lat.upper()}" if lat in ("dx", "sx") else "")
                    for _, lat, lab, *_rest in body_hits
                )
            )
        sede_bits.append(Paragraph(lat_line, meta))
        if arto_note:
            sede_bits.append(Paragraph(html.escape(arto_note), body))
        sede_bits.append(Spacer(1, 6))

        test_cat = cfg.get("test_movimento") or []
        esami_cat = list(cfg.get("esami_consigliati") or [])
        test_sel = {_norm_key(x) for x in _lista_str(ofi.get("test_movimento"))}
        esami_sel = {_norm_key(x) for x in _lista_str(ofi.get("esami_consigliati"))}
        doc_ex = (ofi.get("documentazione_esaminata") or "").strip()

        test_paras = [_checkbox_line(t, _norm_key(t) in test_sel, chk) for t in test_cat]
        esami_paras = [
            _checkbox_line(e, _norm_key(e) in esami_sel, chk) for e in esami_cat
        ]
        while len(test_paras) < len(esami_paras):
            test_paras.append(Paragraph("", chk))
        while len(esami_paras) < len(test_paras):
            esami_paras.append(Paragraph("", chk))

        box_test = [[Paragraph("<b>TEST / ANALISI MOVIMENTO</b>", chk)]] + [
            [p] for p in test_paras
        ]
        box_esami = [[Paragraph("<b>ESAMI CONSIGLIATI</b>", chk)]] + [
            [p] for p in esami_paras
        ]
        if doc_ex:
            box_esami.append([Paragraph(f"<i>{html.escape(doc_ex)}</i>", small)])
        t_test = Table(box_test, colWidths=[8.2 * cm])
        t_esami = Table(box_esami, colWidths=[8.2 * cm])
        for t in (t_test, t_esami):
            t.setStyle(
                TableStyle(
                    [
                        ("BOX", (0, 0), (-1, -1), 0.45, _LINE),
                        ("BACKGROUND", (0, 0), (-1, 0), _SOFT),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
        t_mid = Table([[t_test, t_esami]], colWidths=[8.35 * cm, 8.35 * cm])
        t_mid.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 2),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        sede_bits.append(t_mid)
        sede_bits.append(Spacer(1, 10))
        append_kept_chapter(
            story,
            Paragraph("5. SEDE INTERESSATA E APPROFONDIMENTI", h2),
            *sede_bits,
        )

        # ----- H. Follow-up OFI (brevi, non doppiano l'inquadramento) -----
        fu_bits: List[Any] = []
        fu_bits.extend(
            _section_text(
                "Diario / valutazioni intermedie",
                ofi.get("diario") or "",
                h2,
                body,
                small,
                min_lines=4,
            )
        )
        fu_bits.extend(
            _section_text(
                "Valutazione fisioterapica finale",
                ofi.get("valutazione_finale") or "",
                h2,
                body,
                small,
                min_lines=3,
            )
        )
        append_kept_chapter(story, Paragraph("6. FOLLOW-UP", h2), *fu_bits)

        # ----- I. Firma -----
        firma_rows = [
            [
                Paragraph("<b>Data</b><br/><br/>________________", meta),
                Paragraph(
                    f"<b>Fisioterapista</b><br/><br/>{html.escape(nome_p or '________________')}",
                    meta,
                ),
                Paragraph("<b>Firma</b><br/><br/>________________", meta),
            ]
        ]
        t_firma = Table(firma_rows, colWidths=[4.5 * cm, 6.2 * cm, 5.8 * cm])
        t_firma.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.45, _LINE),
                    ("INNERGRID", (0, 0), (-1, -1), 0.25, _RULE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 16),
                ]
            )
        )
        story.append(t_firma)
        # Centri + disclaimer: piè di pagina canvas (ogni foglio)

        doc.build(story)
        return buffer.getvalue()
    except Exception:
        return None
