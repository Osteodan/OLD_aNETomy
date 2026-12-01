# -*- coding: utf-8 -*-
"""
Second-pass section-specific prose formalization (classic path).

Pass 1 = classic extract (browser_grezzo + Pipeline B) — facts.
Pass 2 = formalize Motivo/S, O, P, and APR (`storia_clinica`) separately:
no new facts, no inventiva P/APR, keep laterality; APR may drop vague/dups
and must stay grezzo-attested (deterministic scrub after LLM).

Gate: ``ANETOMY_SOAP_SECTION_POLISH`` (default ON; set 0/off to disable).
"""

from __future__ import annotations

import json
import logging
import os
import re
from copy import deepcopy
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

LlmFn = Callable[[str, str], str]

_RX_LAT = re.compile(
    r"(?i)\b(?:"
    r"destra|destro|sinistra|sinistro|dx|sx|"
    r"bilateral\w*|controlateral\w*"
    r")\b"
)
_RX_STRETCH_INVENTIVA = re.compile(
    r"(?i)^\s*(?:stretching|mobilizzazione|manipolazione|eserciz\w*)"
    r"\s+indicato\s+in\s+seduta\.?\s*$"
)

_O_KEYS = (
    "osservazioni_esame",
    "segni_clinici",
    "limitazioni_funzionali",
)
_P_KEYS = (
    "interventi_in_seduta",
    "esercizi_autocura",
    "monitoraggio_followup",
    "raccomandazioni_immediate",
    "esami_da_prescrivere",
)


def section_polish_enabled() -> bool:
    """Default ON. Opt-out: ANETOMY_SOAP_SECTION_POLISH=0|off|false|no."""
    try:
        from core.config import Config

        if hasattr(Config, "SOAP_SECTION_POLISH_ENABLED"):
            return bool(Config.SOAP_SECTION_POLISH_ENABLED)
    except Exception:
        pass
    raw = os.getenv("ANETOMY_SOAP_SECTION_POLISH", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _norm_lat_tokens(text: str) -> set:
    return {m.group(0).lower() for m in _RX_LAT.finditer(str(text or ""))}


def _side_token(tok: str) -> str:
    t = (tok or "").lower()
    if t in ("destra", "destro", "dx"):
        return "dx"
    if t in ("sinistra", "sinistro", "sx"):
        return "sx"
    if t.startswith("bilateral"):
        return "bilat"
    if t.startswith("controlateral"):
        return "contra"
    return t


def _laterality_preserved(before: str, after: str) -> bool:
    """
    Keep attested DX/SX; do not invent new unilateral sides.

    bilaterale → sinistra/destra alone is rejected (fact change).
    Synonym collapse (destro↔dx) is allowed.
    """
    src = {_side_token(t) for t in _norm_lat_tokens(before)}
    dst = {_side_token(t) for t in _norm_lat_tokens(after)}
    # Must not drop attested unilateral sides.
    for side in ("dx", "sx"):
        if side in src and side not in dst:
            return False
    # bilaterale must stay bilaterale (no rewrite to unilateral).
    if "bilat" in src and "bilat" not in dst:
        return False
    # Must not invent unilateral sides absent from source (unless bilat present).
    for side in ("dx", "sx"):
        if side in dst and side not in src and "bilat" not in src:
            return False
    return True


def _content_overlap_ok(before: str, after: str, *, min_ratio: float = 0.45) -> bool:
    """Require enough source content words to survive formalization."""
    def _words(t: str) -> set:
        return {
            w
            for w in re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9']{4,}", (t or "").lower())
            if w
            not in {
                "della",
                "delle",
                "dello",
                "degli",
                "anche",
                "dopo",
                "come",
                "quando",
                "riferisce",
                "lamenta",
                "presenta",
                "paziente",
                "oltre",
                "durante",
                "quindi",
                "molto",
                "essere",
                "avere",
            }
        }

    src = _words(before)
    if len(src) < 6:
        return True
    dst = _words(after)
    if not dst:
        return False
    hit = len(src & dst) / float(len(src))
    return hit >= min_ratio


_RX_ASR_DUMP = re.compile(
    r"(?i)\b(?:"
    r"tu\s+come\s+hai\s+detto|"
    r"facciamo\s+paura|"
    r"aura\s+immane|"
    r"sandisco|"
    r"due\s+invece\s+la\s+parte|"
    r"accumuli\s+somatizzi|"
    r"ce\s+l['\u2019]hai|"
    r",\s*ok\?"
    r")\b"
)


def _as_str_list(val: Any) -> List[str]:
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x or "").strip()]
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    return []


