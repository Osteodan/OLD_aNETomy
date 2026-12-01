# -*- coding: utf-8 -*-
"""
Motore S-completezza (deterministico, evidence-gated).

Quando la Subjective è troppo magra / incompleta rispetto all'inventario grezzo,
ricostruisce una prosa ricca da atomi inventario + path-of-care, poi riapplica
anti-shrink / scrub ASR. Non inventa fatti; non tocca O/A salvo chiamate collegate.

Hook tipico: ``applica_motori_soap_corpus`` (dopo finalize S / anti-shrink).

Disable: ``ANETOMY_S_COMPLETEZZA_MOTOR=0``.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Set

_RX_LEAD_OK = re.compile(
    r"(?i)\b(?:viene|riferisce|dopo|il\s+paziente|la\s+paziente|"
    r"dolor|fastid|cervical|lomb|spall|ginocch|pied|mastic)\w*"
)

# Meta / optional path — prefs: not required in Motivo sintomi box.
_RX_MOTIVO_META = re.compile(
    r"(?i)\s*\(?\s*compenso\s*/\s*ADL\s*\)?\s*,?\s*"
    r"non\s+come\s+motivo\s+dominante(?:\s+della\s+visita)?\.?"
)
_RX_MOTIVO_PERCORSO = re.compile(
    r"(?i)(?:^|[.!?]\s+|\s+)Percorso\s+di\s+cure\s+già\s+intrapreso\s*:[^.!?]*[.!]?"
)
_RX_INVENTORY_TELEGRAPHIC = re.compile(
    r"(?i)(?:Fastidio\s*/\s*dolore|Fastidio\s*/\s*difficolt|"
    r"non\s+come\s+motivo\s+dominante|Percorso\s+di\s+cure\s+già)"
)
# Activity/sport/work trigger as Motivo lead = concomitant, not visit reason.
_RX_ACTIVITY_LEAD = re.compile(
    r"(?i)^\s*(?:"
    r"Ha\s+ripreso\s+attivit|"
    r"Attivit[aà]\s+(?:in\s+)?(?:palestra|sportiv|fisic)|"
    r"(?:Durante|Dopo|Con)\s+(?:l['\u2019]?)?(?:allenament|palestra|corsa|equitaz|"
    r"nuoto|lavoro\s+fisico)|"
    r"Fastidio\s*/\s*dolore"
    r")"
)
_RX_BAD_MOTIVO_LEAD = _RX_ACTIVITY_LEAD
# Corpus-general: anatomical domain + HPI slot (duration/night/onset/limit),
# or open visit lead — no patient-specific durations.
_RX_HPI_SLOT = (
    r"(?:notturn|incident|trauma|risvegli|mattin|limitaz|peggior|miglior|"
    r"da\s+(?:circa\s+)?(?:\d+|un|una|due|tre|quattro|cinque|sei|mezzo)\s*"
    r"(?:giorn|settiman|mes|ann)|"
    r"anno\s+e\s+mezzo|mezzo\s+anno|"
    r"(?:da|per)\s+(?:anni|mesi|settimane))"
)
_RX_ANAT = (
    r"(?:cervical|collo|capo|lombare|schiena|dorso-?lomb|spall|ginocch|"
    r"anca|pied|mastic|mandibol|mano|gomito|polso|cavigl)\w*"
)
_RX_DOMINANT_HPI = re.compile(
    rf"(?i)(?:\b(?:{_RX_ANAT})\b.{{0,100}}(?:{_RX_HPI_SLOT})|"
    rf"(?:{_RX_HPI_SLOT}).{{0,100}}\b(?:{_RX_ANAT})\b|"
    r"^(?:viene\s+per|il\s+paziente\s+riferisce|la\s+paziente\s+riferisce))"
)
_RX_ACTIVITY_ATOM = re.compile(
    r"(?i)\b(?:palestra|allenament|equitaz|corsa\b|nuot|lavoro\s+fisico|"
    r"ha\s+ripreso\s+attivit|attivit[aà]\s+(?:sportiv|fisic|in\s+palestra))\b"
)


def s_completezza_motor_enabled() -> bool:
    raw = os.getenv("ANETOMY_S_COMPLETEZZA_MOTOR", "1").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    try:
        from core.config import Config

        return bool(getattr(Config, "S_COMPLETEZZA_MOTOR_ENABLED", True))
    except Exception:
        return True


def _domains(grezzo: str) -> Set[str]:
    try:
        from core.s_clinical_inventory import inventario_domini_sintomatici

        return set(inventario_domini_sintomatici(grezzo) or [])
    except Exception:
        return set()


def _domains_in_text(text: str) -> Set[str]:
    try:
        from core.soap_s_agent import _domains_in_text, _norm_domain_set

        return _norm_domain_set(_domains_in_text(text) or set())
    except Exception:
        return set()


def scrub_motivo_meta_e_percorso(text: str) -> str:
    """Drop Motivo meta scaffolding and optional path-of-care sentence."""
    s = str(text or "").strip()
    if not s:
        return ""
    s = _RX_MOTIVO_META.sub("", s)
    s = _RX_MOTIVO_PERCORSO.sub(" ", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s+([.!?])", r"\1", s)
    s = re.sub(r"\.{2,}", ".", s)
    s = s.strip(" .;")
    if not s:
        return ""
    if not s.endswith((".", "!", "?")):
        s += "."
    return s


def _ds_is_medical_scribe_prosa(ds: str) -> bool:
    """True if Motivo already looks like continuous Medical Scribe (not inventory stub)."""
    s = str(ds or "").strip()
    if len(s) < 280:
        return False
    if _RX_INVENTORY_TELEGRAPHIC.search(s):
        return False
    # Continuous prose: few slash stubs, opens clinically
    slash_stubs = len(re.findall(r"(?i)Fastidio\s*/", s))
    if slash_stubs >= 2:
        return False
    first = (re.split(r"(?<=[.!?])\s+", s) or [s])[0]
    if _RX_DOMINANT_HPI.search(first) or re.search(
        r"(?i)^(?:viene\s+per|il\s+paziente|la\s+paziente|riferisce)",
        first,
    ):
        return True
    # Rich continuous paragraph without Distretto:/inventory markers
    if "\n- " in s or re.search(r"(?i)^\s*-\s*(?:Cervicale|Lombare|Spalla)\s*:", s, re.M):
        return False
    return len(s) >= 600 and slash_stubs == 0


def _s_needs_enrichment(ds: str, grezzo_doms: Set[str], covered: Set[str]) -> bool:
    """True se S è scheletrica / incompleta vs inventario (corpus-general)."""
    n_g = len(grezzo_doms)
    if n_g < 2:
        # Anche 1 dominio: S troppo corta + grezzo lungo → arricchisci HPI
        if n_g == 1 and len(ds) < 450:
            return True
        return False
    cov = len(covered & grezzo_doms) / float(n_g)
    n = len(ds)
    # Prefer restore-first Medical Scribe Motivo over inventory salvage.
    # Residual domain gaps → anti-shrink append-only (do not full-rebuild and
    # drop already-present districts / inject ASR stubs — 245/251 class).
    if _ds_is_medical_scribe_prosa(ds):
        return False
    # Classic restore: if coverage is already strong, do not full-rebuild
    # (avoids Motivo cervical sentence duplicated from lead + inventory atoms).
    # Residual gaps → anti-shrink gap-fill only.
    if cov >= 0.85 and n >= 500 and not _RX_INVENTORY_TELEGRAPHIC.search(ds):
        return False
    # Inventory telegraphic / activity-first Motivo → rebuild with dominant HPI lead.
    if n_g >= 2 and (
        _RX_INVENTORY_TELEGRAPHIC.search(ds) or _RX_BAD_MOTIVO_LEAD.search(ds)
    ):
        return True
    if cov < 0.7:
        return True
    if n_g >= 3 and n < 1200:
        return True
    if n_g >= 2 and n < 800:
        return True
    # Sporca ASR anche se lunga a metà
    try:
        from core.soap_extract_quality import testo_e_dump_dialogo_asr_s

        if n < 1600 and testo_e_dump_dialogo_asr_s(ds):
            return True
    except Exception:
        pass
    return False


def _atom_motivo_priority(atom: str) -> int:
    """Higher = better Motivo lead (rich anatomical HPI before activity concomitants)."""
    a = str(atom or "")
    low = a.lower()
    score = 0
    # Any symptomatic district can be Motivo lead; richness decides order.
    if re.search(rf"(?i)\b(?:{_RX_ANAT})\b", low):
        score += 25
    if re.search(rf"(?i){_RX_HPI_SLOT}", low):
        score += 30
    if re.search(r"(?i)^(?:viene\s+per|riferisce)", low):
        score += 15
    # Activity/sport/work trigger = concomitant, demote as lead.
    if _RX_ACTIVITY_ATOM.search(low):
        score -= 40
    if re.search(r"(?i)fastidio\s*/\s*dolore|fastidio\s*/\s*difficolt", low):
        score -= 15
    if re.search(r"(?i)percorso\s+di\s+cure|non\s+come\s+motivo\s+dominante", low):
        score -= 50
    return score


def build_prosa_s_da_inventario(grezzo: str, *, lead: str = "") -> str:
    """
    Prosa Subjective evidence-gated da inventario (canone ricco, no bullet Distretto:).

    Ordine: lead motivo dominante (se pulito) → atomi sintomi. Path-of-care
    omesso dal Motivo (prefs: non required in sintomi box).
    """
    tr = re.sub(r"\s+", " ", str(grezzo or "")).strip()
    if len(tr) < 80:
        return ""

    from core.s_clinical_inventory import (
        inventario_concomitanti_da_grezzo,
        linee_sintomi_inventario_da_grezzo,
    )

    inv = linee_sintomi_inventario_da_grezzo(tr)
    atoms: List[str] = []
    seen: Set[str] = set()

    def _add(raw: str) -> None:
        s = str(raw or "").strip()
        if not s:
            return
        # Prefs: path-of-care optional — never glue into Motivo.
        if re.search(r"(?i)^percorso\s+di\s+cure", s):
            return
        s = scrub_motivo_meta_e_percorso(s)
        if not s:
            return
        try:
            from core.soap_extract_quality import (
                strip_dialogo_asr_da_s_text,
                testo_e_dump_dialogo_asr_s,
            )

            s = strip_dialogo_asr_da_s_text(s) or ""
            if not s or testo_e_dump_dialogo_asr_s(s):
                return
        except Exception:
            pass
        # Togli etichette Distretto:
        s = re.sub(
            r"(?i)^\s*[-•*]?\s*(?:distretto\s*)?(?:cervicale|lombare|spalla|"
            r"ginocchio|piede|masticazione|mandibolare|mano|anca)"
            r"(?:\s+(?:sinistr\w*|destr\w*))?\s*:\s*",
            "",
            s,
        ).strip()
        if not s:
            return
        key = re.sub(r"\W+", " ", s.lower()).strip()[:120]
        if not key or key in seen:
            return
        seen.add(key)
        if s[0].islower():
            s = s[0].upper() + s[1:]
        if not s.endswith((".", "!", "?")):
            s += "."
        atoms.append(s)

    for ln in inv.get("sintomi_attuali") or []:
        _add(str(ln))
    for ln in inv.get("storia_recente") or []:
        _add(str(ln))
    try:
        conc = inventario_concomitanti_da_grezzo(tr) or {}
        for _k, frase in conc.items():
            _add(str(frase))
    except Exception:
        pass
    # path_cura_lines intentionally omitted from Motivo (prefs).

    if not atoms:
        return ""

    # Ensure dominant HPI opens Motivo when no clean Gemini lead.
    atoms = [
        a
        for _prio, _i, a in sorted(
            ((-_atom_motivo_priority(a), i, a) for i, a in enumerate(atoms))
        )
    ]

    lead_s = str(lead or "").strip()
    if lead_s:
        try:
            from core.soap_extract_quality import (
                lead_s_e_telegraphic_asr_mash,
                strip_dialogo_asr_da_s_text,
                testo_e_dump_dialogo_asr_s,
            )

            lead_s = strip_dialogo_asr_da_s_text(lead_s) or ""
            if lead_s and (
                testo_e_dump_dialogo_asr_s(lead_s)
                or lead_s_e_telegraphic_asr_mash(lead_s)
            ):
                lead_s = ""
        except Exception:
            pass
        if lead_s and not _RX_LEAD_OK.search(lead_s):
            lead_s = ""
        if lead_s:
            parts = re.split(r"(?<=[.!?])\s+", lead_s)
            lead_s = " ".join(parts[:2]).strip()
            if len(lead_s) > 480:
                try:
                    from core.soap_browser_path import clamp_browser_descrizione_sintomi_text

                    lead_s = clamp_browser_descrizione_sintomi_text(
                        lead_s, max_chars=480
                    )
                except Exception:
                    lead_s = lead_s[:480]
            try:
                from core.soap_extract_quality import lead_s_e_telegraphic_asr_mash

                if lead_s_e_telegraphic_asr_mash(lead_s):
                    lead_s = ""
            except Exception:
                pass

    # Canone: motivo + «Riferisce inoltre» per i restanti (prosa continua)
    body_atoms = list(atoms)
    if lead_s:
        # Drop atoms already said in lead (exact / near-dup) — 852 Motivo cervical ×2
        lead_parts = [
            p.strip()
            for p in re.split(r"(?<=[.!?])\s+", lead_s)
            if p.strip()
        ]
        try:
            from core.soap_extract_quality import _frasi_sono_near_dup

            body_atoms = [
                a
                for a in body_atoms
                if not any(_frasi_sono_near_dup(a, lp) for lp in lead_parts)
            ]
        except Exception:
            first_low = body_atoms[0].lower()[:50] if body_atoms else ""
            if first_low and first_low in lead_s.lower():
                body_atoms = body_atoms[1:]
        chunks = [lead_s.rstrip(".") + "."]
        if body_atoms:
            rest = " ".join(body_atoms)
            if not re.match(r"(?i)^(?:riferisce|ha\s+già|percorso)", rest):
                rest = "Riferisce inoltre " + rest[0].lower() + rest[1:]
            chunks.append(rest)
        prose = " ".join(chunks).strip()
    else:
        if len(body_atoms) == 1:
            prose = body_atoms[0]
        else:
            head = body_atoms[0]
            rest = " ".join(body_atoms[1:])
            if not re.match(r"(?i)^(?:riferisce|ha\s+già|percorso)", rest):
                rest = "Riferisce inoltre " + rest[0].lower() + rest[1:]
            prose = f"{head} {rest}".strip()

    try:
        from core.soap_extract_quality import (
            _collapse_frasi_ripetute_in_body,
            strip_dialogo_asr_da_s_text,
        )
        from core.soap_browser_path import (
            browser_ds_hard_cap_chars,
            clamp_browser_descrizione_sintomi_text,
        )

        prose = strip_dialogo_asr_da_s_text(prose) or prose
        prose = _collapse_frasi_ripetute_in_body(prose) or prose
        prose = scrub_motivo_meta_e_percorso(prose) or prose
        cap = browser_ds_hard_cap_chars()
        if len(prose) > cap:
            prose = clamp_browser_descrizione_sintomi_text(prose, max_chars=cap)
    except Exception:
        pass
    return prose.strip()


def run_s_completezza_motor(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    force: bool = False,
) -> Dict[str, int]:
    """
    Arricchisce S in-place se magra/incompleta. Ritorna stats.

    Anche sotto browser/V1 lock: solo rewrite evidence-gated da inventario
    (stessa policy dell'anti-shrink).
    """
    stats = {
        "ran": 0,
        "enriched": 0,
        "skipped": 0,
        "plan_enriched": 0,
        "ds_before": 0,
        "ds_after": 0,
    }
    if not s_completezza_motor_enabled():
        stats["skipped"] = 1
        return stats
    if not isinstance(soap, dict):
        stats["skipped"] = 1
        return stats
    # Section-polish Motivo lock: do not rebuild/scrub Motivo after Pass-2 accept.
    if soap.get("_soap_section_polish_motivo_locked") and not force:
        stats["skipped"] = 1
        stats["motivo_polish_lock_skip"] = 1
        return stats
    # Path A hermetic: usable phased S — no inventory rebuild / anti-shrink.
    try:
        from core.soap_phased_pipeline import path_a_s_owned

        if path_a_s_owned(soap) and not force:
            stats["skipped"] = 1
            stats["path_a_skip"] = 1
            return stats
    except Exception:
        pass
    tr = (
        grezzo
        or str(soap.get("_trascrizione_riferimento") or "")
        or str(soap.get("_testo_colloquio_grezzo") or "")
    ).strip()
    if len(tr) < 80:
        stats["skipped"] = 1
        return stats

    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub
    ds0 = str(sub.get("descrizione_sintomi") or "").strip()
    try:
        from core.soap_extract_quality import strip_dialogo_asr_da_s_text

        ds0 = strip_dialogo_asr_da_s_text(ds0) or ds0
        sub["descrizione_sintomi"] = ds0
    except Exception:
        pass

    grezzo_doms = _domains(tr)
    covered = _domains_in_text(ds0)
    stats["ds_before"] = len(ds0)
    stats["ran"] = 1

    need = force or _s_needs_enrichment(ds0, grezzo_doms, covered)
    if need:
        # Inventory/telegraphic / activity-first Motivo must not be reused as lead.
        lead_for_rebuild = ""
        if (
            ds0
            and not _RX_INVENTORY_TELEGRAPHIC.search(ds0)
            and not _RX_BAD_MOTIVO_LEAD.search(ds0)
        ):
            lead_for_rebuild = ds0
        prose = build_prosa_s_da_inventario(tr, lead=lead_for_rebuild)
        if prose:
            new_cov = _domains_in_text(prose)
            better = len(new_cov & grezzo_doms) > len(covered & grezzo_doms)
            longer = len(prose) >= max(280, int(len(ds0) * 1.15))
            # Accept rebuild that fixes Motivo lead/meta/path scaffolding.
            bad_before = bool(
                _RX_INVENTORY_TELEGRAPHIC.search(ds0) or _RX_BAD_MOTIVO_LEAD.search(ds0)
            )
            bad_after = bool(
                _RX_INVENTORY_TELEGRAPHIC.search(prose)
                or _RX_BAD_MOTIVO_LEAD.search(prose)
            )
            fixes_inventory = bad_before and not bad_after
            if (
                better
                or longer
                or fixes_inventory
                or (force and len(prose) > len(ds0))
            ):
                sub["descrizione_sintomi"] = prose
                ds0 = prose
                covered = new_cov
                stats["enriched"] = 1
                soap["_soap_s_completezza_motor"] = True

    # Safety net: collapse exact/near-dup Motivo sentences (classic path).
    try:
        from core.soap_extract_quality import _collapse_frasi_ripetute_in_body

        collapsed = _collapse_frasi_ripetute_in_body(ds0)
        if collapsed and collapsed != ds0:
            sub["descrizione_sintomi"] = collapsed
            ds0 = collapsed
            covered = _domains_in_text(ds0)
            stats["enriched"] = 1
            soap["_soap_s_motivo_deduped"] = True
    except Exception:
        pass

    # Sempre: rete anti-shrink per gap residui (no-op when Path A owns S).
    try:
        from core.soap_browser_path import apply_browser_s_anti_shrink

        as_stats = apply_browser_s_anti_shrink(soap, tr)
        if as_stats.get("changed"):
            stats["enriched"] = 1
            ds0 = str(sub.get("descrizione_sintomi") or "").strip()
    except Exception:
        pass

    # Final Motivo scrub: drop meta + optional path-of-care (prefs).
    scrubbed = scrub_motivo_meta_e_percorso(ds0)
    if scrubbed and scrubbed != ds0:
        sub["descrizione_sintomi"] = scrubbed
        ds0 = scrubbed
        stats["enriched"] = 1
        soap["_soap_s_motivo_scrubbed"] = True

    # Plan evidence-gated (follow-up / casa) — stesso grezzo
    try:
        plan = soap.get("plan")
        if isinstance(plan, dict):
            from core.plan_da_grezzo import arricchisci_plan_da_grezzo

            before_mon = str(plan.get("monitoraggio") or "")
            arricchisci_plan_da_grezzo(plan, grezzo=tr, merge=True)
            after_mon = str(plan.get("monitoraggio") or "")
            if after_mon != before_mon or plan.get("_plan_arricchito_grezzo"):
                stats["plan_enriched"] = 1
    except Exception:
        pass

    try:
        from core.soap_extract_quality import scrub_dialogo_asr_da_s_su_soap

        scrub_dialogo_asr_da_s_su_soap(soap)
    except Exception:
        pass

    ds_final = str((soap.get("subjective") or {}).get("descrizione_sintomi") or "")
    stats["ds_after"] = len(ds_final)
    if not str(soap.get("_trascrizione_riferimento") or "").strip():
        soap["_trascrizione_riferimento"] = tr[:200000]
    return stats
