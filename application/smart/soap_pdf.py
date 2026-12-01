# -*- coding: utf-8 -*-
"""PDF SOAP per Smart: sezioni S/O/A/P leggibili + codici ICD/ICF."""
from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

# Logo brand aNETomy (stesso file usato dal gate / Clinica PDF).
_LOGO_CANDIDATES = (
    "logo_anetomy_W.png",
    "logo_anatomy_W.png",
    "logo_anetomy.png",
    "Logo_anetomy_W.png",
    "logo_anetomy_w.png",
    "anetomy_logo.png",
)
_STUDIO_LOGO_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _resolve_anetomy_logo_path() -> Optional[Path]:
    """Percorso logo aNETomy Smart: root progetto e/o api/."""
    root = _project_root()
    api_dir = root / "api"
    for folder in (root, api_dir):
        for name in _LOGO_CANDIDATES:
            candidate = folder / name
            if candidate.is_file():
                return candidate
    return None


def _resolve_studio_logo_path(
    professionista: Optional[Mapping[str, Any]] = None,
) -> Optional[Path]:
    """
    Logo professionista/studio (``logos_personalizzati`` / profilo utente).

    Usa solo un percorso già presente sul profilo; se il file manca → None
    (niente fallback inventato, niente logo brand in testata).

    Accetta path assoluti, relativi, basename, e path Windows con ``\\``
    (basename → ``logos_personalizzati/<file>`` sotto la root progetto).
    """
    if not isinstance(professionista, Mapping):
        return None
    raw = (
        professionista.get("logo_personalizzato")
        or professionista.get("logo_path")
        or professionista.get("logo_studio")
        or ""
    )
    raw = str(raw).strip().strip('"').strip("'")
    if not raw:
        return None
    root = _project_root()
    # Normalizza separatori per basename anche se il DB ha path Windows.
    raw_posix = raw.replace("\\", "/")
    basename = Path(raw_posix).name
    candidates = [
        Path(raw),
        Path(raw_posix),
        root / raw_posix.lstrip("/"),
        root / "logos_personalizzati" / basename,
    ]
    # Evita duplicati preservando ordine.
    seen = set()
    uniq: List[Path] = []
    for p in candidates:
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    for p in uniq:
        try:
            if p.is_file() and p.suffix.lower() in _STUDIO_LOGO_EXTS:
                return p.resolve()
        except OSError:
            continue
    return None


def _scaled_image(path: Path, *, max_w_cm: float, max_h_cm: float):
    """Flowable Image ReportLab con scale proporzionale; None se fallisce."""
    from reportlab.lib.units import cm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image

    try:
        iw, ih = ImageReader(str(path)).getSize()
        if not iw or not ih:
            return None
        max_w, max_h = max_w_cm * cm, max_h_cm * cm
        scale = min(max_w / iw, max_h / ih)
        img = Image(str(path), width=iw * scale, height=ih * scale)
        img.hAlign = "CENTER"
        return img
    except Exception:
        return None


def _format_data_seduta(raw: Any) -> Optional[str]:
    """
    Formatta ``data_colloquio`` come ``dd/mm/yyyy``.
    Ritorna None se assente/non interpretabile (niente data inventata).
    """
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.strftime("%d/%m/%Y")
    s = str(raw).strip()
    if not s:
        return None
    # già dd/mm/yyyy (eventuale orario ignorato)
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return datetime(y, mo, d).strftime("%d/%m/%Y")
        except ValueError:
            return None
    # ISO / SQL: 2026-09-15 o 2026-09-15T10:30:00…
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return datetime(y, mo, d).strftime("%d/%m/%Y")
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except Exception:
        return None


