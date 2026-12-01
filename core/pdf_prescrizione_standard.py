# -*- coding: utf-8 -*-
"""
PDF «Scheda Prescrizione Fisioterapica» per colleghi nella stessa struttura.

Contiene: intestazione con logo, riferimenti clinici sintetici, terapie con sedute,
indicazioni per il trattamento. Non è il referto SOAP completo.
"""

from __future__ import annotations

import html
import os
import re
from datetime import datetime
from io import BytesIO
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.pdf_keep import append_kept_chapter, ensure_keep_with_next, keep_chapter_start
from core.pdf_standard_canvas import (
    footer_left_lines_from_user_data,
    make_standard_pdf_canvas_callback,
    suggested_bottom_margin_cm,
    suggested_top_margin_cm,
)
from core.prescrizione_fisioterapica import (
    EMPTY_INDICAZIONI_DOCUMENTATE,
    HEADER_PROPOSTE_AI_PENDENTI,
    HEADER_PRIORITA_CF_REVIEW,
    compone_indicazioni_per_terapista,
    format_voce_prescrizione_label,
    lista_indicazioni_documentate,
    normalizza_voci_prescrizione,
)

# Padding compatto blocco metadati intestazione (codice/data/rif./prescritto da).
META_TABLE_PAD_LR = 4
META_TABLE_PAD_TB = 1
META_AFTER_SPACER_PT = 3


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


def _norm_header_indicazione(s: str) -> str:
    t = (s or "").strip().lower().rstrip(":")
    t = re.sub(r"\s+", " ", t)
    return t


def _meta_table_style() -> TableStyle:
    """Stile denso per la tabella metadati iniziale (meno gap verticali)."""
    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0fdfa")),
            ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#99f6e4")),
            ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#ccfbf1")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), META_TABLE_PAD_LR),
            ("RIGHTPADDING", (0, 0), (-1, -1), META_TABLE_PAD_LR),
            ("TOPPADDING", (0, 0), (-1, -1), META_TABLE_PAD_TB),
            ("BOTTOMPADDING", (0, 0), (-1, -1), META_TABLE_PAD_TB),
        ]
    )


def _norm_text(text: Any) -> str:
    """Normalizza spazi; non tronca (il PDF Prescrizione stampa il testo completo)."""
    return " ".join(str(text or "").replace("\r", "\n").split())