def _field_blob(val: Any) -> str:
    if isinstance(val, list):
        return "\n".join(_as_str_list(val))
    return str(val or "").strip()


def _parse_json_obj(raw: str) -> Optional[Dict[str, Any]]:
    txt = str(raw or "").strip()
    if not txt:
        return None
    txt = re.sub(r"```json\s*", "", txt, flags=re.I)
    txt = re.sub(r"```\s*", "", txt)
    start = txt.find("{")
    end = txt.rfind("}") + 1
    if start < 0 or end <= start:
        return None
    try:
        from core.json_utils import parse_json_llm_response

        data, _ = parse_json_llm_response(txt[start:end])
        return data if isinstance(data, dict) else None
    except Exception:
        try:
            data = json.loads(txt[start:end])
            return data if isinstance(data, dict) else None
        except Exception:
            return None


def _domains_in_motivo(text: str) -> set:
    """Stable Motivo domain markers (cervicale/spalla/…) for preserve-gate."""
    try:
        from core.soap_s_agent import _domains_in_text, _norm_domain_set

        return set(_norm_domain_set(_domains_in_text(text) or set()) or set())
    except Exception:
        try:
            from core.soap_corpus_gate import _domains_in_text as _dom_gate

            return set(_dom_gate(text) or set())
        except Exception:
            return set()


def _domains_preserved(
    before: str,
    after: str,
    *,
    grezzo: str = "",
) -> bool:
    """
    Never drop domains already present in pre-polish Motivo.

    If grezzo is available, only enforce domains that are also grezzo-attested
    (inventory / sintomatici) — inventiva false-positives may be scrubbed.
    """
    src = _domains_in_motivo(before)
    if not src:
        return True
    dst = _domains_in_motivo(after)
    must = set(src)
    g = str(grezzo or "").strip()
    if len(g) >= 80:
        g_dom: set = set()
        try:
            from core.soap_corpus_gate import _domains_sintomatici_grezzo

            g_dom = set(_domains_sintomatici_grezzo(g) or set())
        except Exception:
            g_dom = set()
        if not g_dom:
            try:
                from core.s_clinical_inventory import inventario_domini_sintomatici

                g_dom = set(inventario_domini_sintomatici(g) or set())
            except Exception:
                g_dom = set()
        if g_dom:
            try:
                from core.soap_s_agent import _norm_domain_set

                g_dom = set(_norm_domain_set(g_dom) or g_dom)
            except Exception:
                pass
            # Grezzo-attested ∩ Motivo-before; else keep all Motivo domains.
            inter = src & g_dom
            if inter:
                must = inter
            else:
                # Textual grezzo attestation of Motivo domains (e.g. anca outside gate set).
                must = src & _domains_in_motivo(g) or src
    missing = must - dst
    return not missing


def _gender_sys_suffix(sesso: Any = None) -> str:
    try:
        from core.soap_gender_agreement import gender_prompt_directive, norm_sesso_anagrafica

        if not norm_sesso_anagrafica(sesso):
            # Still warn polish not to invent flips when sex unknown.
            return " " + gender_prompt_directive(None)
        return " " + gender_prompt_directive(sesso)
    except Exception:
        return ""


def _prompt_motivo(ds: str, *, sesso: Any = None) -> Tuple[str, str]:
    system = (
        "Sei un medical scribe osteopatico. Formalizza SOLO la prosa del Motivo/"
        "sintomi principali già estratti. Nessun fatto nuovo. Niente reperti d'esame, "
        "niente piano terapeutico, niente jargon O (TART, sticky, DS). "
        "Mantieni lateralità DX/SX già presenti."
        f"{_gender_sys_suffix(sesso)} "
        "Rispondi solo JSON."
    )
    user = (
        "Riscrivi in prosa clinica continua e fluida (lead = motivo dominante della visita). "
        "Vietato aggiungere sintomi, sedi, durate, farmaci o path-of-care assenti dal testo. "
        "Vietato elenco «Distretto:» / «A livello…». "
        "OBBLIGO: conserva OGNI dominio/sintomo già presente (cervicale, cefalea, spalla, "
        "lombare, anca/inguine, ginocchio, mano, masticazione, …) con i relativi HPI "
        "(onset, durata, impatto) già scritti — formalizza, non omettere e non riassumere via. "
        "Vietato collassare multi-dominio nel solo motivo dominante. "
        "Vietato copiare dialogo ASR/clinico grezzo.\n\n"
        "TESTO_ATTUALE:\n"
        f"{ds}\n\n"
        'Risposta JSON: {"descrizione_sintomi": "..."}'
    )
    return system, user