def _make_anetomy_footer_callback(
    *,
    data_seduta: Optional[str] = None,
    data_stampa: Optional[str] = None,
):
    """
    Callback canvas (ogni pagina):
    - sinistra: data di stampa (preferita) o data seduta;
    - destra: logo brand aNETomy.

    Contratto Smart PDF: footer = riferimento stampa + logo aNETomy.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.lib.utils import ImageReader

    logo_path = _resolve_anetomy_logo_path()
    stampa = str(data_stampa or "").strip()
    seduta = str(data_seduta or "").strip()
    if stampa:
        date_txt = stampa if stampa.lower().startswith("stampat") else f"Stampato: {stampa}"
    elif seduta:
        date_txt = seduta
    else:
        date_txt = None

    def _cb(canvas, doc) -> None:
        canvas.saveState()
        try:
            pw, _ph = A4
            y = 0.65 * cm
            left = getattr(doc, "leftMargin", 1.8 * cm)
            right = getattr(doc, "rightMargin", 1.8 * cm)

            if date_txt:
                canvas.setFont("Helvetica", 8)
                canvas.setFillColorRGB(0.39, 0.45, 0.55)  # #64748b
                canvas.drawString(left, y + 0.12 * cm, date_txt)

            if logo_path is not None:
                try:
                    iw, ih = ImageReader(str(logo_path)).getSize()
                    if iw and ih:
                        max_w, max_h = 2.4 * cm, 0.75 * cm
                        scale = min(max_w / iw, max_h / ih)
                        w, h = iw * scale, ih * scale
                        x = pw - right - w
                        canvas.drawImage(
                            str(logo_path),
                            x,
                            y,
                            width=w,
                            height=h,
                            mask="auto",
                            preserveAspectRatio=True,
                        )
                except Exception:
                    pass
        finally:
            canvas.restoreState()

    return _cb


def _smart_pdf_footer_callback(*, data_seduta: Optional[str] = None):
    """Footer contratto Smart: Stampato ora + logo aNETomy (data seduta solo fallback)."""
    return _make_anetomy_footer_callback(
        data_stampa=datetime.now().strftime("%d/%m/%Y %H:%M"),
        data_seduta=data_seduta,
    )


def _append_studio_logo_header(story: List[Any], professionista: Optional[Mapping[str, Any]]) -> None:
    """Header: solo logo professionista/studio centrato (niente brand aNETomy)."""
    from reportlab.lib.units import cm
    from reportlab.platypus import Spacer

    studio_logo = _resolve_studio_logo_path(professionista)
    if studio_logo is None:
        return
    logo = _scaled_image(studio_logo, max_w_cm=4.2, max_h_cm=1.5)
    if logo is None:
        return
    logo.hAlign = "CENTER"
    story.append(logo)
    story.append(Spacer(1, 0.28 * cm))


def _label(key: str) -> str:
    labels = {
        "descrizione_sintomi": "Motivo del consulto e sintomatologia attuale",
        "sintomi_riferiti": "Sintomi riferiti",
        "motivo_consulto": "Motivo del consulto",
        "storia_clinica": "Storia clinica (anamnesi remota)",
        "fattori_aggravanti": "Fattori aggravanti",
        "fattori_allevianti": "Fattori allevianti",
        "red_flags": "Red flags",
        "limitazioni_funzionali": "Limitazioni funzionali",
        "osservazioni_esame": "Note d'esame",
        "segni_clinici": "Segni clinici",
        "disfunzioni_somatiche": "Disfunzioni somatiche",
        "trigger_points": "Trigger point",
        "range_of_motion": "Range of motion",
        "problemi": "Problemi",
        "problemi_clinici": "Problemi clinici",
        "problema_n": "Problema n",
        "stato_evolutivo": "Stato evolutivo",
        "diagnosi": "Diagnosi",
        "ipotesi_diagnostiche": "Ipotesi diagnostiche",
        "sintesi_clinica": "Sintesi clinica",
        "priorita_clinica": "Priorità clinica",
        "valutazione_interpretativa": "Valutazione interpretativa",
        "trattamento": "Trattamento",
        "piano_trattamento": "Piano di trattamento",
        "educazione": "Educazione",
        "follow_up": "Follow-up",
        "prescrizione": "Prescrizione",
        "obiettivi": "Obiettivi",
        "indicazioni": "Indicazioni",
        "vah": "VAH",
        "phs": "PHS",
        "vas_medio": "VAS medio",
        "scc": "SCC",
        "score_complessita": "Score complessità",
        "metriche_codici": "Metriche codici",
        "osservazioni_specifiche": "Osservazioni specifiche",
        "livello_certezza_globale": "Livello certezza globale",
        "interventi_in_seduta": "Interventi in seduta (documentati / storico)",
        "priorita_clinico_funzionali": "Priorità clinico-funzionali (AI)",
        "esercizi_autocura": "Autocura / esercizi",
        "monitoraggio_followup": "Monitoraggio / follow-up",
        "monitoraggio": "Monitoraggio / follow-up",
        "esami_da_prescrivere": "Esami / invii",
        "esami_consigliati": "Esami / invii",
        "terapie_prescritte": "Terapie prescritte",
        "terapie_in_corso": "Terapie in corso",
        "raccomandazioni_immediate": "Raccomandazioni",
    }
    return labels.get(key, key.replace("_", " ").strip().capitalize())


# Metriche A: in PDF vanno in griglia chip (come Report Dettagliato), non stacked.
_ASSESSMENT_METRIC_CHIP_KEYS: tuple = (
    "vah",
    "phs",
    "vas_medio",
    "scc",
    "score_complessita",
)
_ASSESSMENT_METRICHE_INLINE_KEY = "metriche_codici"
_ASSESSMENT_METRIC_SKIP_KEYS = frozenset(
    _ASSESSMENT_METRIC_CHIP_KEYS + (_ASSESSMENT_METRICHE_INLINE_KEY,)
)


# Ordine clinico dei campi per sezione (PDF + coerenza Clinica/Smart HTML).
_SOAP_FIELD_ORDER: Dict[str, tuple] = {
    "subjective": (
        "motivo_consulto",
        "descrizione_sintomi",
        "sintomi_riferiti",
        "storia_clinica",
        "fattori_aggravanti",
        "fattori_allevianti",
    ),
    "objective": (
        "limitazioni_funzionali",
        "segni_clinici",
        "osservazioni_esame",
        "disfunzioni_somatiche",
        "trigger_points",
        "range_of_motion",
    ),
    "assessment": (
        "sintesi_clinica",
        "priorita_clinica",
        # problemi_clinici / problemi → sostituiti dalla griglia Codici (P1/P2/P3)
        "diagnosi",
        "ipotesi_diagnostiche",
        "valutazione_interpretativa",
    ),
    "plan": (
        "priorita_clinico_funzionali",
        "interventi_in_seduta",
        "esercizi_autocura",
        "monitoraggio_followup",
        "esami_da_prescrivere",
        "terapie_in_corso",
        "terapie_prescritte",
        # legacy / raramente usati (in coda se presenti e non vuoti)
        "raccomandazioni_immediate",
        "esami_consigliati",
        "monitoraggio",
        "trattamento",
        "piano_trattamento",
        "indicazioni",
        "prescrizione",
        "educazione",
        "obiettivi",
        "follow_up",
    ),
}

_SOAP_SECTION_TITLES: Dict[str, str] = {
    "subjective": "S — Soggettivo",
    "objective": "O — Obiettivo",
    "assessment": "A — Assessment",
    "plan": "P — Plan",
}


def _fmt_metric_chip_value(value: Any) -> str:
    """Valore numerico/stringa per chip A (senza dump)."""
    if value is None or value == "" or value == [] or value == {}:
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        try:
            f = float(value)
            if abs(f - round(f)) < 1e-9:
                return str(int(round(f)))
            return f"{f:.1f}".rstrip("0").rstrip(".")
        except (TypeError, ValueError):
            return str(value).strip()
    s = str(value).strip()
    return s


def _fmt_metriche_codici_inline(value: Any) -> str:
    """Riga compatta «N attuali · N pregressi · …» (no stacked label)."""
    if not isinstance(value, Mapping):
        return _fmt_value(value)
    order = (
        ("n_attuali_vas", "N attuali VAS"),
        ("n_pregressi_scc", "N pregressi SCC"),
        ("n_croniche_scc", "N croniche SCC"),
        ("vas_medio_solo_attuali", "VAS medio attuali"),
    )
    bits: List[str] = []
    used = set()
    for key, lab in order:
        if key not in value:
            continue
        used.add(key)
        v = value.get(key)
        if v in (None, "", [], {}):
            continue
        if isinstance(v, bool):
            continue
        bits.append(f"{lab}: {_fmt_metric_chip_value(v)}")
    for k, v in value.items():
        if str(k).startswith("_") or k in used:
            continue
        if isinstance(v, bool) or v in (None, "", [], {}):
            continue
        bits.append(f"{_label(str(k))}: {_fmt_metric_chip_value(v)}")
    return " · ".join(bits)


def assessment_metrics_chips_for_pdf(
    assessment: Mapping[str, Any],
) -> List[Dict[str, str]]:
    """Chip VAH | PHS | VAS medio | SCC | Score complessità (solo valori presenti)."""
    if not isinstance(assessment, Mapping):
        return []
    out: List[Dict[str, str]] = []
    for key in _ASSESSMENT_METRIC_CHIP_KEYS:
        if key not in assessment:
            continue
        # Evita doppio SCC se score_complessita == scc
        if key == "score_complessita":
            scc = assessment.get("scc")
            sc = assessment.get("score_complessita")
            if scc is not None and sc is not None:
                try:
                    if abs(float(scc) - float(sc)) < 1e-6:
                        continue
                except (TypeError, ValueError):
                    if str(scc).strip() == str(sc).strip():
                        continue
        val = _fmt_metric_chip_value(assessment.get(key))
        if not val:
            continue
        out.append({"label": _label(key), "value": val})
    return out


# In PDF A: lista «Problemi clinici» / dump tecnico codici → solo griglia Codici.
# ``assessment.codici`` è il mirror interno della griglia (ambito_ui, suggestion_ai,
# in_attesa_codifica…): MAI serializzarlo come testo in A (regressione analisi 538).
_ASSESSMENT_PDF_SKIP_KEYS = frozenset(
    {
        "problemi_clinici",
        "problemi",
        "codici",
        "categorizzazione_sintomi",
        "livello_certezza_globale",
        "osservazioni_generiche",
    }
) | _ASSESSMENT_METRIC_SKIP_KEYS

# Plan: solo campi clinici composti (niente meta pipeline / preferenze UI).
# priorita_clinico_funzionali: skipped when display flag OFF (see _plan_pdf_skip_keys).
_PLAN_PDF_SKIP_KEYS = frozenset(
    {
        "suggerimenti_terapeutici",
        "suggerimenti_sistema",
        "plan_output_preferences",
        "plan_output_formatted",
        "plan_terapie_buckets",
        "plan_arricchito_grezzo",
    }
)


def _plan_pdf_skip_keys() -> frozenset:
    """Skip priorita CF in SOAP PDF when auto-display is disabled (JSON kept)."""
    keys = set(_PLAN_PDF_SKIP_KEYS)
    try:
        from core.priorita_clinico_funzionali import priorita_cf_auto_display_enabled

        if not priorita_cf_auto_display_enabled():
            keys.add("priorita_clinico_funzionali")
    except Exception:
        keys.add("priorita_clinico_funzionali")
    return frozenset(keys)

_EXPORT_DUMP_MARKER_RE = re.compile(
    r"(?i)("
    r"suggestion_ai"
    r"|in_attesa_codifica"
    r"|ambito_ui"
    r"|p1_attuali"
    r"|p2_baseline"
    r"|p3_valutazione"
    r"|fonte_codifica"
    r"|tipo_problema_suggested"
    r"|sezione_ui"
    r"|confermato\s+umano"
    r"|stato\s+pipeline"
    r"|pipeline_nota"
    r")"
)


def _looks_like_codice_dump(item: Any) -> bool:
    """True se il dict è un nodo codice/pipeline, non prosa clinica."""
    if not isinstance(item, Mapping):
        return False
    keys = {str(k).lower() for k in item.keys()}
    markers = {
        "ambito_ui",
        "fonte_codifica",
        "codice_icd11",
        "codice_icd",
        "codice_icf",
        "suggestion_ai",
        "tipo_problema_suggested",
        "sezione_ui",
        "oms_categoria",
        "stato_pipeline",
        "stato_codifica",
    }
    return bool(keys & markers)


def _text_has_export_dump(text: str) -> bool:
    return bool(text) and bool(_EXPORT_DUMP_MARKER_RE.search(text))


def _ordered_block_fields(block: Mapping[str, Any], section_key: str) -> List[Dict[str, str]]:
    """Campi non vuoti in ordine clinico; resto in coda (salta meta/_)."""
    if not isinstance(block, dict):
        return []
    preferred = _SOAP_FIELD_ORDER.get(section_key) or ()
    used = set()
    fields: List[Dict[str, str]] = []
    for bk in preferred:
        if bk not in block:
            continue
        if section_key == "assessment" and str(bk) in _ASSESSMENT_PDF_SKIP_KEYS:
            continue
        if section_key == "plan" and str(bk) in _plan_pdf_skip_keys():
            continue
        text = _fmt_field_value(str(bk), block.get(bk))
        if not text or _text_has_export_dump(text):
            continue
        used.add(bk)
        fields.append(
            {
                "label": _plan_field_label(str(bk), block)
                if section_key == "plan"
                else _label(str(bk)),
                "text": text,
                "key": str(bk),
            }
        )
    for bk, bv in block.items():
        if str(bk).startswith("_") or bk in used:
            continue
        if bk in ("red_flags",) and section_key == "subjective":
            # Red flags top-level / blocco dedicato — evita doppio.
            continue
        if section_key == "assessment" and str(bk) in _ASSESSMENT_PDF_SKIP_KEYS:
            # Metriche → chip; problemi/codici interni → griglia Codici.
            continue
        if section_key == "plan" and str(bk) in _plan_pdf_skip_keys():
            continue
        if isinstance(bv, bool) or str(bk).endswith("_operatore"):
            continue
        if section_key == "plan":
            # Una sola sezione monitoraggio; evita eco esami/racc vuote
            if str(bk) == "monitoraggio" and block.get("monitoraggio_followup"):
                continue
            if str(bk) == "esami_consigliati" and block.get("esami_da_prescrivere"):
                continue
            if str(bk) == "raccomandazioni_immediate":
                # Solo se ha contenuto distinto (gia filtrato a upstream)
                pass
        text = _fmt_field_value(str(bk), bv)
        if not text or _text_has_export_dump(text):
            continue
        fields.append(
            {
                "label": _plan_field_label(str(bk), block)
                if section_key == "plan"
                else _label(str(bk)),
                "text": text,
                "key": str(bk),
            }
        )
    return fields


def _plan_field_label(key: str, plan: Mapping[str, Any]) -> str:
    """Etichette Plan: priorità CF vs interventi storici (provenienza)."""
    k = str(key or "")
    if k == "interventi_in_seduta":
        try:
            from core.priorita_clinico_funzionali import soap_pdf_etichetta_interventi

            return soap_pdf_etichetta_interventi(dict(plan) if isinstance(plan, Mapping) else {})
        except Exception:
            return _label(k)
    if k == "priorita_clinico_funzionali":
        return "Priorità clinico-funzionali (AI — stato per voce)"
    return _label(k)


# Note pipeline su problemi_clinici: restano nel modello, fuori dal PDF stampabile.
_PROBLEMA_META_NOTA_RE = re.compile(
    r"(?i)("
    r"ricostruito\s+da\s+(ipotesi|sintomi)"
    r"|lista\s+problemi\s+assente"
    r"|scaffold\s+deterministico"
    r"|deterministic\s+scaffold"
    r"|da\s+domini\s+S\s*/\s*O"
    r"|enrich\s+A\b"
    r")"
)

_PROBLEMA_PDF_SKIP_KEYS = frozenset(
    {
        "nota",
        "note",
        "note_meta",
        "fonte",
        "origine",
        "scaffold",
        "pipeline_nota",
        "id",
        "uuid",
    }
)

_PROBLEMA_PDF_FIELD_ORDER = (
    "problema_n",
    "descrizione",
    "tipo",
    "stato_evolutivo",
    "gravita",
    "priorita",
)


def _is_problema_meta_nota(text: Any) -> bool:
    s = str(text or "").strip()
    return bool(s) and bool(_PROBLEMA_META_NOTA_RE.search(s))


def _fmt_problema_clinico_light(p: Mapping[str, Any]) -> str:
    """Riga clinica Problema n. — senza note meta pipeline/scaffold."""
    if not isinstance(p, Mapping):
        t = str(p or "").strip()
        return t
    bits: List[str] = []
    used = set()
    for k in _PROBLEMA_PDF_FIELD_ORDER:
        if k not in p:
            continue
        v = p.get(k)
        if v in (None, "", [], {}):
            continue
        used.add(k)
        bits.append(f"{_label(str(k))}: {_fmt_value(v)}")
    for k, v in p.items():
        sk = str(k)
        if sk.startswith("_") or sk in used or sk in _PROBLEMA_PDF_SKIP_KEYS:
            continue
        if v in (None, "", [], {}):
            continue
        if sk in ("nota", "note") and _is_problema_meta_nota(v):
            continue
        bits.append(f"{_label(sk)}: {_fmt_value(v)}")
    return " · ".join(bits)


def _fmt_valutazione_interpretativa(value: Any) -> str:
    """Solo sintesi clinica; niente dump nested di meta A."""
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, Mapping):
        return str(value or "").strip()
    for key in (
        "sintesi_interpretativa",
        "sintesi",
        "testo",
        "valutazione",
        "prosa",
    ):
        t = str(value.get(key) or "").strip()
        if t:
            return t
    # Fallback sobrio: solo valori stringa brevi, no nested dump
    bits: List[str] = []
    for k, v in value.items():
        if str(k).startswith("_") or isinstance(v, (dict, list)):
            continue
        if v in (None, "", False):
            continue
        s = str(v).strip()
        if s and not _text_has_export_dump(s):
            bits.append(s)
    return " ".join(bits)


def _fmt_value(value: Any) -> str:
    if value is None or value == "" or value == [] or value == {}:
        return ""
    if isinstance(value, (list, tuple)):
        parts: List[str] = []
        for item in value:
            if item in (None, "", {}, []):
                continue
            if isinstance(item, dict):
                # Nodi codice/pipeline: mai come bullet «Problema n» nel PDF.
                if _looks_like_codice_dump(item):
                    continue
                # Se sembra un problema clinico, usa il formatter light (no nota meta).
                if "problema_n" in item or (
                    "descrizione" in item and ("tipo" in item or "stato_evolutivo" in item)
                ):
                    line = _fmt_problema_clinico_light(item)
                    if line and not _text_has_export_dump(line):
                        parts.append(line)
                    continue
                bits = []
                for k, v in item.items():
                    if str(k).startswith("_") or v in (None, "", [], {}):
                        continue
                    if str(k) in ("nota", "note") and _is_problema_meta_nota(v):
                        continue
                    bits.append(f"{_label(str(k))}: {_fmt_value(v)}")
                line = " · ".join(bits)
                if line and not _text_has_export_dump(line):
                    parts.append(line)
            else:
                t = str(item).strip()
                if t and not _text_has_export_dump(t):
                    parts.append(t)
        return "\n".join(f"• {p}" for p in parts)
    if isinstance(value, dict):
        if _looks_like_codice_dump(value):
            return ""
        if "problema_n" in value or (
            "descrizione" in value and ("tipo" in value or "stato_evolutivo" in value)
        ):
            line = _fmt_problema_clinico_light(value)
            return "" if _text_has_export_dump(line) else line
        bits = []
        for k, v in value.items():
            if str(k).startswith("_") or v in (None, "", [], {}):
                continue
            if str(k) in ("nota", "note") and _is_problema_meta_nota(v):
                continue
            bits.append(f"{_label(str(k))}: {_fmt_value(v)}")
        line = " · ".join(bits)
        return "" if _text_has_export_dump(line) else line
    return str(value).strip()


_DS_SKIP_KEYS = frozenset(
    {
        "stato_rilevazione",
        "origine",
        "origine_codifica",
        "riga_origine",
        "ancoraggio",
        "modulo",
        "distretto_osservazione",
        "fonte",
        "note_meta",
        "id",
        "uuid",
        "locking",
        "user_edited",
    }
)


def _sede_clinica_breve(raw: Any) -> str:
    """Sede anatomica breve; scarta etichette modulo/meta."""
    s = str(raw or "").strip()
    if not s:
        return ""
    if re.match(r"(?i)^modulo\b", s):
        return ""
    if re.search(r"(?i)ancoraggio|distretto_osserv|origine", s):
        return ""
    if len(s) > 40:
        return ""
    return s


def _tart_tuple(ds: Mapping[str, Any]) -> Tuple[Any, Any, Any, Any]:
    tart = ds.get("tart") if isinstance(ds.get("tart"), dict) else {}
    return (
        tart.get("T", tart.get("t")),
        tart.get("A", tart.get("a")),
        tart.get("R", tart.get("r")),
        tart.get("Tenderness", tart.get("tenderness", tart.get("Te"))),
    )


def _fmt_disfunzione_somatica_light(ds: Mapping[str, Any]) -> str:
    """Una riga clinica: nodo (+ sede) e TART — niente dump tecnico."""
    if not isinstance(ds, Mapping):
        t = str(ds or "").strip()
        return t
    nodo = (
        ds.get("nodo_specifico")
        or ds.get("nodo")
        or ds.get("sede")
        or ds.get("distretto")
        or ""
    )
    nodo = str(nodo).strip() or "DS"
    if re.match(r"(?i)^modulo\b", nodo):
        # Nodo “Modulo …” non è una DS clinica utile in stampa.
        return ""
    sede = _sede_clinica_breve(ds.get("regione") or ds.get("localizzazione"))
    lato = str(ds.get("laterality") or ds.get("lateralita") or ds.get("lato") or "").strip()
    head = nodo
    extras: List[str] = []
    if sede and sede.lower() not in head.lower():
        extras.append(sede)
    if lato and lato.lower() not in ("n/a", "nd", "-", "bilaterale ambiguo"):
        extras.append(lato)
    if extras:
        head = f"{head} ({', '.join(extras)})"

    t, a, r, te = _tart_tuple(ds)
    bits: List[str] = []
    if any(x not in (None, "") for x in (t, a, r, te)):
        bits.append(f"TART T={t}/A={a}/R={r}/Te={te}")
    # Note cliniche brevi e non-meta; niente eco di segni/limitazioni già in O.
    note = str(ds.get("note") or ds.get("nota") or "").strip()
    if (
        note
        and len(note) <= 80
        and not re.search(r"(?i)origine|ancoraggio|modulo|riga_origine", note)
        and not re.search(r"(?i)mobilita|tono elevato|limitaz", note)
    ):
        bits.append(note)
    icd = str(ds.get("codice_icd") or "").strip()
    if icd:
        bits.append(f"ICD {icd}")

    if bits:
        return f"{head} — {' · '.join(bits)}"
    return head


def _fmt_trigger_point_light(tp: Mapping[str, Any]) -> str:
    if not isinstance(tp, Mapping):
        return str(tp or "").strip()
    nome = str(tp.get("muscolo") or tp.get("nodo") or tp.get("sede") or "Trigger point").strip()
    lato = str(tp.get("laterality") or tp.get("lateralita") or tp.get("lato") or "").strip()
    if lato:
        nome = f"{nome} ({lato})"
    intens = tp.get("intensita") or tp.get("severita") or tp.get("vas")
    if intens not in (None, ""):
        return f"{nome} — intensità {intens}"
    return nome


def _compact_ds_lines(items: List[Mapping[str, Any]]) -> List[str]:
    """Compatta DS contigue stesso distretto/TART (es. L1–L5) in una riga."""
    rows: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        nodo = str(
            item.get("nodo_specifico") or item.get("nodo") or item.get("sede") or ""
        ).strip()
        if not nodo or re.match(r"(?i)^modulo\b", nodo):
            continue
        sede = _sede_clinica_breve(item.get("regione") or item.get("localizzazione"))
        tart = _tart_tuple(item)
        line = _fmt_disfunzione_somatica_light(item)
        if not line:
            continue
        rows.append({"nodo": nodo, "sede": sede, "tart": tart, "line": line, "raw": item})

    if not rows:
        return []

    # Raggruppa nodi tipo L1,L2,L3… con stesso TART e stessa sede.
    out: List[str] = []
    i = 0
    while i < len(rows):
        cur = rows[i]
        m = re.fullmatch(r"(?i)([A-Za-z]+)(\d+)$", cur["nodo"])
        if not m:
            out.append(cur["line"])
            i += 1
            continue
        prefix, num = m.group(1), int(m.group(2))
        j = i + 1
        nums = [num]
        while j < len(rows):
            nxt = rows[j]
            m2 = re.fullmatch(r"(?i)([A-Za-z]+)(\d+)$", nxt["nodo"])
            if (
                not m2
                or m2.group(1).lower() != prefix.lower()
                or int(m2.group(2)) != nums[-1] + 1
                or nxt["tart"] != cur["tart"]
                or nxt["sede"] != cur["sede"]
            ):
                break
            nums.append(int(m2.group(2)))
            j += 1
        if len(nums) >= 2:
            head = f"{prefix.upper()}{nums[0]}–{prefix.upper()}{nums[-1]}"
            if cur["sede"]:
                head = f"{head} ({cur['sede']})"
            t, a, r, te = cur["tart"]
            if any(x not in (None, "") for x in (t, a, r, te)):
                out.append(f"{head} — TART T={t}/A={a}/R={r}/Te={te}")
            else:
                out.append(head)
            i = j
        else:
            out.append(cur["line"])
            i += 1
    return out


def _fmt_field_value(key: str, value: Any) -> str:
    """Formatter per-campo: DS/TP alleggeriti; resto generico."""
    k = str(key or "")
    # Hard gate: dump tecnico codici / problemi lunghi mai in testo PDF.
    if k in ("problemi_clinici", "problemi", "codici", "categorizzazione_sintomi"):
        return ""
    if k == "valutazione_interpretativa":
        return _fmt_valutazione_interpretativa(value)
    if k == "disfunzioni_somatiche":
        if isinstance(value, (list, tuple)):
            dicts = [x for x in value if isinstance(x, dict)]
            others = [
                str(x).strip()
                for x in value
                if x not in (None, "", {}, []) and not isinstance(x, dict)
            ]
            lines = [f"• {x}" for x in _compact_ds_lines(dicts) if x]
            lines.extend(f"• {x}" for x in others if x)
            return "\n".join(lines)
        if isinstance(value, dict):
            line = _fmt_disfunzione_somatica_light(value)
            return f"• {line}" if line else ""
        return _fmt_value(value)
    if k == "trigger_points":
        if isinstance(value, (list, tuple)):
            lines = []
            for item in value:
                if item in (None, "", {}, []):
                    continue
                if isinstance(item, dict):
                    line = _fmt_trigger_point_light(item)
                else:
                    line = str(item).strip()
                if line:
                    lines.append(f"• {line}")
            return "\n".join(lines)
        if isinstance(value, dict):
            line = _fmt_trigger_point_light(value)
            return f"• {line}" if line else ""
        return _fmt_value(value)
    if k == "terapie_prescritte":
        try:
            from core.prescrizione_fisioterapica import (
                format_voce_prescrizione_label,
                normalizza_voci_prescrizione,
            )

            labs = [
                format_voce_prescrizione_label(v)
                for v in normalizza_voci_prescrizione(value)
            ]
            labs = [x for x in labs if x and not _text_has_export_dump(x)]
            return "\n".join(f"• {x}" for x in labs)
        except Exception:
            pass
    if k == "priorita_clinico_funzionali":
        try:
            from core.priorita_clinico_funzionali import (
                STATO_ESCLUSA,
                format_voce_priorita_multiline,
                lista_priorita_cf,
                priorita_cf_auto_display_enabled,
            )

            if not priorita_cf_auto_display_enabled():
                return ""
            # Lista di dict: blocco multi-riga con evidenze+fonte prominent.
            voci = lista_priorita_cf({"priorita_clinico_funzionali": value})
            blocks = []
            for v in voci:
                if v.get("stato") == STATO_ESCLUSA:
                    continue
                block = format_voce_priorita_multiline(v)
                if not block or _text_has_export_dump(block):
                    continue
                # Prima riga con bullet; evidenze indentate sotto.
                blines = block.splitlines()
                if not blines:
                    continue
                chunk = [f"• {blines[0]}"]
                chunk.extend(blines[1:])
                blocks.append("\n".join(chunk))
            return "\n\n".join(blocks)
        except Exception:
            return ""
    return _fmt_value(value)


def _collect_codici_for_pdf(
    soap: Mapping[str, Any],
    seduta: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Codici da colonna seduta o da ``classificazione_icd`` in SOAP."""
    raw: Any = None
    if isinstance(seduta, Mapping):
        raw = seduta.get("codici_icd")
    if not isinstance(raw, list) or not raw:
        if isinstance(soap, Mapping):
            raw = soap.get("classificazione_icd") or soap.get("codici_icd")
    if isinstance(raw, str) and raw.strip():
        try:
            import json as _json

            raw = _json.loads(raw)
        except Exception:
            raw = []
    out: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for c in raw:
            if isinstance(c, dict):
                out.append(c)
    return out


