# -*- coding: utf-8 -*-
"""Discorso clinico in prosa per la sezione S (Soggettivo).

Composizione **deterministica** del «Quadro soggettivo»: motivo attuale, evoluzione,
fattori modulanti e contesto anamnestico sintetico — senza duplicare l'intero elenco
dei sintomi riferiti (che resta nel box dedicato sotto).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_MAX_FRASE = 320
_MAX_MOTIVO = 480

_RX_APERTURA_ELENCO_EVOL = re.compile(
    r"(?i)^("
    r"permangono|persistono|restano(?:\s+invariati)?|"
    r"riferisce\s+persistenza\s+di|persiste(?:\s+la)?|"
    r"segnala\s+inoltre"
    r")\s*"
)


def _cap_first(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    return s[0].upper() + s[1:] if len(s) > 1 else s.upper()


def _ensure_period(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    return s if s.endswith((".", "!", "?")) else s + "."


def _dedup(items: List[str]) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for x in items:
        s = re.sub(r"\s+", " ", str(x or "").strip())
        if not s:
            continue
        k = s.lower()[:140]
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out


def _field_text(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, list):
        return " ".join(str(x).strip() for x in raw if str(x).strip())
    return str(raw).strip()


def _prime_frasi(testo: str, *, max_chars: int = _MAX_MOTIVO, max_frasi: int = 3) -> str:
    t = re.sub(r"\s+", " ", str(testo or "").replace("\r\n", "\n").replace("\n", " ")).strip()
    if not t:
        return ""
    if len(t) <= max_chars:
        return _ensure_period(t)
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", t) if p.strip()]
    buf: List[str] = []
    n = 0
    for p in parts:
        if n >= max_frasi:
            break
        cand = " ".join(buf + [p])
        if len(cand) > max_chars and buf:
            break
        buf.append(p.rstrip("."))
        n += 1
    out = _ensure_period(". ".join(buf))
    if len(out) > max_chars + 4:
        out = out[: max_chars - 1].rsplit(" ", 1)[0].strip(" ,;.") + "…"
        if not out.endswith("."):
            out += "."
    return out


def _motivo_da_descrizione(descrizione: str) -> str:
    raw = str(descrizione or "").strip()
    if not raw:
        return ""
    parts_pre = [
        p.strip()
        for p in re.split(r"(?<=[.!?])\s+", raw.replace("\r\n", "\n").replace("\n", " "))
        if p.strip()
    ]
    if len(parts_pre) > 3:
        try:
            from core.clinical_narrative_flow import compose_motivo_lines_to_prose

            prose = compose_motivo_lines_to_prose(parts_pre[:8])
            if prose.strip():
                return _prime_frasi(prose, max_frasi=2)
        except Exception:
            pass
        return _prime_frasi(". ".join(parts_pre[:2]), max_frasi=2)
    try:
        from core.clinical_narrative_flow import smooth_continuous_prose

        raw = smooth_continuous_prose(raw)
    except Exception:
        raw = re.sub(r"\s+", " ", raw.replace("\n", " "))
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", raw) if p.strip()]
    max_frasi = 2 if len(parts) > 3 else 3
    return _prime_frasi(raw, max_frasi=max_frasi)


def _seduta_evolutiva(
    step1_parsed: Optional[Dict[str, Any]],
    subjective: Dict[str, Any],
) -> bool:
    if isinstance(step1_parsed, dict):
        try:
            from core.step1_longitudinale import is_seduta_evolutiva

            if is_seduta_evolutiva(step1_parsed):
                return True
        except Exception:
            pass
        if _linee_da_step1(step1_parsed, "evoluzione_rispetto_seduta_precedente"):
            return True
    ds = str(subjective.get("descrizione_sintomi") or "")
    if _RX_APERTURA_ELENCO_EVOL.match(ds.strip()):
        return True
    if _evoluzione_da_storia(str(subjective.get("storia_clinica") or "")):
        return True
    return False


def _lead_da_cmr(step1_parsed: Optional[Dict[str, Any]]) -> str:
    if not isinstance(step1_parsed, dict):
        return ""
    cmr = step1_parsed.get("clinical_medical_reasoning")
    if not isinstance(cmr, dict):
        return ""
    rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
    if len(rapp) < 40:
        return ""
    try:
        from core.assessment_referto_compose import _lead_sintesi_da_rapp

        return _lead_sintesi_da_rapp(rapp)
    except Exception:
        lead = rapp[:280].rsplit(" ", 1)[0].strip(" ,;.-") + "…" if len(rapp) > 280 else rapp
        return _ensure_period(lead)


def _rifinisci_apertura_quadro(testo: str, *, evolutiva: bool) -> str:
    """
    Il «Quadro soggettivo» è una sintesi interpretativa (come A), non l'incipit
    dell'elenco «Sintomi riferiti» (permangono/persistono…).
    """
    s = re.sub(r"\s+", " ", str(testo or "").strip())
    if not s:
        return ""

    body = s.rstrip(".")
    m = re.match(
        r"(?i)^(permangono|persistono|restano(?:\s+invariati)?)\s+(.+)$",
        body,
    )
    if m:
        rest = m.group(2).strip()
        if evolutiva:
            return _ensure_period(
                f"In follow-up, il paziente riferisce ancora "
                f"{rest[0].lower()}{rest[1:] if len(rest) > 1 else ''}"
            )
        return _ensure_period(f"Il paziente riferisce {rest[0].lower()}{rest[1:]}")

    m = re.match(r"(?i)^riferisce\s+persistenza\s+di\s+(.+)$", body)
    if m:
        rest = m.group(1).strip()
        return _ensure_period(
            f"In follow-up, il paziente riferisce ancora "
            f"{rest[0].lower()}{rest[1:] if len(rest) > 1 else ''}"
            if evolutiva
            else f"Il paziente riferisce {rest[0].lower()}{rest[1:]}"
        )

    m = re.match(r"(?i)^persiste(?:\s+la)?\s+(.+)$", body)
    if m:
        rest = m.group(1).strip()
        return _ensure_period(
            f"In follow-up, persiste {rest[0].lower()}{rest[1:] if len(rest) > 1 else ''}"
            if evolutiva
            else f"Persiste {rest[0].lower()}{rest[1:]}"
        )

    if re.match(r"(?i)^segnala\s+inoltre\s+", body):
        rest = re.sub(r"(?i)^segnala\s+inoltre\s+", "", body).strip()
        return _ensure_period(
            f"In follow-up, il paziente segnala anche "
            f"{rest[0].lower()}{rest[1:] if len(rest) > 1 else ''}"
            if evolutiva
            else f"Il paziente segnala anche {rest[0].lower()}{rest[1:]}"
        )

    if _RX_APERTURA_ELENCO_EVOL.match(body):
        rest = _RX_APERTURA_ELENCO_EVOL.sub("", body).strip()
        if rest:
            return _rifinisci_apertura_quadro(rest, evolutiva=evolutiva)

    low = body.lower()
    if evolutiva and not re.match(
        r"(?i)^(il paziente|in follow-up|rispetto alla|presenta|il quadro)",
        body,
    ):
        if low.startswith("riferisce "):
            return _ensure_period(f"In follow-up, il paziente {body[10:].strip()}")
        return _ensure_period(f"In follow-up, il paziente riferisce {body[0].lower()}{body[1:]}")

    if not re.match(r"(?i)^(il paziente|riferisce|presenta|in follow-up)", body):
        return _ensure_period(f"Il paziente riferisce {body[0].lower()}{body[1:]}")
    return _ensure_period(body)


def _motivo_quadro_apertura(
    subjective: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    evo = _seduta_evolutiva(step1_parsed, subjective)
    ds = str(subjective.get("descrizione_sintomi") or "").strip()

    if evo:
        lead_cmr = _lead_da_cmr(step1_parsed)
        if lead_cmr:
            return lead_cmr

    estratto = _motivo_da_descrizione(ds)
    if not estratto:
        return ""
    return _rifinisci_apertura_quadro(estratto.strip(), evolutiva=evo)


def _evo_ridondante_con_motivo(motivo: str, evo: str) -> bool:
    if not motivo or not evo:
        return False
    m = motivo.lower()
    e = evo.lower()
    if len(e) > 20 and e[: min(80, len(e))] in m:
        return True
    if any(k in m for k in ("miglioramento", "peggioramento", "seduta precedente")):
        return any(k in e for k in ("miglioramento", "peggioramento", "seduta precedente"))
    return False


def _linee_da_step1(step1_parsed: Optional[Dict[str, Any]], key: str) -> List[str]:
    if not isinstance(step1_parsed, dict):
        return []
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return []
    out: List[str] = []
    for x in estr.get(key) or []:
        s = str(x or "").strip()
        if s:
            out.append(s)
    return out


def _evoluzione_da_storia(storia_clinica: str) -> List[str]:
    blob = str(storia_clinica or "")
    if not blob.strip():
        return []
    m = re.search(
        r"(?is)###\s*Evoluzione rispetto[^\n]*\n(.*?)(?=###|\Z)",
        blob,
    )
    if not m:
        return []
    lines: List[str] = []
    for raw in m.group(1).splitlines():
        s = re.sub(r"^[\s\-•*]+", "", raw.strip())
        if s:
            lines.append(s)
    return lines


def _evoluzione_in_prosa(
    step1_parsed: Optional[Dict[str, Any]],
    storia_clinica: str,
) -> str:
    lines = _linee_da_step1(step1_parsed, "evoluzione_rispetto_seduta_precedente")
    if not lines:
        lines = _evoluzione_da_storia(storia_clinica)
    lines = _dedup(lines)[:5]
    if not lines:
        return ""
    try:
        from core.clinical_narrative_flow import compose_iter_prose

        body = compose_iter_prose(lines)
        if body.strip():
            return _prime_frasi(body, max_chars=_MAX_FRASE, max_frasi=2)
    except Exception:
        pass
    joined = "; ".join(lines[:3])
    return _ensure_period(_cap_first(joined))


def _contesto_anamnestico_breve(storia_clinica: str) -> str:
    blob = str(storia_clinica or "").strip()
    if not blob:
        return ""
    highlights: List[str] = []
    try:
        from core.storia_clinica_format import format_storia_clinica_parsed

        parsed = format_storia_clinica_parsed(blob)
        for ln in (parsed.get("anamnesi_remota") or [])[:3]:
            s = str(ln).strip().lstrip("-•* ").strip()
            if len(s) >= 12:
                highlights.append(s)
        if not highlights:
            for ln in (parsed.get("comorbidita") or [])[:2]:
                s = str(ln).strip().lstrip("-•* ").strip()
                if len(s) >= 8:
                    highlights.append(s)
    except Exception:
        pass
    if not highlights:
        for raw in blob.splitlines():
            s = re.sub(r"^[\s#\-•*]+", "", raw.strip())
            if len(s) >= 12 and not s.lower().startswith("anamnesi"):
                highlights.append(s)
                if len(highlights) >= 2:
                    break
    if not highlights:
        return ""
    if len(highlights) == 1:
        return _ensure_period(
            f"Sul piano anamnestico rilevante: {highlights[0]}"
        )
    return _ensure_period(
        "Sul piano anamnestico concorrono "
        + highlights[0]
        + "; "
        + highlights[1].lower()
        + (f"; {highlights[2].lower()}" if len(highlights) > 2 else "")
        + "."
    )


def _fattori_modulanti(subjective: Dict[str, Any]) -> str:
    ag = _field_text(subjective.get("fattori_aggravanti"))
    al = _field_text(subjective.get("fattori_allevianti"))
    bits: List[str] = []
    if ag:
        bits.append(f"peggiorano con {ag.rstrip('.')}")
    if al:
        bits.append(f"migliorano con {al.rstrip('.')}")
    if not bits:
        return ""
    return _ensure_period(_cap_first(" e ".join(bits)))


def componi_discorso_soggettivo(
    subjective: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Prosa scorrevole per il «Quadro soggettivo» (sezione S).

    Regole generali:
      1. motivo/sintomi attuali (estratto da ``descrizione_sintomi``, non l'intero elenco);
      2. evoluzione vs seduta precedente (se follow-up);
      3. fattori aggravanti/allevianti;
      4. contesto anamnestico sintetico (senza ripetere l'intera storia clinica).
    """
    if not isinstance(subjective, dict):
        return ""

    motivo = _motivo_quadro_apertura(subjective, step1_parsed=step1_parsed)
    evo = _evoluzione_in_prosa(step1_parsed, str(subjective.get("storia_clinica") or ""))
    fatt = _fattori_modulanti(subjective)
    contesto = _contesto_anamnestico_breve(str(subjective.get("storia_clinica") or ""))

    frasi: List[str] = []
    if motivo:
        frasi.append(motivo if motivo.endswith(".") else motivo + ".")
    elif evo:
        frasi.append(
            "Il paziente è in follow-up; l'andamento rispetto alla seduta precedente "
            "emerge dai sintomi riferiti sotto."
        )
    if evo and not _evo_ridondante_con_motivo(motivo, evo):
        lead = "Rispetto alla seduta precedente, "
        evo_body = evo[0].lower() + evo[1:] if evo and evo[0].isupper() else evo
        if evo_body.lower().startswith(("rispetto", "in follow")):
            frasi.append(_ensure_period(evo_body))
        else:
            frasi.append(_ensure_period(lead + evo_body))
    if fatt:
        frasi.append(fatt)
    if contesto:
        frasi.append(contesto)

    if not frasi:
        return ""
    return " ".join(frasi)