def _lista_str(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        return [ln.strip() for ln in raw.splitlines() if ln.strip()]
    return []


def _branding_from_db(db_manager: Any, user_id: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not db_manager or not user_id:
        return out
    try:
        with db_manager.get_connection() as conn:
            cur = conn.cursor()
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
        try:
            from core.auth import AuthManager

            fr = AuthManager(db_manager).get_footer_report_utente(user_id)
            if fr:
                out["footer_report"] = fr
        except Exception:
            pass
    except Exception:
        return out
    return out


def _sintesi_clinica_blocks(soap: Dict[str, Any]) -> List[Dict[str, str]]:
    """Blocchi clinici per orientare il collega (testo completo, non referto SOAP intero)."""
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
            {
                "titolo": "Note d'esame rilevanti",
                "testo": " · ".join(_norm_text(x) for x in oss),
            }
        )

    problemi = ass.get("problemi_clinici") or []
    attuali = []
    if isinstance(problemi, list):
        for p in problemi:
            if not isinstance(p, dict):
                continue
            tipo = str(p.get("tipo") or "").lower()
            if tipo and tipo not in ("attuale", "attuali", "p1", "priorita_1", "priorità_1"):
                # accetta anche senza tipo se priorità alta
                if str(p.get("priorita") or p.get("priorità") or "").lower() not in (
                    "1",
                    "alta",
                    "p1",
                ):
                    continue
            desc = _norm_text(p.get("descrizione") or p.get("problema") or "")
            if desc:
                attuali.append(desc)
    if attuali:
        blocks.append(
            {
                "titolo": "Problemi clinici attuali",
                "testo": " · ".join(attuali),
            }
        )

    priorita = str(ass.get("priorita_clinica") or "").strip()
    phs = ass.get("vah") or ass.get("phs")
    bits = []
    if priorita:
        bits.append(f"Priorità: {priorita}")
    if phs not in (None, "", []):
        bits.append(f"PHS/VAH: {phs}")
    if bits:
        blocks.append({"titolo": "Priorità / carico", "testo": " · ".join(bits)})

    return blocks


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
    include_proposte_ai: bool = False,
) -> Optional[bytes]:
    """
    Genera PDF bytes della scheda prescrittiva per colleghi (nota interna).

    ``codici_icd`` è accettato per compatibilità API ma non viene stampato:
    i codici clinici restano nel PDF SOAP.

    Default ``include_proposte_ai=False``: niente priorità AI nel PDF collega.
    Passare ``True`` solo per stampa revisione interna (priorità CF, non tecniche).

    Returns:
        bytes PDF oppure None in caso di errore.
    """
    try:
        soap = dict(soap_data) if isinstance(soap_data, dict) else {}
        plan = _as_dict(soap.get("plan"))
        voci = normalizza_voci_prescrizione(
            plan.get("terapie_prescritte") or [], plan.get("numero_sedute")
        )
        # Solo note documentate di default; AI solo se revisione esplicita
        note = compone_indicazioni_per_terapista(
            plan, include_proposte_ai=bool(include_proposte_ai)
        )
        has_documentate = bool(lista_indicazioni_documentate(plan))

        branding = dict(branding_user_data or {})
        if not branding and db_manager and user_id:
            branding = _branding_from_db(db_manager, user_id)

        has_logo = bool((branding.get("logo_personalizzato") or "").strip()) and os.path.exists(
            str(branding.get("logo_personalizzato") or "")
        )
        _footer_n = len(footer_left_lines_from_user_data(branding))
        _y_foot = 3.5
        top_m = suggested_top_margin_cm(has_logo) * cm
        bot_m = suggested_bottom_margin_cm(
            y_footer_line_cm=_y_foot,
            footer_lines=_footer_n,
        ) * cm

        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=1.8 * cm,
            rightMargin=1.8 * cm,
            topMargin=top_m,
            bottomMargin=bot_m,
        )
        cb = make_standard_pdf_canvas_callback(
            left_margin_cm=1.8,
            right_margin_cm=1.8,
            branding_user_data=branding,
            y_footer_line_cm=_y_foot,
        )
        doc.onFirstPage = cb
        doc.onLaterPages = cb

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "PrescTitle",
            parent=styles["Heading1"],
            fontSize=14,
            textColor=colors.HexColor("#0f766e"),
            alignment=TA_CENTER,
            spaceAfter=2,
            spaceBefore=0,
            leading=16,
        )
        body = ParagraphStyle(
            "PrescBody",
            parent=styles["Normal"],
            fontSize=9.5,
            textColor=colors.HexColor("#1f2937"),
            leading=13,
            alignment=TA_LEFT,
        )
        h2 = ensure_keep_with_next(
            ParagraphStyle(
                "PrescH2",
                parent=styles["Heading2"],
                fontSize=11,
                textColor=colors.HexColor("#134e4a"),
                spaceBefore=6,
                spaceAfter=2,
                leading=13,
            )
        )
        sub_h = ensure_keep_with_next(
            ParagraphStyle(
                "PrescSubH",
                parent=body,
                fontSize=9.5,
                textColor=colors.HexColor("#1f2937"),
                leading=12,
                spaceBefore=2,
                spaceAfter=1,
                fontName="Helvetica-Bold",
            )
        )
        pending_h = ensure_keep_with_next(
            ParagraphStyle(
                "PrescPendingH",
                parent=body,
                fontSize=9,
                textColor=colors.HexColor("#92400e"),
                leading=12,
                spaceBefore=3,
                spaceAfter=1,
                fontName="Helvetica-Bold",
            )
        )
        body_tight = ParagraphStyle(
            "PrescBodyTight",
            parent=body,
            leading=12,
            spaceBefore=0,
            spaceAfter=0,
        )
        meta = ParagraphStyle(
            "PrescMeta",
            parent=styles["Normal"],
            fontSize=8.5,
            textColor=colors.HexColor("#4b5563"),
            leading=10,
            spaceBefore=0,
            spaceAfter=0,
        )
        small = ParagraphStyle(
            "PrescSmall",
            parent=styles["Normal"],
            fontSize=8,
            textColor=colors.HexColor("#6b7280"),
            leading=11,
        )

        story: List[Any] = []
        story.append(Paragraph("Scheda di Prescrizione Fisioterapica", title_style))
        story.append(
            Paragraph(
                "Direttive di trattamento per colleghi della struttura",
                ParagraphStyle(
                    "PrescSub",
                    parent=meta,
                    alignment=TA_CENTER,
                    textColor=colors.HexColor("#0f766e"),
                    spaceBefore=0,
                    spaceAfter=0,
                    leading=11,
                ),
            )
        )
        story.append(Spacer(1, 2))

        data_doc = data_documento or datetime.now().strftime("%d/%m/%Y")
        mittente = ""
        fl = footer_left_lines_from_user_data(branding)
        if fl:
            mittente = fl[0]
        meta_rows = [
            [Paragraph("<b>Codice paziente</b>", meta), Paragraph(html.escape(str(paziente_id or "—")), meta)],
            [Paragraph("<b>Data documento</b>", meta), Paragraph(html.escape(str(data_doc)), meta)],
        ]
        if analisi_id is not None:
            meta_rows.append(
                [
                    Paragraph("<b>Rif. analisi</b>", meta),
                    Paragraph(html.escape(str(analisi_id)), meta),
                ]
            )
        if mittente:
            meta_rows.append(
                [
                    Paragraph("<b>Prescritto da</b>", meta),
                    Paragraph(html.escape(mittente), meta),
                ]
            )
        t_meta = Table(meta_rows, colWidths=[4.2 * cm, 11.5 * cm])
        t_meta.setStyle(_meta_table_style())
        story.append(t_meta)
        story.append(Spacer(1, META_AFTER_SPACER_PT))

        # --- Riferimenti clinici ---
        sintesi = _sintesi_clinica_blocks(soap)
        rif_body: List[Any] = []
        if sintesi:
            for i, blk in enumerate(sintesi):
                rif_body.append(
                    Paragraph(
                        f"<b>{html.escape(blk['titolo'])}</b><br/>{html.escape(blk['testo'])}",
                        body_tight,
                    )
                )
                if i < len(sintesi) - 1:
                    rif_body.append(Spacer(1, 2))
        else:
            rif_body.append(
                Paragraph(
                    "Nessun riferimento clinico strutturato disponibile in SOAP "
                    "(compilare almeno Obiettivo/Assessment).",
                    small,
                )
            )
        append_kept_chapter(
            story, Paragraph("1. Riferimenti clinici", h2), *rif_body
        )

        # Nota interna: non stampare OMS/ICD/ICF (restano in SOAP PDF).
        _ = codici_icd  # accettato per compat API; non renderizzato

        # --- Prescrizione (titolo + tabella/header+prima riga restano insieme) ---
        presc_follow: List[Any] = []
        if voci:
            rows = [
                [
                    Paragraph("<b>Terapia</b>", body),
                    Paragraph("<b>Sedute</b>", body),
                ]
            ]
            for v in voci:
                nome = html.escape(str(v.get("nome") or ""))
                ns = v.get("numero_sedute")
                sed = str(ns) if ns else "—"
                rows.append(
                    [
                        Paragraph(nome, body),
                        Paragraph(sed, body),
                    ]
                )
            t_ter = Table(rows, colWidths=[12.5 * cm, 3.2 * cm])
            t_ter.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f8fafc")),
                        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#0f766e")),
                        ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#99f6e4")),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("ALIGN", (1, 0), (1, -1), "CENTER"),
                    ]
                )
            )
            presc_follow.append(t_ter)
            presc_follow.append(Spacer(1, 3))
            for v in voci:
                lab = format_voce_prescrizione_label(v)
                if lab:
                    presc_follow.append(Paragraph(f"[X] {html.escape(lab)}", body_tight))
        else:
            presc_follow.append(
                Paragraph(
                    "Nessuna terapia selezionata nella scheda di Prescrizione.",
                    small,
                )
            )
        append_kept_chapter(
            story, Paragraph("2. Prescrizione di trattamento", h2), *presc_follow
        )

        # --- Indicazioni: documentate come direttive; proposte AI solo etichettate ---
        ind_paras: List[Any] = []
        if not has_documentate:
            ind_paras.append(Paragraph(html.escape(EMPTY_INDICAZIONI_DOCUMENTATE), small))
        if note:
            pending_sub: Optional[Any] = None
            for ln in note.splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                # Intestazioni di sezione: tenute col primo bullet successivo
                if ln.endswith(":") and not ln.lstrip().startswith(("•", "-", "*")):
                    if pending_sub is not None:
                        ind_paras.append(pending_sub)
                    _h = _norm_header_indicazione(ln)
                    is_ai = _h.startswith(
                        _norm_header_indicazione(HEADER_PRIORITA_CF_REVIEW)
                    ) or _h.startswith(
                        _norm_header_indicazione(HEADER_PROPOSTE_AI_PENDENTI)
                    ) or (
                        _h.startswith("priorit") and "clinico" in _h
                    )
                    pending_sub = Paragraph(
                        f"<b>{html.escape(ln)}</b>",
                        pending_h if is_ai else sub_h,
                    )
                    continue
                clean = re.sub(r"^[\s•\-–—*]+", "", ln).strip() or ln
                bullet = Paragraph(f"• {html.escape(clean)}", body_tight)
                if pending_sub is not None:
                    ind_paras.extend(keep_chapter_start(pending_sub, bullet))
                    pending_sub = None
                else:
                    ind_paras.append(bullet)
            if pending_sub is not None:
                ind_paras.append(pending_sub)
        append_kept_chapter(
            story, Paragraph("3. Indicazioni per il trattamento", h2), *ind_paras
        )

        story.append(Spacer(1, 8))
        story.append(
            KeepTogether(
                [
                    Paragraph(
                        "Documento interno di coordinamento clinico: non sostituisce la cartella SOAP completa "
                        "né costituisce certificazione diagnostica autonoma.",
                        small,
                    ),
                ]
            )
        )

        doc.build(story)
        return buffer.getvalue()
    except Exception:
        return None