def _ambito_to_p_label(amb: str) -> str:
    """Mappa ambiti interni → etichette griglia P1/P2/P3 (stesso modello Clinica)."""
    try:
        from core.codici_ambito_clinico import (
            AMBITO_COSTANTE,
            AMBITO_DINAMICO,
            AMBITO_VALUTAZIONE_O,
        )
    except Exception:
        AMBITO_DINAMICO, AMBITO_COSTANTE, AMBITO_VALUTAZIONE_O = (
            "dinamici",
            "costanti",
            "valutazione_o",
        )
    if amb == AMBITO_DINAMICO:
        return "P1"
    if amb == AMBITO_COSTANTE:
        return "P2"
    if amb == AMBITO_VALUTAZIONE_O:
        return "P3"
    return "P1"


def _fmt_vas_cell(codice: Mapping[str, Any], *, p_label: str) -> str:
    vas = codice.get("vas_condizione", codice.get("vas"))
    if vas in (None, "", "N/D", "n/d", "—"):
        return "—"
    try:
        vas_n = float(str(vas).replace(",", ".").split("/")[0])
    except (TypeError, ValueError):
        return str(vas).strip() or "—"
    # Baseline P2: VAS 0 non informativa → cella vuota sobria
    if p_label == "P2" and vas_n <= 0:
        return "—"
    if vas_n == int(vas_n):
        return str(int(vas_n))
    return f"{vas_n:.1f}".rstrip("0").rstrip(".")


def _fmt_tipo_cell(codice: Mapping[str, Any], *, p_label: str) -> str:
    """Tipo sobrio; P3 = Esame (O) come in codici_pdf_distretto."""
    if p_label == "P3":
        return "Esame (O)"
    tipo = str(codice.get("tipo") or "").strip().lower()
    if tipo in ("pregresso", "anamnesi", "remoto") or p_label == "P2":
        return "Pregresso"
    if tipo in ("attuale",) or p_label == "P1":
        return "Attuale"
    return tipo.capitalize() if tipo else "—"


def _codice_label_cell(codice: Mapping[str, Any]) -> str:
    try:
        from core.codici_pdf_distretto import _codice_display

        code = _codice_display(codice, sportiva=False)
    except Exception:
        code = str(
            codice.get("codice_icd11")
            or codice.get("codice_icd")
            or codice.get("codice_icf")
            or codice.get("codice")
            or ""
        ).strip()
    return code or "—"


def _condizione_label_cell(codice: Mapping[str, Any]) -> str:
    cond = str(
        codice.get("condizione")
        or codice.get("diagnosis")
        or codice.get("descrizione_codice")
        or codice.get("descrizione")
        or ""
    ).strip()
    cond = re.sub(
        r"(?i)^(?:-\s*)?(?:([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s/]{1,40}):\s*)+",
        "",
        cond,
    ).strip()
    return cond or "—"


def codici_grid_rows_for_pdf(
    codici: List[Dict[str, Any]],
    *,
    soap: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, str]]:
    """
    Righe griglia Codici per PDF: P | Codice | Condizione | VAS | Tipo.

    Usa ``partiziona_codici_soap`` / ``ambito_ui`` (P1 dinamici, P2 costanti, P3 O).
    """
    if not codici:
        return []
    problemi: List[Any] = []
    if isinstance(soap, Mapping):
        ass = soap.get("assessment")
        if isinstance(ass, Mapping):
            pc = ass.get("problemi_clinici")
            if isinstance(pc, list):
                problemi = [p for p in pc if isinstance(p, dict)]

    rows_out: List[Dict[str, str]] = []
    try:
        from core.codici_ambito_clinico import (
            AMBITO_COSTANTE,
            AMBITO_DINAMICO,
            AMBITO_VALUTAZIONE_O,
            partiziona_codici_soap,
        )

        part = partiziona_codici_soap(list(codici), problemi)
        ordered = (
            (AMBITO_DINAMICO, part.get(AMBITO_DINAMICO) or []),
            (AMBITO_COSTANTE, part.get(AMBITO_COSTANTE) or []),
            (AMBITO_VALUTAZIONE_O, part.get(AMBITO_VALUTAZIONE_O) or []),
        )
        for amb, group in ordered:
            p_lab = _ambito_to_p_label(amb)
            for c in group:
                if not isinstance(c, dict):
                    continue
                rows_out.append(
                    {
                        "p": p_lab,
                        "codice": _codice_label_cell(c),
                        "condizione": _condizione_label_cell(c),
                        "vas": _fmt_vas_cell(c, p_label=p_lab),
                        "tipo": _fmt_tipo_cell(c, p_label=p_lab),
                    }
                )
    except Exception:
        for c in codici:
            if not isinstance(c, dict):
                continue
            tipo = str(c.get("tipo") or "").strip().lower()
            amb_ui = str(c.get("ambito_ui") or "").strip().lower()
            if amb_ui in ("p3_valutazione_o", "valutazione_o"):
                p_lab = "P3"
            elif amb_ui in ("p2_baseline", "baseline_cronica") or tipo in (
                "pregresso",
                "anamnesi",
                "remoto",
            ):
                p_lab = "P2"
            else:
                p_lab = "P1"
            rows_out.append(
                {
                    "p": p_lab,
                    "codice": _codice_label_cell(c),
                    "condizione": _condizione_label_cell(c),
                    "vas": _fmt_vas_cell(c, p_label=p_lab),
                    "tipo": _fmt_tipo_cell(c, p_label=p_lab),
                }
            )
    # Scarta righe senza codice né condizione utili
    cleaned = [
        r
        for r in rows_out
        if (r.get("codice") or "—") != "—" or (r.get("condizione") or "—") != "—"
    ]
    return cleaned


