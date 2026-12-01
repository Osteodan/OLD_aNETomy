# -*- coding: utf-8 -*-
"""
Fedeltà Step 1 → SOAP ``descrizione_sintomi`` (S-MOTIVO-02 / S-LAT-01).

- **Fonte primaria:** array ``estratto_strutturato`` (precisione clinica + lateralità).
- **Narrativa «Sintomi riferiti»:** solo integrazione di ciò che manca in struttura.
- **Lateralità:** sinistra/destra/dx/sx non devono sparire nel merge narrativa/struttura.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_RX_LATERALITA = re.compile(
    r"(?i)\b("
    r"sinistr[oa]?|dest[r]?[oa]?|"
    r"dx\b|sx\b|sn\b|"
    r"bilaterale|"
    r"monolaterale\s+a\s+(?:destra|sinistra)|"
    r"lato\s+(?:destro|sinistro)"
    r")\b"
)
_RX_DISTRICT_ONLY_PAREN = re.compile(
    r"(?i)^\s*\("
    r"(?:cervical\w*|lombare|dorsale|mandibol\w*|ginocch\w*|"
    r"spalla|anca|cosci\w*|piede|schiena|collo|atm\w*)"
    r"\)\s*:?\s*"
)


def lateralita_markers(text: str) -> set[str]:
    return {m.group(0).lower() for m in _RX_LATERALITA.finditer(str(text or ""))}


def struttura_copre_narrativa_riga(narr: str, line: str, *, overlap: float = 0.6) -> bool:
    """True se la riga strutturata è già rappresentata nella narrativa (token + lateralità)."""
    from core.soap_compila_da_step1 import _sintomi_merge_tokens

    narr_tok = _sintomi_merge_tokens(narr)
    line_tok = _sintomi_merge_tokens(line)
    if not line_tok:
        return True
    lat_line = lateralita_markers(line)
    lat_narr = lateralita_markers(narr)
    if lat_line and not lat_line.issubset(lat_narr):
        return False
    if not narr_tok:
        return False
    return len(line_tok & narr_tok) / len(line_tok) >= overlap


def merge_sintomi_narrativa_e_struttura_fedele(
    narrativa: str,
    struttura_lines: Optional[List[Any]],
) -> str:
    """
    Unisce narrativa e righe strutturate Step 1 senza perdere lateralità né righe mancanti.
    """
    from core.soap_compila_da_step1 import _bullet_list_to_text

    narr = (narrativa or "").strip()
    lines = [str(x).strip() for x in (struttura_lines or []) if str(x).strip()]
    if not lines:
        return narr
    if not narr:
        return _bullet_list_to_text(lines)

    mancanti: List[str] = []
    for ln in lines:
        if struttura_copre_narrativa_riga(narr, ln):
            continue
        mancanti.append(ln)
    if not mancanti:
        return narr
    coda = " ".join(s if s.endswith((".", "!", "?")) else s + "." for s in mancanti)
    sep = " " if narr.endswith((".", "!", "?")) else ". "
    return f"{narr}{sep}{coda}".strip()


def strip_distretto_tag_preserva_lateralita(raw: str) -> str:
    """Rimuove tag distretto `(cervicale):` in testa, non `(sinistra)` o `(DX)`."""
    s = str(raw or "").strip()
    if not s:
        return ""
    if _RX_DISTRICT_ONLY_PAREN.match(s):
        return _RX_DISTRICT_ONLY_PAREN.sub("", s).strip()
    return s


def compila_descrizione_sintomi_da_step1(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    sintomi_narrativa: str = "",
    estr: Optional[Dict[str, Any]] = None,
    finalize: bool = True,
    spill_out: Optional[List[str]] = None,
) -> str:
    """
    Compila ``descrizione_sintomi`` fedele a Step 1 (strutturato + narrativa integrativa).
    """
    if not isinstance(step1_parsed, dict):
        return ""

    compila_depth = int(step1_parsed.get("_compila_s_depth") or 0)
    if compila_depth >= 4:
        return (sintomi_narrativa or "").strip()
    try:
        from core.step1_soap_project import (
            compila_descrizione_sintomi_proiezione,
            soap_deterministic_projection_enabled,
        )

        if soap_deterministic_projection_enabled():
            step1_parsed["_compila_s_depth"] = compila_depth + 1
            try:
                return compila_descrizione_sintomi_proiezione(
                    step1_parsed, finalize=finalize, spill_out=spill_out
                )
            finally:
                step1_parsed["_compila_s_depth"] = max(0, compila_depth)
    except Exception:
        pass
    step1_parsed["_compila_s_depth"] = compila_depth + 1
    try:
        return _compila_descrizione_sintomi_da_step1_impl(
            step1_parsed,
            sintomi_narrativa=sintomi_narrativa,
            estr=estr,
            finalize=finalize,
            spill_out=spill_out,
        )
    finally:
        step1_parsed["_compila_s_depth"] = max(0, compila_depth)


def _compila_descrizione_sintomi_da_step1_impl(
    step1_parsed: Dict[str, Any],
    *,
    sintomi_narrativa: str = "",
    estr: Optional[Dict[str, Any]] = None,
    finalize: bool = True,
    spill_out: Optional[List[str]] = None,
) -> str:
    try:
        from core.motivo_consulto_estrazione import enrich_step1_da_grezzo_inplace

        enrich_step1_da_grezzo_inplace(step1_parsed)
    except Exception:
        pass

    if estr is None:
        estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = None

    try:
        from core.step1_longitudinale import (
            format_motivo_descrizione,
            is_seduta_evolutiva,
            motivo_sintomi_da_estratto,
        )
    except Exception:
        return (sintomi_narrativa or "").strip()

    evo = is_seduta_evolutiva(step1_parsed)
    tipo_val = None
    try:
        from core.seduta_percorso_clinico import tipo_seduta_da_step1

        _ts = tipo_seduta_da_step1(step1_parsed)
        tipo_val = _ts.value if _ts else None
    except Exception:
        pass

    if estr is not None:
        try:
            from core.step1_subjective_smistamento import applica_s_smist02_sintomi_attuali

            applica_s_smist02_sintomi_attuali(estr, evolutiva=evo, full_pool=False)
        except Exception:
            pass

    if evo and isinstance(step1_parsed, dict):
        try:
            from core.lateralita_chiarimenti_anamnesi import applica_postprocess_lateralita_step1

            transcript = str(
                step1_parsed.get("_testo_colloquio_grezzo")
                or step1_parsed.get("testo_colloquio_grezzo")
                or step1_parsed.get("_testo_colloquio_per_tipo")
                or step1_parsed.get("testo_sorgente")
                or ""
            )
            if transcript.strip():
                applica_postprocess_lateralita_step1(step1_parsed, transcript=transcript)
        except Exception:
            pass

    lines: List[str] = []
    if estr is not None:
        lines = motivo_sintomi_da_estratto(
            estr,
            evolutiva=evo,
            tipo_seduta_percorso=tipo_val,
        )
        try:
            from core.lateralita_chiarimenti_anamnesi import applica_lateralita_su_righe_sintomi

            transcript = str(
                step1_parsed.get("_testo_colloquio_grezzo")
                or step1_parsed.get("testo_colloquio_grezzo")
                or step1_parsed.get("_testo_colloquio_per_tipo")
                or step1_parsed.get("testo_sorgente")
                or ""
            )
            baseline = step1_parsed.get("_step1_baseline_lateralita")
            master = step1_parsed.get("_master_lateralita")
            lines = applica_lateralita_su_righe_sintomi(
                lines,
                step1_parsed,
                transcript=transcript,
                master=master if isinstance(master, dict) else None,
                baseline_prev=baseline if isinstance(baseline, dict) else None,
            )
        except Exception:
            pass

    if evo and isinstance(estr, dict):
        inv = [
            str(x).strip()
            for x in (estr.get("sintomi_invariati_rispetto_baseline") or [])
            if str(x).strip()
        ]
        if inv and lines:
            try:
                from core.step1_longitudinale import _near_duplicate_line

                lines = [
                    ln
                    for ln in lines
                    if not any(_near_duplicate_line(ln, i) for i in inv)
                ]
            except Exception:
                pass

    if lines:
        try:
            from core.subjective_s_gate import gate_righe_sintomi

            lines, spill = gate_righe_sintomi(lines, evolutiva=evo)
            if spill_out is not None:
                spill_out.extend(spill)
        except Exception:
            pass

    narr = (sintomi_narrativa or "").strip()
    if not narr and not lines:
        narr = _sintomi_narrativa_da_narrativa_clinica(step1_parsed)

    if lines:
        # Prosa clinica completa (ordine colloquio), non elenco puntato
        if narr and not evo:
            try:
                from core.sintomi_riferiti_narrativa import righe_mancanti_da_narrativa

                extra = righe_mancanti_da_narrativa(narr, lines)
                if extra:
                    try:
                        from core.step1_longitudinale import _near_duplicate_line
                    except Exception:
                        _near_duplicate_line = lambda a, b: False  # type: ignore
                    for x in extra:
                        if not any(_near_duplicate_line(x, ln) for ln in lines):
                            lines.append(x)
            except Exception:
                pass
        out = format_motivo_descrizione(lines)
    elif narr:
        try:
            from core.sintomi_s_elenco import prosa_sintomi_a_voci

            chunks = prosa_sintomi_a_voci(narr)
            out = format_motivo_descrizione(chunks if chunks else [narr])
        except Exception:
            out = format_motivo_descrizione([narr])
    else:
        return ""

    try:
        from core.lateralita_chiarimenti_anamnesi import (
            _correggi_lateralita_testo_sintomi,
            depura_lateralita_in_prosa_s,
        )

        transcript = str(
            step1_parsed.get("_testo_colloquio_grezzo")
            or step1_parsed.get("testo_colloquio_grezzo")
            or step1_parsed.get("_testo_colloquio_per_tipo")
            or step1_parsed.get("testo_sorgente")
            or ""
        )
        for ch in step1_parsed.get("chiarimenti_lateralita") or []:
            if not isinstance(ch, dict) or ch.get("stato") != "confermato":
                continue
            dist = str(ch.get("distretto") or "").strip().lower()
            lato = ch.get("lato_confermato") or ch.get("lateralita_paziente")
            if dist and lato:
                out = _correggi_lateralita_testo_sintomi(out, dist, str(lato))
        out = depura_lateralita_in_prosa_s(out, step1_parsed, transcript=transcript)
    except Exception:
        pass

    out = _verifica_lateralita_step1(out, lines + ([narr] if narr else []))
    if lines and not evo:
        out = integra_righe_step1_mancanti(out, lines)
    if not evo:
        try:
            from core.sintomi_riferiti_evolutiva import arricchisci_s_da_cmr_rappresentazione

            out = arricchisci_s_da_cmr_rappresentazione(out, step1_parsed)
        except Exception:
            pass
    if finalize:
        try:
            from core.clinical_narrative_flow import finalizza_prosa_descrizione_sintomi

            out = finalizza_prosa_descrizione_sintomi(
                out,
                step1_parsed=step1_parsed,
                allow_ricompila_da_step1=False,
            )
        except Exception:
            pass
    return out


def _sintomi_narrativa_da_narrativa_clinica(step1_parsed: Dict[str, Any]) -> str:
    narr = str(step1_parsed.get("narrativa_clinica_estratta") or "").strip()
    if not narr:
        return ""
    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione
        from core.copia_anamnesi_normalize import parse_copia_anamnesi_section

        anam = (split_sezioni_trascrizione(narr).get("ANAMNESI") or "").strip()
        return str(parse_copia_anamnesi_section(anam).get("sintomi_riferiti") or "").strip()
    except Exception:
        return ""


def integra_righe_step1_mancanti(
    output: str,
    righe: List[Any],
    *,
    max_extra: int = 4,
    overlap: float = 0.52,
) -> str:
    """
    Ripristina bullet Step 1 persi nella compattazione prosa (fedeltà S, no duplicati).
    """
    out = (output or "").strip()
    if not righe:
        return out
    missing: List[str] = []
    seen_missing: set[str] = set()
    try:
        from core.sintomi_riferiti_narrativa import _ripara_riga_sintomo
    except Exception:
        _ripara_riga_sintomo = None
    for raw in righe:
        line = str(raw or "").strip()
        if not line:
            continue
        if _ripara_riga_sintomo:
            line = _ripara_riga_sintomo(line) or line
        if not line:
            continue
        if struttura_copre_narrativa_riga(out, line, overlap=overlap):
            lat_line = lateralita_markers(line)
            lat_out = lateralita_markers(out)
            if lat_line and not lat_line.issubset(lat_out):
                pass
            else:
                continue
        k = re.sub(r"\s+", " ", line.lower())[:120]
        if k in seen_missing:
            continue
        seen_missing.add(k)
        missing.append(line)
        if len(missing) >= max_extra:
            break
    if not missing:
        return out
    try:
        from core.sintomi_riferiti_narrativa import compila_sintomi_riferiti_narrativa

        extra_prose = compila_sintomi_riferiti_narrativa(missing)
        if extra_prose.strip():
            if not out:
                return extra_prose.strip()
            if not struttura_copre_narrativa_riga(out, extra_prose, overlap=0.72):
                sep = " " if out.endswith((".", "!", "?")) else ". "
                return f"{out}{sep}{extra_prose.strip()}".strip()
        return out
    except Exception:
        extra = " ".join(
            s if s.endswith((".", "!", "?")) else s + "." for s in missing
        )
        sep = " " if out.endswith((".", "!", "?")) else ". "
        return f"{out}{sep}{extra}".strip() if out else extra.strip()


def _verifica_lateralita_step1(output: str, sorgenti: List[Any]) -> str:
    """Se Step 1 indica lateralità assente in output, riporta la frase strutturata mancante."""
    out = (output or "").strip()
    if not out or not sorgenti:
        return out
    out_lat = lateralita_markers(out)
    missing: List[str] = []
    seen_missing: set[str] = set()
    try:
        from core.sintomi_riferiti_narrativa import _ripara_riga_sintomo
    except Exception:
        _ripara_riga_sintomo = None
    for raw in sorgenti:
        line = str(raw or "").strip()
        if not line:
            continue
        if _ripara_riga_sintomo:
            line = _ripara_riga_sintomo(line) or ""
        if not line:
            continue
        lat = lateralita_markers(line)
        if not lat or lat.issubset(out_lat):
            continue
        if struttura_copre_narrativa_riga(out, line, overlap=0.45):
            continue
        k = re.sub(r"\s+", " ", line.lower())[:120]
        if k in seen_missing:
            continue
        seen_missing.add(k)
        missing.append(line)
    if not missing:
        return out
    extra = " ".join(
        s if s.endswith((".", "!", "?")) else s + "." for s in missing[:3]
    )
    sep = " " if out.endswith((".", "!", "?")) else ". "
    return f"{out}{sep}{extra}".strip()


def applica_fedelta_sintomi_soap(
    soap: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Forza S sintomi da Step 1 se disponibile."""
    if not isinstance(soap, dict) or not isinstance(step1_parsed, dict):
        return soap or {}
    compiled = compila_descrizione_sintomi_da_step1(step1_parsed)
    if not compiled.strip():
        return soap
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
    sub = dict(sub)
    sub["descrizione_sintomi"] = compiled
    soap = dict(soap)
    soap["subjective"] = sub
    return soap
