# -*- coding: utf-8 -*-
"""Pipeline consult: grezzo → facts tracciabili → bozza SOAP → verifica.

Non sostituisce browser_grezzo di default. Shadow logging via
``ANETOMY_SOAP_FACTS_SHADOW`` (default ON, opt-out ``=0``).

Cutover produzione (opt-in esplicito):
  ``ANETOMY_SOAP_FACTS_CUTOVER=1`` → SOAP body da compiler facts (+ note);
  path Gemini SOAP saltato o solo ICD (vedi ``docs/SOAP_FACTS_PIPELINE.md``).
  Default **OFF** (``0``): resta enrich additivo post-browser_grezzo.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.soap_strangler.ambiguity import apply_ambiguity_flags, build_verifica_items
from core.soap_strangler.compile_draft import compile_soap_draft, render_draft_text
from core.soap_strangler.extract import extract_factset
from core.soap_strangler.facts_schema import (
    FACTS_SCHEMA_VERSION,
    fact_to_consult_dict,
    validate_fact_dict,
)
from core.soap_strangler.schema import ClinicalFact, FactSet


def facts_cutover_enabled() -> bool:
    """
    Cutover facts→SOAP body. Default OFF.

    Opt-in: ``ANETOMY_SOAP_FACTS_CUTOVER=1`` (true/yes/on).
    Quando ON: il body S/O/A/P salvato preferisce la bozza compiler (+ note);
    Gemini SOAP viene saltato (ICD opzionale). Non è lo strangler cutover.
    """
    raw = os.getenv("ANETOMY_SOAP_FACTS_CUTOVER", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def facts_shadow_enabled() -> bool:
    """
    Shadow facts: default ON in runtime (log/report + enrich O/A/P da note/clinico).

    Opt-out: ``ANETOMY_SOAP_FACTS_SHADOW=0``.
    Sotto pytest: default OFF salvo ``=1`` esplicito (evita flood ``data/soap_facts_shadow/``).
    Se STRANGLER_SHADOW=1 o ``ANETOMY_SOAP_FACTS_CUTOVER=1`` resta comunque attivo.
    """
    if facts_cutover_enabled():
        return True
    raw_env = os.getenv("ANETOMY_SOAP_FACTS_SHADOW")
    under_pytest = bool(os.getenv("PYTEST_CURRENT_TEST"))
    if raw_env is None:
        default = "0" if under_pytest else "1"
        raw = default
    else:
        raw = raw_env.strip().lower()
    if raw in {"0", "false", "no", "off"}:
        raw_s = os.getenv("ANETOMY_SOAP_STRANGLER_SHADOW", "0").strip().lower()
        return raw_s in {"1", "true", "yes", "on"}
    if raw in {"1", "true", "yes", "on", ""}:
        return True
    return not under_pytest


def resolve_grezzo_e_note(
    grezzo: str,
    *,
    note_cliniche: str = "",
    soap: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """
    Risolve (grezzo_per_extract, note_cliniche).

    Se note esplicite mancano, spezza il footer ``NOTE AGGIUNTIVE DELL'OPERATORE``
    dal grezzo composto (Smart/Clinica → analisi).
    """
    tr = str(grezzo or "").strip()
    notes = str(note_cliniche or "").strip()
    if soap and isinstance(soap, dict) and not notes:
        notes = (
            str(soap.get("note_operatore") or "").strip()
            or str(soap.get("note_cliniche") or "").strip()
            or str(soap.get("_note_operatore") or "").strip()
        )
    if not notes and tr:
        try:
            from core.acquisizione_sessione import split_analisi_grezzo_e_note

            dialogo, notes_split = split_analisi_grezzo_e_note(tr)
            if notes_split:
                notes = notes_split
                tr = dialogo or tr
        except Exception:
            pass
    return tr, notes


def run_facts_pipeline(
    grezzo: str,
    *,
    grezzo_ref: str = "",
    ai_facts: Optional[List[Dict[str, Any]]] = None,
    prefer_ai: bool = False,
    extra_facts: Optional[List[Dict[str, Any]]] = None,
    note_cliniche: str = "",
) -> Dict[str, Any]:
    """
    Extract (detector ± AI) → annotate source/dest/ambiguity → compile draft.

    ``note_cliniche`` / note operatore: secondo canale clinico → fatti S/O/A/P
    (sintomi/QoL→S, osservazioni→O, ipotesi→A, piano/farmaci→P; equivalente
    ai segmenti ``⟦clinico⟧`` / mic-on nel grezzo).
    Se ``grezzo`` è il payload composto con footer NOTE AGGIUNTIVE e note vuote,
    lo split è automatico.

    Ritorna dict con factset, facts (consult JSON), draft, verifica, draft_text.
    Non persiste e non muta SOAP produzione (salvo chiamante enrich).
    """
    prefer = prefer_ai
    tr, notes = resolve_grezzo_e_note(grezzo, note_cliniche=note_cliniche)
    facts_in = ai_facts
    if facts_in is None:
        try:
            from core.soap_strangler.ai_adapter import (
                ai_prefer_enabled,
                try_extract_ai_facts,
            )

            facts_in = try_extract_ai_facts(tr)
            if facts_in and ai_prefer_enabled():
                prefer = True
        except Exception:
            facts_in = None

    factset = extract_factset(
        tr,
        grezzo_ref=grezzo_ref,
        ai_facts=facts_in,
        prefer_ai=prefer,
        note_cliniche=notes,
    )
    if extra_facts:
        for raw in extra_facts:
            if not isinstance(raw, dict):
                continue
            try:
                factset.facts.append(
                    ClinicalFact.from_dict(
                        {**raw, "extractor": raw.get("extractor") or "extra"}
                    )
                )
            except Exception:
                continue

    factset.facts = apply_ambiguity_flags(factset.facts, grezzo=tr)
    factset.facts_schema_version = FACTS_SCHEMA_VERSION
    factset.meta = {
        **dict(factset.meta or {}),
        "n_facts": len(factset.facts),
        "n_needs_review": sum(1 for f in factset.facts if f.needs_review),
        "pipeline": "facts_consult_v1",
        "has_note_cliniche": bool(notes),
    }

    draft = compile_soap_draft(factset, grezzo=tr)
    verifica = list(
        draft.get("verifica") or build_verifica_items(factset.facts, grezzo=tr)
    )
    consult_facts = [fact_to_consult_dict(f) for f in factset.facts]
    schema_errors = []
    for cf in consult_facts:
        schema_errors.extend(validate_fact_dict(cf))

    return {
        "ok": not schema_errors,
        "schema_errors": schema_errors,
        "factset": factset,
        "facts": consult_facts,
        "draft": draft,
        "verifica": verifica,
        "draft_text": render_draft_text(draft),
        "note_cliniche": notes,
        "metrics": {
            "n_facts": len(consult_facts),
            "n_needs_review": sum(1 for f in consult_facts if f.get("needs_review")),
            "n_verifica": len(verifica),
            "grezzo_sha1": factset.grezzo_sha1,
            "grezzo_ref": factset.grezzo_ref,
            "has_note_cliniche": bool(notes),
        },
    }


def _attest_norm(text: str) -> str:
    s = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return s.lstrip("-•* ").strip()


def _already_attested(needle: str, haystack: str, *, min_prefix: int = 28) -> bool:
    """Dedupe per significato/testo: substring o prefisso sostanziale già presente."""
    n = _attest_norm(needle)
    h = _attest_norm(haystack)
    if not n or not h:
        return False
    if n in h:
        return True
    pref_len = max(min_prefix, min(48, len(n)))
    pref = n[:pref_len]
    return len(pref) >= 12 and pref in h


def _merge_oap_text_additive(cur: str, new: str) -> Tuple[str, bool, str]:
    """
    Merge testo O (o slot analoghi).

    - Produzione vuota/magra (<24): fill da draft (fallback magro).
    - Produzione già ricca: append solo righe draft non già attestate (note additive).
    """
    cur_s = str(cur or "").strip()
    new_s = str(new or "").strip()
    if not new_s:
        return cur_s, False, ""
    if not cur_s or len(cur_s) < 24:
        if _attest_norm(cur_s) == _attest_norm(new_s):
            return cur_s, False, ""
        return new_s, True, "fill"
    to_add: List[str] = []
    for ln in new_s.splitlines():
        core = ln.lstrip("-•* ").strip()
        if not core:
            continue
        if _already_attested(core, cur_s):
            continue
        to_add.append(ln if ln.lstrip().startswith("-") else f"- {core}")
    if not to_add:
        return cur_s, False, ""
    return (cur_s.rstrip() + "\n" + "\n".join(to_add)).strip(), True, "additive"


def _merge_oap_list_additive(
    cur: Any, new_items: List[str], *, max_items: int = 24
) -> Tuple[List[str], bool, str]:
    """Merge liste P/A: fill se vuota, altrimenti additivo con dedupe."""
    items = [str(x).strip() for x in (new_items or []) if str(x).strip()]
    if not items:
        base = [str(x).strip() for x in cur] if isinstance(cur, list) else []
        return base, False, ""
    if not isinstance(cur, list) or not cur:
        return items, True, "fill"
    out = [str(x).strip() for x in cur if str(x).strip()]
    blob = " ".join(_attest_norm(x) for x in out)
    added = False
    for item in items:
        if _already_attested(item, blob):
            continue
        out.append(item)
        blob = f"{blob} {_attest_norm(item)}"
        added = True
        if len(out) > max_items:
            break
    if not added:
        return out, False, ""
    return out, True, "additive"


_RX_LAT_RIGHT = re.compile(
    r"(?i)\b(?:destr[oaie]|\bdx\b|a\s+destra)\b"
)
_RX_LAT_LEFT = re.compile(
    r"(?i)\b(?:sinistr[oaie]|\bsx\b|a\s+sinistra)\b"
)
_RX_ANAT_CONFLICT = re.compile(
    r"(?i)\b(?P<a>cervical\w*|lomb\w*|spalla|ginocch\w*|anca|gomito|"
    r"polso|piede|cavigli\w*|mascell\w*|mandibol\w*)\b"
)


def _hard_conflict_s_note(note_item: str, prod_s: str) -> str:
    """
    Conflitto duro laterality su stessa anatomia: note vs S produzione.
    Ritorna motivo breve o '' se nessun conflitto chiaro.
    """
    n = str(note_item or "")
    h = str(prod_s or "")
    if not n.strip() or not h.strip():
        return ""
    anat_m = _RX_ANAT_CONFLICT.search(n)
    if not anat_m:
        return ""
    anat = anat_m.group("a").lower()[:6]
    # Cerca stesso distretto in produzione
    if anat not in h.lower():
        return ""
    n_r, n_l = bool(_RX_LAT_RIGHT.search(n)), bool(_RX_LAT_LEFT.search(n))
    # Laterality produzione vicino al distretto (finestra grezza)
    idx = h.lower().find(anat)
    window = h[max(0, idx - 40) : idx + 60] if idx >= 0 else h
    h_r, h_l = bool(_RX_LAT_RIGHT.search(window)), bool(_RX_LAT_LEFT.search(window))
    if n_r and h_l and not h_r:
        return f"laterality_conflict:{anat}:note_dx_vs_s_sx"
    if n_l and h_r and not h_l:
        return f"laterality_conflict:{anat}:note_sx_vs_s_dx"
    return ""


def _merge_s_note_additive(
    prod_s: str, note_items: List[str]
) -> Tuple[str, bool, List[Dict[str, str]]]:
    """
    Append additivo a S di fatti sintomo/QoL da note non già attestati.
    Formato: prosa canone (non dump bullet). Hard conflict → verifica[].
    """
    cur = str(prod_s or "").strip()
    items = [str(x).strip() for x in (note_items or []) if str(x).strip()]
    if not items:
        return cur, False, []
    verifica: List[Dict[str, str]] = []
    pending: List[str] = []
    for item in items:
        if _already_attested(item, cur):
            continue
        conflict = _hard_conflict_s_note(item, cur)
        pending.append(item.lstrip("-•* ").strip())
        if conflict:
            verifica.append(
                {
                    "code": "NOTE_S_HARD_CONFLICT",
                    "message": conflict,
                    "note_fact": item[:160],
                }
            )
    if not pending:
        return cur, False, verifica
    try:
        from core.soap_strangler.compile_s import weave_additive_into_s

        merged = weave_additive_into_s(cur, pending)
    except Exception:
        # Fallback prosa semplice (mai bullet nudi)
        add = "Riferisce inoltre " + "; ".join(
            p.rstrip(".") for p in pending if p
        ) + "."
        merged = (cur + " " + add).strip() if cur else (
            f"Viene per {pending[0][0].lower() + pending[0][1:]}."
            if pending
            else cur
        )
    if _attest_norm(merged) == _attest_norm(cur):
        return cur, False, verifica
    return merged, True, verifica


def draft_to_production_soap(
    draft: Dict[str, Any],
    *,
    verifica: Optional[List[Dict[str, Any]]] = None,
    base: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Mappa bozza facts → shape SOAP produzione (S/O/A/P).

    Usato dal cutover ``ANETOMY_SOAP_FACTS_CUTOVER=1``. Non inventa campi
    assenti dal draft. Scrub O applicato.
    """
    soap: Dict[str, Any] = dict(base) if isinstance(base, dict) else {}
    dsubj = draft.get("subjective") if isinstance(draft.get("subjective"), dict) else {}
    dobj = draft.get("objective") if isinstance(draft.get("objective"), dict) else {}
    dass = draft.get("assessment") if isinstance(draft.get("assessment"), dict) else {}
    dplan = draft.get("plan") if isinstance(draft.get("plan"), dict) else {}

    desc = str(dsubj.get("descrizione_sintomi") or "").strip()
    note_add = [
        str(x).strip()
        for x in (dsubj.get("note_sintomi_additivi") or [])
        if str(x).strip()
    ]
    if note_add:
        try:
            from core.soap_strangler.compile_s import weave_additive_into_s

            desc = weave_additive_into_s(desc, note_add)
        except Exception:
            pass
    soap["subjective"] = {
        **(soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}),
        "descrizione_sintomi": desc,
        "storia_clinica": str(dsubj.get("storia_clinica") or "").strip(),
        "fattori_aggravanti": str(dsubj.get("fattori_aggravanti") or "").strip(),
        "fattori_allevianti": str(dsubj.get("fattori_allevianti") or "").strip(),
    }
    try:
        from core.soap_strangler.compile_o import scrub_o_slot_text
    except Exception:
        scrub_o_slot_text = lambda x: str(x or "")  # type: ignore[assignment]
    soap["objective"] = {
        **(soap.get("objective") if isinstance(soap.get("objective"), dict) else {}),
        "segni_clinici": scrub_o_slot_text(str(dobj.get("segni_clinici") or "")),
        "limitazioni": scrub_o_slot_text(str(dobj.get("limitazioni") or "")),
        "note": scrub_o_slot_text(str(dobj.get("note") or "")),
    }
    if dobj.get("disfunzioni_somatiche"):
        soap["objective"]["disfunzioni_somatiche"] = list(
            dobj.get("disfunzioni_somatiche") or []
        )
    soap["assessment"] = {
        **(soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}),
        "ipotesi_diagnostiche": [
            str(x).strip() for x in (dass.get("ipotesi") or []) if str(x).strip()
        ],
    }
    soap["plan"] = {
        **(soap.get("plan") if isinstance(soap.get("plan"), dict) else {}),
        "interventi_in_seduta": [
            str(x).strip() for x in (dplan.get("eseguito_oggi") or []) if str(x).strip()
        ],
        "esercizi_autocura": [
            str(x).strip() for x in (dplan.get("programmato") or []) if str(x).strip()
        ],
    }
    ver = list(verifica or draft.get("verifica") or [])
    soap["verifica"] = ver
    soap["_soap_facts_cutover"] = True
    soap["_soap_compiler"] = "facts_consult_v1"
    return soap