def _codici_section_for_pdf(
    codici: List[Dict[str, Any]],
    *,
    soap: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Sezione Codici come griglia P1/P2/P3 (niente blocchi testuali lunghi)."""
    grid_rows = codici_grid_rows_for_pdf(codici, soap=soap)
    if not grid_rows:
        return None
    return {
        "title": "Codici clinici",
        "section_key": "codici",
        "fields": [],
        "grid_columns": ("P", "Codice", "Condizione", "VAS", "Tipo"),
        "grid_rows": grid_rows,
    }


def soap_sections_for_pdf(
    soap: Mapping[str, Any],
    *,
    seduta: Optional[Mapping[str, Any]] = None,
    include_codici: bool = True,
) -> List[Dict[str, Any]]:
    """Blocchi S→O→A→P (+ Codici); Red flags dopo S; DS/TP alleggeriti."""
    if not isinstance(soap, dict):
        return []
    order = [
        ("subjective", _SOAP_SECTION_TITLES["subjective"]),
        ("objective", _SOAP_SECTION_TITLES["objective"]),
        ("assessment", _SOAP_SECTION_TITLES["assessment"]),
        ("plan", _SOAP_SECTION_TITLES["plan"]),
    ]
    out: List[Dict[str, Any]] = []
    try:
        from application.smart.smart_report_fields import format_red_flags_for_soap

        rf_txt = format_red_flags_for_soap(soap, include_rifiutati=False)
    except Exception:
        rf_txt = ""

    for key, title in order:
        block = soap.get(key)
        if not isinstance(block, dict):
            if block not in (None, ""):
                out.append(
                    {
                        "title": title,
                        "section_key": key,
                        "fields": [{"label": title, "text": str(block), "key": key}],
                    }
                )
            continue
        fields = _ordered_block_fields(block, key)
        if key == "subjective" and rf_txt:
            # Skip red_flags inline se già top-level dedicato.
            fields = [f for f in fields if f.get("key") != "red_flags"]
        if fields:
            out.append({"title": title, "section_key": key, "fields": fields})
        # Red flags subito dopo S (come Clinica PDF), prima di O.
        if key == "subjective" and rf_txt:
            out.append(
                {
                    "title": "Red flags",
                    "section_key": "red_flags",
                    "fields": [
                        {
                            "label": "Dettaglio (fonte nel colloquio)",
                            "text": rf_txt,
                            "key": "red_flags",
                        }
                    ],
                }
            )
    if include_codici:
        cod_sec = _codici_section_for_pdf(
            _collect_codici_for_pdf(soap, seduta),
            soap=soap if isinstance(soap, Mapping) else None,
        )
        if cod_sec:
            out.append(cod_sec)
    return out


def _build_codici_grid_table(
    grid_rows: List[Mapping[str, Any]],
    *,
    body_style,
    header_style,
) -> Any:
    """Table ReportLab: P | Codice | Condizione | VAS | Tipo."""
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Table, TableStyle

    header = [
        Paragraph("<b>P</b>", header_style),
        Paragraph("<b>Codice</b>", header_style),
        Paragraph("<b>Condizione</b>", header_style),
        Paragraph("<b>VAS</b>", header_style),
        Paragraph("<b>Tipo</b>", header_style),
    ]
    data = [header]
    for r in grid_rows:
        data.append(
            [
                Paragraph(_esc_pdf(r.get("p") or "—"), body_style),
                Paragraph(_esc_pdf(r.get("codice") or "—"), body_style),
                Paragraph(_esc_pdf(r.get("condizione") or "—"), body_style),
                Paragraph(_esc_pdf(r.get("vas") or "—"), body_style),
                Paragraph(_esc_pdf(r.get("tipo") or "—"), body_style),
            ]
        )
    # Larghezza utile ~16.5 cm (allineata alle altre table SOAP)
    col_w = [1.2 * cm, 2.6 * cm, 8.5 * cm, 1.6 * cm, 2.6 * cm]
    tbl = Table(data, colWidths=col_w, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ccfbf1")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (3, 0), (3, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#99f6e4")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f0fdfa")),
    ]
    # Righe alternate leggere
    for i in range(1, len(data)):
        if i % 2 == 0:
            style_cmds.append(
                ("BACKGROUND", (0, i), (-1, i), colors.HexColor("#ecfeff"))
            )
    tbl.setStyle(TableStyle(style_cmds))
    return tbl


def _pdf_text_chunks(text: str) -> List[str]:
    """Spezza testo in paragrafi / bullet per maggiore leggibilità."""
    raw = str(text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    lines = [ln.rstrip() for ln in raw.split("\n")]
    chunks: List[str] = []
    buf: List[str] = []

    def _flush() -> None:
        nonlocal buf
        if buf:
            chunks.append(" ".join(x.strip() for x in buf if x.strip()).strip())
            buf = []

    for ln in lines:
        s = ln.strip()
        if not s:
            _flush()
            continue
        if re.match(r"^[-*•]\s+", s) or re.match(r"^\d+[.)]\s+", s):
            _flush()
            s = re.sub(r"^[-*•]\s+", "", s)
            s = re.sub(r"^\d+[.)]\s+", "", s)
            chunks.append(f"• {s}")
        else:
            buf.append(s)
    _flush()
    return chunks or [raw]


def _section_banner(title: str, *, fill: str, styles_title) -> Any:
    """Banda sezione colorata (Table a tutta larghezza utile)."""
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Table, TableStyle

    cell = Paragraph(f"<b>{_esc_pdf(title)}</b>", styles_title)
    tbl = Table([[cell]], colWidths=[16.5 * cm])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(fill)),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return tbl


def _soap_drop_oms_inappropriate_for_pdf(
    soap: Dict[str, Any],
    *,
    seduta: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Rimuove voci codice con OMS lemma-mismatch / N/D / dup filone (sblocca export PDF)."""
    if not isinstance(soap, dict):
        return {}

    def _keep(c: Any) -> bool:
        if not isinstance(c, dict):
            return False
        code = str(
            c.get("codice_icd11") or c.get("codice") or c.get("codice_icf") or ""
        ).strip()
        if not code or code.upper() in ("N/D", "ND", "—", "-"):
            title = str(c.get("condizione") or c.get("descrizione_codice") or "")
            # N/D con solo title EN/IT grezzo: fuori dal PDF
            if re.search(r"(?i)^history of\b", title):
                return False
            return False
        try:
            from core.codici_oms_associazione import (
                elemento_clinico_da_voce,
                valida_appropriatezza_clinica,
            )

            el = elemento_clinico_da_voce(c)
            cand = {
                "codice": code,
                "title": str(
                    c.get("descrizione_codice") or c.get("condizione") or ""
                ),
            }
            if cand["codice"] or cand["title"]:
                ok, why = valida_appropriatezza_clinica(el, cand)
                if not ok and why:
                    return False
        except Exception:
            pass
        return True

    def _dedupe_filone(rows: List[Any]) -> List[Any]:
        kept: List[Any] = []
        seen = set()
        for c in rows:
            if not isinstance(c, dict):
                continue
            try:
                from core.soap_conformita_gate import _filone_key

                key = _filone_key(c)
            except Exception:
                key = "|".join(
                    [
                        str(c.get("codice_icd11") or c.get("codice") or ""),
                        str(c.get("condizione") or "")[:40],
                        str(c.get("tipo") or ""),
                    ]
                )
            if key in seen and not str(key).startswith("na|"):
                continue
            seen.add(key)
            kept.append(c)
        return kept

    def _clean_list(raw: Any) -> List[Any]:
        if not isinstance(raw, list):
            return []
        return _dedupe_filone([c for c in raw if _keep(c)])

    for key in ("classificazione_icd", "codici_icd"):
        raw = soap.get(key)
        if isinstance(raw, list):
            soap[key] = _clean_list(raw)
    ass = soap.get("assessment")
    if isinstance(ass, dict) and isinstance(ass.get("codici"), list):
        ass["codici"] = _clean_list(ass.get("codici"))
    if isinstance(seduta, dict):
        raw_s = seduta.get("codici_icd")
        if isinstance(raw_s, list):
            try:
                seduta["codici_icd"] = _clean_list(raw_s)  # type: ignore[index]
            except Exception:
                pass
    return soap


def genera_pdf_soap_smart(
    *,
    seduta: Mapping[str, Any],
    paziente_label: Optional[str] = None,
    operatore: Optional[str] = None,
    professionista: Optional[Mapping[str, Any]] = None,
) -> bytes:
    """Genera PDF SOAP — layout a sezioni chiare, con codici se presenti.

    Branding fisso:
    - header: logo professionista/studio centrato (se presente sul profilo);
    - footer: data di stampa a sinistra + logo aNETomy a destra.
    """
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from core.pdf_keep import keep_chapter_start

    soap = seduta.get("analisi_soap") or {}
    if not isinstance(soap, dict):
        soap = {}
    else:
        soap = dict(soap)
    # Allinea classificazione_icd da colonna seduta prima del gate conformità.
    if isinstance(seduta, Mapping):
        cod_sed = seduta.get("codici_icd")
        if isinstance(cod_sed, list) and cod_sed:
            soap["classificazione_icd"] = list(cod_sed)
    # Pre-clean: evita ConformitaExportBlocked su dup/lemma-mismatch (PDF anteprima).
    soap = _soap_drop_oms_inappropriate_for_pdf(
        soap, seduta=seduta if isinstance(seduta, Mapping) else None
    )
    try:
        from core.soap_export_sanitize import sanitize_soap_for_export

        soap, _ = sanitize_soap_for_export(soap)
    except Exception as _e_san:
        from core.soap_conformita_rimedi import ConformitaExportBlocked

        if isinstance(_e_san, ConformitaExportBlocked):
            # Soft-fail PDF: ritaglia ancora e riprova; poi layout hard-gate.
            soap = _soap_drop_oms_inappropriate_for_pdf(
                soap if isinstance(soap, dict) else {},
                seduta=seduta if isinstance(seduta, Mapping) else None,
            )
            try:
                from core.soap_export_sanitize import sanitize_soap_for_export as _san2

                soap, _ = _san2(soap)
            except ConformitaExportBlocked:
                pass
            except Exception:
                pass
        else:
            soap = soap if isinstance(soap, dict) else {}

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.7 * cm,
        rightMargin=1.7 * cm,
        topMargin=1.5 * cm,
        bottomMargin=2.2 * cm,
    )
    styles = getSampleStyleSheet()
    title = ParagraphStyle(
        "SmartSoapTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0f172a"),
        alignment=TA_CENTER,
        spaceAfter=4,
        leading=18,
    )
    meta = ParagraphStyle(
        "SmartSoapMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#64748b"),
        alignment=TA_CENTER,
        spaceAfter=10,
        leading=11,
    )
    section_title = ParagraphStyle(
        "SmartSoapSection",
        parent=styles["Normal"],
        fontSize=11,
        textColor=colors.HexColor("#0f172a"),
        leading=14,
    )
    label_s = ParagraphStyle(
        "SmartSoapLabel",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.HexColor("#0f766e"),
        spaceBefore=2,
        spaceAfter=3,
        leading=10,
        fontName="Helvetica-Bold",
    )
    body = ParagraphStyle(
        "SmartSoapBody",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#1f2937"),
        alignment=TA_LEFT,
        leading=13.5,
        spaceAfter=3,
    )
    body_bullet = ParagraphStyle(
        "SmartSoapBullet",
        parent=body,
        leftIndent=10,
        spaceAfter=2,
        leading=13,
    )
    note = ParagraphStyle(
        "SmartSoapNote",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.HexColor("#64748b"),
        alignment=TA_CENTER,
        leading=10,
    )

    section_fills = {
        "subjective": "#ecfdf5",
        "objective": "#eff6ff",
        "assessment": "#fff7ed",
        "plan": "#f5f3ff",
        "red_flags": "#fef2f2",
        "codici": "#f0fdfa",
    }

    story: List[Any] = []
    # Header: logo professionista/studio centrato (brand aNETomy solo in footer).
    _append_studio_logo_header(story, professionista)
    story.append(Paragraph("Referto SOAP", title))
    pid = seduta.get("paziente_id") or ""
    label = paziente_label or pid
    bits = [f"Paziente: {_esc_pdf(label)}", f"Seduta #{seduta.get('colloquio_id')}"]
    data_seduta = _format_data_seduta(seduta.get("data_colloquio"))
    if data_seduta:
        bits.append(f"Colloquio: {data_seduta}")
    elif seduta.get("data_colloquio"):
        bits.append(f"Colloquio: {_esc_pdf(seduta.get('data_colloquio'))}")
    if seduta.get("data_analisi"):
        bits.append(f"Analisi: {_esc_pdf(seduta.get('data_analisi'))}")
    if operatore:
        bits.append(f"Operatore: {_esc_pdf(operatore)}")
    story.append(Paragraph(" · ".join(bits), meta))

    profilo = seduta.get("profilo") or {}
    if isinstance(profilo, dict) and profilo:
        pe = profilo.get("etichetta_profilo") or profilo.get("tipo") or ""
        ne = profilo.get("etichetta_natura") or profilo.get("natura") or ""
        if pe or ne:
            story.append(
                Paragraph(
                    f"<b>Profilo seduta:</b> {_esc_pdf(pe)}"
                    + (f" — {_esc_pdf(ne)}" if ne else ""),
                    body,
                )
            )
            story.append(Spacer(1, 0.15 * cm))

    sections = soap_sections_for_pdf(
        soap if isinstance(soap, dict) else {},
        seduta=seduta if isinstance(seduta, Mapping) else None,
        include_codici=True,
    )
    for section in sections:
        sk = str(section.get("section_key") or "")
        fill = section_fills.get(sk, "#f1f5f9")
        banner = _section_banner(
            str(section.get("title") or ""), fill=fill, styles_title=section_title
        )
        body_flow: List[Any] = [Spacer(1, 0.18 * cm)]
        fields = list(section.get("fields") or [])

        # Assessment: metriche in griglia chip (come Report Dettagliato), non stacked.
        if sk == "assessment":
            ass_block = soap.get("assessment") if isinstance(soap, dict) else {}
            chips = assessment_metrics_chips_for_pdf(
                ass_block if isinstance(ass_block, Mapping) else {}
            )
            if chips:
                try:
                    from ui.clinica_report_pdf_branding import (
                        REPORT_CONTENT_WIDTH_CM,
                        build_stato_clinico_chips,
                    )

                    chip_style = ParagraphStyle(
                        "SoapAMetricChip",
                        parent=body,
                        fontSize=8,
                        leading=10,
                        textColor=colors.HexColor("#0f172a"),
                    )
                    body_flow.append(
                        build_stato_clinico_chips(
                            chips,
                            style=chip_style,
                            color_bg_light=colors.HexColor("#fff7ed"),
                            color_border=colors.HexColor("#fed7aa"),
                            total_width_cm=REPORT_CONTENT_WIDTH_CM,
                        )
                    )
                    body_flow.append(Spacer(1, 0.12 * cm))
                except Exception:
                    # Fallback: una riga inline se branding non disponibile
                    inline = "  ·  ".join(
                        f"{c.get('label')}: {c.get('value')}" for c in chips
                    )
                    body_flow.append(Paragraph(_esc_pdf(inline), body))
                    body_flow.append(Spacer(1, 0.1 * cm))
            met_inline = ""
            if isinstance(ass_block, Mapping) and ass_block.get(
                _ASSESSMENT_METRICHE_INLINE_KEY
            ) not in (None, "", {}, []):
                met_inline = _fmt_metriche_codici_inline(
                    ass_block.get(_ASSESSMENT_METRICHE_INLINE_KEY)
                )
            if met_inline:
                body_flow.append(
                    Paragraph(
                        f"<b>{_esc_pdf(_label(_ASSESSMENT_METRICHE_INLINE_KEY)).upper()}</b>  "
                        f"{_esc_pdf(met_inline)}",
                        body,
                    )
                )
                body_flow.append(Spacer(1, 0.1 * cm))

        # Fattori aggravanti + allevianti affiancati se entrambi presenti in S.
        if sk == "subjective":
            by_key = {str(f.get("key") or ""): f for f in fields}
            if "fattori_aggravanti" in by_key and "fattori_allevianti" in by_key:
                left = by_key["fattori_aggravanti"]
                right = by_key["fattori_allevianti"]
                fields = [
                    f
                    for f in fields
                    if f.get("key") not in ("fattori_aggravanti", "fattori_allevianti")
                ]
                for f in fields:
                    body_flow.append(
                        Paragraph(_esc_pdf(str(f.get("label") or "")).upper(), label_s)
                    )
                    for chunk in _pdf_text_chunks(str(f.get("text") or "")):
                        style = body_bullet if chunk.startswith("• ") else body
                        body_flow.append(Paragraph(_esc_pdf(chunk), style))
                    body_flow.append(Spacer(1, 0.12 * cm))
                def _cell_html(field: Mapping[str, Any]) -> str:
                    parts = [f"<b>{_esc_pdf(field.get('label') or '').upper()}</b>"]
                    for c in _pdf_text_chunks(str(field.get("text") or "")):
                        parts.append(_esc_pdf(c))
                    return "<br/>".join(parts)

                cell_l = Paragraph(_cell_html(left), body)
                cell_r = Paragraph(_cell_html(right), body)
                twin = Table([[cell_l, cell_r]], colWidths=[8.1 * cm, 8.1 * cm])
                twin.setStyle(
                    TableStyle(
                        [
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                            ("BOX", (0, 0), (0, 0), 0.4, colors.HexColor("#e2e8f0")),
                            ("BOX", (1, 0), (1, 0), 0.4, colors.HexColor("#e2e8f0")),
                            ("TOPPADDING", (0, 0), (-1, -1), 6),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                            ("LEFTPADDING", (0, 0), (-1, -1), 6),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                            ("RIGHTPADDING", (0, 0), (0, 0), 10),
                            ("LEFTPADDING", (1, 0), (1, 0), 10),
                        ]
                    )
                )
                body_flow.append(twin)
                body_flow.append(Spacer(1, 0.25 * cm))
                story.extend(keep_chapter_start(banner, *body_flow))
                continue

        if sk == "codici":
            grid_rows = list(section.get("grid_rows") or [])
            if grid_rows:
                header_style = ParagraphStyle(
                    "SoapCodiciGridHdr",
                    parent=body,
                    fontSize=8,
                    leading=10,
                    textColor=colors.HexColor("#0f766e"),
                )
                grid_body = ParagraphStyle(
                    "SoapCodiciGridBody",
                    parent=body,
                    fontSize=8,
                    leading=10,
                )
                body_flow.append(
                    _build_codici_grid_table(
                        grid_rows,
                        body_style=grid_body,
                        header_style=header_style,
                    )
                )
                body_flow.append(Spacer(1, 0.18 * cm))
            story.extend(keep_chapter_start(banner, *body_flow))
            continue

        for f in fields:
            if sk == "assessment" and str(f.get("key") or "") in _ASSESSMENT_METRIC_SKIP_KEYS:
                continue
            body_flow.append(
                Paragraph(_esc_pdf(str(f.get("label") or "")).upper(), label_s)
            )
            for chunk in _pdf_text_chunks(str(f.get("text") or "")):
                style = body_bullet if chunk.startswith("• ") else body
                body_flow.append(Paragraph(_esc_pdf(chunk), style))
            body_flow.append(Spacer(1, 0.14 * cm))
        body_flow.append(Spacer(1, 0.12 * cm))
        story.extend(keep_chapter_start(banner, *body_flow))

    if not sections:
        story.append(Paragraph("SOAP non disponibile.", body))

    # Note digitate dal terapista (profilo Smart / colloquio): non inventiva AI.
    # Stampale anche se Plan P è magro o lo scrub anti-inventiva ha tenuto poco.
    try:
        from application.smart.note_operatore_export import (
            note_operatore_already_covered,
            resolve_note_operatore_export,
        )

        note_op = resolve_note_operatore_export(
            seduta if isinstance(seduta, Mapping) else None,
            soap if isinstance(soap, dict) else None,
        )
        plan_txt = ""
        if isinstance(soap, dict) and isinstance(soap.get("plan"), Mapping):
            plan_txt = " ".join(
                str(v)
                for v in (soap.get("plan") or {}).values()
                if isinstance(v, (str, list))
            )
        if note_op and not note_operatore_already_covered(note_op, plan_txt):
            banner_n = _section_banner(
                "Note cliniche operatore",
                fill="#f8fafc",
                styles_title=section_title,
            )
            body_n: List[Any] = [Spacer(1, 0.18 * cm)]
            for chunk in _pdf_text_chunks(note_op):
                style = body_bullet if chunk.startswith("• ") else body
                body_n.append(Paragraph(_esc_pdf(chunk), style))
            body_n.append(Spacer(1, 0.12 * cm))
            story.extend(keep_chapter_start(banner_n, *body_n))
    except Exception:
        pass

    story.append(Spacer(1, 0.35 * cm))
    story.append(
        Paragraph(
            "<i>Documento clinico generato da aNETomy Smart. Validare sempre in cartella.</i>",
            note,
        )
    )
    footer_cb = _smart_pdf_footer_callback(data_seduta=data_seduta)
    doc.build(story, onFirstPage=footer_cb, onLaterPages=footer_cb)
    return buf.getvalue()


