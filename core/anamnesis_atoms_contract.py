# -*- coding: utf-8 -*-
"""Contratto ``anamnesis_atoms`` LLM ↔ Core (v1 — comunicazione, non SSOT produzione).

Principi
--------
- Canale parallelo JSON: l'LLM estrae fatti attestati; il Core assegna UID, proietta
  candidati Anamnesi/P2 (e conta sintomi/P1). **Non** gonfiare il prompt SOAP.
- Campi assenti = ``null``. ``evidence_quote`` obbligatorio (senza → atomo scartato).
- Laterality solo se detta; ``concept`` = lemma snake_case libero; ``status`` current|past.
- Idempotenza v1: stesso ``evidence_quote`` + type/concept/body_site/laterality → stesso UID
  (hash deterministico).
- Rispetta SOAP S: no inventare; 1 atomo APR → 1 bullet; sintomi ``current`` fuori da Anamnesi.
- v1 shadow-only: calcola proiezione e confronta con S/P2 attuali; **non** applicare come
  SSOT. ``ANAMNESIS_ATOMS_APPLY`` default ``0``; anche se ``1``, apply non è cablato in v1.

Quarantena legacy (Anamnesi parallela / ciclo S↔P2)
--------------------------------------------------
I writer soft-ripopola / allinea automatico / Core inject sono spenti di default
(``ANAMNESIS_LEGACY_WRITERS=0``). La CTA manuale Ripopola resta attiva.
Inventario keep/quarantine/drop-later: ``core/anamnesis_quarantine.py``.
Non accendere apply atomi in UI finché lo
shadow sul corpus (es. colloquio 153) non è sensato.

Schema payload (esempio)::

    {
      "schema_version": "1.0",
      "anamnesis_atoms": [
        {
          "type": "trauma",
          "concept": "fracture",
          "body_site": "humerus",
          "laterality": "right",
          "status": "past",
          "time": {"text": "circa 2010"},
          "detail": "trattamento conservativo",
          "evidence_quote": "Mi sono rotto l'omero destro circa nel 2010.",
          "certainty": "reported"
        }
      ]
    }

Shadow::

    report = run_shadow_anamnesis_atoms(payload, storia_attuale, p2_attuali)
    # oppure CLI: python scripts/shadow_anamnesis_atoms.py --atoms path.json ...
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Dict, List, Mapping, MutableMapping, Optional, Sequence, Tuple, Union

SCHEMA_VERSION = "1.0"

ATOM_TYPES = frozenset(
    {
        "symptom",
        "disease",
        "trauma",
        "surgery",
        "therapy",
        "exam",
        "allergy",
        "habit",
        "family_history",
        "medication",
    }
)

# Tipi tipici → Anamnesi remota / P2 (non sintomi acuti).
APR_P2_TYPES = frozenset(
    {
        "disease",
        "trauma",
        "surgery",
        "therapy",
        "medication",
        "exam",
        "allergy",
        "habit",
        "family_history",
    }
)

LATERALITY_VALUES = frozenset({"left", "right", "bilateral"})
STATUS_VALUES = frozenset({"current", "past"})
CERTAINTY_VALUES = frozenset({"reported", "confirmed", "suspected"})

_LATERALITY_IT = {"left": "sinistro", "right": "destro", "bilateral": "bilaterale"}
_TYPE_IT = {
    "trauma": "Trauma",
    "surgery": "Intervento",
    "disease": "Patologia",
    "therapy": "Terapia",
    "medication": "Terapia farmacologica",
    "exam": "Esame",
    "allergy": "Allergia",
    "habit": "Abitudine",
    "family_history": "Anamnesi familiare",
    "symptom": "Sintomo",
}


def anamnesis_atoms_apply_enabled() -> bool:
    """True solo se ``ANAMNESIS_ATOMS_APPLY=1`` (v1: apply comunque non muta S/P2)."""
    raw = (os.getenv("ANAMNESIS_ATOMS_APPLY", "0") or "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def anamnesis_atoms_llm_enabled() -> bool:
    """Estrazione LLM dedicata (default off; non tocca prompt SOAP monolith)."""
    raw = (os.getenv("ANAMNESIS_ATOMS_LLM", "0") or "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _null_if_blank(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip()
        return s if s else None
    return value


def _norm_snake(value: Any) -> Optional[str]:
    s = _null_if_blank(value)
    if s is None:
        return None
    s = str(s).strip().lower().replace(" ", "_")
    s = re.sub(r"[^a-z0-9_]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or None


def _norm_laterality(value: Any) -> Optional[str]:
    s = _null_if_blank(value)
    if s is None:
        return None
    key = str(s).strip().lower()
    aliases = {
        "dx": "right",
        "destra": "right",
        "destro": "right",
        "right": "right",
        "sx": "left",
        "sinistra": "left",
        "sinistro": "left",
        "left": "left",
        "bilaterale": "bilateral",
        "bilateral": "bilateral",
        "entrambi": "bilateral",
    }
    mapped = aliases.get(key)
    if mapped in LATERALITY_VALUES:
        return mapped
    return None


def _norm_status(value: Any) -> Optional[str]:
    s = _null_if_blank(value)
    if s is None:
        return None
    key = str(s).strip().lower()
    if key in STATUS_VALUES:
        return key
    return None


def _norm_time(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        return {"text": text} if text else None
    if isinstance(value, Mapping):
        text = _null_if_blank(value.get("text"))
        out: Dict[str, Any] = {}
        if text is not None:
            out["text"] = str(text).strip()
        return out or None
    return None


def atom_identity_key(atom: Mapping[str, Any]) -> str:
    """Chiave di idempotenza (pre-hash) per UID stabile."""
    parts = [
        str(atom.get("evidence_quote") or "").strip(),
        str(atom.get("type") or "").strip().lower(),
        str(atom.get("concept") or "").strip().lower(),
        str(atom.get("body_site") or "").strip().lower(),
        str(atom.get("laterality") or "").strip().lower(),
    ]
    return "\x1f".join(parts)


def compute_atom_uid(atom: Mapping[str, Any]) -> str:
    digest = hashlib.sha256(atom_identity_key(atom).encode("utf-8")).hexdigest()
    return f"aa_{digest[:16]}"


def normalize_atom(raw: Any) -> Optional[Dict[str, Any]]:
    """Normalizza un atomo v1. Manca ``evidence_quote`` / type invalido → ``None`` (skip)."""
    if not isinstance(raw, Mapping):
        return None
    evidence = _null_if_blank(raw.get("evidence_quote"))
    if evidence is None:
        return None
    typ = _null_if_blank(raw.get("type"))
    if typ is None:
        return None
    typ_l = str(typ).strip().lower()
    if typ_l not in ATOM_TYPES:
        return None
    concept = _norm_snake(raw.get("concept"))
    if concept is None:
        return None

    laterality = _norm_laterality(raw.get("laterality"))
    status = _norm_status(raw.get("status"))
    if status is None and typ_l == "symptom":
        status = "current"

    certainty = _null_if_blank(raw.get("certainty"))
    if certainty is not None:
        certainty = str(certainty).strip().lower()
        if certainty not in CERTAINTY_VALUES:
            certainty = "reported"
    else:
        certainty = "reported"

    atom: Dict[str, Any] = {
        "type": typ_l,
        "concept": concept,
        "body_site": _norm_snake(raw.get("body_site")),
        "laterality": laterality,
        "status": status,
        "time": _norm_time(raw.get("time")),
        "detail": _null_if_blank(raw.get("detail")),
        "evidence_quote": str(evidence).strip(),
        "certainty": certainty,
    }
    return atom


def parse_anamnesis_atoms_payload(
    payload: Union[str, Mapping[str, Any], Sequence[Any], None],
) -> Dict[str, Any]:
    """Valida/normalizza payload v1.

    Accetta dict completo, lista di atomi, o JSON string.
    Atomi senza ``evidence_quote`` (o invalidi) sono saltati e contati in ``skipped``.
    """
    skipped: List[Dict[str, Any]] = []
    raw_atoms: Sequence[Any] = ()
    schema_version = SCHEMA_VERSION

    if payload is None:
        return {
            "schema_version": schema_version,
            "anamnesis_atoms": [],
            "skipped": [],
            "ok": True,
        }

    data: Any = payload
    if isinstance(payload, str):
        text = payload.strip()
        if not text:
            return {
                "schema_version": schema_version,
                "anamnesis_atoms": [],
                "skipped": [],
                "ok": True,
            }
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            return {
                "schema_version": schema_version,
                "anamnesis_atoms": [],
                "skipped": [{"reason": "invalid_json", "detail": str(exc)}],
                "ok": False,
            }

    if isinstance(data, Mapping):
        sv = _null_if_blank(data.get("schema_version"))
        if sv is not None:
            schema_version = str(sv).strip()
        cand = data.get("anamnesis_atoms", data.get("atoms"))
        if isinstance(cand, Sequence) and not isinstance(cand, (str, bytes)):
            raw_atoms = cand
        elif cand is None:
            raw_atoms = ()
        else:
            skipped.append({"reason": "anamnesis_atoms_not_list"})
            raw_atoms = ()
    elif isinstance(data, Sequence) and not isinstance(data, (str, bytes)):
        raw_atoms = data
    else:
        return {
            "schema_version": schema_version,
            "anamnesis_atoms": [],
            "skipped": [{"reason": "unsupported_payload_type"}],
            "ok": False,
        }

    atoms: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_atoms):
        norm = normalize_atom(item)
        if norm is None:
            skipped.append(
                {
                    "reason": "rejected_atom",
                    "index": idx,
                    "has_evidence": bool(
                        isinstance(item, Mapping) and _null_if_blank(item.get("evidence_quote"))
                    ),
                }
            )
            continue
        atoms.append(norm)

    return {
        "schema_version": schema_version,
        "anamnesis_atoms": atoms,
        "skipped": skipped,
        "ok": True,
    }


def assign_uids(atoms: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Assegna UID deterministici; copia gli atomi (non muta input)."""
    out: List[Dict[str, Any]] = []
    for raw in atoms:
        atom = dict(raw)
        atom["uid"] = compute_atom_uid(atom)
        out.append(atom)
    return out