def build_motivo_sintesi(
    subjective: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    if not isinstance(subjective, dict):
        return ""
    return _motivo_quadro_apertura(subjective, step1_parsed=step1_parsed)


def build_quadro_soggettivo_struct(
    subjective: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Blocchi strutturati per UI/PDF (analogo a ``valutazione_interpretativa`` in A)."""
    if not isinstance(subjective, dict):
        return {}
    sub = subjective
    motivo = build_motivo_sintesi(sub, step1_parsed=step1_parsed)
    evo = _evoluzione_in_prosa(step1_parsed, str(sub.get("storia_clinica") or ""))
    fatt = _fattori_modulanti(sub)
    contesto = _contesto_anamnestico_breve(str(sub.get("storia_clinica") or ""))
    sintesi = componi_discorso_soggettivo(sub, step1_parsed=step1_parsed)
    out: Dict[str, Any] = {
        "sintesi_narrativa": sintesi,
        "motivo_sintesi": motivo,
        "evoluzione_sintesi": evo,
        "contesto_anamnestico_breve": contesto,
    }
    if fatt:
        out["fattori_modulanti"] = {
            "aggravanti": _field_text(sub.get("fattori_aggravanti")),
            "allevianti": _field_text(sub.get("fattori_allevianti")),
            "sintesi": fatt,
        }
    evo_lines = _linee_da_step1(step1_parsed, "evoluzione_rispetto_seduta_precedente")
    if evo_lines:
        out["evoluzione_voci"] = evo_lines[:6]
    return out
