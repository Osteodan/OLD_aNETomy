# -*- coding: utf-8 -*-
"""
Micro-agente ICD per voci P1/P2 senza codice o ambigue.

Solo proposta codice + motivazione breve; **non** riscrive S/O.
I motori accettano/rifiutano (veto sede mismatch + lemma).

Attivazione:
  ANETOMY_P1_ICD_AGENT=0|off     → disabilitato (default)
  ANETOMY_P1_ICD_AGENT=1|on      → abilitato (richiede API key a runtime)
  ANETOMY_P1_ICD_AGENT=auto      → on solo se GEMINI_API_KEY / ANETOMY_GEMINI_API_KEY presente

Riusa il pattern OMS selection agent (candidati locali + JSON Gemini + veto hard).
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

EsitoP1Icd = Literal["ok", "defer"]

P1_ICD_AGENT_TIMEOUT_SEC = 12.0
P1_ICD_AGENT_MAX_SNIPPET = 320
P1_ICD_AGENT_TOP_N = 8


def p1_icd_agent_enabled() -> bool:
    """Default OFF; ``1`` forza on; ``auto`` = on se chiave Gemini presente."""
    raw = os.getenv("ANETOMY_P1_ICD_AGENT", "").strip().lower()
    if raw in ("0", "false", "no", "off", ""):
        return False
    if raw in ("auto",):
        return bool(_resolve_api_key(None))
    return raw in ("1", "true", "yes", "on")


@dataclass
class P1IcdAgentResult:
    codice: str
    titolo: str
    confidenza: float
    esito: EsitoP1Icd
    motivo: str = ""

    def to_audit(self) -> Dict[str, Any]:
        d = asdict(self)
        d["invoked"] = True
        return d


def _s(v: Any) -> str:
    return str(v or "").strip()


def _resolve_api_key(api_key: Optional[str]) -> str:
    if _s(api_key):
        return _s(api_key)
    return _s(
        os.getenv("GEMINI_API_KEY")
        or os.getenv("ANETOMY_GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
    )


def _codice_di(c: dict) -> str:
    for k in ("codice", "theCode", "code", "codice_icd11", "codice_icf"):
        v = _s(c.get(k))
        if v:
            return v
    return ""


def _titolo_di(c: dict) -> str:
    return _s(
        c.get("title")
        or c.get("descrizione")
        or c.get("descrizione_codice")
        or c.get("label")
        or c.get("name")
    )[:160]


def _voce_ha_codice(voce: dict) -> bool:
    return bool(_codice_di(voce) if isinstance(voce, dict) else "")


def _voce_p1_o_p2(voce: dict) -> bool:
    if not isinstance(voce, dict):
        return False
    tipo = _s(voce.get("tipo") or voce.get("tipo_problema_suggested")).lower()
    fonte = _s(voce.get("fonte_codifica")).lower()
    ambito = _s(voce.get("ambito_ui") or voce.get("categoria")).lower()
    if tipo in ("icf", "valutazione", "esame"):
        return False
    if "icf" in fonte or ambito in ("p3", "valutazione_o", "o"):
        return False
    if tipo in ("attuale", "pregresso", "anamnesi", "baseline", ""):
        return True
    if fonte in ("sintomi_anamnesi", "anamnesi", "storia_clinica", "baseline"):
        return True
    if ambito in ("p1", "p2"):
        return True
    return False


def _voce_ambigua(voce: dict) -> bool:
    """True se ha candidati multipli senza codice scelto, o flag ambiguità."""
    if _voce_ha_codice(voce):
        return False
    cands = voce.get("codice_candidati") or voce.get("oms_candidati") or []
    if isinstance(cands, list) and len(cands) > 1:
        return True
    esito = _s(voce.get("oms_esito") or voce.get("esito_codifica")).lower()
    return "ambig" in esito or esito in (
        "nessuna_corrispondenza_adeguata",
        "chiarimento_richiesto",
    )


def voci_gap_icd_p1_p2(codici: Sequence[dict]) -> List[dict]:
    """Voci P1/P2 senza ICD o marcate ambigue."""
    out: List[dict] = []
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        if not _voce_p1_o_p2(c):
            continue
        if (not _voce_ha_codice(c)) or _voce_ambigua(c):
            out.append(c)
    return out


def _distretto_voce(voce: dict) -> str:
    for k in (
        "regione_anatomica",
        "localizzazione_distretto",
        "distretto",
        "sede",
    ):
        v = _s(voce.get(k))
        if v:
            # togli lato in coda
            v = re.sub(r"(?i)\s+(destra|sinistra|dx|sx)$", "", v).strip()
            return v[:80]
    return ""


def _lato_voce(voce: dict) -> str:
    for k in ("lato", "laterality", "lateralita", "lato_distretto"):
        v = _s(voce.get(k))
        if v:
            return v[:40]
    loc = _s(voce.get("localizzazione_distretto"))
    m = re.search(r"(?i)\b(destra|sinistra|dx|sx)\b", loc)
    return m.group(1).lower() if m else ""


# Alias anatomici compatibili per veto sede (low back ↔ lombare, ecc.).
_SEDE_ALIAS_GROUPS: Tuple[frozenset, ...] = (
    frozenset({"lombare", "dorso"}),
    frozenset({"collo", "atm_trigemino", "masticazione"}),  # cervico-cranio-ATM vicino
    frozenset({"piede", "tallone", "caviglia"}),
)


def _sedi_compatibili(a: set, b: set) -> bool:
    if a & b:
        return True
    for grp in _SEDE_ALIAS_GROUPS:
        if (a & grp) and (b & grp):
            return True
    return False


def _veto_sede_mismatch(voce: dict, codice_blob: str) -> Optional[str]:
    """Rifiuta se il titolo/codice punta a distretto diverso dalla voce."""
    try:
        from core.codici_problema_n_geo import region_labels_da_testo
    except Exception:
        return None
    sede = " ".join(
        [
            _distretto_voce(voce),
            _s(voce.get("condizione")),
            _s(voce.get("motivazione")),
        ]
    )
    rs = region_labels_da_testo(sede) or set()
    rc = region_labels_da_testo(codice_blob) or set()
    if not rs or not rc:
        return None
    if _sedi_compatibili(rs, rc):
        return None
    return f"SEDE_MISMATCH voce={sorted(rs)} codice={sorted(rc)}"


def _normalizza_candidati(
    candidati: Sequence[dict], *, top_n: int = P1_ICD_AGENT_TOP_N
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for c in candidati or []:
        if not isinstance(c, dict):
            continue
        code = _codice_di(c)
        if not code:
            continue
        key = code.upper()
        if key in seen:
            continue
        seen.add(key)
        out.append({"codice": code, "titolo": _titolo_di(c)})
        if len(out) >= max(1, int(top_n)):
            break
    return out


def _raccogli_candidati_locali(voce: dict) -> List[dict]:
    existing = voce.get("codice_candidati") or voce.get("oms_candidati") or []
    if isinstance(existing, list) and existing:
        return [c for c in existing if isinstance(c, dict)]
    query = " ".join(
        [
            _s(voce.get("condizione")),
            _s(voce.get("motivazione"))[:120],
        ]
    ).strip()
    if len(query) < 4:
        return []
    try:
        from core.codici_selezione_da_soap import risolvi_codice_icd

        resolved = risolvi_codice_icd(
            query, contesto=query, tipo=_s(voce.get("tipo") or "attuale") or "attuale", vas=None
        )
    except Exception:
        return []
    if not isinstance(resolved, dict):
        return []
    cands = resolved.get("codice_candidati") or []
    if isinstance(cands, list) and cands:
        return [c for c in cands if isinstance(c, dict)]
    if _s(resolved.get("codice")):
        return [
            {
                "codice": resolved.get("codice"),
                "title": resolved.get("descrizione_codice")
                or resolved.get("descrizione")
                or "",
            }
        ]
    return []


def _build_prompt(
    *,
    condizione: str,
    distretto: str,
    lato: str,
    candidati: List[Dict[str, Any]],
    transcript_snippet: str,
) -> str:
    payload = {
        "condizione": (condizione or "")[:200],
        "distretto": (distretto or "")[:80],
        "lato": (lato or "")[:40],
        "candidati": candidati,
        "transcript_snippet": (transcript_snippet or "")[:P1_ICD_AGENT_MAX_SNIPPET],
    }
    return f"""Sei un micro-agente di proposta codice ICD-11 per motivi clinici P1/P2.