def apply_facts_cutover_to_soap(
    soap: Dict[str, Any],
    draft: Dict[str, Any],
    *,
    verifica: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Sostituisce body S/O/A/P produzione con draft compiler (cutover ON)."""
    meta: Dict[str, Any] = {"applied": False, "mode": "cutover", "slots": []}
    if not isinstance(soap, dict) or not isinstance(draft, dict):
        return meta
    built = draft_to_production_soap(draft, verifica=verifica, base=soap)
    for sec in ("subjective", "objective", "assessment", "plan"):
        soap[sec] = built.get(sec) or {}
        meta["slots"].append(sec)
    soap["verifica"] = list(built.get("verifica") or [])
    soap["_soap_facts_cutover"] = True
    soap["_soap_compiler"] = "facts_consult_v1"
    meta["applied"] = True
    soap["_soap_facts_enrich"] = meta
    return meta


def enrich_production_soap_from_facts_draft(
    soap: Dict[str, Any],
    draft: Dict[str, Any],
    *,
    notes_nonempty: bool = False,
) -> Dict[str, Any]:
    """
    Bridge: merge fatti S/O/A/P dalla bozza facts (note_cliniche / ⟦clinico⟧) in SOAP produzione.

    Policy (corpus-general) — note = secondo canale clinico:
    - Sintomi/QoL da note → **S additiva in prosa** (anche se S produzione già ricca);
      **mai** sostituire S ricca con S facts scheletrica.
    - Osservazioni/test → O; ipotesi → A; piano/farmaci → P: sempre additivi
      se non già attestati (fill magro resta fallback). Scrub O su (lato?)/leak/mash.
    - Conferma grezzo → dedupe; fatto nota preferito se reinterpretazione terapista.
    - Hard conflict → verifica[] (opzionale), niente silent-drop dei fatti nota.
    """
    meta: Dict[str, Any] = {
        "applied": False,
        "slots": [],
        "policy": "additive_note_soap",
        "verifica": [],
    }
    if not isinstance(soap, dict) or not isinstance(draft, dict):
        return meta
    dsubj = (
        draft.get("subjective")
        if isinstance(draft.get("subjective"), dict)
        else {}
    )
    note_s_items = [
        str(x).strip()
        for x in (dsubj.get("note_sintomi_additivi") or [])
        if str(x).strip()
    ]
    if not notes_nonempty:
        # Inline clinico markers already extracted into draft O/A/P — allow if draft has OAP/S-note
        dobj = draft.get("objective") or {}
        has_oap = bool(
            str((dobj or {}).get("segni_clinici") or "").strip()
            or (draft.get("assessment") or {}).get("ipotesi")
            or (draft.get("plan") or {}).get("programmato")
            or (draft.get("plan") or {}).get("eseguito_oggi")
            or note_s_items
        )
        if not has_oap:
            return meta

    # --- S: fill se vuota; se ricca → solo append fatti nota non attestati ---
    subj = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else None
    if subj is None:
        soap["subjective"] = {}
        subj = soap["subjective"]
    prod_s = str(subj.get("descrizione_sintomi") or "").strip()
    draft_s = str(dsubj.get("descrizione_sintomi") or "").strip()
    if not prod_s and draft_s:
        subj["descrizione_sintomi"] = draft_s
        meta["slots"].append("S")
        meta["applied"] = True
        prod_s = draft_s
    elif note_s_items:
        merged_s, changed_s, conf_s = _merge_s_note_additive(prod_s, note_s_items)
        if conf_s:
            meta["verifica"].extend(conf_s)
            existing_v = soap.get("verifica")
            if not isinstance(existing_v, list):
                existing_v = []
            soap["verifica"] = existing_v + conf_s
        if changed_s:
            # Mai rimpiazzare con bozza scheletrica: solo append/fill da note_sintomi
            subj["descrizione_sintomi"] = merged_s
            meta["slots"].append("S+" if prod_s else "S")
            meta["applied"] = True

    # --- O (sempre additivo se draft ha linee non attestate; scrub (lato?)/leak/mash) ---
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else None
    if obj is None:
        soap["objective"] = {}
        obj = soap["objective"]
    dobj = draft.get("objective") if isinstance(draft.get("objective"), dict) else {}
    try:
        from core.soap_strangler.compile_o import scrub_o_slot_text
    except Exception:
        scrub_o_slot_text = None  # type: ignore[assignment]
    for key in ("segni_clinici", "limitazioni", "note"):
        cur = str(obj.get(key) or "").strip()
        new = str(dobj.get(key) or "").strip()
        if scrub_o_slot_text is not None:
            if cur:
                scrubbed_cur = scrub_o_slot_text(cur)
                if scrubbed_cur != cur:
                    obj[key] = scrubbed_cur
                    cur = scrubbed_cur
                    meta["slots"].append(f"O.{key}.scrub")
                    meta["applied"] = True
            if new:
                new = scrub_o_slot_text(new)
        if not new:
            continue
        merged, changed, mode = _merge_oap_text_additive(cur, new)
        if changed:
            if scrub_o_slot_text is not None:
                merged = scrub_o_slot_text(merged) or merged
            obj[key] = merged
            suffix = "" if mode == "fill" else "+"
            meta["slots"].append(f"O.{key}{suffix}")
            meta["applied"] = True

    # --- A (ipotesi_diagnostiche produzione) ---
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else None
    if ass is None:
        soap["assessment"] = {}
        ass = soap["assessment"]
    dass = draft.get("assessment") if isinstance(draft.get("assessment"), dict) else {}
    ipotesi = [str(x).strip() for x in (dass.get("ipotesi") or []) if str(x).strip()]
    if ipotesi:
        merged_a, changed_a, mode_a = _merge_oap_list_additive(
            ass.get("ipotesi_diagnostiche"), ipotesi, max_items=8
        )
        if changed_a:
            ass["ipotesi_diagnostiche"] = merged_a
            meta["slots"].append("A.ipotesi" if mode_a == "fill" else "A.ipotesi+")
            meta["applied"] = True

    # --- P (sempre additivo: note plan items non devono perdersi su P già pieno) ---
    plan = soap.get("plan") if isinstance(soap.get("plan"), dict) else None
    if plan is None:
        soap["plan"] = {}
        plan = soap["plan"]
    dplan = draft.get("plan") if isinstance(draft.get("plan"), dict) else {}
    done = [str(x).strip() for x in (dplan.get("eseguito_oggi") or []) if str(x).strip()]
    prog = [str(x).strip() for x in (dplan.get("programmato") or []) if str(x).strip()]
    if done:
        merged_d, changed_d, mode_d = _merge_oap_list_additive(
            plan.get("interventi_in_seduta"), done
        )
        if changed_d:
            plan["interventi_in_seduta"] = merged_d
            meta["slots"].append("P.eseguito" if mode_d == "fill" else "P.eseguito+")
            meta["applied"] = True
    if prog:
        merged_p, changed_p, mode_p = _merge_oap_list_additive(
            plan.get("esercizi_autocura"), prog
        )
        if changed_p:
            plan["esercizi_autocura"] = merged_p
            meta["slots"].append(
                "P.programmato" if mode_p == "fill" else "P.programmato+"
            )
            meta["applied"] = True

    if meta["applied"]:
        soap["_soap_facts_enrich"] = meta
    return meta


def maybe_run_facts_shadow_after_motori(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    grezzo_ref: str = "",
    note_cliniche: str = "",
    enrich_production: bool = True,
) -> Optional[Dict[str, Any]]:
    """
    Hook shadow: esegue facts pipeline e logga under ``data/soap_facts_shadow/``.

    Con ``enrich_production`` e note/clinico presenti, merge **additivo** dei fatti
    draft in S/O/A/P (anche se produzione già ricca): sintomi/QoL nota → S+;
    mai sostituire S ricca con S facts scheletrica.
    """
    if not facts_shadow_enabled():
        return None
    if not isinstance(soap, dict):
        return None

    tr_raw = (
        grezzo
        or str(soap.get("_trascrizione_riferimento") or "")
        or str(soap.get("_testo_colloquio_grezzo") or "")
    ).strip()
    if not tr_raw and not str(note_cliniche or "").strip():
        return {"skipped": True, "reason": "no_grezzo"}

    tr, notes = resolve_grezzo_e_note(tr_raw, note_cliniche=note_cliniche, soap=soap)
    if notes:
        soap.setdefault("_note_operatore", notes)
        if not str(soap.get("note_operatore") or "").strip():
            soap["note_operatore"] = notes
        soap["note_cliniche"] = notes

    # Grezzo per extract: dialogo (+ marker inline); note separate
    if not tr.strip() and notes:
        tr = ""  # solo note → extract usa note_cliniche

    try:
        result = run_facts_pipeline(
            tr or tr_raw,
            grezzo_ref=grezzo_ref or str(soap.get("_colloquio_id") or ""),
            note_cliniche=notes,
        )
    except Exception as exc:  # noqa: BLE001
        payload = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        soap["_soap_facts_shadow"] = payload
        return payload

    metrics = result.get("metrics") or {}
    notes_eff = str(result.get("note_cliniche") or notes or "").strip()
    has_inline = bool(
        re.search(r"⟦(?:mic:|clinico)", tr_raw or tr or "", flags=re.I)
    )
    verifica_full = list(result.get("verifica") or [])
    enrich_meta: Dict[str, Any] = {}
    cutover_on = facts_cutover_enabled()
    if enrich_production and cutover_on:
        try:
            enrich_meta = apply_facts_cutover_to_soap(
                soap,
                result.get("draft") or {},
                verifica=verifica_full,
            )
        except Exception:
            enrich_meta = {"applied": False, "mode": "cutover", "error": True}
    elif enrich_production and (notes_eff or has_inline):
        try:
            enrich_meta = enrich_production_soap_from_facts_draft(
                soap,
                result.get("draft") or {},
                notes_nonempty=bool(notes_eff or has_inline),
            )
        except Exception:
            enrich_meta = {}

    # Persist verifica[] su SOAP (UI Smart) — unisci senza silent-drop
    if verifica_full:
        existing_v = soap.get("verifica")
        if not isinstance(existing_v, list):
            existing_v = []
        seen_keys = {
            (
                str(v.get("reason") or v.get("code") or ""),
                str(v.get("quote") or v.get("message") or "")[:80],
            )
            for v in existing_v
            if isinstance(v, dict)
        }
        for v in verifica_full:
            if not isinstance(v, dict):
                continue
            key = (
                str(v.get("reason") or v.get("code") or ""),
                str(v.get("quote") or v.get("message") or "")[:80],
            )
            if key in seen_keys:
                continue
            existing_v.append(v)
            seen_keys.add(key)
        soap["verifica"] = existing_v

    # Coda UI-friendly (senza jargon debug)
    soap["_verifica_ui"] = _verifica_for_ui(
        soap.get("verifica") or [],
        acknowledged=soap.get("_verifica_ack") or [],
    )

    summary = {
        "ok": bool(result.get("ok")),
        "n_facts": metrics.get("n_facts"),
        "n_needs_review": metrics.get("n_needs_review"),
        "n_verifica": metrics.get("n_verifica"),
        "grezzo_sha1": metrics.get("grezzo_sha1"),
        "has_note_cliniche": bool(notes_eff),
        "enrich": enrich_meta,
        "cutover": bool(cutover_on and (enrich_meta or {}).get("applied")),
        "verifica_preview": (result.get("verifica") or [])[:8],
        "s_preview": str(
            ((result.get("draft") or {}).get("subjective") or {}).get(
                "descrizione_sintomi"
            )
            or ""
        )[:500],
        "o_preview": str(
            ((result.get("draft") or {}).get("objective") or {}).get("segni_clinici")
            or ""
        )[:400],
    }
    soap["_soap_facts_shadow"] = {
        "ok": summary["ok"],
        "n_facts": summary["n_facts"],
        "n_needs_review": summary["n_needs_review"],
        "n_verifica": summary["n_verifica"],
        "has_note_cliniche": summary["has_note_cliniche"],
        "enrich_applied": bool((enrich_meta or {}).get("applied")),
        "cutover": summary["cutover"],
        "verifica": verifica_full[:24],
    }
    _persist_facts_shadow(summary, result, grezzo_ref=str(metrics.get("grezzo_ref") or ""))
    return summary


_VERIFICA_LABELS = {
    "vertebral_level_asr_garbled": "Livello vertebrale poco chiaro nella trascrizione",
    "drug_name_asr_unclear": "Nome farmaco poco chiaro — da confermare",
    "drug_dosage_unclear": "Dosaggio farmaco non chiaro",
    "missing_laterality": "Lateralità (destra/sinistra) da confermare",
    "imaging_ref_unclear": "Referto / imaging senza riferimento chiaro",
    "interpretation_hypothesis_only": "Ipotesi clinica — non certezza",
    "fascia_toraco_lombare_asr": "Anatomia «fascia» da verificare (ASR)",
    "NOTE_S_HARD_CONFLICT": "Conflitto laterality tra note e sintomi",
    "note_hard_conflict": "Conflitto tra note e colloquio",
}


def _verifica_for_ui(
    verifica: List[Any],
    *,
    acknowledged: Optional[List[Any]] = None,
) -> List[Dict[str, str]]:
    """Lista corta ambiguità leggibili (no jargon interno)."""
    ack = set()
    for a in acknowledged or []:
        if isinstance(a, dict):
            ack.add(str(a.get("id") or a.get("key") or ""))
        else:
            ack.add(str(a))
    out: List[Dict[str, str]] = []
    for i, v in enumerate(verifica or []):
        if not isinstance(v, dict):
            continue
        reason = str(v.get("reason") or v.get("code") or "").strip()
        vid = str(v.get("fact_id") or v.get("id") or f"v{i}")
        key = f"{reason}:{vid}"
        if key in ack or vid in ack:
            continue
        label = _VERIFICA_LABELS.get(reason) or (
            reason.replace("_", " ").strip() if reason else "Punto da confermare"
        )
        quote = str(v.get("quote") or v.get("note_fact") or v.get("message") or "").strip()
        note = str(v.get("note") or "").strip()
        detail = quote or note
        if detail and len(detail) > 160:
            detail = detail[:157] + "…"
        out.append(
            {
                "id": key,
                "label": label[:120],
                "detail": detail,
                "reason": reason[:80],
            }
        )
        if len(out) >= 12:
            break
    return out


def _persist_facts_shadow(
    summary: Dict[str, Any],
    result: Dict[str, Any],
    *,
    grezzo_ref: str,
) -> None:
    try:
        override = os.getenv("ANETOMY_SOAP_FACTS_SHADOW_DIR", "").strip()
        if override:
            d = Path(override)
        else:
            strangler_dir = os.getenv("ANETOMY_SOAP_STRANGLER_SHADOW_DIR", "").strip()
            if strangler_dir:
                d = Path(strangler_dir) / "facts"
            else:
                d = (
                    Path(__file__).resolve().parents[2]
                    / "data"
                    / "soap_facts_shadow"
                )
        d.mkdir(parents=True, exist_ok=True)
        import time

        ts = time.strftime("%Y%m%dT%H%M%S")
        safe = "".join(
            c if c.isalnum() or c in "-_" else "_"
            for c in (grezzo_ref or summary.get("grezzo_sha1") or "anon")[:40]
        )
        (d / f"facts_{ts}_{safe}.json").write_text(
            json.dumps(
                {
                    "summary": summary,
                    "metrics": result.get("metrics"),
                    "verifica": result.get("verifica"),
                    "n_facts": summary.get("n_facts"),
                    "has_note_cliniche": summary.get("has_note_cliniche"),
                    "enrich": summary.get("enrich"),
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        (d / f"facts_{ts}_{safe}_draft.txt").write_text(
            str(result.get("draft_text") or ""),
            encoding="utf-8",
        )
    except Exception:
        pass