def _esc_pdf(text: Any) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


_RX_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _normalize_prose(text: Any) -> str:
    t = str(text or "").replace("\r\n", "\n").replace("\u2026", "…")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _strip_hanging_ellipsis(text: str) -> str:
    """Toglie ellissi/troncature in coda lasciate da clip precedenti."""
    t = text.strip()
    t = re.sub(r"(?:\s*[.]{3}|…)+\s*$", "", t).strip()
    # coda sospesa tipo «Dopo onde d'urto,» senza chiusura
    if t and t[-1] in ",;:":
        m = re.search(r"[.!?…](?!.*[.!?…])", t)
        if m:
            t = t[: m.end()].strip()
            t = re.sub(r"(?:\s*[.]{3}|…)+\s*$", "", t).strip()
        else:
            t = t.rstrip(" ,;:")
    return t.strip()


def _split_sentences(text: str) -> List[str]:
    t = _strip_hanging_ellipsis(_normalize_prose(text))
    if not t:
        return []
    # Spezza anche su ellissi mid-frase (periodo troncato → scartato sotto)
    parts = re.split(r"(?<=[.!?])\s+|(?<=…)\s+|(?<=\.\.\.)\s+", t)
    out: List[str] = []
    for p in parts:
        s = p.strip()
        if not s:
            continue
        # Solo periodi davvero chiusi (niente «…» / sospensione mid o in coda)
        if "…" in s or "..." in s:
            continue
        if s.endswith(("…", "...")):
            continue
        if s[-1] not in ".!?":
            continue
        out.append(s)
    return out


def _fix_glued_words(text: str) -> str:
    """Inserisce spazio/punto tra parola e maiuscola incollata (typo scheda)."""
    t = str(text or "")
    # «ortopedicoDurante» → «ortopedico. Durante»
    t = re.sub(r"([a-zàèéìòù])([A-ZÀÈÉÌÒÙ])", r"\1. \2", t)
    # Ripara elisioni spezzate dal passo sopra / da scrub («dell. Escursione»)
    try:
        from application.smart.note_operatore_export import heal_false_elision_periods

        t = heal_false_elision_periods(t)
    except Exception:
        pass
    return t


def _prose_from_scheda(text: Any, *, max_len: int = 1200) -> str:
    """
    Prosa fedele allo slot scheda: solo periodi completi, niente «…».
    Max_len alto — priorità completezza rispetto allo snelling.
    """
    raw = _fix_glued_words(_normalize_prose(text))
    if not raw:
        return ""
    clipped = _clip_handoff(raw, max_len=max_len)
    if clipped:
        return clipped
    # Riga breve senza punto (flag, etichetta) — solo se senza ellissi
    brief = _strip_hanging_ellipsis(raw)
    if brief and "…" not in brief and "..." not in brief and len(brief) <= max_len:
        if "\n" not in brief and brief[-1:] not in ",;:":
            return brief
    return ""


