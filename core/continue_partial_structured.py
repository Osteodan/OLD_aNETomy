# -*- coding: utf-8 -*-
"""MAX_TOKENS / truncated structured JSON — continue+merge (shared).

Prefer keep-partial → N continuation calls for missing attested sections →
deterministic merge → hard-fail only if still incomplete or DS mash.

Guardrails:
- never invent facts (caller seeds grezzo + partial JSON; fill must be attested)
- merge only attested non-empty keys; lock richer S (no anti-shrink overwrite)
- refuse telegraphic/mash descrizione_sintomi as success
- max N continuations then calm IT hard-fail
"""

from __future__ import annotations

import copy
import os
from typing import Any, Callable, Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence, Tuple

# Calm operator message (IT) — no scary HARD FAIL primary copy.
HARD_FAIL_IT_CONTINUE_INCOMPLETE = (
    "Analisi incompleta: la risposta AI è stata troncata e, dopo i tentativi "
    "di continuazione, mancano ancora sezioni obbligatorie (S/O). "
    "Rianalizzare — non si impoverisce il testo già prodotto."
)

HARD_FAIL_IT_CONTINUE_MASH = (
    "Analisi non salvata: la Subjective risultante è telegrafica o mash "
    "inventario/ASR. Rianalizzare con modello più forte — nessun referto mush."
)

SOAP_SECTION_ORDER: Tuple[str, ...] = (
    "subjective",
    "objective",
    "assessment",
    "plan",
)

STEP1_LIST_KEYS: Tuple[str, ...] = (
    "sintomi_attuali",
    "storia_recente_problema_attuale",
    "anamnesi_patologica_remota",
    "farmaci_comorbidita_fattori_rischio",
    "esami_referti_citati",
    "percorso_di_cure",
    "fattori_aggravanti",
    "fattori_allevianti",
    "reperti_obiettivi_terapista",
    "reperti_obiettivo_chiave",
    "piano_esplicito",
)


def max_continuations(default: int = 2) -> int:
    raw = os.getenv("ANETOMY_CONTINUE_PARTIAL_MAX", "").strip()
    if not raw:
        return max(1, min(3, int(default)))
    try:
        n = int(raw)
    except Exception:
        n = int(default)
    return max(1, min(3, n))