def _prompt_o(
    obj_payload: Dict[str, Any],
    *,
    sesso: Any = None,
    grezzo: str = "",
) -> Tuple[str, str]:
    system = (
        "Sei un medical scribe osteopatico. Formalizza SOLO i campi Objective già estratti. "
        "Nessun fatto nuovo, niente dialogo terapista, niente comandi d'esame "
        "(ROT, Lasègue, All'esame). Mantieni lateralità DX/SX/bilaterale."
        f"{_gender_sys_suffix(sesso)} "
        "Rispondi solo JSON."
    )
    lat_block = ""
    try:
        from core.o_laterality_checklist import build_o_laterality_checklist_prompt_block

        lat_block = build_o_laterality_checklist_prompt_block(grezzo or "")
    except Exception:
        lat_block = ""
    user = (
        "Riscrivi in prosa clinica per distretto i campi sotto. "
        "Non inventare reperti. Non spostare sintomi Subjective in O. "
        "Se un campo è vuoto, lascialo []."
        f"{lat_block}\n"
        f"O_ATTUALE:\n{json.dumps(obj_payload, ensure_ascii=False, indent=2)}\n\n"
        'Risposta JSON: {"osservazioni_esame": [...], "segni_clinici": [...], '
        '"limitazioni_funzionali": [...]}'
    )
    return system, user


def _prompt_p(plan_payload: Dict[str, Any], *, sesso: Any = None) -> Tuple[str, str]:
    system = (
        "Sei un medical scribe osteopatico. Formalizza SOLO le voci Plan già estratte. "
        "Nessuna inventiva: vietato aggiungere stretching, esercizi, tecniche, follow-up "
        "o «indicato in seduta» non già presenti. Niente Proposta AI nuove."
        f"{_gender_sys_suffix(sesso)} "
        "Rispondi solo JSON."
    )
    user = (
        "Riscrivi in forma clinica compatta le voci esistenti. "
        "Collassa doppioni e parafrasi della stessa tecnica/distretto "
        "(es. «onde d'urto primo raggio / MTP» ≡ «onde d'urto sul primo raggio / MTP»; "
        "«respirazione addominale» ≡ «respirazione diaframmatica/costale» se stesso consiglio; "
        "«continuare esercizi domiciliari» ≡ «continuare gli esercizi domiciliari concordati»). "
        "Un solo follow-up se è la stessa finestra temporale "
        "(«rivalutazione tra un mese» ≡ «tra 1 mese» ≡ «tra 3-4 settimane»). "
        "Non aggiungere terapie. Non riscrivere anamnesi in Plan.\n\n"
        f"P_ATTUALE:\n{json.dumps(plan_payload, ensure_ascii=False, indent=2)}\n\n"
        'Risposta JSON con le stesse chiavi (liste di stringhe).'
    )
    return system, user


def _prompt_apr(storia: str, *, sesso: Any = None, grezzo: str = "") -> Tuple[str, str]:
    system = (
        "Sei un medical scribe osteopatico. Formalizza SOLO l'anamnesi patologica "
        "remota / comorbidità (`storia_clinica`) già estratta. "
        "Nessun fatto nuovo: vietato inventare traumi, interventi, diagnosi, farmaci. "
        "Puoi eliminare bullet vaghi/sovrapposti (es. «Ha subito un intervento» nudo; "
        "thin «Trauma cranico minore» se già coperto da «diversi traumi cranici»). "
        "Attacca cue temporali orfani all'evento clinico chiaro. "
        "Mantieni lateralità DX/SX già presenti. Solo fatti attestati dal grezzo/testo."
        f"{_gender_sys_suffix(sesso)} "
        "Rispondi solo JSON."
    )
    g_snip = str(grezzo or "").strip()
    if len(g_snip) > 3500:
        g_snip = g_snip[:3500] + "\n…"
    grezzo_block = (
        f"\nGREZZO_COLLOQUIO (solo attestazione; non inventare da qui):\n{g_snip}\n"
        if len(g_snip) >= 40
        else ""
    )
    user = (
        "Riscrivi in bullet atomici clinici (un evento per riga, prefisso «- »). "
        "Formalizza la prosa; collassa parafrasi dello stesso fatto; "
        "elimina stub vaghi e orologi orfani senza evento. "
        "Non aggiungere eventi assenti dal TESTO_ATTUALE (né dal grezzo se non già in APR).\n"
        f"{grezzo_block}\n"
        f"TESTO_ATTUALE:\n{storia}\n\n"
        'Risposta JSON: {"storia_clinica": "- …\\n- …"}'
    )
    return system, user