Scegli AL PIÙ un codice dalla lista candidati, fedele a condizione+distretto+lato.
Vietato: inventare codici assenti; cambiare sede anatomica; riscrivere SOAP S/O.

Rispondi SOLO JSON:
{{"codice":"<codice o vuoto>","titolo":"<titolo o vuoto>","confidenza":0.0,"esito":"ok"|"defer","motivo":"<breve>"}}

Regole:
- "ok" solo se un candidato matcha lemma e sede.
- "defer" se nessuno è fedele, sede mismatch, o confidenza bassa.

Input:
{json.dumps(payload, ensure_ascii=False)}
"""


def _parse_agent_json(raw: str) -> Optional[P1IcdAgentResult]:
    txt = _s(raw)
    if not txt:
        return None
    txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.I)
    txt = re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(txt[start : end + 1])
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    esito = _s(data.get("esito")).lower()
    if esito not in ("ok", "defer"):
        esito = "ok" if _s(data.get("codice")) else "defer"
    try:
        conf = float(data.get("confidenza") or 0.0)
    except (TypeError, ValueError):
        conf = 0.0
    return P1IcdAgentResult(
        codice=_s(data.get("codice")),
        titolo=_s(data.get("titolo")),
        confidenza=conf,
        esito=esito,  # type: ignore[arg-type]
        motivo=_s(data.get("motivo")),
    )


def _call_gemini_json(prompt: str, *, api_key: str, timeout_sec: float) -> str:
    del timeout_sec  # client google-generativeai non espone timeout uniforme
    import google.generativeai as genai

    genai.configure(api_key=api_key)
    model_name = (
        os.getenv("ANETOMY_P1_ICD_AGENT_MODEL")
        or os.getenv("ANETOMY_OMS_SELECTION_AGENT_MODEL")
        or "gemini-2.0-flash"
    )
    model = genai.GenerativeModel(model_name)
    resp = model.generate_content(
        prompt,
        generation_config={"temperature": 0.1, "max_output_tokens": 256},
    )
    return getattr(resp, "text", None) or ""


def _vincola_a_lista(
    res: P1IcdAgentResult, candidati: List[Dict[str, Any]]
) -> P1IcdAgentResult:
    if res.esito != "ok":
        return P1IcdAgentResult(
            codice="",
            titolo="",
            confidenza=res.confidenza,
            esito="defer",
            motivo=res.motivo or "defer",
        )
    code_u = res.codice.upper()
    for c in candidati:
        if _s(c.get("codice")).upper() == code_u:
            return P1IcdAgentResult(
                codice=_s(c.get("codice")),
                titolo=_s(c.get("titolo")) or res.titolo,
                confidenza=res.confidenza,
                esito="ok",
                motivo=res.motivo or "scelta_agente",
            )
    return P1IcdAgentResult(
        codice="",
        titolo="",
        confidenza=res.confidenza,
        esito="defer",
        motivo="codice_non_in_lista",
    )


def proponi_codice_p1_icd_con_agente(
    *,
    voce: dict,
    candidati: Sequence[dict],
    transcript_snippet: str = "",
    api_key: Optional[str] = None,
    agent_fn: Optional[Callable[..., P1IcdAgentResult]] = None,
) -> P1IcdAgentResult:
    """Invoca micro-agente (o mock). Fail/timeout → defer."""
    norm = _normalizza_candidati(candidati)
    if not norm:
        return P1IcdAgentResult(
            codice="", titolo="", confidenza=0.0, esito="defer", motivo="nessun_candidato"
        )
    condizione = _s(voce.get("condizione")) or _s(voce.get("motivazione"))[:120]
    distretto = _distretto_voce(voce)
    lato = _lato_voce(voce)

    if agent_fn is not None:
        try:
            res = agent_fn(
                condizione=condizione,
                distretto=distretto,
                lato=lato,
                candidati=norm,
                transcript_snippet=transcript_snippet,
            )
            if isinstance(res, P1IcdAgentResult):
                return _vincola_a_lista(res, norm)
            if isinstance(res, dict):
                parsed = P1IcdAgentResult(
                    codice=_s(res.get("codice")),
                    titolo=_s(res.get("titolo")),
                    confidenza=float(res.get("confidenza") or 0.0),
                    esito="ok" if _s(res.get("esito")).lower() == "ok" else "defer",
                    motivo=_s(res.get("motivo")),
                )
                return _vincola_a_lista(parsed, norm)
        except Exception as exc:
            logger.info("p1_icd_agent mock/fn fail → defer: %s", exc)
            return P1IcdAgentResult(
                codice="", titolo="", confidenza=0.0, esito="defer", motivo="agent_fn_error"
            )

    key = _resolve_api_key(api_key)
    if not key:
        return P1IcdAgentResult(
            codice="", titolo="", confidenza=0.0, esito="defer", motivo="api_key_assente"
        )
    prompt = _build_prompt(
        condizione=condizione,
        distretto=distretto,
        lato=lato,
        candidati=norm,
        transcript_snippet=transcript_snippet,
    )
    try:
        raw = _call_gemini_json(
            prompt, api_key=key, timeout_sec=P1_ICD_AGENT_TIMEOUT_SEC
        )
        parsed = _parse_agent_json(raw)
        if parsed is None:
            return P1IcdAgentResult(
                codice="", titolo="", confidenza=0.0, esito="defer", motivo="json_invalido"
            )
        return _vincola_a_lista(parsed, norm)
    except Exception as exc:
        logger.info("p1_icd_agent fail → defer: %s", exc)
        return P1IcdAgentResult(
            codice="", titolo="", confidenza=0.0, esito="defer", motivo="timeout_o_errore"
        )


def applica_proposta_p1_icd_con_veto(
    *,
    voce: dict,
    scelta: P1IcdAgentResult,
    candidati_raw: Sequence[dict],
) -> Dict[str, Any]:
    """
    Post-scelta: veto sede + lemma. Ritorna
    ``accettato``, ``candidato``, ``motivo_veto``, ``agent``.
    """
    audit = scelta.to_audit()
    if scelta.esito != "ok" or not scelta.codice:
        return {
            "accettato": False,
            "candidato": None,
            "motivo_veto": scelta.motivo or "defer",
            "agent": audit,
        }
    cand = None
    for c in candidati_raw or []:
        if not isinstance(c, dict):
            continue
        if _codice_di(c).upper() == scelta.codice.upper():
            cand = c
            break
    if cand is None:
        cand = {
            "codice": scelta.codice,
            "title": scelta.titolo,
            "descrizione": scelta.titolo,
        }
    code_blob = f"{_codice_di(cand)} {_titolo_di(cand)}"
    sede_why = _veto_sede_mismatch(voce, code_blob)
    if sede_why:
        return {
            "accettato": False,
            "candidato": None,
            "motivo_veto": sede_why,
            "agent": {**audit, "veto_hard": sede_why, "esito": "defer"},
        }
    condizione_blob = " ".join(
        [_s(voce.get("condizione")), _s(voce.get("motivazione"))[:160]]
    )
    try:
        from core.codici_associazione_regole import valida_lemma_condizione_vs_codice

        ok, why = valida_lemma_condizione_vs_codice(condizione_blob, code_blob)
    except Exception:
        ok, why = True, "ok"
    if not ok:
        return {
            "accettato": False,
            "candidato": None,
            "motivo_veto": why,
            "agent": {**audit, "veto_hard": why, "esito": "defer"},
        }
    return {
        "accettato": True,
        "candidato": cand,
        "motivo_veto": "",
        "agent": audit,
    }


def arricchisci_codici_p1_icd_con_agente(
    soap: Any,
    codici: Any,
    *,
    transcript_snippet: str = "",
    api_key: Optional[str] = None,
    agent_fn: Optional[Callable[..., P1IcdAgentResult]] = None,
    enabled: Optional[bool] = None,
) -> Any:
    """
    Per ogni gap P1/P2 senza ICD: propone codice via agente; applica solo se veto ok.
    No-op se flag off. Non tocca S/O.
    """
    if enabled is None:
        enabled = p1_icd_agent_enabled()
    if not enabled or not isinstance(codici, list):
        return codici

    snippet = _s(transcript_snippet)
    if not snippet and isinstance(soap, dict):
        try:
            from core.codici_coerenza_clinica import _subjective_motivo_testo

            snippet = _subjective_motivo_testo(soap)[:P1_ICD_AGENT_MAX_SNIPPET]
        except Exception:
            snippet = ""

    out = list(codici)
    for idx, voce in enumerate(out):
        if not isinstance(voce, dict):
            continue
        if not _voce_p1_o_p2(voce):
            continue
        if _voce_ha_codice(voce) and not _voce_ambigua(voce):
            continue
        # Lock operatore: non toccare
        try:
            from core.codici_lock_operatore import voce_lock_operatore

            if voce_lock_operatore(voce):
                continue
        except Exception:
            pass
        if voce.get("confermato_umano") or _s(voce.get("stato_pipeline")).lower() == (
            "confermato_umano"
        ):
            continue

        candidati = _raccogli_candidati_locali(voce)
        if not candidati:
            voce = dict(voce)
            voce["p1_icd_agent"] = {
                "invoked": False,
                "reason": "nessun_candidato_locale",
            }
            out[idx] = voce
            continue

        scelta = proponi_codice_p1_icd_con_agente(
            voce=voce,
            candidati=candidati,
            transcript_snippet=snippet,
            api_key=api_key,
            agent_fn=agent_fn,
        )
        post = applica_proposta_p1_icd_con_veto(
            voce=voce, scelta=scelta, candidati_raw=candidati
        )
        fixed = dict(voce)
        fixed["p1_icd_agent"] = post.get("agent") or scelta.to_audit()
        if post.get("accettato") and isinstance(post.get("candidato"), dict):
            cand = post["candidato"]
            code = _codice_di(cand)
            title = _titolo_di(cand)
            if code:
                fixed["codice"] = code
                fixed["codice_icd11"] = code
                if title:
                    fixed["descrizione_codice"] = title
                    fixed.setdefault("descrizione", title)
                fixed["origine_codifica"] = (
                    fixed.get("origine_codifica") or "p1_icd_agente"
                )
                fixed["pipeline_nota"] = (
                    f"ICD proposto da p1_icd_agente ({scelta.motivo or 'ok'})."
                )
        out[idx] = fixed
    return out