def continue_partial_enabled() -> bool:
    """Default ON. Off: ``ANETOMY_CONTINUE_PARTIAL=0``."""
    raw = os.getenv("ANETOMY_CONTINUE_PARTIAL", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _as_dict(x: Any) -> Optional[dict]:
    return x if isinstance(x, dict) else None


def blob_len(section: Any) -> int:
    """Rough richness of a SOAP section or nested mapping/list."""
    if section is None:
        return 0
    if isinstance(section, str):
        return len(section.strip())
    if isinstance(section, list):
        return sum(blob_len(x) for x in section)
    if isinstance(section, dict):
        n = 0
        for v in section.values():
            n += blob_len(v)
        return n
    return len(str(section).strip())


def _soap_root(risultato: Mapping[str, Any]) -> Optional[dict]:
    soap = risultato.get("analisi_soap")
    if isinstance(soap, dict):
        return soap
    # Already flat SOAP (persist shape).
    if any(k in risultato for k in SOAP_SECTION_ORDER):
        return dict(risultato)  # type: ignore[arg-type]
    return None


def descrizione_sintomi_of(risultato: Any) -> str:
    if not isinstance(risultato, dict):
        return ""
    soap = _soap_root(risultato) or {}
    subj = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    return str((subj or {}).get("descrizione_sintomi") or "").strip()


def is_mash_descrizione_sintomi(text_or_risultato: Any) -> bool:
    if isinstance(text_or_risultato, dict):
        ds = descrizione_sintomi_of(text_or_risultato)
    else:
        ds = str(text_or_risultato or "").strip()
    if not ds:
        return False
    try:
        from core.soap_extract_quality import descrizione_sintomi_e_browser_grezzo_mash

        return bool(descrizione_sintomi_e_browser_grezzo_mash(ds))
    except Exception:
        return False


def missing_soap_sections(
    risultato: Any,
    *,
    require: Sequence[str] = ("objective",),
    min_blob: int = 12,
) -> List[str]:
    """Return SOAP section names that are missing/too thin."""
    if not isinstance(risultato, dict):
        return list(require) or ["subjective", "objective"]
    soap = _soap_root(risultato)
    if soap is None:
        return list(require) or ["subjective", "objective"]
    missing: List[str] = []
    for key in require:
        sec = soap.get(key)
        if blob_len(sec) < int(min_blob):
            missing.append(key)
    return missing


def missing_step1_lists(
    parsed: Any,
    *,
    require: Sequence[str] = (
        "sintomi_attuali",
        "anamnesi_patologica_remota",
    ),
) -> List[str]:
    if not isinstance(parsed, dict):
        return list(require)
    es = parsed.get("estratto_strutturato")
    if not isinstance(es, dict):
        return list(require)
    missing: List[str] = []
    for key in require:
        val = es.get(key)
        if not isinstance(val, list) or not any(str(x).strip() for x in val):
            missing.append(key)
    return missing


def merge_attested_mapping(
    base: MutableMapping[str, Any],
    fill: Mapping[str, Any],
    *,
    keys: Iterable[str],
    lock_keys: Iterable[str] = (),
    only_if_richer: bool = True,
) -> Dict[str, bool]:
    """
    Copy attested keys from fill into base.

    - ``lock_keys``: never overwrite (keep base).
    - ``only_if_richer``: replace only when fill blob_len > base blob_len,
      or base empty.
    Returns dict of key → whether merged.
    """
    locked = {str(k) for k in lock_keys}
    changed: Dict[str, bool] = {}
    for key in keys:
        k = str(key)
        if k in locked:
            changed[k] = False
            continue
        if k not in fill:
            changed[k] = False
            continue
        fv = fill[k]
        if blob_len(fv) <= 0:
            changed[k] = False
            continue
        bv = base.get(k)
        if only_if_richer and blob_len(fv) <= blob_len(bv):
            changed[k] = False
            continue
        if isinstance(fv, dict):
            base[k] = copy.deepcopy(fv)
        elif isinstance(fv, list):
            base[k] = list(fv)
        else:
            base[k] = fv
        changed[k] = True
    return changed


def merge_partial_soap(
    base_risultato: Any,
    fill_risultato: Any,
    *,
    lock_subjective: bool = True,
    fill_sections: Sequence[str] = ("objective", "assessment", "plan"),
    merge_icd: bool = True,
    refuse_mash_ds: bool = True,
) -> Any:
    """
    Deterministic SOAP merge: keep rich S; fill missing/thinner O/A/P from fill.

    If ``refuse_mash_ds`` and fill would introduce mash DS while base DS is
    non-mash, S stays locked. If base DS is mash and fill DS is richer non-mash,
    unlock S only when ``lock_subjective`` is False.
    """
    if not isinstance(base_risultato, dict):
        return fill_risultato if isinstance(fill_risultato, dict) else base_risultato
    if not isinstance(fill_risultato, dict):
        return base_risultato

    out = copy.deepcopy(base_risultato)
    base_soap = _soap_root(base_risultato)
    fill_soap = _soap_root(fill_risultato)
    if base_soap is None:
        return copy.deepcopy(fill_risultato)
    if fill_soap is None:
        return out

    # Persist flat vs nested root.
    nested = isinstance(base_risultato.get("analisi_soap"), dict)
    merged_soap: Dict[str, Any] = copy.deepcopy(base_soap)

    # Subjective lock (restore-first).
    base_subj = base_soap.get("subjective")
    fill_subj = fill_soap.get("subjective")
    if lock_subjective and isinstance(base_subj, dict) and blob_len(base_subj) > 0:
        if refuse_mash_ds and is_mash_descrizione_sintomi(
            {"analisi_soap": {"subjective": fill_subj}}
            if isinstance(fill_subj, dict)
            else {}
        ):
            merged_soap["subjective"] = copy.deepcopy(base_subj)
        else:
            # Keep base S even if fill is longer — continue must not rewrite S.
            merged_soap["subjective"] = copy.deepcopy(base_subj)
    elif isinstance(fill_subj, dict) and blob_len(fill_subj) > blob_len(base_subj):
        if not (refuse_mash_ds and is_mash_descrizione_sintomi(
            {"analisi_soap": {"subjective": fill_subj}}
        )):
            merged_soap["subjective"] = copy.deepcopy(fill_subj)

    merge_attested_mapping(
        merged_soap,
        fill_soap,
        keys=fill_sections,
        lock_keys=(),
        only_if_richer=True,
    )

    if nested:
        out["analisi_soap"] = merged_soap
    else:
        for k, v in merged_soap.items():
            if k.startswith("_"):
                continue
            out[k] = v

    if merge_icd:
        base_icd = base_risultato.get("classificazione_icd")
        fill_icd = fill_risultato.get("classificazione_icd")
        if (not isinstance(base_icd, list) or not base_icd) and isinstance(
            fill_icd, list
        ):
            out["classificazione_icd"] = list(fill_icd)
        elif isinstance(base_icd, list) and isinstance(fill_icd, list) and fill_icd:
            # Append unique codes by codice string.
            seen = {
                str((x or {}).get("codice") or "").strip().lower()
                for x in base_icd
                if isinstance(x, dict)
            }
            merged_icd = list(base_icd)
            for x in fill_icd:
                if not isinstance(x, dict):
                    continue
                code = str(x.get("codice") or "").strip().lower()
                if code and code in seen:
                    continue
                if code:
                    seen.add(code)
                merged_icd.append(x)
            out["classificazione_icd"] = merged_icd

    out["_continue_partial_merged"] = True
    return out


def merge_partial_step1_inventory(
    base_parsed: Any,
    fill_parsed: Any,
    *,
    list_keys: Sequence[str] = STEP1_LIST_KEYS,
) -> Any:
    """Merge inventory list keys: append unique non-empty atoms; no invent."""
    if not isinstance(base_parsed, dict):
        return fill_parsed if isinstance(fill_parsed, dict) else base_parsed
    if not isinstance(fill_parsed, dict):
        return base_parsed
    out = copy.deepcopy(base_parsed)
    base_es = out.get("estratto_strutturato")
    fill_es = fill_parsed.get("estratto_strutturato")
    if not isinstance(base_es, dict):
        if isinstance(fill_es, dict):
            out["estratto_strutturato"] = copy.deepcopy(fill_es)
            out["_continue_partial_merged"] = True
        return out
    if not isinstance(fill_es, dict):
        return out
    for key in list_keys:
        b = base_es.get(key)
        f = fill_es.get(key)
        if not isinstance(f, list) or not f:
            continue
        if not isinstance(b, list):
            b = []
        seen = {str(x).strip().lower() for x in b if str(x).strip()}
        merged = list(b)
        for x in f:
            s = str(x).strip()
            if not s:
                continue
            low = s.lower()
            if low in seen:
                continue
            seen.add(low)
            merged.append(s)
        base_es[key] = merged
    out["estratto_strutturato"] = base_es
    out["_continue_partial_merged"] = True
    return out


def _coerce_icd_items(raw: Any) -> List[dict]:
    """Listify ICD payload; wrap single ``{ambito, condizione, …}`` object."""
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, dict):
        nested = (
            raw.get("classificazione_icd")
            or raw.get("codici_icd")
            or raw.get("codici")
            or raw.get("items")
        )
        if isinstance(nested, list):
            return [x for x in nested if isinstance(x, dict)]
        if isinstance(nested, dict):
            return [nested]
        keys = {str(k).lower() for k in raw.keys()}
        if keys & {
            "ambito",
            "condizione",
            "codice",
            "distretto",
            "laterality",
            "evidenza",
            "fonte_codifica",
            "sezione_ui",
            "motivazione",
        }:
            return [raw]
    return []