def _call_section(
    llm_fn: LlmFn, system: str, user: str, *, label: str
) -> Optional[Dict[str, Any]]:
    try:
        raw = llm_fn(system, user)
    except Exception as e:
        logger.info("section_polish %s llm skip: %s", label, e)
        return None
    data = _parse_json_obj(raw)
    if not data:
        logger.info("section_polish %s parse empty/fail", label)
    return data


def _accept_motivo(before: str, after: str, *, grezzo: str = "") -> bool:
    a = str(after or "").strip()
    b = str(before or "").strip()
    if not a or len(a) < 24:
        return False
    if not _laterality_preserved(b, a):
        return False
    if _RX_ASR_DUMP.search(a) and not _RX_ASR_DUMP.search(b):
        return False
    if not _content_overlap_ok(b, a):
        return False
    # Never drop grezzo-attested domains already present in pre-polish Motivo.
    if not _domains_preserved(b, a, grezzo=grezzo):
        return False
    # Anti-inventiva length explosion (formalize, don't essay).
    if len(a) > max(len(b) * 1.6, len(b) + 220):
        return False
    # Anti-shrink of multi-domain Motivo: refuse if collapsed too hard.
    if len(b) > 180 and len(a) < max(60, int(len(b) * 0.45)):
        return False
    return True


def _apr_bullets(text: str) -> List[str]:
    out: List[str] = []
    for ln in str(text or "").replace("\r\n", "\n").split("\n"):
        st = ln.strip()
        if not st:
            continue
        if re.match(r"(?i)^(?:anamnesi|storia|comorbid|APR)\b", st) and not re.match(
            r"^[-•*]\s*", st
        ):
            continue
        core = re.sub(r"^[-•*]\s*", "", st).strip()
        if core:
            out.append(core)
    return out


def _apr_fact_tokens(text: str) -> set:
    """Distinctive clinical tokens for APR inventiva/overlap gates."""
    stop = {
        "anni",
        "anno",
        "fa",
        "circa",
        "dopo",
        "prima",
        "anche",
        "avere",
        "avuto",
        "subito",
        "stato",
        "stata",
        "paziente",
        "anamnesi",
        "storia",
        "eta",
        "età",
        "giovane",
        "adulto",
        "adulta",
        "infantile",
        "passato",
        "pregresso",
        "pregressa",
        "riferisce",
        "riferito",
        "ha",
        "un",
        "una",
        "dei",
        "delle",
        "del",
        "della",
        "con",
        "per",
        "nel",
        "nella",
        "alla",
        "allo",
        "minore",
        "diversi",
        "diverse",
    }
    return {
        w
        for w in re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ]{4,}", str(text or "").lower())
        if w not in stop
    }


