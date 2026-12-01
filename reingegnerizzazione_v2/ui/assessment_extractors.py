from __future__ import annotations


def _coerce_number(value: object) -> float | None:
    """Converte stringhe tipo '8', '8/10', '8,5' in float. Ritorna None se non parseable."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        import re

        m = re.search(r"(-?\d+(?:[.,]\d+)?)", value.strip())
        if not m:
            return None
        try:
            return float(m.group(1).replace(",", "."))
        except (TypeError, ValueError):
            return None
    return None


def _clamp_0_10(x: float) -> float:
    return 0.0 if x < 0.0 else 10.0 if x > 10.0 else x


def _phs_raw_from_assessment(assessment: dict) -> object:
    """PHS da assessment; vas_medio solo legacy se manca vah/phs."""
    if not isinstance(assessment, dict):
        return None
    raw = assessment.get("phs")
    if raw is None:
        raw = assessment.get("vah")
    if raw is None:
        return assessment.get("vas_medio")
    return raw


def estrai_phs_num_or_none(assessment: dict, *, clamp_0_10: bool = True) -> float | None:
    """
    Estrae PHS come numero robusto (float) o None.

    Sorgente legacy: preferisce `phs`/`vah`; fallback a `vas_medio` solo se assenti.
    """
    if not isinstance(assessment, dict):
        return None
    raw = _phs_raw_from_assessment(assessment)
    val = _coerce_number(raw)
    if val is None:
        return None
    return _clamp_0_10(val) if clamp_0_10 else val


def estrai_phs_legacy_fallback(assessment: dict) -> object:
    """
    Estrae PHS per UI legacy dashboard.

    Comportamento invariato rispetto ai punti legacy in `ui/dashboard.py`:
    - preferisce `vah`
    - fallback a `vas_medio` (legacy: in vecchi dati poteva contenere PHS)
    - se non presente ritorna "N/D" (non None) perché molte UI fanno `.../10`
    - stringhe numeriche (`"5"`, `"8/10"`) → numero per confronti e slider
    """

    if not isinstance(assessment, dict):
        return "N/D"
    raw = _phs_raw_from_assessment(assessment)
    if raw is None or raw == "":
        return "N/D"
    val = _coerce_number(raw)
    if val is not None:
        return int(val) if val == int(val) else val
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return "N/D"


_PRIORITA_CLINICA_ETICHETTE = ("Bassa", "Media", "Alta", "Urgente")
_PRIORITA_CLINICA_MAX_LABEL_LEN = 32


def _infer_priorita_da_testo(cur: str) -> str | None:
    """Mappa keyword brevi → etichetta lista; None se non riconosciuta."""
    u = cur.upper()
    if "URGENT" in u:
        return "Urgente"
    if "ALTA" in u or "HIGH" in u:
        return "Alta"
    if "MEDIA" in u or "MODERAT" in u:
        return "Media"
    if "BASSA" in u or "LOW" in u:
        return "Bassa"
    return None


def estrai_priorita_clinica_display(assessment: dict) -> object:
    """
    Estrae `priorita_clinica` per UI compatta (liste, timeline, KPI).

    Accetta solo etichette corte (Bassa/Media/Alta/Urgente). Testo narrativo
    erroneamente salvato nel campo (es. obiettivi terapeutici da browser path)
    non viene mostrato per intero: si inferisce l'etichetta se possibile, altrimenti N/D.
    """

    if not isinstance(assessment, dict):
        return "N/D"
    raw = assessment.get("priorita_clinica")
    if raw is None or raw == "":
        return "N/D"
    cur = str(raw).strip()
    if not cur:
        return "N/D"
    low = cur.lower()
    if low in ("n/d", "nd", "—", "-"):
        return "N/D"
    for opt in _PRIORITA_CLINICA_ETICHETTE:
        if low == opt.lower():
            return opt
    inferred = _infer_priorita_da_testo(cur)
    if inferred and len(cur) <= _PRIORITA_CLINICA_MAX_LABEL_LEN:
        return inferred
    if len(cur) <= _PRIORITA_CLINICA_MAX_LABEL_LEN:
        return cur
    return inferred or "N/D"


def estrai_phs_number_default(assessment: dict, default: int = 5) -> int:
    """
    Estrae un valore numerico (int) per widget che richiedono un numero.

    Replica la logica legacy:
    `int(assessment.get('vah') or assessment.get('vas_medio', default))` se presente, altrimenti default.
    """

    if not isinstance(assessment, dict):
        return int(default)
    raw = assessment.get("vah")
    if raw is None:
        raw = assessment.get("vas_medio")
    if raw is None:
        return int(default)
    val = _coerce_number(raw)
    if val is not None:
        return int(round(val))
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


def estrai_phs_raw_with_phs_fallback(assessment: dict) -> object:
    """
    Estrae PHS “raw” con fallback `phs → vah → vas_medio`.
    Utile per punti legacy che già considerano anche `phs`.
    """

    if not isinstance(assessment, dict):
        return None
    return _phs_raw_from_assessment(assessment)