def merge_partial_icd_list(base_icd: Any, fill_icd: Any) -> List[dict]:
    base = _coerce_icd_items(base_icd)
    fill = _coerce_icd_items(fill_icd)
    out: List[dict] = list(base)
    seen = {
        str((x or {}).get("codice") or "").strip().lower()
        for x in out
    }
    for x in fill:
        if not isinstance(x, dict):
            continue
        code = str(x.get("codice") or "").strip().lower()
        if code and code in seen:
            continue
        if code:
            seen.add(code)
        out.append(x)
    return out


def choose_continue_partial_path(
    *,
    truncated: bool,
    incomplete_so: bool,
    s_ok: bool,
    has_s_and_o: bool,
    body_chars: int = 0,
    s_mash: bool = False,
    long_grezzo_chars: int = 12000,
    lean_enabled: bool = True,
) -> str:
    """
    Path picker for truncated / incomplete structured SOAP.

    Prefer ``continue_partial`` when S is usable and O (or map) is incomplete —
    keep rich S in memory and fill missing sections.

    Returns one of:
    ``continue_partial`` | ``skip_s_usable`` | ``lean_so_retry`` |
    ``clearer_retry`` | ``nonlite_retry`` | ``none``.
    """
    if s_mash:
        return "nonlite_retry"
    if not lean_enabled:
        if truncated or incomplete_so or not s_ok:
            return "clearer_retry"
        return "none"
    if not (truncated or incomplete_so):
        return "none" if s_ok else "clearer_retry"

    long_body = int(body_chars or 0) >= int(long_grezzo_chars or 12000)

    # S+O already usable: strip trunc A/P/ICD in post — no continue needed.
    if s_ok and has_s_and_o and not incomplete_so:
        return "skip_s_usable"

    # S usable, O gap / mid-map: continue+merge (primary).
    if s_ok and continue_partial_enabled():
        return "continue_partial"

    # S not ok on long grezzo: one non-lite full retry (legacy).
    if truncated and long_body:
        return "nonlite_retry"
    if s_ok:
        return "lean_so_retry"
    return "clearer_retry"