def _accept_apr(before: str, after: str, *, grezzo: str = "") -> bool:
    """
    Accept APR formalize if laterality holds, no inventiva, grezzo-safe.

    Drops of vague/dups are allowed; brand-new clinical facts are not.
    """
    a = str(after or "").strip()
    b = str(before or "").strip()
    if not a:
        return False
    if not _laterality_preserved(b, a):
        return False
    if _RX_ASR_DUMP.search(a) and not _RX_ASR_DUMP.search(b):
        return False
    # Formalize, don't essay / invent long narrative.
    if len(a) > max(len(b) * 1.55, len(b) + 180):
        return False
    src_tok = _apr_fact_tokens(b)
    dst_tok = _apr_fact_tokens(a)
    if src_tok and dst_tok:
        # Enough of the source clinical lexicon must survive (drops OK, wipe not).
        hit = len(src_tok & dst_tok) / float(len(src_tok))
        if hit < 0.28 and len(src_tok) >= 4:
            return False
    # Inventiva: new clinical tokens in after must appear in grezzo (or be stop).
    novel = dst_tok - src_tok
    g = str(grezzo or "")
    g_low = g.lower()
    if novel and len(g.strip()) >= 40:
        for tok in novel:
            if len(tok) < 5:
                continue
            if not re.search(rf"(?i)\b{re.escape(tok)}\w*\b", g_low):
                # Soft: allow typography variants already near source (stem overlap).
                if any(tok[:5] == s[:5] for s in src_tok if len(s) >= 5):
                    continue
                return False
    elif novel and len(g.strip()) < 40:
        # Without grezzo, refuse novel clinical content (formalize-only).
        if len(novel) >= 2:
            return False
    # Per-bullet grezzo attest when available (defense in depth).
    if len(g.strip()) >= 40:
        try:
            from core.apr_inventiva_gate import grezzo_attesta_atomo_apr

            for bullet in _apr_bullets(a):
                if len(bullet) < 8:
                    continue
                # Orphan time alone is scrubbed later; skip here.
                try:
                    from core.apr_inventiva_gate import e_orphan_time_only_apr

                    if e_orphan_time_only_apr(bullet):
                        continue
                except Exception:
                    pass
                # If bullet is clearly a rewrite of a source bullet, skip attest.
                bt = _apr_fact_tokens(bullet)
                if bt and any(
                    len(bt & _apr_fact_tokens(sb)) / float(len(bt)) >= 0.5
                    for sb in _apr_bullets(b)
                    if _apr_fact_tokens(sb)
                ):
                    continue
                if not grezzo_attesta_atomo_apr(bullet, g):
                    return False
        except Exception:
            pass
    return True


def _finalize_apr_storia(storia: str, *, grezzo: str = "") -> str:
    """Deterministic APR scrub after LLM (vague/dups/orphan time; grezzo gate)."""
    text = str(storia or "")
    if not text.strip():
        return text
    try:
        from core.soap_extract_quality import scrub_storia_clinica_apr

        cleaned = scrub_storia_clinica_apr(text, transcript=grezzo or "")
        if cleaned and cleaned.strip():
            text = cleaned
    except Exception:
        pass
    try:
        from core.anamnesi_remota_estrazione import polish_testo_anamnesi_remota_bullets

        polished = polish_testo_anamnesi_remota_bullets(text)
        if polished and polished.strip():
            text = polished
    except Exception:
        pass
    return text.strip()


def _merge_list_field(before: Any, after: Any, *, allow_fewer: bool = True) -> Any:
    src = _as_str_list(before)
    dst = _as_str_list(after)
    if not dst:
        return before
    # Laterality: whole-field guard
    if not _laterality_preserved(_field_blob(src), _field_blob(dst)):
        return before
    if not allow_fewer and len(dst) < len(src):
        return before
    # Cap inventiva: refuse large list growth
    if len(dst) > len(src) + 1 and len(dst) > max(2, int(len(src) * 1.5)):
        return before
    return dst