def classify_atom_bucket(atom: Mapping[str, Any]) -> str:
    """``apr_p2`` | ``p1_symptom`` | ``symptom_other`` | ``unknown``."""
    typ = str(atom.get("type") or "").strip().lower()
    status = atom.get("status")
    if typ == "symptom" and (status is None or status == "current"):
        return "p1_symptom"
    if typ == "symptom":
        return "symptom_other"
    if typ in APR_P2_TYPES:
        return "apr_p2"
    return "unknown"


def split_atoms_for_targets(
    atoms: Sequence[Mapping[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Split: Anamnesi/P2 vs sintomi/P1 (current) vs altri."""
    apr: List[Dict[str, Any]] = []
    p1: List[Dict[str, Any]] = []
    other: List[Dict[str, Any]] = []
    for raw in atoms:
        atom = dict(raw)
        bucket = classify_atom_bucket(atom)
        atom["bucket"] = bucket
        if bucket == "apr_p2":
            apr.append(atom)
        elif bucket == "p1_symptom":
            p1.append(atom)
        else:
            other.append(atom)
    return {
        "apr_p2": apr,
        "p1_symptoms": p1,
        "other": other,
    }


def _human_lemma(value: Optional[str]) -> str:
    if not value:
        return ""
    return str(value).replace("_", " ").strip()


def _laterality_it(lat: Optional[str]) -> str:
    if not lat:
        return ""
    return _LATERALITY_IT.get(str(lat), str(lat))


def render_atom_bullet_it(atom: Mapping[str, Any]) -> str:
    """Una riga prosa IT semplice (senza prefisso '- ')."""
    typ = str(atom.get("type") or "")
    concept_raw = atom.get("concept") if isinstance(atom.get("concept"), str) else None
    concept = _human_lemma(concept_raw)
    site = _human_lemma(atom.get("body_site") if isinstance(atom.get("body_site"), str) else None)
    lat = _laterality_it(atom.get("laterality") if isinstance(atom.get("laterality"), str) else None)
    time_obj = atom.get("time") if isinstance(atom.get("time"), Mapping) else None
    time_text = str(time_obj.get("text") or "").strip() if time_obj else ""
    detail = str(atom.get("detail") or "").strip()
    type_label = _TYPE_IT.get(typ, typ.capitalize() if typ else "Fatto")

    if typ == "trauma" and (concept_raw or "") == "fracture":
        head = "Frattura"
        if site:
            head = f"{head} {site}"
        if lat:
            head = f"{head} {lat}"
    elif typ == "surgery":
        head = f"Intervento {concept}".strip() if concept else "Intervento"
        site_bits = " ".join(x for x in (site, lat) if x).strip()
        if site_bits:
            head = f"{head} {site_bits}"
    else:
        head = f"{type_label}: {concept}" if concept else type_label
        site_bits = " ".join(x for x in (site, lat) if x).strip()
        if site_bits:
            head = f"{head} ({site_bits})"

    line = head
    if time_text:
        line = f"{line} ({time_text})"
    if detail:
        line = f"{line}: {detail}"
    if line and line[0].islower():
        line = line[0].upper() + line[1:]
    return line.strip()


def render_storia_clinica_da_atomi(atoms: Sequence[Mapping[str, Any]]) -> str:
    """Prosa Anamnesi: solo atomi APR/P2; 1 atomo → 1 bullet. Sintomi current esclusi."""
    split = split_atoms_for_targets(atoms)
    lines: List[str] = []
    for atom in split["apr_p2"]:
        bullet = render_atom_bullet_it(atom)
        if bullet:
            lines.append(f"- {bullet}")
    return "\n".join(lines).strip()


def render_p2_rows_da_atomi(atoms: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Bozza righe P2 minime da atomi APR (non ICD definitivo)."""
    split = split_atoms_for_targets(atoms)
    rows: List[Dict[str, Any]] = []
    for atom in split["apr_p2"]:
        voce = render_atom_bullet_it(atom)
        evidence = str(atom.get("evidence_quote") or "").strip()
        uid = str(atom.get("uid") or compute_atom_uid(atom))
        status = atom.get("status") or "past"
        row = {
            "uid_atom": uid,
            "condizione": voce,
            "descrizione_codice": voce,
            "codice_icd11": "N/D",
            "tipo": "pregresso" if status == "past" else "attuale",
            "categoria": "Anamnesi remota",
            "fonte_codifica": "anamnesis_atoms_v1",
            "motivazione": f"Proiezione atomo {atom.get('type')}/{atom.get('concept')}: {voce}",
            "citazione_anamnesi": evidence,
            "evidence_quote": evidence,
            "ambito_ui": "p2_baseline",
            "baseline_tipologia": str(atom.get("type") or "disease"),
            "atom_type": atom.get("type"),
            "atom_concept": atom.get("concept"),
            "body_site": atom.get("body_site"),
            "laterality": atom.get("laterality"),
            "status": status,
        }
        rows.append(row)
    return rows


def _storia_lines(storia: Optional[str]) -> List[str]:
    lines: List[str] = []
    for raw in (storia or "").splitlines():
        s = re.sub(r"\s+", " ", raw.strip()).lstrip("-•* ").strip()
        if len(s) < 4:
            continue
        # Salta header di sezione
        if s.lower().startswith("anamnesi") and len(s) < 40:
            continue
        lines.append(s)
    return lines


def _norm_cmp(text: str) -> str:
    t = (text or "").lower()
    t = t.replace("à", "a").replace("è", "e").replace("é", "e").replace("ì", "i")
    t = t.replace("ò", "o").replace("ù", "u")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _token_set(text: str) -> set:
    return {t for t in _norm_cmp(text).split() if len(t) > 2}


def _soft_match(a: str, b: str) -> bool:
    na, nb = _norm_cmp(a), _norm_cmp(b)
    if not na or not nb:
        return False
    if na in nb or nb in na:
        return True
    ta, tb = _token_set(a), _token_set(b)
    if not ta or not tb:
        return False
    inter = ta & tb
    if len(inter) >= 2:
        return True
    if len(inter) == 1 and (len(ta) <= 2 or len(tb) <= 2):
        return True
    return False


def _p2_voce(row: Mapping[str, Any]) -> str:
    for key in ("condizione", "descrizione_codice", "citazione_anamnesi", "motivazione"):
        v = str(row.get(key) or "").strip()
        if v:
            return v
    return ""


def shadow_diff_anamnesi(
    atoms: Sequence[Mapping[str, Any]],
    storia_attuale: Optional[str],
    p2_attuali: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Confronta proiezione da atomi con S/P2 attuali — non applica modifiche.

    Report: count, missing (in storia/P2 ma attesi da atomi), extra (in S/P2 senza
    match atomico), sample.
    """
    with_uid = assign_uids(atoms)
    split = split_atoms_for_targets(with_uid)
    projected_storia = render_storia_clinica_da_atomi(with_uid)
    projected_bullets = _storia_lines(projected_storia)
    current_bullets = _storia_lines(storia_attuale)

    missing_in_storia: List[str] = []
    matched_current: set = set()
    for proj in projected_bullets:
        found = False
        for i, cur in enumerate(current_bullets):
            if i in matched_current:
                continue
            if _soft_match(proj, cur):
                matched_current.add(i)
                found = True
                break
        if not found:
            missing_in_storia.append(proj)

    extra_in_storia: List[str] = [
        current_bullets[i] for i in range(len(current_bullets)) if i not in matched_current
    ]

    projected_p2 = render_p2_rows_da_atomi(with_uid)
    p2_list = [r for r in (p2_attuali or []) if isinstance(r, Mapping)]
    p2_voices = [_p2_voce(r) for r in p2_list if _p2_voce(r)]

    missing_in_p2: List[str] = []
    matched_p2: set = set()
    for row in projected_p2:
        voce = str(row.get("condizione") or "")
        found = False
        for i, cur in enumerate(p2_voices):
            if i in matched_p2:
                continue
            if _soft_match(voce, cur):
                matched_p2.add(i)
                found = True
                break
        if not found:
            missing_in_p2.append(voce)

    extra_in_p2: List[str] = [
        p2_voices[i] for i in range(len(p2_voices)) if i not in matched_p2
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "apply_enabled": anamnesis_atoms_apply_enabled(),
        "applied": False,
        "counts": {
            "atoms_total": len(with_uid),
            "apr_p2": len(split["apr_p2"]),
            "p1_symptoms": len(split["p1_symptoms"]),
            "other": len(split["other"]),
            "storia_projected": len(projected_bullets),
            "storia_current": len(current_bullets),
            "p2_projected": len(projected_p2),
            "p2_current": len(p2_voices),
            "missing_in_storia": len(missing_in_storia),
            "extra_in_storia": len(extra_in_storia),
            "missing_in_p2": len(missing_in_p2),
            "extra_in_p2": len(extra_in_p2),
        },
        "missing_in_storia": missing_in_storia,
        "extra_in_storia": extra_in_storia,
        "missing_in_p2": missing_in_p2,
        "extra_in_p2": extra_in_p2,
        "sample": {
            "projected_storia": projected_storia,
            "projected_p2_condizioni": [r.get("condizione") for r in projected_p2[:8]],
            "uids": [a.get("uid") for a in with_uid[:12]],
            "p1_concepts": [a.get("concept") for a in split["p1_symptoms"]],
        },
        "atoms": with_uid,
        "split": split,
    }


def run_shadow_anamnesis_atoms(
    payload: Union[str, Mapping[str, Any], Sequence[Any], None],
    storia_attuale: Optional[str],
    p2_attuali: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Entry point shadow: parse → UID → diff. Mai riscrive S/P2."""
    parsed = parse_anamnesis_atoms_payload(payload)
    report = shadow_diff_anamnesi(
        parsed.get("anamnesis_atoms") or [],
        storia_attuale,
        p2_attuali,
    )
    report["parse"] = {
        "ok": parsed.get("ok"),
        "schema_version": parsed.get("schema_version"),
        "skipped": parsed.get("skipped") or [],
        "skipped_count": len(parsed.get("skipped") or []),
    }
    # Guardrail: anche con flag apply, v1 non muta produzione.
    report["applied"] = False
    if anamnesis_atoms_apply_enabled():
        report["apply_note"] = (
            "ANAMNESIS_ATOMS_APPLY=1 ma apply SSOT non implementato in v1 "
            "(solo shadow; S/P2 non modificati)."
        )
    return report


def maybe_apply_anamnesis_atoms_to_soap(
    soap: MutableMapping[str, Any],
    atoms: Sequence[Mapping[str, Any]],
) -> Tuple[MutableMapping[str, Any], bool]:
    """v1 no-op: non modifica ``soap``. Ritorna (soap, applied=False)."""
    _ = atoms
    if anamnesis_atoms_apply_enabled():
        # Esplicito: flag non abilita ancora la scrittura.
        return soap, False
    return soap, False


# ---------------------------------------------------------------------------
# Estrazione LLM (flag-off): prompt corto dedicato, fuori dal monolith SOAP.
# ---------------------------------------------------------------------------

ANAMNESIS_ATOMS_EXTRACT_PROMPT = """\
Estrai fatti anamnestici attestati dal colloquio in JSON schema_version 1.0.
Campi atomo: type, concept (snake_case), body_site, laterality (left|right|bilateral|null),
status (current|past), time.text, detail, evidence_quote (obbligatorio, citazione fedele),
certainty (reported).
type ∈ symptom|disease|trauma|surgery|therapy|exam|allergy|habit|family_history|medication.
Laterality solo se detta. Non inventare. Sintomi attuali = type symptom status current.
Rispondi solo con JSON: {"schema_version":"1.0","anamnesis_atoms":[...]}
"""


def estrai_anamnesis_atoms_da_grezzo(
    testo: str,
    *,
    call_llm: Any = None,
) -> Optional[Dict[str, Any]]:
    """Percorso minimo per ottenere atomi dal grezzo.

    Default: disabilitato (``ANAMNESIS_ATOMS_LLM=0``). Non tocca prompt SOAP.
    Se abilitato e ``call_llm`` è fornito, chiama il callable con prompt corto + testo
    e fa parse del JSON. Altrimenti ritorna ``None`` (stub documentato).

    TODO integrazione produzione: cablare ``call_llm`` verso Gemini/Flash con flag env,
    senza mergiare regole nel monolith SOAP.
    """
    grezzo = (testo or "").strip()
    if not grezzo:
        return None
    if not anamnesis_atoms_llm_enabled():
        return None
    if call_llm is None:
        # Flag on ma nessuna callable → stub esplicito.
        return None
    prompt = (
        ANAMNESIS_ATOMS_EXTRACT_PROMPT
        + "\n\n--- COLLOQUIO ---\n"
        + grezzo[:12000]
    )
    raw = call_llm(prompt)
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        return parse_anamnesis_atoms_payload(raw)
    return parse_anamnesis_atoms_payload(str(raw))


def load_atoms_from_path(path: str) -> Dict[str, Any]:
    """Carica e valida un file JSON atomi (fixture / export shadow)."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return parse_anamnesis_atoms_payload(data)