def build_continue_compito(missing: Sequence[str], *, kind: str = "soap") -> str:
    """Italian COMPITO snippet: fill only missing sections; do not rewrite good S."""
    miss = ", ".join(missing) if missing else "sezioni mancanti"
    if kind == "step1":
        return (
            "CONTINUA inventario Step1 (JSON parziale già prodotto).\n"
            f"Compila SOLO le liste ancora vuote/mancanti: {miss}.\n"
            "Non inventare fatti assenti dal transcript. Non riscrivere liste già piene.\n"
            "Rispondi SOLO JSON con estratto_strutturato."
        )
    if kind == "icd":
        return (
            "CONTINUA classificazione_icd (array parziale già prodotto).\n"
            "Aggiungi solo voci ICD/ICF ancora mancanti e attestabili.\n"
            "Non inventare. Rispondi SOLO JSON con classificazione_icd."
        )
    return (
        "CONTINUA SOAP strutturata O-ONLY (JSON parziale già in memoria).\n"
        f"Compila SOLO le sezioni mancanti/incomplete: {miss}.\n"
        "NON includere subjective / descrizione_sintomi / storia_clinica "
        "(già locked — non ri-emetterli).\n"
        "Non inventare fatti assenti dal grezzo. Niente mash telegrafico.\n"
        "classificazione_icd=[] se non richiesta. Frasi JSON complete.\n"
        "SOLO JSON: analisi_soap.objective (+ assessment/plan) + classificazione_icd."
    )


def continue_partial_structured(
    *,
    base: Any,
    missing: Sequence[str],
    call_continue: Callable[[Sequence[str], Any], Any],
    merge_fn: Callable[[Any, Any], Any],
    is_complete: Callable[[Any], bool],
    is_refuse: Optional[Callable[[Any], bool]] = None,
    max_n: Optional[int] = None,
    kind: str = "soap",
) -> Tuple[Any, Dict[str, Any]]:
    """
    Run up to N continuation calls; merge each into base; stop when complete.

    ``call_continue(missing, current_base)`` must return a fill structured object
    (same shape as base). Does not invent — caller owns prompting/evidence.

    Returns ``(merged, meta)``.
    """
    n_max = max_continuations() if max_n is None else max(1, min(3, int(max_n)))
    current = base
    miss = list(missing)
    calls = 0
    meta: Dict[str, Any] = {
        "path": "continue_partial",
        "kind": kind,
        "max_n": n_max,
        "calls": 0,
        "missing_initial": list(miss),
        "missing_final": list(miss),
        "complete": False,
        "refused_mash": False,
        "hard_fail_it": "",
    }
    if is_refuse is not None and is_refuse(current):
        meta["refused_mash"] = True
        meta["hard_fail_it"] = HARD_FAIL_IT_CONTINUE_MASH
        return current, meta
    if is_complete(current):
        meta["complete"] = True
        meta["missing_final"] = []
        return current, meta

    for _ in range(n_max):
        if not miss:
            break
        fill = call_continue(miss, current)
        calls += 1
        meta["calls"] = calls
        if fill is None:
            break
        current = merge_fn(current, fill)
        if is_refuse is not None and is_refuse(current):
            meta["refused_mash"] = True
            meta["hard_fail_it"] = HARD_FAIL_IT_CONTINUE_MASH
            meta["missing_final"] = miss
            return current, meta
        if is_complete(current):
            meta["complete"] = True
            meta["missing_final"] = []
            return current, meta
        # Recompute missing via caller-provided miss list shrink: keep previous
        # miss as hint; complete check is authoritative.
        miss = [m for m in miss]  # caller may pass updated miss next loop
        # Allow call_continue side-effect-free; re-detect if soap-like.
        if kind == "soap" and isinstance(current, dict):
            miss = missing_soap_sections(current, require=tuple(miss) or ("objective",))
        elif kind == "step1" and isinstance(current, dict):
            miss = missing_step1_lists(current, require=tuple(miss) or ("sintomi_attuali",))

    meta["missing_final"] = list(miss)
    meta["complete"] = bool(is_complete(current))
    if not meta["complete"]:
        meta["hard_fail_it"] = HARD_FAIL_IT_CONTINUE_INCOMPLETE
    return current, meta


# Back-compat alias used by browser O-fill lineage.
def merge_browser_o_fill_into_base(base_risultato: Any, o_fill_risultato: Any) -> Any:
    return merge_partial_soap(
        base_risultato,
        o_fill_risultato,
        lock_subjective=True,
        fill_sections=("objective", "assessment", "plan"),
        merge_icd=True,
        refuse_mash_ds=True,
    )