def _scrub_plan_therapy_dups(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Collapse same technique/district paraphrases + bare FU window dups (deterministic)."""
    out = dict(plan) if isinstance(plan, dict) else {}
    try:
        from core.plan_trattamento import deduplica_plan_sezioni

        deduplica_plan_sezioni(out)
    except Exception:
        try:
            from core.plan_trattamento import dedupe_plan_voci_near

            for key in _P_KEYS + (
                "monitoraggio_followup",
                "raccomandazioni_immediate",
                "terapie_prescritte",
                "esami_consigliati",
                "suggerimenti_sistema",
                "suggerimenti_terapeutici",
            ):
                cur = out.get(key)
                if isinstance(cur, list):
                    out[key] = dedupe_plan_voci_near([str(x) for x in cur])
        except Exception:
            pass
    return out


def _scrub_plan_inventiva(plan: Dict[str, Any], grezzo: str = "") -> Dict[str, Any]:
    """Drop inventiva P patterns; then collapse therapy/FU paraphrases."""
    out = dict(plan)
    g = str(grezzo or "")
    grezzo_attests_stretch = bool(
        re.search(
            r"(?i)\b(?:fatto|eseguit\w*|trattat\w*|abbiamo\s+fatto)\b.{0,40}stretch",
            g,
        )
    )
    try:
        from core.soap_phased_pipeline import (
            _plan_voce_e_inventiva_non_documentata,
            _plan_voce_e_proposta_ai_marcata,
        )
    except Exception:
        _plan_voce_e_inventiva_non_documentata = None  # type: ignore
        _plan_voce_e_proposta_ai_marcata = None  # type: ignore

    for key in _P_KEYS + ("suggerimenti_sistema", "suggerimenti_terapeutici"):
        cur = out.get(key)
        if not isinstance(cur, list):
            continue
        kept: List[Any] = []
        for x in cur:
            xs = str(x or "").strip()
            if not xs:
                continue
            # Bare inventiva label (with or without trailing period).
            if re.match(
                r"(?i)^\s*stretching(?:\s+indicato\s+in\s+seduta)?\.?\s*$", xs
            ) and not grezzo_attests_stretch:
                continue
            if _RX_STRETCH_INVENTIVA.match(xs) and not grezzo_attests_stretch:
                continue
            if _plan_voce_e_inventiva_non_documentata and _plan_voce_e_inventiva_non_documentata(
                xs
            ):
                if not (
                    _plan_voce_e_proposta_ai_marcata
                    and _plan_voce_e_proposta_ai_marcata(xs)
                ):
                    continue
            kept.append(xs)
        out[key] = kept
    return _scrub_plan_therapy_dups(out)


def apply_section_prose_polish(
    soap: Dict[str, Any],
    *,
    llm_fn: LlmFn,
    grezzo: str = "",
    sections: Optional[Sequence[str]] = None,
    sesso: Any = None,
) -> Dict[str, Any]:
    """
    In-place-ish: returns a (possibly new) SOAP dict with Motivo/O/P/APR formalized.

    APR (``subjective.storia_clinica``): formalize + drop vague/dups; grezzo-attested
    only; no inventiva. Deterministic scrub always runs after the LLM candidate.
    ``sesso`` anagrafica (M/F) guida accordo di genere in prompt + post-align.
    """
    if not isinstance(soap, dict) or not callable(llm_fn):
        return soap if isinstance(soap, dict) else {}
    if not section_polish_enabled():
        return soap

    want = {str(s).strip().lower() for s in (sections or ("s", "o", "p", "apr"))}
    # Aliases for APR section
    if "storia" in want or "storia_clinica" in want:
        want.add("apr")
    out = deepcopy(soap)
    try:
        from core.soap_gender_agreement import resolve_sesso

        sesso = resolve_sesso(sesso=sesso, soap=out)
    except Exception:
        pass
    flags: Dict[str, bool] = {}
    apr_before = ""
    sub0 = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
    if isinstance(sub0, dict):
        apr_before = str(sub0.get("storia_clinica") or "")
    # Snapshot for smoke/docs before/after (Motivo / O / P only).
    before_snap: Dict[str, Any] = {
        "descrizione_sintomi": str(sub0.get("descrizione_sintomi") or "")
        if isinstance(sub0, dict)
        else "",
        "storia_clinica": apr_before,
        "objective": {
            k: _as_str_list((out.get("objective") or {}).get(k))
            if isinstance(out.get("objective"), dict)
            else []
            for k in _O_KEYS
        },
        "plan": {
            k: _as_str_list((out.get("plan") or {}).get(k))
            if isinstance(out.get("plan"), dict)
            else []
            for k in _P_KEYS
        },
    }

    # --- S Motivo ---
    if "s" in want:
        sub = dict(out.get("subjective") or {}) if isinstance(out.get("subjective"), dict) else {}
        ds = str(sub.get("descrizione_sintomi") or "").strip()
        if ds:
            system, user = _prompt_motivo(ds, sesso=sesso)
            data = _call_section(llm_fn, system, user, label="motivo")
            cand = ""
            if isinstance(data, dict):
                cand = str(data.get("descrizione_sintomi") or "").strip()
            if cand and _accept_motivo(ds, cand, grezzo=grezzo):
                sub["descrizione_sintomi"] = cand
                out["subjective"] = sub
                # Freeze Motivo so late persist / anti-shrink cannot reinject inventory/ASR.
                out["_s_prose_locked"] = True
                out["_soap_section_polish_motivo_locked"] = True
                flags["s"] = True
            else:
                flags["s"] = False
                # Even on reject, freeze pre-polish Motivo against late inventory rebuild.
                out["_s_prose_locked"] = True
                out["_soap_section_polish_motivo_locked"] = True

    # --- O ---
    if "o" in want:
        obj = dict(out.get("objective") or {}) if isinstance(out.get("objective"), dict) else {}
        payload = {k: _as_str_list(obj.get(k)) for k in _O_KEYS}
        if any(payload.values()):
            system, user = _prompt_o(payload, sesso=sesso, grezzo=grezzo)
            data = _call_section(llm_fn, system, user, label="o")
            if isinstance(data, dict):
                changed = False
                for k in _O_KEYS:
                    if k not in data:
                        continue
                    merged = _merge_list_field(obj.get(k), data.get(k))
                    if merged != obj.get(k) and _as_str_list(merged):
                        obj[k] = merged
                        changed = True
                if changed:
                    out["objective"] = obj
                flags["o"] = changed
            else:
                flags["o"] = False
            # Post-polish O laterality gap-fill (grezzo DX/SX/bilaterale checklist).
            try:
                from core.o_laterality_checklist import gap_fill_o_laterality_da_grezzo

                gap_fill_o_laterality_da_grezzo(out, grezzo or "")
            except Exception:
                pass

    # --- P ---
    if "p" in want:
        plan = dict(out.get("plan") or {}) if isinstance(out.get("plan"), dict) else {}
        payload = {k: _as_str_list(plan.get(k)) for k in _P_KEYS if plan.get(k)}
        if payload:
            system, user = _prompt_p(payload, sesso=sesso)
            data = _call_section(llm_fn, system, user, label="p")
            if isinstance(data, dict):
                changed = False
                for k in _P_KEYS:
                    if k not in data:
                        continue
                    merged = _merge_list_field(plan.get(k), data.get(k), allow_fewer=True)
                    if merged != plan.get(k) and (
                        _as_str_list(merged) or not _as_str_list(plan.get(k))
                    ):
                        plan[k] = merged
                        changed = True
                before_plan_blob = json.dumps(payload, ensure_ascii=False)
                plan = _scrub_plan_inventiva(plan, grezzo=grezzo)
                # No net list growth vs source payload (formalize ≠ invent items).
                for k in _P_KEYS:
                    src_n = len(payload.get(k) or [])
                    cur = plan.get(k)
                    if isinstance(cur, list) and src_n and len(cur) > src_n:
                        plan[k] = cur[:src_n]
                        changed = True
                after_plan_blob = json.dumps(
                    {k: plan.get(k) for k in _P_KEYS}, ensure_ascii=False
                )
                if after_plan_blob != before_plan_blob:
                    changed = True
                out["plan"] = plan
                flags["p"] = changed
            else:
                flags["p"] = False
                out["plan"] = _scrub_plan_inventiva(plan, grezzo=grezzo)

    # --- APR / storia_clinica ---
    if "apr" in want:
        sub_apr = (
            dict(out.get("subjective") or {})
            if isinstance(out.get("subjective"), dict)
            else {}
        )
        sc0 = str(sub_apr.get("storia_clinica") or apr_before or "").strip()
        if sc0:
            cand = ""
            system, user = _prompt_apr(sc0, sesso=sesso, grezzo=grezzo)
            data = _call_section(llm_fn, system, user, label="apr")
            if isinstance(data, dict):
                cand = str(data.get("storia_clinica") or "").strip()
            working = sc0
            if cand and _accept_apr(sc0, cand, grezzo=grezzo):
                working = cand
            finalized = _finalize_apr_storia(working, grezzo=grezzo)
            if not finalized.strip():
                finalized = _finalize_apr_storia(sc0, grezzo=grezzo) or sc0
            sub_apr["storia_clinica"] = finalized
            out["subjective"] = sub_apr
            flags["apr"] = finalized.strip() != sc0.strip()
        else:
            flags["apr"] = False
    else:
        # Motivo/O/P-only runs must not rewrite APR.
        sub_final = out.get("subjective")
        if isinstance(sub_final, dict):
            sub_final = dict(sub_final)
            sub_final["storia_clinica"] = apr_before
            out["subjective"] = sub_final

    out["_soap_section_polish_before"] = before_snap
    if any(flags.values()):
        out["_soap_section_polished"] = True
        out["_soap_section_polish_flags"] = flags
    else:
        out["_soap_section_polished"] = False
        if flags:
            out["_soap_section_polish_flags"] = flags
    # Deterministic gender align after formalize (polish can reintroduce il/la wrong).
    try:
        from core.soap_gender_agreement import allinea_accordo_genere_soap

        out = allinea_accordo_genere_soap(out, sesso)
    except Exception:
        pass
    return out
