# -*- coding: utf-8 -*-
"""Metadati FSE allegati alla SOAP clinica (PDF / coda Anagrafica).

I campi vivono in `soap["fse_metadata"]` e in session_state UI; questa helper
raccoglie/normalizza e fa merge senza toccare S/O/A/P clinici.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, MutableMapping, Optional, Sequence

FSE_TIPO_DOCUMENTO_OPTIONS: Sequence[str] = (
    "Valutazione (anamnestica/funzionale)",
    "Relazione di trattamento",
    "Follow-up (aggiornamento clinico)",
    "Relazione di dimissione",
    "Relazione/Referto (SOAP)",
)

FSE_SETTING_OPTIONS: Sequence[str] = ("N/D", "Studio", "Domicilio", "Struttura", "Altro")


def _as_lines(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x).strip() for x in value if x not in (None, "")]
    text = str(value).strip()
    if not text:
        return []
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _lines_to_text(value: Any) -> str:
    return "\n".join(_as_lines(value))


def normalize_fse_metadata(raw: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Normalizza un dict metadati FSE (da SOAP, session o form)."""
    src = dict(raw or {})
    tipo = str(src.get("tipo_documento") or "").strip() or "Relazione/Referto (SOAP)"
    setting = str(src.get("setting") or "").strip() or "N/D"
    durata = src.get("durata_minuti")
    try:
        durata_i = int(durata) if durata not in (None, "") else None
    except (TypeError, ValueError):
        durata_i = None
    data_prest = src.get("data_prestazione")
    data_prest_s = str(data_prest).strip() if data_prest not in (None, "") else None
    return {
        "tipo_documento": tipo,
        "data_prestazione": data_prest_s,
        "setting": setting,
        "durata_minuti": durata_i,
        "include_cf_in_pdf": bool(src.get("include_cf_in_pdf")),
        "tecniche": _as_lines(src.get("tecniche")),
        "strumenti": _as_lines(src.get("strumenti")),
        "obiettivi": _as_lines(src.get("obiettivi")),
        "prossimi_passi": _as_lines(src.get("prossimi_passi")),
    }


def collect_fse_metadata_from_session(session: Mapping[str, Any], analisi_id: Any) -> Dict[str, Any]:
    """Legge i widget Streamlit `fse_*_{analisi_id}` e restituisce metadati normalizzati."""
    aid = analisi_id

    def _get(suffix: str, default: Any = None) -> Any:
        return session.get(f"fse_{suffix}_{aid}", default)

    return normalize_fse_metadata(
        {
            "tipo_documento": _get("tipo_documento"),
            "data_prestazione": _get("data_prestazione") or None,
            "setting": _get("setting"),
            "durata_minuti": _get("durata_min"),
            "include_cf_in_pdf": _get("include_cf_pdf"),
            "tecniche": _get("tecniche") or "",
            "strumenti": _get("strumenti") or "",
            "obiettivi": _get("obiettivi") or "",
            "prossimi_passi": _get("prossimi") or "",
        }
    )


def widget_defaults_from_soap(
    soap: Optional[Mapping[str, Any]],
    *,
    data_prestazione_fallback: str = "",
    tecniche_fallback: str = "",
    prossimi_fallback: str = "",
) -> Dict[str, Any]:
    """Valori iniziali widget: preferisce `soap['fse_metadata']`, poi fallback da plan/colloquio."""
    saved = normalize_fse_metadata((soap or {}).get("fse_metadata") if isinstance(soap, Mapping) else None)
    has_saved = isinstance((soap or {}).get("fse_metadata"), Mapping) and bool((soap or {}).get("fse_metadata"))

    tipo = saved["tipo_documento"] if has_saved else "Relazione/Referto (SOAP)"
    try:
        tipo_idx = list(FSE_TIPO_DOCUMENTO_OPTIONS).index(tipo)
    except ValueError:
        tipo_idx = 4

    setting = saved["setting"] if has_saved else "Studio"
    try:
        setting_idx = list(FSE_SETTING_OPTIONS).index(setting)
    except ValueError:
        setting_idx = 1

    data_prest = saved.get("data_prestazione") or data_prestazione_fallback or ""
    durata = saved.get("durata_minuti")
    if durata is None:
        durata = 45

    tecniche = _lines_to_text(saved.get("tecniche")) if has_saved else (tecniche_fallback or "")
    strumenti = _lines_to_text(saved.get("strumenti")) if has_saved else ""
    obiettivi = _lines_to_text(saved.get("obiettivi")) if has_saved else ""
    prossimi = (
        _lines_to_text(saved.get("prossimi_passi")) if has_saved else (prossimi_fallback or "")
    )

    return {
        "include_cf_in_pdf": bool(saved.get("include_cf_in_pdf")) if has_saved else False,
        "tipo_documento": tipo,
        "tipo_documento_index": tipo_idx,
        "data_prestazione": str(data_prest or ""),
        "setting": setting,
        "setting_index": setting_idx,
        "durata_minuti": int(durata) if durata is not None else 45,
        "tecniche": tecniche,
        "strumenti": strumenti,
        "obiettivi": obiettivi,
        "prossimi_passi": prossimi,
    }


def ensure_fse_session_defaults(
    session: MutableMapping[str, Any],
    analisi_id: Any,
    defaults: Mapping[str, Any],
) -> None:
    """Inizializza le chiavi session una sola volta (evita reset su edit Streamlit)."""
    aid = analisi_id
    mapping = {
        f"fse_include_cf_pdf_{aid}": defaults.get("include_cf_in_pdf", False),
        f"fse_tipo_documento_{aid}": defaults.get("tipo_documento", "Relazione/Referto (SOAP)"),
        f"fse_data_prestazione_{aid}": defaults.get("data_prestazione", ""),
        f"fse_setting_{aid}": defaults.get("setting", "Studio"),
        f"fse_durata_min_{aid}": defaults.get("durata_minuti", 45),
        f"fse_tecniche_{aid}": defaults.get("tecniche", ""),
        f"fse_strumenti_{aid}": defaults.get("strumenti", ""),
        f"fse_obiettivi_{aid}": defaults.get("obiettivi", ""),
        f"fse_prossimi_{aid}": defaults.get("prossimi_passi", ""),
    }
    for key, val in mapping.items():
        if key not in session:
            session[key] = val


def merge_fse_metadata_into_soap(
    soap: Optional[Mapping[str, Any]],
    meta: Mapping[str, Any],
) -> Dict[str, Any]:
    """Copia soap e imposta `fse_metadata` normalizzato."""
    out = dict(soap or {})
    out["fse_metadata"] = normalize_fse_metadata(meta)
    return out