def _norm_tokens_prose(text: str) -> str:
    s = str(text or "").lower()
    s = re.sub(r"[^a-z0-9àèéìòù\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _is_near_same_prose(a: str, b: str, *, min_overlap: float = 0.55) -> bool:
    """True se due testi sono sostanzialmente lo stesso contenuto (dedupe soft)."""
    fa, fb = _norm_tokens_prose(a), _norm_tokens_prose(b)
    if not fa or not fb:
        return False
    if fa == fb:
        return True
    if fa in fb or fb in fa:
        shorter, longer = (fa, fb) if len(fa) <= len(fb) else (fb, fa)
        if len(shorter) >= 28 and len(shorter) / max(len(longer), 1) >= 0.45:
            return True
    ta, tb = set(fa.split()), set(fb.split())
    if len(ta) < 6 or len(tb) < 6:
        return fa[:100] == fb[:100]
    inter = len(ta & tb)
    return inter / max(min(len(ta), len(tb)), 1) >= min_overlap


def _distinct_scheda_sentences(candidate: str, already: str) -> str:
    """
    Tiene solo periodi di ``candidate`` non quasi-identici a ``already``.
    Dedup di ripetizioni, non cancellazione di contenuto distinto
    (es. recupero in trattamento vs stato residuo attuale).
    """
    kept: List[str] = []
    base = already or ""
    for sent in _split_sentences(candidate):
        if _is_near_same_prose(sent, base, min_overlap=0.58):
            continue
        if any(_is_near_same_prose(sent, k, min_overlap=0.72) for k in kept):
            continue
        # Correlati / APR già nel quadro: skip etichetta + corpo se ridondante
        low = sent.lower().lstrip()
        if low.startswith("correlati:"):
            body = sent.split(":", 1)[-1].strip()
            if body and _is_near_same_prose(body, base, min_overlap=0.50):
                continue
        kept.append(sent)
        base = (base + " " + sent).strip()
    return " ".join(kept).strip()


_RX_COURSE_CUE = re.compile(
    r"(?i)\b(?:"
    # Stem + coda (trattamento/fisioterapia/…): niente \b dopo lo stem.
    r"recuper\w*|miglior\w*|scompar\w*|fisioterap\w*|trattament\w*|"
    r"ciclo\s+di|da\s+\w+\s+a\s+\w+|mesi\s+di|"
    r"andat[ao]\s+(?:quasi\s+)?a\s+scomparire|progressiv\w*"
    r")"
)

# Mezzi / manovre documentati in seduta (anche senza «recupero» / «miglioramento»).
_RX_TREATMENT_MEANS = re.compile(
    r"(?i)\b(?:"
    r"onde\s+d['\u2019]?urto|laser|kinesi(?:terapia)?|\bKNT\b|tecar|"
    r"terapia\s+manuale|ultrasuon\w*|manipolaz\w*|mobilizzaz\w*|rilascio|"
    r"dry\s+needling|taping|HVLA|\bMET\b"
    r")\b"
)

# Etichette bucket Piano scheda (anche inline sulla stessa riga).
_PIANO_BUCKET_LABELS = (
    "In seduta",
    "Percorso",
    "Casa",
    "Consigli",
    "Accertamenti",
    "Follow-up",
)
_RX_PIANO_BUCKET_SPLIT = re.compile(
    r"(?im)(?=(?:^|\s)(?:In seduta|Percorso|Casa|Consigli|Accertamenti|Follow-up)\s*:)"
)
_RX_PIANO_BUCKET_HEAD = re.compile(
    r"(?is)^\s*(In seduta|Percorso|Casa|Consigli|Accertamenti|Follow-up)\s*:\s*(.*)$"
)

def _parse_piano_labeled_buckets(piano: Any) -> Dict[str, str]:
    """
    Spezza ``scheda.piano`` in bucket etichettati.

    Accetta sia multilinea (`Casa:\\n…`) sia riga unica
    (`In seduta: … Percorso: … Casa: …`) — frequente dopo distillazione Step 4.
    """
    raw = _fix_glued_words(_normalize_prose(piano))
    if not raw:
        return {}
    chunks = _RX_PIANO_BUCKET_SPLIT.split(raw)
    out: Dict[str, str] = {}
    for ch in chunks:
        ch = (ch or "").strip()
        if not ch:
            continue
        m = _RX_PIANO_BUCKET_HEAD.match(ch)
        if not m:
            continue
        label = m.group(1).strip()
        body = (m.group(2) or "").strip()
        # Rimuovi eventuale coda che inizia con altra etichetta (split imperfetto).
        body = _RX_PIANO_BUCKET_SPLIT.split(body, maxsplit=1)[0].strip()
        if not body:
            continue
        # Se lo stesso label compare più volte, tieni il più lungo.
        prev = out.get(label) or ""
        if len(body) >= len(prev):
            out[label] = body
    return out


def _ensure_closed_sentence(text: str) -> str:
    """Garantisce un periodo chiuso per `_prose_from_scheda` / clip."""
    t = _strip_hanging_ellipsis(_normalize_prose(text))
    if not t:
        return ""
    if t[-1] not in ".!?":
        t = t.rstrip(";,:") + "."
    return t


def _extract_piano_in_seduta_course(piano: Any) -> str:
    """
    Dalla scheda ``piano``, solo il bucket «In seduta» come decorso clinico
    già documentato (recupero/trattamento eseguito), non i bucket prescrittivi.
    """
    body = _parse_piano_labeled_buckets(piano).get("In seduta") or ""
    if not body:
        return ""
    prose = _prose_from_scheda(_ensure_closed_sentence(body), max_len=900)
    if not prose:
        return ""
    # Decorso/recupero **oppure** mezzi/manovre documentati (onde d'urto, laser, …).
    # Senza cue: non iniettare reperti d'esame nudi.
    if not (_RX_COURSE_CUE.search(prose) or _RX_TREATMENT_MEANS.search(prose)):
        return ""
    return prose


# Bucket piano con indicazioni terapeutiche (inclusa «In seduta» documentata).
_THERAPY_BUCKET_LABELS = (
    "In seduta",
    "Percorso",
    "Casa",
    "Consigli",
    "Accertamenti",
    "Follow-up",
)
_THERAPY_AZIONE_KINDS = frozenset(
    {
        "in_seduta",
        "inseduta",
        "trattamento",
        "casa",
        "consigli",
        "percorso",
        "prescrizione",
        "accertamenti",
        "followup",
        "follow_up",
        "monitoraggio",
    }
)


def _therapist_bucket_prose(body: Any, *, max_len: int = 2400) -> str:
    """Prosa bucket terapista: periodi completi, budget alto, no mid-frase."""
    raw = _fix_glued_words(_normalize_prose(body))
    if not raw:
        return ""
    closed = _ensure_closed_sentence(raw)
    prose = _prose_from_scheda(closed, max_len=max_len)
    if prose:
        return prose
    # Fallback verbatim se clip ha rifiutato (riga lunga senza punto)
    brief = _strip_hanging_ellipsis(raw)
    if brief and "…" not in brief and "..." not in brief:
        if brief[-1:] not in ".!?":
            brief = brief.rstrip(";,:") + "."
        return brief
    return ""


def _extract_indicazioni_trattamento(
    piano: Any,
    *,
    azione_groups: Optional[Any] = None,
) -> str:
    """
    Consigli / piano terapeutico documentato → prosa formale per relazione clinica.

    Sorgenti (in ordine):
    1. bucket scheda ``piano`` In seduta·Percorso·Casa·Consigli·Accertamenti·Follow-up
       (testo terapista / scheda — completo, no taglio mid-frase)
    2. fallback ``azione_groups`` (stessi kind, già usati dalla nota collega)

    Tono descrittivo clinico (non handoff «Cosa fare» / bullet operativi).
    """
    pieces: List[str] = []
    buckets = _parse_piano_labeled_buckets(piano)
    for lab in _THERAPY_BUCKET_LABELS:
        body = buckets.get(lab) or ""
        if not body:
            continue
        # «In seduta» solo se documenta mezzi/manovre o decorso (no reperti nudi)
        if lab == "In seduta":
            probe = _fix_glued_words(_normalize_prose(body))
            if not (
                _RX_COURSE_CUE.search(probe) or _RX_TREATMENT_MEANS.search(probe)
            ):
                continue
        prose = _therapist_bucket_prose(body, max_len=2400)
        if not prose:
            continue
        if any(_is_near_same_prose(prose, p, min_overlap=0.72) for p in pieces):
            continue
        pieces.append(prose)

    if not pieces and isinstance(azione_groups, list):
        for g in azione_groups:
            if not isinstance(g, Mapping):
                continue
            kind = str(g.get("kind") or g.get("key") or "").strip().lower()
            title = str(g.get("title") or "").strip().lower()
            ok_kind = kind in _THERAPY_AZIONE_KINDS
            ok_title = any(
                x in title
                for x in (
                    "seduta",
                    "casa",
                    "consigl",
                    "percorso",
                    "prescriz",
                    "accert",
                    "follow",
                    "monitor",
                    "lavoro a casa",
                    "trattamento",
                )
            )
            if not (ok_kind or ok_title):
                continue
            for p in g.get("points") or []:
                prose = _therapist_bucket_prose(p, max_len=2400)
                if not prose:
                    continue
                if any(_is_near_same_prose(prose, x, min_overlap=0.72) for x in pieces):
                    continue
                pieces.append(prose)

    if not pieces:
        return ""
    joined = " ".join(pieces).strip()
    if not joined:
        return ""
    # Lead formale (assicurazioni / commissioni): non «Cosa fare».
    if joined.lower().startswith("indicazioni"):
        return joined
    return f"Indicazioni di trattamento: {joined}"


def _append_if_distinct(blocks: List[str], text: str, *, accumulated: str) -> str:
    """Appende prosa distinta; ritorna nuovo accumulo."""
    t = (text or "").strip()
    if not t:
        return accumulated
    distinct = _distinct_scheda_sentences(t, accumulated)
    if not distinct:
        return accumulated
    blocks.append(distinct)
    return (accumulated + " " + distinct).strip()


def _clip_handoff(text: Any, *, max_len: int = 520) -> str:
    """
    Tiene solo periodi completi (terminati da . ! ?).
    Mai taglio mid-frase né append di «…».
    Se il primo periodo supera max_len, lo tiene comunque intero.
    """
    sentences = _split_sentences(text)
    if not sentences:
        # Nessun periodo chiuso: se il testo grezzo è breve e non sembra troncato, tienilo
        raw = _strip_hanging_ellipsis(_normalize_prose(text))
        if not raw or raw.endswith(("…", "...")) or raw[-1:] in ",;:":
            return ""
        # riga breve tipo bullet/azione senza punto
        if len(raw) <= max_len and "\n" not in raw:
            return raw
        return ""

    kept: List[str] = []
    total = 0
    for i, sent in enumerate(sentences):
        add = len(sent) + (1 if kept else 0)
        if kept and total + add > max_len:
            break
        if not kept and len(sent) > max_len:
            # Preferisci frase completa anche se lunga
            kept.append(sent)
            break
        kept.append(sent)
        total += add
    return " ".join(kept).strip()


def format_professionista_refs(refs: Optional[Mapping[str, Any]]) -> Dict[str, str]:
    """
    Compone etichette disponibili (senza inventare campi assenti).

    Ritorna ``{display_name, studio, contatti_line, meta_bits}``.
    """
    r = refs if isinstance(refs, Mapping) else {}
    nome = str(r.get("nome") or "").strip()
    cognome = str(r.get("cognome") or "").strip()
    username = str(r.get("username") or "").strip()
    titolo = str(r.get("titolo") or r.get("titolo_professionale") or "").strip()
    display = " ".join(p for p in (titolo, nome, cognome) if p).strip()
    if not display:
        display = username
    studio = (
        str(r.get("nome_studio") or "").strip()
        or str(r.get("struttura") or "").strip()
        or str(r.get("studio") or "").strip()
    )
    contatti: List[str] = []
    for key in ("email", "telefono", "pec"):
        v = str(r.get(key) or "").strip()
        if v and v not in contatti:
            contatti.append(v)
    # footer personalizzato: solo se presente e non ridondante
    footer = str(r.get("footer_report") or "").strip()
    footer_first = ""
    if footer:
        for ln in footer.replace("\r\n", "\n").split("\n"):
            s = ln.strip()
            if s:
                footer_first = s
                break

    meta_bits: List[str] = []
    if display:
        meta_bits.append(display)
    if studio and studio.lower() not in display.lower():
        meta_bits.append(studio)
    if contatti:
        meta_bits.append(" · ".join(contatti[:2]))
    elif footer_first and footer_first.lower() not in " ".join(meta_bits).lower():
        meta_bits.append(footer_first)

    return {
        "display_name": display,
        "studio": studio,
        "contatti_line": " · ".join(contatti),
        "meta_bits": " · ".join(meta_bits),
        "footer_first": footer_first,
    }


def articolo_paziente_from_sesso(sesso: Any) -> str:
    """``il`` / ``la`` da sesso se noto; default ``il`` (niente anagrafica inventata)."""
    s = str(sesso or "").strip().lower()
    if s in ("f", "femmina", "female", "donna", "female_f"):
        return "la"
    return "il"


def format_paziente_ident_nota(
    paziente_id: Optional[str],
    paziente_label: Optional[str] = None,
) -> Dict[str, str]:
    """
    Identificativo paziente per Nota PDF / meta (uso clinico e relazione formale).

    Se ``paziente_label`` ha un nome anagrafico → ``Nome (P-XXXX)``.
    Altrimenti resta solo il codice (retrocompatibilità handoff anonimo).
    """
    pid = str(paziente_id or "").strip()
    raw = str(paziente_label or "").strip()
    # Eventuali suffix tipo «, 45 anni, M» → solo il nome.
    name = raw.split(",")[0].strip() if raw else ""
    if name and pid and name.upper() == pid.upper():
        name = ""
    if name and re.fullmatch(r"P-[A-Z0-9]+", name, flags=re.I):
        name = ""
    if name and pid:
        display = f"{name} ({pid})"
    elif name:
        display = name
    else:
        display = pid or "Paziente"
    return {"pid": pid, "name": name, "display": display}


_RE_LETTER_PAZIENTE_APERTURA = re.compile(
    r"(ti invio (?:il|la) paziente )(P-[A-Z0-9]+)\b",
    flags=re.I,
)


def apply_paziente_display_to_letter(
    letter: str,
    *,
    display: str,
    paziente_id: Optional[str] = None,
) -> str:
    """Sostituisce «ti invio il/la paziente P-XXXX» con display (nome + codice) se noto."""
    t = str(letter or "")
    disp = str(display or "").strip()
    if not t.strip() or not disp:
        return t
    if disp.lower() in t.lower():
        return t
    pid = str(paziente_id or "").strip()

    def _repl(m: re.Match) -> str:
        code = str(m.group(2) or "")
        if pid and code.upper() != pid.upper():
            return m.group(0)
        return f"{m.group(1)}{disp}"

    return _RE_LETTER_PAZIENTE_APERTURA.sub(_repl, t, count=1)


def is_valid_lettera_collega(text: Any) -> bool:
    """True se la nota Step 4 è una lettera usabile (non stub / non dump)."""
    t = _normalize_prose(text)
    if not t or len(t) < 40:
        return False
    if "…" in t or t.endswith("..."):
        return False
    low = t.lower()
    if "egregio collega" not in low and "gentile collega" not in low:
        return False
    if low.count("situazione:") and low.count("cosa fare:"):
        # dump densificato, non lettera
        return False
    return True


def _letter_clinical_picture(scheda: Mapping[str, Any]) -> str:
    """1–3 periodi essenziali (quadro + andamento breve), senza mid-frase."""
    parts: List[str] = []
    qc = _clip_handoff(scheda.get("quadro_clinico"), max_len=320)
    if qc:
        parts.append(qc)
    andamento = _clip_handoff(scheda.get("andamento_sintomi"), max_len=200)
    if andamento and andamento.lower() not in (qc or "").lower():
        # lettera: al massimo un periodo aggiuntivo
        first = _clip_handoff(andamento, max_len=200)
        if first and first.lower() not in (qc or "").lower():
            parts.append(first)
    joined = " ".join(parts).strip()
    return _clip_handoff(joined, max_len=420) or joined


def _letter_red_flags_brief(scheda: Mapping[str, Any]) -> str:
    """Solo red flag critici, in prosa breve (niente yellow)."""
    bits: List[str] = []
    items = scheda.get("red_flags_items") or []
    if isinstance(items, list) and items:
        for it in items[:2]:
            if not isinstance(it, Mapping):
                continue
            seg = _clip_handoff(it.get("segnale"), max_len=140) or _strip_hanging_ellipsis(
                _normalize_prose(it.get("segnale"))
            )
            if not seg or len(seg) > 160 or seg.endswith(("…", "...")):
                continue
            act = _clip_handoff(it.get("azione"), max_len=100) or ""
            if act and len(act) <= 100:
                bits.append(f"{seg.rstrip('.')} ({act.rstrip('.')})")
            else:
                bits.append(seg.rstrip("."))
    else:
        for it in (scheda.get("red_flags") or [])[:2]:
            t = _clip_handoff(it, max_len=160) or _strip_hanging_ellipsis(_normalize_prose(it))
            if t and not t.endswith(("…", "...")):
                bits.append(t.rstrip("."))
    if not bits:
        return ""
    body = "; ".join(bits)
    if body and body[-1] not in ".!?":
        body += "."
    return f"Segnalo in particolare: {body}"


def _letter_actions_brief(
    scheda: Mapping[str, Any],
    *,
    azione_groups: Optional[Any] = None,
    note_operatore: Optional[str] = None,
) -> str:
    """
    Indicazioni terapeutiche per lettera collegiale — testo terapista completo.

    Preferisce ``scheda.piano`` etichettato (tutti i bucket), non 2×140 char
    da azione_groups (che tronca onde/laser/kinesi e spezza «dell'escursione»).
    """
    points: List[str] = []
    buckets = _parse_piano_labeled_buckets(scheda.get("piano"))
    for lab in _THERAPY_BUCKET_LABELS:
        body = buckets.get(lab) or ""
        if not body:
            continue
        prose = _therapist_bucket_prose(body, max_len=2400)
        if not prose:
            continue
        bit = prose.rstrip(".")
        if any(_is_near_same_prose(bit, p, min_overlap=0.72) for p in points):
            continue
        points.append(bit)

    if not points and isinstance(azione_groups, list):
        for g in azione_groups:
            if not isinstance(g, Mapping):
                continue
            kind = str(g.get("kind") or g.get("key") or "").strip().lower()
            title = str(g.get("title") or "").strip().lower()
            ok = kind in _THERAPY_AZIONE_KINDS or any(
                x in title
                for x in (
                    "seduta",
                    "casa",
                    "consigl",
                    "percorso",
                    "prescriz",
                    "accert",
                    "follow",
                    "monitor",
                    "trattamento",
                )
            )
            if not ok:
                continue
            for p in g.get("points") or []:
                prose = _therapist_bucket_prose(p, max_len=2400)
                if not prose:
                    continue
                bit = prose.rstrip(".")
                if any(_is_near_same_prose(bit, x, min_overlap=0.72) for x in points):
                    continue
                points.append(bit)

    # Nota operatore / nota clinica terapista non già nel piano
    note_extra = ""
    raw_note = str(note_operatore or "").strip()
    if raw_note:
        try:
            from application.smart.note_operatore_export import (
                format_note_operatore_block,
                note_operatore_already_covered,
            )

            corpus = " ".join(points) + " " + str(scheda.get("piano") or "")
            if not note_operatore_already_covered(raw_note, corpus):
                note_extra = format_note_operatore_block(raw_note)
        except Exception:
            note_extra = ""

    if not points and not note_extra:
        return ""
    if points:
        body = "; ".join(points)
        if body and body[-1] not in ".!?":
            body += "."
        lead = f"Per il collega può essere utile: {body}"
        if note_extra:
            return f"{lead}\n\n{note_extra}"
        return lead
    return note_extra


def _letter_signature_lines(professionista: Optional[Mapping[str, Any]]) -> List[str]:
    prof = format_professionista_refs(professionista if isinstance(professionista, Mapping) else None)
    lines = ["Cordiali saluti,"]
    if prof.get("display_name"):
        lines.append(str(prof["display_name"]))
    studio = str(prof.get("studio") or "").strip()
    if studio and studio.lower() not in " ".join(lines).lower():
        lines.append(studio)
    return lines


def ensure_lettera_signature(
    letter: str,
    *,
    professionista: Optional[Mapping[str, Any]] = None,
) -> str:
    """Aggancia mittente/studio se la lettera chiude solo con «Cordiali saluti»."""
    t = _normalize_prose(letter).rstrip()
    if not t:
        return t
    sig = _letter_signature_lines(professionista)
    # già firmata con nome?
    display = format_professionista_refs(
        professionista if isinstance(professionista, Mapping) else None
    ).get("display_name") or ""
    if display and display.lower() in t.lower():
        return t + ("\n" if not t.endswith("\n") else "")
    # sostituisci chiusura nuda
    if re.search(r"cordiali saluti[,.]?\s*$", t, flags=re.I):
        t = re.sub(r"\s*cordiali saluti[,.]?\s*$", "", t, flags=re.I).rstrip()
        t = t + "\n\n" + "\n".join(sig)
        return t + "\n"
    if "cordiali saluti" not in t.lower():
        t = t + "\n\n" + "\n".join(sig)
        return t + "\n"
    return t + ("\n" if not t.endswith("\n") else "")


def compose_lettera_collega(
    scheda: Optional[Mapping[str, Any]],
    *,
    paziente_id: str,
    professionista: Optional[Mapping[str, Any]] = None,
    articolo: str = "il",
    azione_groups: Optional[Any] = None,
    paziente_label: Optional[str] = None,
    note_operatore: Optional[str] = None,
) -> str:
    """
    Lettera collegiale breve (Nota PDF), deterministica dagli slot scheda.

    Identificativo: nome + codice se ``paziente_label`` noto, altrimenti solo codice.
    Periodi completi, no mid-frase «…». Indicazioni terapeutiche complete
    (piano + note operatore), senza taglio a 2×140 caratteri.
    """
    sc = scheda if isinstance(scheda, Mapping) else {}
    pid = str(paziente_id or "").strip() or "—"
    ident = format_paziente_ident_nota(pid, paziente_label)
    art = (articolo or "il").strip().lower()
    if art not in ("il", "la"):
        art = "il"

    blocks: List[str] = [
        "Egregio collega,",
        f"ti invio {art} paziente {ident['display']}.",
    ]
    picture = _letter_clinical_picture(sc)
    if picture:
        blocks.append(picture)
    rf = _letter_red_flags_brief(sc)
    if rf:
        blocks.append(rf)
    actions = _letter_actions_brief(
        sc, azione_groups=azione_groups, note_operatore=note_operatore
    )
    if actions:
        blocks.append(actions)
    blocks.append("\n".join(_letter_signature_lines(professionista)))
    return "\n\n".join(blocks).strip() + "\n"


def attach_nota_collega_to_scheda(
    scheda: Dict[str, Any],
    *,
    paziente_id: Optional[str] = None,
    professionista: Optional[Mapping[str, Any]] = None,
    articolo: str = "il",
    note_operatore: Optional[str] = None,
) -> Dict[str, Any]:
    """Persiste ``nota_collega`` sulla scheda Step 4 (in-place)."""
    if not isinstance(scheda, dict):
        return scheda
    pid = str(paziente_id or scheda.get("nota_collega_paziente_id") or "").strip()
    if not pid:
        # tenta dal testo già salvato
        m = re.search(r"\b(P-[A-Z0-9]+)\b", str(scheda.get("nota_collega") or ""), re.I)
        if m:
            pid = m.group(1)
    if not pid:
        return scheda
    letter = compose_lettera_collega(
        scheda,
        paziente_id=pid,
        professionista=professionista,
        articolo=articolo,
        note_operatore=note_operatore,
    )
    if is_valid_lettera_collega(letter):
        scheda["nota_collega"] = letter
        scheda["nota_collega_paziente_id"] = pid
    return scheda


def _ml_sig_lines(professionista: Optional[Mapping[str, Any]]) -> List[str]:
    """Chiusura formale (non «Cordiali saluti» collegiale)."""
    prof = format_professionista_refs(
        professionista if isinstance(professionista, Mapping) else None
    )
    lines = ["Il professionista sottoscritto,",]
    if prof.get("display_name"):
        lines.append(str(prof["display_name"]))
    studio = str(prof.get("studio") or "").strip()
    if studio and studio.lower() not in " ".join(lines).lower():
        lines.append(studio)
    return lines


def _ml_red_flags_clinical(scheda: Mapping[str, Any]) -> str:
    """Elementi clinici rilevanti (red flags) in prosa — non handoff terapeutico."""
    bits: List[str] = []
    items = scheda.get("red_flags_items") or []
    if isinstance(items, list) and items:
        for it in items[:4]:
            if not isinstance(it, Mapping):
                continue
            seg = _clip_handoff(it.get("segnale"), max_len=180) or _strip_hanging_ellipsis(
                _normalize_prose(it.get("segnale"))
            )
            if not seg or len(seg) > 200 or seg.endswith(("…", "...")):
                continue
            bits.append(seg.rstrip("."))
    else:
        for it in (scheda.get("red_flags") or [])[:4]:
            t = _clip_handoff(it, max_len=180) or _strip_hanging_ellipsis(_normalize_prose(it))
            if t and not t.endswith(("…", "...")):
                bits.append(t.rstrip("."))
    if not bits:
        return ""
    body = "; ".join(bits)
    if body and body[-1] not in ".!?":
        body += "."
    return (
        "Elementi clinici di particolare rilievo emersi nel percorso: "
        f"{body}"
    )


def compose_report_relazione_clinica(
    scheda: Optional[Mapping[str, Any]],
    *,
    paziente_id: str,
    paziente_label: Optional[str] = None,
    professionista: Optional[Mapping[str, Any]] = None,
    articolo: str = "il",
    data_seduta: Optional[str] = None,
    azione_groups: Optional[Any] = None,
    note_operatore: Optional[str] = None,
) -> str:
    """
    Relazione clinica narrativa formale (assicurazioni, commissioni, usi ufficiali).

    Fedeltà alla scheda Smart (Step 4): quadro, andamento distinto, decorso da
    «In seduta» se documenta recupero/trattamento, interpretazione, red flags,
    e indicazioni di trattamento (Casa·Consigli·Percorso·Follow-up) in prosa
    formale — non tono handoff «Cosa fare» / bullet operativi.
    Include ``note_operatore`` digitato dal terapista se non già nel piano/scheda
    (testo confermato ≠ inventiva AI).
    Dedup solo di ripetizioni quasi identiche — non snellire via fatti distinti.
    Niente label medico-legale/forense.
    """
    sc = scheda if isinstance(scheda, Mapping) else {}
    pid = str(paziente_id or "").strip() or "—"
    ident = format_paziente_ident_nota(pid, paziente_label)
    art = (articolo or "il").strip().lower()
    if art not in ("il", "la"):
        art = "il"
    al_art = "alla" if art == "la" else "al"

    blocks: List[str] = []
    if data_seduta:
        blocks.append(
            f"Relazione clinica riferita alla seduta del {data_seduta}, "
            f"relativa {al_art} paziente {ident['display']}."
        )
    else:
        blocks.append(
            f"Relazione clinica relativa {al_art} paziente {ident['display']}."
        )

    accumulated = ""

    # 1) Quadro — periodi completi, budget generoso (fedeltà scheda)
    quadro = _prose_from_scheda(sc.get("quadro_clinico"), max_len=1200)
    accumulated = _append_if_distinct(blocks, quadro, accumulated=accumulated)

    # 2) Andamento / filo rosso — solo periodi distinti dal quadro
    andamento = _prose_from_scheda(sc.get("andamento_sintomi"), max_len=1200)
    accumulated = _append_if_distinct(blocks, andamento, accumulated=accumulated)

    # 3) Decorso da piano «In seduta» (recupero mesi trattamento se in scheda)
    course = _extract_piano_in_seduta_course(sc.get("piano"))
    accumulated = _append_if_distinct(blocks, course, accumulated=accumulated)

    # 4) Red flags come elementi clinici (non handoff terapeutico)
    rf = _ml_red_flags_clinical(sc)
    if rf and not _is_near_same_prose(rf, accumulated, min_overlap=0.70):
        blocks.append(rf)
        accumulated = (accumulated + " " + rf).strip()

    # 5) Interpretazione / lettura — se distinta
    interp = _prose_from_scheda(sc.get("interpretazione"), max_len=800)
    accumulated = _append_if_distinct(blocks, interp, accumulated=accumulated)

    # 6) Indicazioni di trattamento (In seduta·Percorso·Casa·… documentati)
    # Dedup a livello di periodo (non token-overlap sul blocco intero): altrimenti
    # «Terapia manuale…» già in decorso sopprime onde/laser/kinesi del piano.
    indicazioni = _extract_indicazioni_trattamento(
        sc.get("piano"), azione_groups=azione_groups
    )
    if indicazioni:
        lead = ""
        body_ind = indicazioni
        low_ind = indicazioni.lower()
        prefix = "indicazioni di trattamento:"
        if low_ind.startswith(prefix):
            lead = indicazioni[: len(prefix)] + " "
            body_ind = indicazioni[len(prefix) :].strip()
        distinct_ind = _distinct_scheda_sentences(body_ind, accumulated)
        if distinct_ind:
            block_ind = f"{lead}{distinct_ind}" if lead else distinct_ind
            blocks.append(block_ind)
            accumulated = (accumulated + " " + distinct_ind).strip()

    # 7) Note cliniche operatore (terapista) — se non già coperte da piano/scheda.
    # Mai usare near_same sul blocco intero: una frase breve in accumulo non deve
    # cancellare edema/RM/onde/laser/kinesi della nota.
    try:
        from application.smart.note_operatore_export import (
            format_note_operatore_block,
            note_operatore_already_covered,
        )

        raw_note = str(note_operatore or "").strip()
        if raw_note and not note_operatore_already_covered(
            raw_note, accumulated + " " + str(sc.get("piano") or "")
        ):
            note_block = format_note_operatore_block(raw_note)
            if note_block:
                blocks.append(note_block)
                accumulated = (accumulated + " " + note_block).strip()
    except Exception:
        pass

    if len(blocks) <= 1:
        blocks.append(
            "Al momento non risultano elementi clinici strutturati sufficienti "
            "nella scheda Smart per una relazione completa."
        )

    body_check = "\n\n".join(blocks[1:] if len(blocks) > 1 else blocks)
    if "…" in body_check or "..." in body_check:
        # Rete di sicurezza: togli qualsiasi ellissi residua dai blocchi clinici
        cleaned: List[str] = [blocks[0]]
        for b in blocks[1:]:
            if b.startswith("La presente relazione"):
                cleaned.append(b)
                continue
            if "\n" in b and b.startswith("Il professionista"):
                cleaned.append(b)
                continue
            safe = _prose_from_scheda(b.replace("…", " ").replace("...", " "), max_len=1200)
            if safe:
                cleaned.append(safe)
            elif "Elementi clinici di particolare rilievo" in b:
                cleaned.append(b.replace("…", "").replace("...", ""))
        blocks = cleaned

    blocks.append(
        "La presente relazione costituisce una sintesi descrittiva dell'iter clinico "
        "documentato e non sostituisce la cartella clinica."
    )
    blocks.append("\n".join(_ml_sig_lines(professionista)))
    return "\n\n".join(blocks).strip() + "\n"


# Alias retrocompatibili (nome storico prodotto)
compose_report_medico_legale = compose_report_relazione_clinica


def build_relazione_clinica_report(
    quadro: Mapping[str, Any],
    *,
    seduta: Optional[Mapping[str, Any]] = None,
    paziente_label: Optional[str] = None,
    operatore: Optional[str] = None,
    professionista: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Report formale «Relazione clinica» (assicurazioni, commissioni, usi ufficiali).

    Separato da ``build_handoff_report`` (nota collega): non usa ``nota_collega``
    né tono handoff; include però le indicazioni di trattamento documentate
    in scheda (Casa/Consigli/Percorso/Follow-up) in prosa formale.
    """
    scheda = quadro.get("scheda") if isinstance(quadro, Mapping) else None
    if not isinstance(scheda, dict):
        scheda = {}
    seduta = seduta if isinstance(seduta, Mapping) else {}

    pid = str(seduta.get("paziente_id") or "").strip()
    ident = format_paziente_ident_nota(pid, paziente_label)
    data_seduta = _format_data_seduta(seduta.get("data_colloquio"))

    meta_bits: List[str] = [
        f"Paziente {ident['display']}",
        "Relazione clinica",
    ]
    if data_seduta:
        meta_bits.append(f"seduta {data_seduta}")

    prof_map = professionista
    if not isinstance(prof_map, Mapping) and operatore:
        prof_map = {"username": operatore}
    prof = format_professionista_refs(prof_map if isinstance(prof_map, Mapping) else None)
    if prof.get("meta_bits"):
        meta_bits.append(f"a cura di {prof['meta_bits']}")
    elif operatore:
        meta_bits.append(f"a cura di {operatore}")
    meta_line = " · ".join(meta_bits)

    sesso_raw = seduta.get("sesso")
    paziente_obj = seduta.get("paziente")
    if not sesso_raw and isinstance(paziente_obj, Mapping):
        sesso_raw = paziente_obj.get("sesso")
    articolo = articolo_paziente_from_sesso(sesso_raw)

    note_op = ""
    try:
        from application.smart.note_operatore_export import resolve_note_operatore_export

        note_op = resolve_note_operatore_export(seduta)
    except Exception:
        note_op = ""

    body = compose_report_relazione_clinica(
        scheda,
        paziente_id=pid or "—",
        paziente_label=paziente_label,
        professionista=prof_map if isinstance(prof_map, Mapping) else None,
        articolo=articolo,
        data_seduta=data_seduta,
        azione_groups=quadro.get("azione_groups") if isinstance(quadro, Mapping) else None,
        note_operatore=note_op or None,
    )

    plain_lines = [meta_line, "", body.strip(), ""]
    return {
        "title": "Relazione clinica",
        "meta_line": meta_line,
        "data_seduta": data_seduta,
        "paziente_display": ident["display"],
        "professionista": prof,
        "letter_body": body,
        "plain_text": "\n".join(plain_lines).strip() + "\n",
        "has_content": bool(body.strip()),
    }


build_medico_legale_report = build_relazione_clinica_report


def genera_pdf_relazione_clinica_smart(
    *,
    seduta: Mapping[str, Any],
    quadro: Mapping[str, Any],
    paziente_label: Optional[str] = None,
    operatore: Optional[str] = None,
    professionista: Optional[Mapping[str, Any]] = None,
) -> bytes:
    """PDF «Relazione clinica» formale (assicurazioni, commissioni, usi ufficiali).

    Branding: header logo studio; footer Stampato + logo aNETomy.
    """
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    report = build_relazione_clinica_report(
        quadro if isinstance(quadro, Mapping) else {},
        seduta=seduta,
        paziente_label=paziente_label,
        operatore=operatore,
        professionista=professionista,
    )

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.7 * cm,
        rightMargin=1.7 * cm,
        topMargin=1.5 * cm,
        bottomMargin=2.2 * cm,
    )
    styles = getSampleStyleSheet()
    title_s = ParagraphStyle(
        "RcTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0f172a"),
        alignment=TA_CENTER,
        spaceAfter=4,
        leading=18,
    )
    meta = ParagraphStyle(
        "RcMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#64748b"),
        alignment=TA_CENTER,
        spaceAfter=10,
        leading=11,
    )
    body = ParagraphStyle(
        "RcBody",
        parent=styles["Normal"],
        fontSize=10,
        textColor=colors.HexColor("#1f2937"),
        alignment=TA_LEFT,
        leading=14.5,
        spaceAfter=8,
    )
    note = ParagraphStyle(
        "RcNote",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.HexColor("#64748b"),
        alignment=TA_CENTER,
        leading=10,
    )

    story: List[Any] = []
    _append_studio_logo_header(story, professionista)
    story.append(Paragraph(_esc_pdf("Relazione clinica"), title_s))
    story.append(Paragraph(_esc_pdf(report.get("meta_line") or ""), meta))
    story.append(
        _section_banner(
            "Documento clinico",
            fill="#f0fdfa",
            styles_title=ParagraphStyle(
                "RcBanner",
                parent=styles["Normal"],
                fontSize=10,
                textColor=colors.HexColor("#0f172a"),
                leading=13,
            ),
        )
    )
    story.append(Spacer(1, 0.22 * cm))

    letter = str(report.get("letter_body") or "").strip()
    if letter:
        for block in re.split(r"\n\s*\n", letter):
            para = block.strip()
            if not para:
                continue
            story.append(Paragraph(_esc_pdf(para), body))
    else:
        story.append(
            Paragraph(
                "Relazione non ancora disponibile. Completa o rigenera la scheda Smart.",
                body,
            )
        )

    story.append(Spacer(1, 0.35 * cm))
    story.append(
        Paragraph(
            "<i>Documento descrittivo dell'iter clinico. Non sostituisce la "
            "cartella clinica.</i>",
            note,
        )
    )
    footer_cb = _smart_pdf_footer_callback(data_seduta=report.get("data_seduta"))
    doc.build(story, onFirstPage=footer_cb, onLaterPages=footer_cb)
    return buf.getvalue()


genera_pdf_medico_legale_smart = genera_pdf_relazione_clinica_smart


def build_handoff_report(
    quadro: Mapping[str, Any],
    *,
    seduta: Optional[Mapping[str, Any]] = None,
    paziente_label: Optional[str] = None,
    operatore: Optional[str] = None,
    professionista: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Nota breve per un collega (handoff terapeutico), non dump della pagina Smart.

    Dual output:
    - ``plain_text`` / ``sections``: copia densificata (Situazione / Attenzione / Cosa fare)
    - ``letter_body`` / ``pdf_sections``: lettera collegiale per Nota PDF
      (preferisce ``scheda.nota_collega`` da Step 4; fallback compose)

    Per relazione clinica formale usare ``build_relazione_clinica_report``
    (prodotto separato).

    Identificazione paziente: ``paziente_label`` (nome) + ``seduta["paziente_id"]``
    quando l'anagrafica è disponibile. Senza label resta solo il codice.

    Meta testata: ``Paziente Nome (CODE) · Sintesi Clinica al giorno DD/MM/YYYY · da Nome · …``
    """
    scheda = quadro.get("scheda") if isinstance(quadro, Mapping) else None
    if not isinstance(scheda, dict):
        scheda = {}
    seduta = seduta if isinstance(seduta, Mapping) else {}

    pid = str(seduta.get("paziente_id") or "").strip()
    ident = format_paziente_ident_nota(pid, paziente_label)
    data_seduta = _format_data_seduta(seduta.get("data_colloquio"))
    sintesi = (
        f"Sintesi Clinica al giorno {data_seduta}"
        if data_seduta
        else "Sintesi Clinica"
    )
    meta_bits: List[str] = [f"Paziente {ident['display']}", sintesi]

    prof_map = professionista
    if not isinstance(prof_map, Mapping) and operatore:
        prof_map = {"username": operatore}
    prof = format_professionista_refs(prof_map if isinstance(prof_map, Mapping) else None)
    if prof.get("meta_bits"):
        meta_bits.append(f"da {prof['meta_bits']}")
    elif operatore:
        meta_bits.append(f"da {operatore}")
    meta_line = " · ".join(meta_bits)

    sections: List[Dict[str, str]] = []

    situazione_parts: List[str] = []
    qc = _clip_handoff(scheda.get("quadro_clinico"), max_len=560)
    if qc:
        situazione_parts.append(qc)
    andamento = _clip_handoff(scheda.get("andamento_sintomi"), max_len=360)
    if andamento and andamento.lower() not in (qc or "").lower():
        situazione_parts.append(andamento)
    if situazione_parts:
        sections.append({"title": "Situazione", "text": "\n".join(situazione_parts)})

    attenzione: List[str] = []
    items = scheda.get("red_flags_items") or []
    if isinstance(items, list) and items:
        for it in items[:4]:
            if not isinstance(it, Mapping):
                continue
            seg = _clip_handoff(it.get("segnale"), max_len=220)
            if not seg:
                # segnale spesso senza punto: accetta riga intera breve
                seg = _strip_hanging_ellipsis(_normalize_prose(it.get("segnale")))
                if len(seg) > 220:
                    seg = ""
            if not seg:
                continue
            act = _clip_handoff(it.get("azione"), max_len=160) or _strip_hanging_ellipsis(
                _normalize_prose(it.get("azione"))
            )
            if act and len(act) > 160:
                act = _clip_handoff(act + ("." if act[-1:] not in ".!?" else ""), max_len=160) or act
            line = seg
            if act:
                line += f" → {act}"
            attenzione.append(f"• {line}")
    else:
        for it in (scheda.get("red_flags") or [])[:4]:
            t = _clip_handoff(it, max_len=240) or _strip_hanging_ellipsis(_normalize_prose(it))
            if t and not t.endswith(("…", "...")):
                attenzione.append(f"• {t}")
    for it in (scheda.get("yellow_flags") or [])[:3]:
        t = _clip_handoff(it, max_len=200) or _strip_hanging_ellipsis(_normalize_prose(it))
        if t and not t.endswith(("…", "...")):
            attenzione.append(f"• (attenzione) {t}")
    if attenzione:
        sections.append({"title": "Attenzione", "text": "\n".join(attenzione)})

    interp = _clip_handoff(scheda.get("interpretazione"), max_len=360)
    if interp:
        sections.append({"title": "Lettura", "text": interp})

    fare: List[str] = []
    # Preferisci piano etichettato completo (terapista) — no taglio 220/8.
    buckets_fare = _parse_piano_labeled_buckets(scheda.get("piano"))
    for lab in _THERAPY_BUCKET_LABELS:
        body = buckets_fare.get(lab) or ""
        if not body:
            continue
        prose = _therapist_bucket_prose(body, max_len=2400)
        if not prose:
            continue
        fare.append(f"• {lab}: {prose}")
    if not fare:
        for g in quadro.get("azione_groups") or []:
            if not isinstance(g, Mapping):
                continue
            kind_title = str(g.get("title") or "").strip()
            for p in g.get("points") or []:
                prose = _therapist_bucket_prose(p, max_len=2400)
                if not prose:
                    continue
                if kind_title and kind_title.lower() not in prose.lower():
                    fare.append(f"• {kind_title}: {prose}")
                else:
                    fare.append(f"• {prose}")
    if fare:
        sections.append({"title": "Cosa fare", "text": "\n".join(fare)})

    # Data seduta già nella meta («Sintesi Clinica al giorno …»); niente riga Seduta duplicata.
    lines = [
        meta_line,
        "",
    ]
    for sec in sections:
        lines.append(f"{sec['title']}:")
        lines.append(sec["text"])
        lines.append("")
    lines.append("— Nota operativa per il collega; non sostituisce la cartella clinica.")
    plain = "\n".join(lines).strip() + "\n"

    # Lettera PDF: preferisci prodotto Step 4; altrimenti compose dagli slot.
    sesso_raw = seduta.get("sesso")
    paziente_obj = seduta.get("paziente")
    if not sesso_raw and isinstance(paziente_obj, Mapping):
        sesso_raw = paziente_obj.get("sesso")
    articolo = articolo_paziente_from_sesso(sesso_raw)
    pid_letter = pid or str(scheda.get("nota_collega_paziente_id") or "").strip()
    stored = scheda.get("nota_collega") or scheda.get("lettera_collega")
    letter_from_step4 = bool(is_valid_lettera_collega(stored))
    if letter_from_step4:
        letter_body = ensure_lettera_signature(
            str(stored),
            professionista=prof_map if isinstance(prof_map, Mapping) else None,
        )
    else:
        note_op = ""
        try:
            from application.smart.note_operatore_export import resolve_note_operatore_export

            note_op = resolve_note_operatore_export(seduta)
        except Exception:
            note_op = ""
        letter_body = compose_lettera_collega(
            scheda,
            paziente_id=pid_letter or "—",
            professionista=prof_map if isinstance(prof_map, Mapping) else None,
            articolo=articolo,
            azione_groups=quadro.get("azione_groups") if isinstance(quadro, Mapping) else None,
            paziente_label=paziente_label,
            note_operatore=note_op or None,
        )
    # Nota già salvata con solo codice: arricchisci apertura con nome se disponibile.
    letter_body = apply_paziente_display_to_letter(
        letter_body,
        display=ident["display"],
        paziente_id=pid_letter or ident.get("pid") or None,
    )
    # pdf_sections: un unico blocco narrativo (no titoli densificati)
    pdf_sections: List[Dict[str, str]] = []
    if letter_body.strip():
        pdf_sections.append({"title": "", "text": letter_body.strip()})

    return {
        "title": "Sintesi Clinica",
        "meta_line": meta_line,
        "data_seduta": data_seduta,
        "paziente_display": ident["display"],
        "professionista": prof,
        "sections": sections,
        "plain_text": plain,
        "letter_body": letter_body,
        "pdf_sections": pdf_sections,
        "letter_from_step4": letter_from_step4,
        "has_content": bool(sections or letter_body.strip()),
    }


def _scheda_sections_for_pdf(quadro: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Retrocompat: sezioni densificate handoff (non lettera PDF)."""
    return list(build_handoff_report(quadro).get("sections") or [])


def genera_pdf_report_smart(
    *,
    seduta: Mapping[str, Any],
    quadro: Mapping[str, Any],
    paziente_label: Optional[str] = None,
    operatore: Optional[str] = None,
    professionista: Optional[Mapping[str, Any]] = None,
) -> bytes:
    """PDF breve da inviare a un collega — lettera collegiale, non dump densificato.

    Branding: header logo studio; footer Stampato + logo aNETomy.
    """
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    handoff = build_handoff_report(
        quadro if isinstance(quadro, Mapping) else {},
        seduta=seduta,
        paziente_label=paziente_label,
        operatore=operatore,
        professionista=professionista,
    )

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.7 * cm,
        rightMargin=1.7 * cm,
        topMargin=1.5 * cm,
        # Piè riservato al brand aNETomy (canvas footer).
        bottomMargin=2.2 * cm,
    )
    styles = getSampleStyleSheet()
    title_s = ParagraphStyle(
        "HandoffTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0f172a"),
        alignment=TA_CENTER,
        spaceAfter=4,
        leading=18,
    )
    meta = ParagraphStyle(
        "HandoffMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#64748b"),
        alignment=TA_CENTER,
        spaceAfter=10,
        leading=11,
    )
    body = ParagraphStyle(
        "HandoffBody",
        parent=styles["Normal"],
        fontSize=10,
        textColor=colors.HexColor("#1f2937"),
        alignment=TA_LEFT,
        leading=14.5,
        spaceAfter=8,
    )
    note = ParagraphStyle(
        "HandoffNote",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.HexColor("#64748b"),
        alignment=TA_CENTER,
        leading=10,
    )

    story: List[Any] = []
    # Header: solo logo professionista/studio. Brand aNETomy → footer.
    _append_studio_logo_header(story, professionista)
    story.append(Paragraph(_esc_pdf(handoff.get("title") or "Sintesi Clinica"), title_s))
    # Meta: paziente + Sintesi al giorno + refs. Data stampa solo in footer.
    story.append(Paragraph(_esc_pdf(handoff.get("meta_line") or "Sintesi Clinica"), meta))
    story.append(
        _section_banner(
            "Nota per il collega",
            fill="#ecfdf5",
            styles_title=ParagraphStyle(
                "HandoffBanner",
                parent=styles["Normal"],
                fontSize=10,
                textColor=colors.HexColor("#0f172a"),
                leading=13,
            ),
        )
    )
    story.append(Spacer(1, 0.22 * cm))

    letter = str(handoff.get("letter_body") or "").strip()
    if letter:
        for block in re.split(r"\n\s*\n", letter):
            para = block.strip()
            if not para:
                continue
            story.append(Paragraph(_esc_pdf(para), body))
    else:
        story.append(
            Paragraph(
                "Nota non ancora disponibile. Completa o rigenera la scheda Smart.",
                body,
            )
        )

    story.append(Spacer(1, 0.35 * cm))
    story.append(
        Paragraph(
            "<i>Nota operativa per il collega. Non sostituisce SOAP né cartella clinica.</i>",
            note,
        )
    )
    footer_cb = _smart_pdf_footer_callback(data_seduta=handoff.get("data_seduta"))
    doc.build(story, onFirstPage=footer_cb, onLaterPages=footer_cb)
    return buf.getvalue()
