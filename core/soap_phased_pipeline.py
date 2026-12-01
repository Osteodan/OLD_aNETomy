# -*- coding: utf-8 -*-
"""Phased SOAP: S → O → codici → A → P via continue-partial merge.

Intentional multi-call pipeline (not only MAX_TOKENS recovery).
Flag: ``ANETOMY_SOAP_PHASED`` (default OFF). Opt-in con ``=1``.

Fonte per fase:
- S: grezzo (voce paziente)
- O: grezzo ASR esame (**non** da S)
- Codici: da S+O già estratti
- A: da codici (S+O locked come contesto)
- P: grezzo ASR (indicazioni in seduta)

Quality baseline: ``gemini-2.5-flash-lite``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.soap_scribe_s_shared import (  # noqa: F401 — re-export for callers/tests
    ADDENDUM_PHASE_A,
    ADDENDUM_PHASE_ICD,
    ADDENDUM_PHASE_O,
    ADDENDUM_PHASE_P,
    ADDENDUM_PHASE_S,
    COMPITO_PHASE_A,
    COMPITO_PHASE_AP,
    COMPITO_PHASE_ICD,
    COMPITO_PHASE_O,
    COMPITO_PHASE_P,
    COMPITO_PHASE_S,
    addendum_for_phase,
    compito_for_phase,
    looks_like_monolite_compito,
    medical_scribe_base,
)

logger = logging.getLogger(__name__)

# Canonical order (codici before A; P last from grezzo).
PHASE_ORDER: Tuple[str, ...] = ("s", "o", "icd", "a", "p")
DEFAULT_PHASES: Tuple[str, ...] = PHASE_ORDER

# system_instruction = medical_scribe_base() + addendum_for_phase(phase)
# (= SHARED_CANONE + PHASE_DELTA). Never the monolite SOAP+ICD essay on O/ICD/A/P.


def phased_soap_enabled() -> bool:
    """True se la pipeline S→O→ICD→A→P è attiva sul path browser (default OFF)."""
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_PHASED_ENABLED", False))
    except Exception:
        raw = os.getenv("ANETOMY_SOAP_PHASED", "0").strip().lower()
        return raw not in ("0", "false", "no", "off")


def soap_is_path_a(soap: Any) -> bool:
    """True when SOAP was produced by Path A (phased S→O→ICD→A→P)."""
    if not isinstance(soap, dict):
        return False
    if soap.get("_soap_phased") or soap.get("_soap_path") == "path_a":
        return True
    # Non-empty phased meta only — empty ``{}`` must not trip hermetic skips.
    meta = soap.get("_phased_meta")
    return isinstance(meta, dict) and bool(meta)


def path_a_s_owned(soap: Any) -> bool:
    """
    True when Path A owns a usable Subjective S.

    Rival writers that rewrite ``descrizione_sintomi`` / inventory-rebuild must
    hard-skip: browser_grezzo monolite, continue_partial S salvage, anti-shrink /
    ``_browser_rebuild_ds_from_inventory``.

    Hard cut: when ``ANETOMY_SOAP_PHASED`` is OFF, never claim Path A ownership
    (no hermetic hard-skip logs on classic monolite / Pipeline B runs).
    """
    if not phased_soap_enabled():
        return False
    if not soap_is_path_a(soap):
        return False
    # phase_s_ok expects risultato with analisi_soap or flat SOAP keys.
    if isinstance(soap.get("analisi_soap"), dict):
        return phase_s_ok(soap)
    return phase_s_ok({"analisi_soap": soap})


def _path_a_ds_text(soap: Any) -> str:
    if not isinstance(soap, dict):
        return ""
    nested = soap.get("analisi_soap")
    src = nested if isinstance(nested, dict) else soap
    subj = src.get("subjective") if isinstance(src.get("subjective"), dict) else {}
    return str((subj or {}).get("descrizione_sintomi") or "").strip()


def path_a_force_pipeline_b() -> bool:
    """
    True when ``ANETOMY_SOAP_PATH_A_FORCE_B=1`` — always run Path-A-owned
    Pipeline B ``prosa_da_grezzo`` under Path A (never treat phase-S as rich).

    CC-equivalent without Path A: ``ANETOMY_SOAP_PHASED=0`` +
    ``ANETOMY_SOAP_BROWSER_PIPELINE_B=on``. Force-B keeps Path A routing and
    still attaches B as polish.

    Live ``os.environ`` wins over the Config class attribute (frozen at import)
    so a process that picks up ``.env`` late still honors FORCE_B.
    """
    raw = os.getenv("ANETOMY_SOAP_PATH_A_FORCE_B", "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_PATH_A_FORCE_B", False))
    except Exception:
        return False


def descrizione_sintomi_e_slotty_inventory(text: str) -> bool:
    """
    True se DS è checklist/slot inventario (semicolon mash), non prosa restore-first.

    Tipico Path A shadow: «Peggioramento/dolore notturno; decorso/progressione
    attestata; sintomi al risveglio…» — coverage alta, prosa no.
    """
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s or len(s) < 40:
        return False
    n_semi = s.count(";")
    if n_semi < 3:
        return False
    slot_hits = len(
        re.findall(
            r"(?i)\b(?:"
            r"peggioramento(?:/dolore)?|"
            r"decorso(?:/progressione)?|"
            r"progressione\s+attestata|"
            r"sintomi\s+al\s+risveglio|"
            r"assunzione\s+di\s+(?:antinfiammatori|fans)|"
            r"percorso\s+di\s+cure|"
            r"onset(?:/trigger)?|"
            r"impatto\s+funzionale"
            r")\b",
            s,
        )
    )
    if slot_hits >= 2:
        return True
    # Semicolon-checklist without named slots: many short clauses glued by `;`.
    if n_semi >= 5:
        parts = [p.strip() for p in s.split(";") if p.strip()]
        if len(parts) >= 6:
            short = sum(1 for p in parts if len(p) < 70)
            if short >= 4 and (short / len(parts)) >= 0.55:
                return True
    return False


def path_a_ds_is_absurd_dump(text: str) -> bool:
    """
    True when DS length alone proves dump, not readable restore-first prosa.

    Canone S tip. 1500–3500 (hard ≤ browser DS hard-cap, default 3500).
    Raw length must never count as richness — 839-class ~25k mapped_ds_len
    skipped B because the old gate treated long as rich.
    """
    s = str(text or "").strip()
    if not s:
        return False
    try:
        from core.soap_browser_path import browser_ds_hard_cap_chars

        cap = int(browser_ds_hard_cap_chars())
    except Exception:
        cap = 3500
    # Beyond hard-cap → dump (hard-cap is the readable ceiling).
    if len(s) > cap:
        return True
    # Soft band: very long + low sentence punctuation density = wall dump.
    if len(s) >= max(4500, int(cap * 1.2)):
        n_sent = len(re.findall(r"[.!?]", s))
        if n_sent < max(3, len(s) // 900):
            return True
    return False


_RX_PATH_A_SPORT_ACTIVITY_LEAD = re.compile(
    r"(?i)^\s*(?:ha\s+ripreso|ripresa\s+(?:dell['\u2019]?\s*)?attivit|"
    r"ripreso\s+(?:l['\u2019]?\s*)?attivit|"
    r"pratic(?:a|ava|are)\s+(?:sport|palestra|allenament)|"
    r"(?:in\s+)?palestra\b|"
    r"allenament\w*\b)"
)

_RX_PATH_A_PRIMARY_CONSULT_DOMAIN = re.compile(
    r"(?i)\b(?:"
    r"cervical\w*|collo\b|lombar\w*|dorso-?lombar|"
    r"rachide|schiena\b|spalla|masticaz\w*|atm\b|"
    r"parestes\w*|formicol\w*|notturn\w*"
    r")\b"
)


def path_a_ds_wrong_clinical_signals(text: str) -> bool:
    """
    True when DS shows wrong clinical quality (not 153-only): bad lead,
    multi-domain telegram without narrative opener, O/exam mash in S.
    """
    raw = str(text or "").strip()
    if not raw or len(raw) < 80:
        return False
    s = re.sub(r"\s+", " ", raw)
    # Sport/palestra lead while primary consult domains appear later (838/839).
    lead = s[:220]
    if _RX_PATH_A_SPORT_ACTIVITY_LEAD.search(lead):
        body = s[min(len(s), 80) :]
        if _RX_PATH_A_PRIMARY_CONSULT_DOMAIN.search(body):
            # Narrative clinical lead would open with «Viene per…» etc.
            if not re.search(
                r"(?i)^\s*(?:il\s+paziente|la\s+paziente|viene\s+per|"
                r"si\s+presenta|lamenta|riferisce|il\s+motivo)",
                s,
            ):
                return True
    # Multi-domain inventory without narrative lead (telegram/list shape).
    narrative = bool(
        re.search(
            r"(?i)^(?:il\s+paziente|la\s+paziente|viene\s+per|"
            r"si\s+presenta|lamenta|riferisce|il\s+motivo)",
            s,
        )
    )
    if not narrative and len(s) >= 400:
        domain_hits = len(
            re.findall(
                r"(?i)\b(?:"
                r"cervical\w*|lombar\w*|ginocch\w*|spalla|anca|"
                r"masticaz\w*|mano|piede|parestes\w*|formicol\w*"
                r")\b",
                s,
            )
        )
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", s) if p.strip()]
        short = sum(1 for p in parts if len(p) < 55)
        if domain_hits >= 4 and len(parts) >= 4 and short >= 3:
            return True
    # Exam-command / O mash leaking into Subjective.
    if re.search(
        r"(?i)\b(?:stendi|spingi|lascia\s+andare|porta\s+il\s+mento|"
        r"fai\s+forza|ruota\s+la\s+testa)\b",
        s,
    ):
        return True
    return False


def path_a_s_needs_prosa_polish(soap: Any) -> bool:
    """
    True when Path A owns S but DS is NOT rich continuous prosa → need
    restore-first Pipeline B ``prosa_da_grezzo`` (Path-A-owned polish).

    Richness is clinical quality, **not** raw length. NOT rich when:
    thin/empty, telegraphic/slotty/mash/semicolon-checklist, absurdly long
    dump, or wrong clinical quality signals. Force-B always returns True.

    Rich continuous prosa → False (keep phase-S / skip B rewrite).
    """
    if not soap_is_path_a(soap):
        return False
    if path_a_force_pipeline_b():
        return True
    ds = _path_a_ds_text(soap)
    if not ds:
        return True
    # Thin is a quality failure; length alone never proves richness.
    if len(ds) < 120:
        return True
    try:
        if path_a_ds_is_absurd_dump(ds):
            return True
    except Exception:
        if len(ds) > 3500:
            return True
    try:
        if descrizione_sintomi_e_slotty_inventory(ds):
            return True
    except Exception:
        pass
    try:
        from core.soap_extract_quality import descrizione_sintomi_e_browser_grezzo_mash

        if descrizione_sintomi_e_browser_grezzo_mash(ds):
            return True
    except Exception:
        pass
    # Multi-domain telegram without narrative lead (838-class).
    try:
        from core.soap_extract_quality import s_e_telegraphic_soft_mash

        if s_e_telegraphic_soft_mash(ds):
            return True
    except Exception:
        pass
    try:
        if path_a_ds_wrong_clinical_signals(ds):
            return True
    except Exception:
        pass
    return False


def stamp_path_a_meta(soap: Any, *, phased_meta: Any = None) -> Any:
    """Durable Path A ownership flags on SOAP (persistable)."""
    if not isinstance(soap, dict):
        return soap
    soap["_soap_phased"] = True
    soap["_soap_path"] = "path_a"
    if isinstance(phased_meta, dict):
        soap["_phased_meta"] = phased_meta
    return soap


def _soap_of(risultato: Any) -> Dict[str, Any]:
    if not isinstance(risultato, dict):
        return {}
    nested = risultato.get("analisi_soap")
    if isinstance(nested, dict):
        return nested
    if any(k in risultato for k in ("subjective", "objective", "assessment", "plan")):
        return risultato
    return {}


def _phased_soap_subjective(risultato: Any) -> Tuple[Any, Any, Dict[str, Any]]:
    """Return (soap_container, soap_dict_or_risultato, subjective_dict) or empties."""
    if not isinstance(risultato, dict):
        return None, None, {}
    soap = risultato.get("analisi_soap")
    if not isinstance(soap, dict):
        if any(k in risultato for k in ("subjective", "objective")):
            soap = risultato
        else:
            return None, None, {}
    subj = soap.get("subjective")
    if not isinstance(subj, dict):
        return soap, soap, {}
    return soap, soap, subj


def _write_phased_subjective(
    risultato: Dict[str, Any], soap: Any, subj: Dict[str, Any]
) -> None:
    if soap is risultato:
        risultato["subjective"] = subj
    else:
        soap2 = dict(soap)
        soap2["subjective"] = subj
        risultato["analisi_soap"] = soap2


def polish_phased_descrizione_sintomi(risultato: Any) -> Any:
    """
    Demash write-time su S phased: collassa eco «A livello» / etichette dominio.
    Mutates risultato in place when dict; idempotent; never invents clinical facts.
    """
    if not isinstance(risultato, dict):
        return risultato
    soap, soap_ref, subj0 = _phased_soap_subjective(risultato)
    if not subj0:
        return risultato
    ds0 = str(subj0.get("descrizione_sintomi") or "").strip()
    if not ds0:
        return risultato
    try:
        from core.soap_pipeline_b.polish_prosa_s import polish_descrizione_sintomi_b

        ds1 = polish_descrizione_sintomi_b(ds0)
    except Exception:
        ds1 = ds0
    if ds1 and ds1 != ds0:
        subj = dict(subj0)
        subj["descrizione_sintomi"] = ds1
        _write_phased_subjective(risultato, soap_ref, subj)
    return risultato


def _norm_apr_key(line: str) -> str:
    import re

    s = re.sub(r"^\s*[-•*]\s*", "", str(line or "").strip().lower())
    s = re.sub(r"\s+", " ", s)
    return s[:160]


_RX_APR_ASR_LEAD = re.compile(
    r"(?i)^(?:ad\s+eccezione\s+di\s+|eccetto\s+|a\s+parte\s+(?:di\s+)?|"
    r"salvo\s+|tranne\s+|oltre\s+(?:a\s+)?)"
)


def _ripulisci_lead_asr_apr(line: str) -> str:
    """Toglie lead ASR da domanda anamnestica («ad eccezione di un intervento…»)."""
    s = str(line or "").strip()
    if not s:
        return ""
    core = s.lstrip("-•* ").strip()
    cleaned = _RX_APR_ASR_LEAD.sub("", core).strip()
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned or core


def merge_apr_grezzo_into_phased_storia(
    risultato: Any, grezzo: str = ""
) -> Any:
    """
    Rete di sicurezza (quarantena ON): se phase-S omette APR attestati nel grezzo,
    appende bullet atomici deterministici mancanti in ``storia_clinica``.
    Non riscrive da P2/Core; non inventa oltre l'estrattore grezzo.
    """
    if not isinstance(risultato, dict):
        return risultato
    tr = str(grezzo or "").strip()
    if len(tr) < 60:
        return risultato
    soap, soap_ref, subj0 = _phased_soap_subjective(risultato)
    if soap is None or not isinstance(subj0, dict):
        return risultato
    if subj0.get("storia_clinica_operatore"):
        return risultato
    try:
        from core.anamnesi_remota_estrazione import (
            estrai_eventi_anamnesi_remota_da_transcript,
        )
        from core.s_clinical_inventory import assicura_lateralita_righe_da_grezzo

        apr_raw = [
            str(x).strip()
            for x in (estrai_eventi_anamnesi_remota_da_transcript(tr) or [])
            if str(x).strip()
        ]
        if not apr_raw:
            return risultato
        apr_lines = assicura_lateralita_righe_da_grezzo(apr_raw, tr, window=80)
    except Exception as e:
        logger.debug("phased APR grezzo merge skip: %s", e)
        return risultato

    sc0 = str(subj0.get("storia_clinica") or "").strip()
    existing_keys = {
        _norm_apr_key(ln)
        for ln in sc0.splitlines()
        if str(ln).strip()
    }
    # Also treat short token overlap as present (vite / piede piatto / trauma bacino).
    sc_low = sc0.lower()
    to_add: List[str] = []
    # Quarantine: never reintroduce ASR dialogue / non-clinical glue into storia.
    _is_dialogo = None
    _is_dump = None
    try:
        from core.soap_extract_quality import (
            _e_dialogo_apr_puro,
            testo_e_dump_dialogo_asr_s,
        )

        _is_dialogo = _e_dialogo_apr_puro
        _is_dump = testo_e_dump_dialogo_asr_s
    except Exception:
        pass

    for ln in apr_lines:
        core = _ripulisci_lead_asr_apr(ln)
        if not core:
            continue
        if _is_dialogo is not None and _is_dialogo(core):
            continue
        if _is_dump is not None and _is_dump(core):
            continue
        k = _norm_apr_key(core)
        if not k or k in existing_keys:
            continue
        # Soft overlap: if key tokens already in storia, skip.
        tokens = [t for t in k.split() if len(t) >= 5][:4]
        if tokens and all(t in sc_low for t in tokens):
            continue
        # Soft overlap on distinctive anatomy+procedure tokens (vite/intervento+piede).
        distinctive = [
            t
            for t in ("vite", "sospensione", "intervento", "protesi", "tiroidectomia")
            if t in k
        ]
        if distinctive and any(t in sc_low for t in distinctive):
            # Same procedure family already present — skip duplicate phrasing.
            if "piede" in k and "piede" in sc_low:
                continue
            if "vite" in k and "vite" in sc_low:
                continue
        to_add.append(f"- {core}")
        existing_keys.add(k)

    if not to_add:
        return risultato
    merged = sc0
    if merged and not merged.endswith("\n"):
        merged += "\n"
    merged += "\n".join(to_add)
    subj = dict(subj0)
    subj["storia_clinica"] = merged.strip()
    _write_phased_subjective(risultato, soap_ref, subj)
    return risultato


def ensure_apr_grezzo_in_storia_soap(soap: Any, grezzo: str = "") -> Any:
    """Late-pipeline: merge APR grezzo into ``soap`` dict (survives baseline rewrite)."""
    if not isinstance(soap, dict):
        return soap
    wrap: Dict[str, Any] = {"analisi_soap": soap}
    merge_apr_grezzo_into_phased_storia(wrap, grezzo)
    out = wrap.get("analisi_soap")
    return out if isinstance(out, dict) else soap


def scrub_phased_storia_apr(risultato: Any, *, grezzo: str = "") -> Any:
    """
    Path-A-owned APR shape: atomic bullets; drop ASR dialogue already in storia
    (phase-S can emit deixis that merge quarantine alone does not strip).
    """
    if not isinstance(risultato, dict):
        return risultato
    soap, soap_ref, subj0 = _phased_soap_subjective(risultato)
    if soap is None or not isinstance(subj0, dict):
        return risultato
    if subj0.get("storia_clinica_operatore"):
        return risultato
    sc0 = str(subj0.get("storia_clinica") or "").strip()
    if not sc0:
        return risultato
    try:
        from core.soap_extract_quality import scrub_storia_clinica_apr

        sc1 = scrub_storia_clinica_apr(
            sc0, transcript=str(grezzo or ""), step1_parsed=None
        )
    except Exception as e:
        logger.debug("phased APR scrub skip: %s", e)
        sc1 = sc0
    if sc1 and sc1 != sc0:
        subj = dict(subj0)
        subj["storia_clinica"] = sc1
        _write_phased_subjective(risultato, soap_ref, subj)
        if isinstance(soap_ref, dict):
            soap_ref["_path_a_apr_scrubbed"] = True
    return risultato


def _plan_voce_e_proposta_ai_marcata(voce: str) -> bool:
    """True se la voce è esplicitamente una proposta AI da confermare."""
    return bool(
        re.search(
            r"(?i)\bproposta\s+ai\b|\bda\s+confermare\b|\bpriorit[aà]\s+"
            r"clinico[- ]funzional",
            str(voce or ""),
        )
    )


def _plan_voce_e_inventiva_non_documentata(voce: str) -> bool:
    """
    True se voce P sembra inventiva non documentata (844-class).

    Keep if explicitly marked as AI proposal. Documented grezzo-attested
    items are filtered by callers that have grezzo; this catches clear
    inventiva patterns even without grezzo.
    """
    t = str(voce or "").strip()
    if not t:
        return True
    if _plan_voce_e_proposta_ai_marcata(t):
        return False
    # Clear inventiva patterns (844): never keep unless marked Proposta AI.
    # Do NOT blanket-drop all short stretching — grezzo-attested homework
    # from plan_da_grezzo must survive the late ASR scrub.
    if re.search(
        r"(?i)\b(?:"
        r"modulare\s+(?:il\s+)?trigemin\w*|"
        r"da\s+definire\s+con\s+(?:il\s+)?terapista|"
        r"monitorare\s+(?:con\s+)?(?:il\s+)?terapista\s+(?:il\s+)?dolore|"
        r"monitoraggio\s+(?:di\s+)?(?:ginnastica|stretching)|"
        r"ginnastica\s*/\s*terapista|"
        r"programma\s+di\s+(?:stretching|ginnastica|rinforzo)\s+generico"
        r")\b",
        t,
    ):
        return True
    return False


def _plan_voce_e_dialogo_asr(voce: str) -> bool:
    """True se una voce Plan è dump dialogo ASR (838/841) o inventiva non documentata."""
    t = str(voce or "").strip()
    if not t:
        return True
    if _plan_voce_e_inventiva_non_documentata(t):
        return True
    try:
        from core.soap_extract_quality import testo_e_dump_dialogo_asr_s

        if testo_e_dump_dialogo_asr_s(t):
            return True
    except Exception:
        pass
    if re.search(r"(?i)(?:^|[\s\[\(,;])\d{1,2}:\d{2}(?::\d{2})?", t):
        return True
    if re.search(
        r"(?i)\b(?:"
        r"sono\s+andato\s+da|"
        r"ti\s+consiglio\s+movimento|"
        r"la\s+prossima\s+settimana\s+non\s+ci\s+sto|"
        r"dopo\s+pasqua|"
        r"c\s+hanno\s+la\s+odorevole|"
        r"non\s+[eè]\s+vero\s+perch[eé]|"
        # 841-class colloquial dump (no documented therapy)
        r"fissare\s+un\s+mandato|"
        r"sai\s+quanti|"
        r"tra\s+virgolette|"
        r"nessuno\s+deve\s+essere\s+sincero|"
        r"non\s+[eè]\s+sempre\s+lineare|"
        r"insomma\s+per[oò]"
        r")\b",
        t,
    ):
        return True
    # Truncated / mid-thought ASR fragment (ends without clinical close)
    if len(t) < 48 and re.search(
        r"(?i)(?:\bpoi\s+c\b|\bquindi\.?\s*$|\becco\b|\binsomma\b)", t
    ):
        return True
    # "consiglio" turn-taking without concrete plan verb / technique
    if re.search(r"(?i)\bconsigli[oa]\b", t) and not re.search(
        r"(?i)\b(?:esercizio|stretch|mobilizz|manipol|tecnica|follow|"
        r"controllo|rived|prescriv|trattamento|osteopatic)\b",
        t,
    ):
        return True
    # Deixis / turn-taking without clinical plan verb
    if re.match(r"(?i)^(?:ah|eh|uhm|ok|no|s[iì])\b", t) and not re.search(
        r"(?i)\b(?:esercizio|stretch|follow|controllo|rived|prescriv)\b", t
    ):
        return True
    return False


def scrub_phased_plan_asr(risultato: Any) -> Any:
    """Drop raw ASR dialogue from Plan list fields (keep documented indications)."""
    if not isinstance(risultato, dict):
        return risultato
    soap = _soap_of(risultato)
    if not soap:
        return risultato
    plan = soap.get("plan")
    if not isinstance(plan, dict):
        return risultato
    plan2 = dict(plan)
    changed = False
    list_keys = (
        "interventi_in_seduta",
        "esercizi_autocura",
        "monitoraggio_followup",
        "esami_da_prescrivere",
        "farmaci_post_seduta",
        "raccomandazioni_immediate",
        "terapie_in_corso",
        "esami_consigliati",
    )
    for key in list_keys:
        cur = plan2.get(key)
        if isinstance(cur, list):
            kept = [x for x in cur if not _plan_voce_e_dialogo_asr(str(x))]
            if kept != cur:
                plan2[key] = kept
                changed = True
        elif isinstance(cur, str) and cur.strip():
            parts = re.split(r"\s*[·\|\n]\s*", cur)
            kept_s = [p for p in parts if p.strip() and not _plan_voce_e_dialogo_asr(p)]
            new_s = " · ".join(kept_s) if kept_s else ""
            if new_s != cur.strip():
                plan2[key] = new_s
                changed = True
    mon = str(plan2.get("monitoraggio") or "").strip()
    if mon and _plan_voce_e_dialogo_asr(mon):
        plan2["monitoraggio"] = ""
        changed = True
    if not changed:
        return risultato
    soap2 = dict(soap)
    soap2["plan"] = plan2
    soap2["_path_a_plan_asr_scrubbed"] = True
    if soap is risultato or "analisi_soap" not in risultato:
        if any(k in risultato for k in ("subjective", "objective", "plan")):
            risultato["plan"] = plan2
            risultato["_path_a_plan_asr_scrubbed"] = True
        else:
            risultato["analisi_soap"] = soap2
    else:
        risultato["analisi_soap"] = soap2
    return risultato


def write_path_a_o_p_primary_da_grezzo(
    risultato: Any,
    *,
    grezzo: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    late: bool = False,
) -> Any:
    """
    Path A hybrid: grezzo ``o_p_da_grezzo`` + ``plan_da_grezzo`` as **primary**
    O+P writers (replace phase-O / phase-P mash — not late polish-on-mash).

    Keeps Path-A-owned S untouched. Prefer this over more demash on phase LLM.
    """
    if not isinstance(risultato, dict):
        return risultato
    soap = _soap_of(risultato)
    if not soap:
        return risultato
    g = str(grezzo or soap.get("_trascrizione_riferimento") or "").strip()
    soap_work = dict(soap)
    flags: Dict[str, bool] = {
        "o_exam": False,
        "o_p_primary": False,
        "plan_asr": False,
    }

    def _scrub_o_exam_inplace() -> None:
        nonlocal soap_work, flags
        try:
            from core.soap_o_loop_clean import clean_objective_loop_leak

            obj = (
                dict(soap_work.get("objective") or {})
                if isinstance(soap_work.get("objective"), dict)
                else {}
            )
            if obj and clean_objective_loop_leak(obj):
                soap_work["objective"] = obj
                soap_work["_path_a_o_exam_scrubbed"] = True
                flags["o_exam"] = True
        except Exception as e:
            logger.debug("path A primary O exam scrub skip: %s", e)

    if len(g) >= 80:
        try:
            from core.o_p_da_grezzo import arricchisci_o_p_da_grezzo

            soap_work = arricchisci_o_p_da_grezzo(
                soap_work,
                grezzo=g,
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
                primary=True,
            )
            flags["o_p_primary"] = bool(
                soap_work.get("_o_p_primary_da_grezzo")
                or soap_work.get("_o_p_arricchito_grezzo")
            )
        except Exception as e:
            logger.debug("path A primary o_p_da_grezzo skip: %s", e)
            try:
                from core.plan_da_grezzo import arricchisci_plan_da_grezzo

                # Fallback: clear inventiva P then write from grezzo only.
                plan = {}
                arricchisci_plan_da_grezzo(plan, grezzo=g, merge=False)
                soap_work["plan"] = plan
                soap_work["objective"] = (
                    dict(soap_work.get("objective") or {})
                    if isinstance(soap_work.get("objective"), dict)
                    else {}
                )
                flags["o_p_primary"] = True
                soap_work["_o_p_primary_da_grezzo"] = True
            except Exception as e2:
                logger.debug("path A primary plan_da_grezzo skip: %s", e2)

    # Safety net after primary write (commands that slipped grezzo extractors).
    _scrub_o_exam_inplace()
    # Drop residual Manovra/stendi lines extract_exam may have re-seeded.
    try:
        obj = (
            dict(soap_work.get("objective") or {})
            if isinstance(soap_work.get("objective"), dict)
            else {}
        )
        _rx_cmd = re.compile(
            r"(?i)\b(?:stendi|distendi|spingi|allunga)\b|manovra\s+d['\u2019]?esame"
        )

        def _drop_cmd_lines(val: Any) -> Any:
            if isinstance(val, list):
                return [x for x in val if not _rx_cmd.search(str(x or ""))]
            if isinstance(val, str) and val.strip():
                parts = re.split(r"\n+", val)
                kept = [p for p in parts if p.strip() and not _rx_cmd.search(p)]
                return "\n".join(kept)
            return val

        changed_o = False
        for key in ("segni_clinici", "osservazioni_esame", "limitazioni_funzionali"):
            before = obj.get(key)
            after = _drop_cmd_lines(before)
            if after != before:
                obj[key] = after
                changed_o = True
        if changed_o:
            soap_work["objective"] = obj
            soap_work["_path_a_o_exam_scrubbed"] = True
            flags["o_exam"] = True
    except Exception as e_cmd:
        logger.debug("path A primary cmd-line drop skip: %s", e_cmd)
    soap_work["_path_a_o_p_primary_writers"] = True
    soap_work["_path_a_o_p_polished"] = True
    if late:
        soap_work["_path_a_o_p_late_polished"] = True

    if soap is risultato or (
        isinstance(risultato.get("analisi_soap"), dict) is False
        and any(k in risultato for k in ("subjective", "objective", "plan"))
    ):
        for k, v in soap_work.items():
            risultato[k] = v
    else:
        risultato["analisi_soap"] = soap_work

    out = scrub_phased_plan_asr(risultato)
    # Drop explicit AI inventiva proposals (851-class) after primary rewrite.
    soap_after = _soap_of(out) or {}
    try:
        plan = soap_after.get("plan")
        if isinstance(plan, dict):
            plan2 = dict(plan)
            changed = False
            for key in (
                "interventi_in_seduta",
                "raccomandazioni_immediate",
                "monitoraggio_followup",
                "esercizi_autocura",
                "esami_da_prescrivere",
                "suggerimenti_sistema",
            ):
                cur = plan2.get(key)
                if isinstance(cur, list) and cur:
                    kept = [
                        x
                        for x in cur
                        if not _plan_voce_e_proposta_ai_marcata(str(x))
                        and not _plan_voce_e_inventiva_non_documentata(str(x))
                    ]
                    if kept != list(cur):
                        plan2[key] = kept
                        changed = True
            mon = str(plan2.get("monitoraggio") or "").strip()
            if mon and (
                _plan_voce_e_proposta_ai_marcata(mon)
                or "proposta ai" in mon.lower()
            ):
                # Keep only non-AI clauses.
                parts = [p.strip() for p in re.split(r"\s*[·|]\s*|\n+", mon) if p.strip()]
                kept_p = [
                    p
                    for p in parts
                    if not _plan_voce_e_proposta_ai_marcata(p)
                    and not _plan_voce_e_inventiva_non_documentata(p)
                ]
                plan2["monitoraggio"] = " · ".join(kept_p)
                changed = True
            if changed:
                soap_after = dict(soap_after)
                soap_after["plan"] = plan2
                if soap_after is out or (
                    isinstance(out.get("analisi_soap"), dict) is False
                    and "plan" in out
                ):
                    out["plan"] = plan2
                elif isinstance(out.get("analisi_soap"), dict):
                    out = dict(out)
                    out["analisi_soap"] = soap_after
    except Exception as e_ai:
        logger.debug("path A primary AI-proposta scrub skip: %s", e_ai)

    soap_final = _soap_of(out) or {}
    flags["plan_asr"] = bool(soap_final.get("_path_a_plan_asr_scrubbed"))
    logger.info(
        "Path A: %s O/P PRIMARY writers "
        "(o_exam=%s o_p_primary=%s plan_asr_scrub=%s grezzo_len=%s)",
        "late" if late else "post-phase",
        flags["o_exam"],
        flags["o_p_primary"],
        flags["plan_asr"],
        len(g),
    )
    return out


def polish_phased_o_p_da_grezzo(
    risultato: Any,
    *,
    grezzo: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    late: bool = False,
    primary: bool = True,
) -> Any:
    """
    Path-A-owned O/P post-phase (CC / pre-CC Pipeline B family).

    Default ``primary=True`` (hybrid after SOAP_851): grezzo writers **replace**
    phase O/P mash. Pass ``primary=False`` only for legacy polish-on-mash.
    """
    if primary:
        return write_path_a_o_p_primary_da_grezzo(
            risultato,
            grezzo=grezzo,
            step1_parsed=step1_parsed,
            late=late,
        )
    if not isinstance(risultato, dict):
        return risultato
    soap = _soap_of(risultato)
    if not soap:
        return risultato
    g = str(grezzo or soap.get("_trascrizione_riferimento") or "").strip()
    soap_work = dict(soap)
    flags: Dict[str, bool] = {
        "o_exam": False,
        "o_p": False,
        "plan_asr": False,
    }

    def _scrub_o_exam_inplace() -> None:
        nonlocal soap_work, flags
        try:
            from core.soap_o_loop_clean import clean_objective_loop_leak

            obj = (
                dict(soap_work.get("objective") or {})
                if isinstance(soap_work.get("objective"), dict)
                else {}
            )
            if obj and clean_objective_loop_leak(obj):
                soap_work["objective"] = obj
                soap_work["_path_a_o_exam_scrubbed"] = True
                flags["o_exam"] = True
        except Exception as e:
            logger.debug("phased O exam scrub skip: %s", e)

    # 1) O demash / exam-command / S→O leak scrub (before enrich)
    _scrub_o_exam_inplace()
    # 2) Controlled O+P from grezzo (never from S; never invent therapies)
    if len(g) >= 80:
        try:
            from core.o_p_da_grezzo import arricchisci_o_p_da_grezzo

            soap_work = arricchisci_o_p_da_grezzo(
                soap_work,
                grezzo=g,
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
            )
            flags["o_p"] = bool(soap_work.get("_o_p_arricchito_grezzo"))
        except Exception as e:
            logger.debug("phased o_p_da_grezzo skip: %s", e)
            try:
                from core.plan_da_grezzo import arricchisci_plan_da_grezzo

                plan = (
                    dict(soap_work.get("plan") or {})
                    if isinstance(soap_work.get("plan"), dict)
                    else {}
                )
                arricchisci_plan_da_grezzo(plan, grezzo=g)
                soap_work["plan"] = plan
                flags["o_p"] = True
            except Exception as e2:
                logger.debug("phased plan_da_grezzo skip: %s", e2)
    # 3) Re-scrub O after grezzo enrich (writers can re-inject foreign-anatomy mash)
    _scrub_o_exam_inplace()
    soap_work["_path_a_o_p_polished"] = True
    if late:
        soap_work["_path_a_o_p_late_polished"] = True
    # Write back then scrub plan ASR (after enrich so dumps from phase-P / late writers die)
    if soap is risultato or (
        isinstance(risultato.get("analisi_soap"), dict) is False
        and any(k in risultato for k in ("subjective", "objective", "plan"))
    ):
        for k, v in soap_work.items():
            risultato[k] = v
    else:
        risultato["analisi_soap"] = soap_work
    before_asr = False
    try:
        plan0 = (_soap_of(risultato) or {}).get("plan") or {}
        before_asr = bool(
            isinstance(plan0, dict)
            and any(
                isinstance(plan0.get(k), list) and plan0.get(k)
                for k in (
                    "interventi_in_seduta",
                    "raccomandazioni_immediate",
                    "monitoraggio_followup",
                )
            )
        )
    except Exception:
        before_asr = False
    out = scrub_phased_plan_asr(risultato)
    soap_after = _soap_of(out) or {}
    flags["plan_asr"] = bool(soap_after.get("_path_a_plan_asr_scrubbed"))
    logger.info(
        "Path A: %s O/P enrich (o_exam=%s o_p_da_grezzo=%s plan_asr_scrub=%s grezzo_len=%s had_plan_lists=%s)",
        "late" if late else "post-phase",
        flags["o_exam"],
        flags["o_p"],
        flags["plan_asr"],
        len(g),
        before_asr,
    )
    return out


# Systemic / chronic-med / lab clauses that must leave descrizione_sintomi (844).
_RX_DS_SYSTEMIC_HIT = re.compile(
    r"(?i)\b(?:"
    r"dal\s+punto\s+di\s+vista\s+sistemic\w*|"
    r"psa\b|"
    r"calcificazion\w*\s+(?:coronar\w*|delle?\s+arterie\s+coronar\w*)|"
    r"cardioaspirin\w*|antiipertensiv\w*|"
    r"(?:assume|assum\w*|in\s+terapia\s+(?:con|cronica)|terapia\s+cronica\s+con)\s+"
    r"(?:cardioaspirin\w*|aspirin\w*|antiipertensiv\w*|statin\w*|ramipril|"
    r"eut[hi]rox|metformin\w*|anticoagulant\w*)|"
    r"(?:cardioaspirin\w*|statin\w*)\s+(?:per|come|in)\b"
    r")"
)
_RX_DS_MEDS_HIT = re.compile(
    r"(?i)\b(?:cardioaspirin|aspirin|antiipertensiv|statin|ramipril|"
    r"eut[hi]rox|metformin|anticoagulant|in\s+terapia\s+con|assume)\b"
)


def _split_ds_clauses(text: str) -> List[str]:
    raw = str(text or "").strip()
    if not raw:
        return []
    parts = re.split(r"(?<=[.!?])\s+|\n+", raw)
    return [p.strip() for p in parts if p and p.strip()]


def route_systemic_out_of_descrizione_sintomi(risultato: Any) -> Any:
    """
    Path-A assembly: move systemic/meds/PSA/calcificazioni out of
    ``descrizione_sintomi`` into ``medicazioni_attuali`` / ``storia_clinica``.
    Prompt-first companion — deterministic lean routing, no inventiva.
    """
    if not isinstance(risultato, dict):
        return risultato
    soap, soap_ref, subj0 = _phased_soap_subjective(risultato)
    if soap is None or not isinstance(subj0, dict):
        return risultato
    ds0 = str(subj0.get("descrizione_sintomi") or "").strip()
    if not ds0 or not _RX_DS_SYSTEMIC_HIT.search(ds0):
        return risultato

    kept: List[str] = []
    meds: List[str] = []
    apr: List[str] = []
    for clause in _split_ds_clauses(ds0):
        if not _RX_DS_SYSTEMIC_HIT.search(clause):
            kept.append(clause)
            continue
        if _RX_DS_MEDS_HIT.search(clause):
            meds.append(clause.rstrip(" .;"))
        else:
            apr.append(clause.rstrip(" .;"))

    if not meds and not apr:
        return risultato

    subj = dict(subj0)
    new_ds = " ".join(kept).strip()
    new_ds = re.sub(r"\s{2,}", " ", new_ds).strip()
    subj["descrizione_sintomi"] = new_ds

    if meds:
        cur_med = str(subj.get("medicazioni_attuali") or "").strip()
        if cur_med:
            for m in meds:
                token = m.lower()[:48]
                if token and token not in cur_med.lower():
                    cur_med = (cur_med.rstrip(" ;") + "; " + m).strip()
            subj["medicazioni_attuali"] = cur_med
        else:
            subj["medicazioni_attuali"] = "; ".join(m for m in meds if m)

    if apr:
        sc0 = str(subj.get("storia_clinica") or "").strip()
        sc_low = sc0.lower()
        bullets = []
        for a in apr:
            core = re.sub(r"^\s*[-•*]\s*", "", a).strip()
            if not core:
                continue
            if core.lower()[:60] in sc_low:
                continue
            bullets.append(f"- {core}")
        if bullets:
            merged = sc0
            if merged and not merged.endswith("\n"):
                merged += "\n"
            merged += "\n".join(bullets)
            subj["storia_clinica"] = merged.strip()

    _write_phased_subjective(risultato, soap_ref, subj)
    if isinstance(soap_ref, dict):
        soap_ref["_path_a_ds_systemic_routed"] = True
    return risultato


def polish_phased_subjective(
    risultato: Any, *, grezzo: str = ""
) -> Any:
    """Demash S + route systemic out of DS + scrub APR + merge APR grezzo."""
    out = polish_phased_descrizione_sintomi(risultato)
    out = route_systemic_out_of_descrizione_sintomi(out)
    out = scrub_phased_storia_apr(out, grezzo=grezzo)
    return merge_apr_grezzo_into_phased_storia(out, grezzo)


def phase_s_ok(risultato: Any, *, min_ds: int = 80) -> bool:
    soap = _soap_of(risultato)
    subj = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    ds = str((subj or {}).get("descrizione_sintomi") or "").strip()
    if len(ds) < int(min_ds):
        return False
    try:
        from core.continue_partial_structured import is_mash_descrizione_sintomi

        if is_mash_descrizione_sintomi(risultato):
            return False
    except Exception:
        pass
    try:
        from core.soap_extract_quality import descrizione_sintomi_e_a_livello_echo_mash

        if descrizione_sintomi_e_a_livello_echo_mash(ds):
            return False
    except Exception:
        pass
    return True


def phase_o_ok(risultato: Any, *, min_blob: int = 40) -> bool:
    from core.continue_partial_structured import blob_len

    soap = _soap_of(risultato)
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    return blob_len(obj) >= int(min_blob)


def run_phased_soap(
    *,
    grezzo: str,
    call_phase: Callable[..., Any],
    phases: Sequence[str] = DEFAULT_PHASES,
    include_icd: bool = False,
    seed_risultato: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Orchestrate phases. ``call_phase(phase=, grezzo=, base_risultato=) -> mapped``.

    Default: s → o → icd → a → p.
    """
    from core.continue_partial_structured import (
        merge_partial_icd_list,
        merge_partial_soap,
    )

    phases_l: List[str] = [str(p).lower() for p in phases if str(p).strip()]
    if include_icd and "icd" not in phases_l:
        # Insert icd after o if missing (canonical).
        if "o" in phases_l:
            i = phases_l.index("o") + 1
            phases_l.insert(i, "icd")
        else:
            phases_l.append("icd")

    base: Dict[str, Any] = (
        dict(seed_risultato) if isinstance(seed_risultato, dict) else {}
    )
    meta_phases: List[Dict[str, Any]] = []
    t0 = time.perf_counter()

    for phase in phases_l:
        t_p = time.perf_counter()
        try:
            fill = call_phase(phase=phase, grezzo=grezzo, base_risultato=base)
        except Exception as e:
            logger.warning("phased SOAP phase %s fail: %s", phase, e)
            meta_phases.append(
                {
                    "phase": phase,
                    "ok": False,
                    "error": str(e)[:200],
                    "ms": int((time.perf_counter() - t_p) * 1000),
                }
            )
            if phase == "s":
                break
            continue

        if not isinstance(fill, dict):
            meta_phases.append(
                {
                    "phase": phase,
                    "ok": False,
                    "error": "non-dict fill",
                    "ms": int((time.perf_counter() - t_p) * 1000),
                }
            )
            if phase == "s":
                break
            continue

        if phase == "s":
            if not base:
                base = fill
            else:
                base = merge_partial_soap(
                    base,
                    fill,
                    lock_subjective=False,
                    fill_sections=("subjective", "objective", "assessment", "plan"),
                )
            # Write-time demash: eco «A livello» / Distretto: non devono persistere.
            try:
                base = polish_phased_descrizione_sintomi(base)
            except Exception as e_pol:
                logger.debug("phased S polish skip: %s", e_pol)
            ok = phase_s_ok(base)
            meta_phases.append(
                {
                    "phase": "s",
                    "ok": ok,
                    "ds_len": len(
                        str(
                            (_soap_of(base).get("subjective") or {}).get(
                                "descrizione_sintomi"
                            )
                            or ""
                        )
                    ),
                    "ms": int((time.perf_counter() - t_p) * 1000),
                }
            )
            if not ok:
                logger.warning("phased SOAP: fase S non ok — stop")
                break
            continue

        if phase == "o":
            base = merge_partial_soap(
                base,
                fill,
                lock_subjective=True,
                fill_sections=("objective",),
            )
            ok = phase_o_ok(base)
            meta_phases.append(
                {
                    "phase": "o",
                    "ok": ok,
                    "ms": int((time.perf_counter() - t_p) * 1000),
                }
            )
            continue

        if phase == "icd":
            merged_icd = merge_partial_icd_list(
                base.get("classificazione_icd"),
                fill.get("classificazione_icd"),
            )
            base = merge_partial_soap(
                base,
                fill,
                lock_subjective=True,
                fill_sections=(),
                merge_icd=False,
            )
            base["classificazione_icd"] = merged_icd
            meta_phases.append(
                {
                    "phase": "icd",
                    "ok": True,
                    "n_icd": len(merged_icd) if isinstance(merged_icd, list) else 0,
                    "ms": int((time.perf_counter() - t_p) * 1000),
                }
            )
            continue

        if phase == "a":
            base = merge_partial_soap(
                base,
                fill,
                lock_subjective=True,
                fill_sections=("assessment",),
            )
            meta_phases.append(
                {
                    "phase": "a",
                    "ok": True,
                    "ms": int((time.perf_counter() - t_p) * 1000),
                }
            )
            continue

        if phase == "p":
            base = merge_partial_soap(
                base,
                fill,
                lock_subjective=True,
                fill_sections=("plan",),
            )
            meta_phases.append(
                {
                    "phase": "p",
                    "ok": True,
                    "ms": int((time.perf_counter() - t_p) * 1000),
                }
            )
            continue

        if phase in ("ap", "a_p"):
            # Legacy: fill assessment only (plan should be separate «p»).
            base = merge_partial_soap(
                base,
                fill,
                lock_subjective=True,
                fill_sections=("assessment", "plan"),
            )
            meta_phases.append(
                {
                    "phase": "ap",
                    "ok": True,
                    "ms": int((time.perf_counter() - t_p) * 1000),
                }
            )

    if not isinstance(base, dict):
        base = {}
    base["_phased_meta"] = {
        "phases": meta_phases,
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "enabled_flag": phased_soap_enabled(),
        "phase_order": list(phases_l),
    }
    return base


