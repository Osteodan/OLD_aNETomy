# -*- coding: utf-8 -*-
"""
Proiezione deterministica Step 1 → SOAP S (ANETOMY A+B).

Step 1 (``estratto_strutturato`` + narrativa) è la fonte di verità; SOAP S è
prosa clinica impersonale completa (non elenco puntato, non Contesto→S).

Abilitazione: ``Config.SOAP_DETERMINISTIC_BODY_FROM_STEP1_ENABLED`` (default on).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

STEP1_ESTRATTO_UI_SECTIONS: tuple[tuple[str, str], ...] = (
    ("Sintomi attuali", "sintomi_attuali"),
    ("Sintomi invariati (baseline)", "sintomi_invariati_rispetto_baseline"),
    ("Evoluzione rispetto seduta precedente", "evoluzione_rispetto_seduta_precedente"),
    ("Storia recente del problema", "storia_recente_problema_attuale"),
    ("Anamnesi patologica remota", "anamnesi_patologica_remota"),
    ("Comorbidità e terapia cronica", "farmaci_comorbidita_fattori_rischio"),
    ("Fattori aggravanti", "fattori_aggravanti"),
    ("Fattori allevianti", "fattori_allevianti"),
    ("Esami e referti citati", "esami_referti_citati"),
    ("Reperti obiettivi (terapista)", "reperti_obiettivi_terapista"),
)


def soap_deterministic_projection_enabled() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_DETERMINISTIC_BODY_FROM_STEP1_ENABLED", True))
    except Exception:
        return True


def _transcript_step1(step1_parsed: Dict[str, Any]) -> str:
    return str(
        step1_parsed.get("_testo_colloquio_grezzo")
        or step1_parsed.get("testo_colloquio_grezzo")
        or step1_parsed.get("_testo_colloquio_per_tipo")
        or step1_parsed.get("testo_sorgente")
        or ""
    ).strip()


def descrizione_sintomi_proiezione_deterministica(
    step1_parsed: Dict[str, Any],
    *,
    compose_mode: str = "prima_visita",
) -> str:
    """
    Sintomi riferiti = prosa clinica impersonale da array Step 1
    (tutti i sintomi in ordine di estratto/colloquio).
    """
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return ""
    try:
        from core.step1_longitudinale import (
            format_motivo_descrizione,
            is_seduta_evolutiva,
            motivo_sintomi_da_estratto,
        )
    except Exception:
        return ""

    evo = compose_mode == "evolutiva" or bool(is_seduta_evolutiva(step1_parsed))
    tipo_val = None
    try:
        from core.seduta_percorso_clinico import tipo_seduta_da_step1

        ts = tipo_seduta_da_step1(step1_parsed)
        tipo_val = ts.value if ts else None
    except Exception:
        pass

    lines = motivo_sintomi_da_estratto(
        estr,
        evolutiva=evo,
        tipo_seduta_percorso=tipo_val,
    )
    if not lines:
        return ""

    try:
        from core.lateralita_chiarimenti_anamnesi import applica_lateralita_su_righe_sintomi

        lines = applica_lateralita_su_righe_sintomi(
            lines,
            step1_parsed,
            transcript=_transcript_step1(step1_parsed),
            espandi_arto=False,
        )
    except Exception:
        pass

    try:
        out = format_motivo_descrizione(lines)
    except Exception:
        try:
            from core.clinical_narrative_flow import compose_motivo_lines_to_prose

            out = compose_motivo_lines_to_prose(lines)
        except Exception:
            parts: List[str] = []
            for raw in lines:
                s = str(raw or "").strip()
                if s:
                    parts.append(s if s.endswith((".", "!", "?")) else s + ".")
            out = " ".join(parts)

    out = str(out or "").strip()
    if not out:
        return ""

    try:
        from core.lateralita_chiarimenti_anamnesi import depura_lateralita_in_prosa_s

        out = depura_lateralita_in_prosa_s(
            out, step1_parsed, transcript=_transcript_step1(step1_parsed)
        )
    except Exception:
        pass

    # Registro clinico impersonale: apertura «Riferisce…»
    if out and not out.lower().startswith(("riferisce", "rispetto", "il paziente")):
        if out[0].islower():
            out = f"Riferisce {out[0].lower()}{out[1:]}" if len(out) > 1 else f"Riferisce {out}"
        elif not out[0].isupper():
            out = out[0].upper() + out[1:]
    try:
        from core.clinical_narrative_flow import (
            apri_prosa_voce_paziente,
            finalizza_prosa_descrizione_sintomi,
        )

        out = apri_prosa_voce_paziente(out)
        out = finalizza_prosa_descrizione_sintomi(
            out,
            step1_parsed=step1_parsed,
            allow_ricompila_da_step1=False,
        )
    except Exception:
        try:
            from core.sintomi_riferiti_narrativa import depura_meta_incipit_sintomi

            out = depura_meta_incipit_sintomi(out)
        except Exception:
            pass
    return out.strip()


def compila_descrizione_sintomi_proiezione(
    step1_parsed: Dict[str, Any],
    *,
    finalize: bool = True,
    spill_out: Optional[List[str]] = None,
    compose_mode: Optional[str] = None,
) -> str:
    """Entry per ``compila_descrizione_sintomi_da_step1`` in modalità deterministica."""
    mode = compose_mode or "prima_visita"
    if mode not in ("prima_visita", "evolutiva"):
        try:
            from core.step1_longitudinale import is_seduta_evolutiva

            mode = "evolutiva" if is_seduta_evolutiva(step1_parsed) else "prima_visita"
        except Exception:
            mode = "prima_visita"
    out = descrizione_sintomi_proiezione_deterministica(step1_parsed, compose_mode=mode)
    if spill_out is not None:
        spill_out.clear()
    if finalize and out:
        try:
            from core.clinical_narrative_flow import finalizza_prosa_descrizione_sintomi

            out = finalizza_prosa_descrizione_sintomi(
                out,
                step1_parsed=step1_parsed,
                allow_ricompila_da_step1=False,
            )
        except Exception:
            try:
                from core.clinical_text_orthography import normalize_clinical_italian_orthography

                out = normalize_clinical_italian_orthography(out)
            except Exception:
                pass
    return str(out or "").strip()


def estratto_sezioni_per_ui(step1_parsed: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Sezioni Step 1 per UI (chiave = titolo)."""
    out: Dict[str, List[str]] = {}
    if not isinstance(step1_parsed, dict):
        return out
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return out
    for titolo, key in STEP1_ESTRATTO_UI_SECTIONS:
        vals = [
            str(x).strip()
            for x in (estr.get(key) or [])
            if str(x).strip()
        ]
        if vals:
            out[titolo] = vals
    return out