def _seed_so_and_icd(base_risultato: Dict[str, Any]) -> Dict[str, Any]:
    soap = _soap_of(base_risultato)
    return {
        "analisi_soap": {
            "subjective": soap.get("subjective") or {},
            "objective": soap.get("objective") or {},
            # Keep empty shells so schema stay stable; locked in compito.
            "assessment": soap.get("assessment") or {},
            "plan": soap.get("plan") or {},
        },
        "classificazione_icd": base_risultato.get("classificazione_icd") or [],
    }


def make_gemini_phase_caller(
    *,
    api_key: str,
    model_name: str,
    timeout_seconds: float = 120.0,
    max_output_tokens: int = 6144,
    contiene_note_operatore: bool = False,
    storico_paziente: str = "",
    on_phase_start: Optional[Callable[[str], None]] = None,
) -> Callable[..., Any]:
    """Build ``call_phase`` using google.generativeai + browser JSON map."""
    import google.generativeai as genai

    from core.json_utils import parse_json_llm_response
    from core.soap_browser_path import (
        extract_browser_json_slice,
        format_browser_user_message,
        map_browser_json_to_app_risultato,
    )

    genai.configure(api_key=api_key)
    storico = (storico_paziente or "").strip()

    def call_phase(
        *,
        phase: str,
        grezzo: str,
        base_risultato: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if on_phase_start is not None:
            try:
                on_phase_start(phase)
            except Exception:
                pass
        compito = compito_for_phase(phase)
        # Guard: O/ICD/A/P must never receive the monolite SOAP+ICD system prompt.
        if phase not in ("s",) and looks_like_monolite_compito(compito):
            raise RuntimeError(
                f"phase {phase}: monolite COMPITO refused as system_instruction"
            )
        # Phase S: same inventory hint as monolite (APR/domini) — quarantine means
        # storia_clinica must come from LLM+hint, not soft P2 rewrite.
        if phase == "s":
            try:
                from core.soap_browser_path import build_browser_inventory_hint

                inv_hint = build_browser_inventory_hint(grezzo or "")
                if inv_hint:
                    compito = f"{compito}\n\n{inv_hint}"
            except Exception as e_hint:
                logger.debug("phased S inventory hint skip: %s", e_hint)
        # Storico solo su S (contesto) e P (follow-up); O/ICD/A restano grezzo/S+O puri.
        use_storico = bool(storico) and phase in ("s", "p")
        grezzo_msg = format_browser_user_message(
            grezzo,
            contiene_note_operatore=contiene_note_operatore,
            storico_paziente=storico if use_storico else "",
        )
        user_msg = grezzo_msg

        if phase == "o":
            # Grezzo-only: no Subjective JSON seed; anti-mash/inventiva a monte.
            user_msg = (
                "NOTA PIPELINE: Subjective NON è fonte per Objective. "
                "Estrai O solo dalla TRASCRIZIONE grezzo (esame). "
                "NON inventare nervi/strutture non detti. "
                "ANTI-MASH: un distretto = una riga/bullet `- Distretto: reperto` "
                "(newline); VIETATO peer Distretto: sulla stessa clausola "
                "(no «Cervicale: … Ginocchio: …», no collo→piede, no "
                "trigemino→ginocchio, no ginocchio↔anca↔sacro). "
                "In dubbio ometti. "
                "limitazioni_funzionali = stringa prosa (mai liste Python `['…']`).\n\n"
                f"{grezzo_msg}"
            )
        elif phase == "p":
            # Plan from ASR indications only — documented-only / marked AI proposals.
            user_msg = (
                "NOTA PIPELINE: Plan SOLO da indicazioni dette nel grezzo ASR. "
                "Non inventare piano da S/codici/A (niente stretching/ginnastica/"
                "«modulare trigemino» non detti). "
                "Proposte AI solo se marcate «Proposta AI da confermare». "
                "Meglio plan vuoto che inventato. Non riscrivere S/O/A.\n\n"
                f"{grezzo_msg}"
            )
        elif phase == "icd" and isinstance(base_risultato, dict) and base_risultato:
            # Codici: SOLO S+O — niente grezzo (contratto pipeline).
            seed = _seed_so_and_icd(base_risultato)
            try:
                seed_txt = json.dumps(seed, ensure_ascii=False)[:14000]
            except Exception:
                seed_txt = ""
            user_msg = (
                "FONTE CODICI = SOLO Subjective + Objective già estratti.\n"
                "NON usare trascrizione grezzo. NON riscrivere S/O.\n"
                f"{seed_txt}"
            )
        elif phase == "a" and isinstance(base_risultato, dict) and base_risultato:
            seed = _seed_so_and_icd(base_risultato)
            try:
                seed_txt = json.dumps(seed, ensure_ascii=False)[:14000]
            except Exception:
                seed_txt = ""
            n_icd_seed = len(seed.get("classificazione_icd") or []) if isinstance(
                seed.get("classificazione_icd"), list
            ) else 0
            user_msg = (
                "FONTE A = Subjective + Objective locked"
                + (
                    f" + classificazione_icd ({n_icd_seed} voci).\n"
                    if n_icd_seed
                    else " (classificazione_icd vuota — sintetizza da S+O).\n"
                )
                + "Compila assessment con chiavi canoniche: "
                "valutazione_interpretativa.sintesi_interpretativa (filo rosso), "
                "problemi_clinici[], ipotesi_diagnostiche[]. "
                "NON eco-solo codici; NON chiavi alternate; NON riscrivere S/O/plan; "
                "NON inventare oltre S/O/codici.\n"
                f"{seed_txt}"
            )
        elif phase in ("ap", "a_p") and isinstance(base_risultato, dict) and base_risultato:
            seed = _seed_so_and_icd(base_risultato)
            try:
                seed_txt = json.dumps(seed, ensure_ascii=False)[:14000]
            except Exception:
                seed_txt = ""
            user_msg = (
                "JSON SOAP PARZIALE (S/O/codici LOCKED):\n"
                f"{seed_txt}\n\n{grezzo_msg}"
            )

        model = genai.GenerativeModel(
            model_name=model_name,
            system_instruction=compito,
            generation_config={
                "temperature": 0.15,
                "top_p": 0.8,
                "top_k": 20,
                "max_output_tokens": int(max_output_tokens),
                "response_mime_type": "application/json",
            },
        )
        resp = model.generate_content(
            user_msg, request_options={"timeout": timeout_seconds}
        )
        txt = ""
        try:
            txt = getattr(resp, "text", None) or ""
        except Exception:
            txt = ""
        if not txt:
            try:
                cands = getattr(resp, "candidates", None) or []
                if cands:
                    parts = (
                        getattr(getattr(cands[0], "content", None), "parts", None) or []
                    )
                    txt = "".join(
                        str(getattr(p, "text", "") or "") for p in parts
                    )
            except Exception:
                pass
        slice_json = extract_browser_json_slice(txt) or txt
        parsed, _ = parse_json_llm_response(slice_json)
        mapped = map_browser_json_to_app_risultato(parsed)
        if not isinstance(mapped, dict):
            raise RuntimeError(f"phase {phase}: map failed")
        mapped["_phased_phase"] = phase
        return mapped

    return call_phase
