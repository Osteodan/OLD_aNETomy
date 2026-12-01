# -*- coding: utf-8 -*-
"""Step 1 Gemini: estrazione clinica canonica, pre-SOAP.

Questo modulo appartiene al runtime Step 1-first e si occupa di:
- prompt e parse dell'estrazione Step 1;
- costruzione dell'artefatto strutturato pre-SOAP;
- produzione del `clinical_source` derivato.

Non genera la SOAP finale e non decide i codici clinici.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from core.soap_step1_invariants import STEP1_NARRATIVA_LETTURA_RAPIDA


CLINICAL_SOURCE_SCHEMA_VERSION = "clinical_source.v2"

_ALLOWED_CF_STATO = frozenset({"attivo", "migliorato", "stabile", "risolto", "incerto"})
_ALLOWED_CF_TIPO = frozenset({"attuale", "recente", "remoto"})
_ALLOWED_CF_ANDAMENTO = frozenset({"peggioramento", "miglioramento", "fluttuante", "stabile"})
_ALLOWED_CF_ORIGINE = frozenset({"paziente", "clinico"})


def _normalize_text_for_fact_id(s: str) -> str:
    t = (s or "").strip().lower()
    t = re.sub(r"\s+", " ", t)
    return t


def compute_clinical_fact_id(categoria: str, sottocategoria: str, descrizione: str) -> str:
    """ID stabile lato server: SHA-256 su categoria + sottocategoria + descrizione normalizzate."""
    key = (
        "clinical_fact_v1|"
        + _normalize_text_for_fact_id(categoria)
        + "|"
        + _normalize_text_for_fact_id(sottocategoria)
        + "|"
        + _normalize_text_for_fact_id(descrizione)
    )
    return "cf_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:20]


def _infer_origine_if_missing(categoria: str, sottocategoria: str) -> str:
    hint = f"{categoria} {sottocategoria}".lower()
    if any(
        x in hint
        for x in (
            "reperto",
            "esame obiettivo",
            "palpaz",
            "palpazione",
            "test ",
            "rom ",
            "tart",
            "postura",
            "misur",
        )
    ):
        return "clinico"
    return "paziente"


def infer_distretto_from_text(desc: str) -> str:
    from core.step1_pipeline import infer_distretto

    return infer_distretto(desc)


def _finalize_clinical_facts_enums_only(data: Dict[str, Any]) -> None:
    """Output minimo TASK 4: solo campi strutturati, niente valore/descrizione."""
    raw = data.get("clinical_facts")
    if not isinstance(raw, list):
        data["clinical_facts"] = []
        return
    out: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        stato = str(item.get("stato") or "attivo").strip().lower()
        if stato not in {"attivo", "risolto"}:
            stato = "attivo"
        temp_raw = item.get("temporalita")
        if isinstance(temp_raw, str):
            temp = temp_raw.strip().lower()
        else:
            temp = "acuto"
        if temp not in {"acuto", "cronico"}:
            temp = "acuto"
        out.append(
            {
                "fact_id": str(item.get("fact_id") or "").strip(),
                "categoria": str(item.get("categoria") or "").strip(),
                "sottocategoria": str(item.get("sottocategoria") or "").strip(),
                "distretto": str(item.get("distretto") or "").strip(),
                "lato": item.get("lato"),
                "stato": stato,
                "temporalita": temp,
            }
        )
    data["clinical_facts"] = out


def _normalize_clinical_facts_in_parsed(data: Dict[str, Any]) -> None:
    """Assegna `fact_id` deterministico, valida enum e ripulisce `clinical_facts` in-place."""
    raw = data.get("clinical_facts")
    if not isinstance(raw, list):
        data["clinical_facts"] = []
        return
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        cat = str(item.get("categoria") or "").strip() or "altro"
        sub = str(item.get("sottocategoria") or "").strip() or "generale"
        desc = str(
            item.get("descrizione") or item.get("evidenza_testuale") or ""
        ).strip()
        if not desc and not str(item.get("fact_id") or "").strip():
            continue
        stato = str(item.get("stato") or "incerto").strip().lower()
        if stato not in _ALLOWED_CF_STATO:
            stato = "incerto"
        temp_raw = item.get("temporalita")
        if not isinstance(temp_raw, dict):
            temp_raw = {}
        tipo = str(temp_raw.get("tipo") or "").strip().lower()
        if tipo not in _ALLOWED_CF_TIPO:
            tipo = "attuale"
        durata = str(temp_raw.get("durata") or "").strip()
        andamento = str(temp_raw.get("andamento") or "stabile").strip().lower()
        if andamento not in _ALLOWED_CF_ANDAMENTO:
            andamento = "stabile"
        orig = str(item.get("origine") or "").strip().lower()
        if orig not in _ALLOWED_CF_ORIGINE:
            orig = _infer_origine_if_missing(cat, sub)
        conf_raw = item.get("confidenza")
        try:
            conf = float(conf_raw)
        except (TypeError, ValueError):
            conf = 0.75
        conf = max(0.0, min(1.0, conf))
        ev = str(item.get("evidenza_testuale") or "").strip()
        if len(ev) > 280:
            ev = ev[:277] + "..."
        coll = item.get("collegamenti")
        if isinstance(coll, list):
            coll_out = [str(x).strip() for x in coll if str(x).strip()]
        else:
            coll_out = []
        dist = str(item.get("distretto") or "").strip() or infer_distretto_from_text(desc)
        lato = item.get("lato")
        fid = str(item.get("fact_id") or "").strip()
        if not fid or fid.startswith("cf_"):
            try:
                from core.step1_pipeline import (
                    extract_lato,
                    generate_fact_id,
                    normalize_distretto,
                )

                dist = normalize_distretto(desc or dist)
                lato = extract_lato(dist, desc)
                fid = generate_fact_id(cat, sub, dist, lato)
            except Exception:
                fid = compute_clinical_fact_id(cat, sub, desc)
        if fid in seen:
            continue
        seen.add(fid)
        out.append(
            {
                "fact_id": fid,
                "categoria": cat,
                "sottocategoria": sub,
                "distretto": dist,
                "lato": lato,
                "stato": stato,
                "temporalita": tipo if tipo in {"acuto", "cronico"} else ("cronico" if tipo == "remoto" else "acuto"),
                "origine": orig,
                "confidenza": conf,
                "evidenza_testuale": ev,
                "collegamenti": coll_out,
            }
        )
    data["clinical_facts"] = out


def build_clinical_source_document(
    *,
    step1_applied: bool,
    step1_parsed: Optional[Dict[str, Any]],
    colloquio_id: Optional[int] = None,
    transcript: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Costruisce il blob `clinical_source_json` persistibile su `analisi`, a partire dal JSON Step 1.
    Non modifica `analisi_soap`. Ritorna None se Step 1 non è stato applicato.

    ``transcript`` (o ``_testo_colloquio_grezzo`` sul parsed) abilita sanitize/recovery da grezzo.
    """
    if not step1_applied or not isinstance(step1_parsed, dict):
        return None

    def _str_list(val: Any) -> List[str]:
        if val is None:
            return []
        if isinstance(val, str):
            lines = [ln.strip() for ln in val.replace("\r\n", "\n").split("\n")]
            return [ln for ln in lines if ln]
        if isinstance(val, list):
            out: List[str] = []
            for x in val:
                s = str(x).strip() if x is not None else ""
                if s:
                    out.append(s)
            return out
        return [str(val).strip()] if str(val).strip() else []

    def _uncertain(val: Any) -> List[Dict[str, str]]:
        if val is None:
            return []
        if isinstance(val, list):
            rows: List[Dict[str, str]] = []
            for x in val:
                if isinstance(x, dict):
                    t = str(x.get("testo") or x.get("text") or x.get("voce") or "").strip()
                    m = str(x.get("motivo") or x.get("reason") or x.get("perche") or "").strip()
                    if t or m:
                        rows.append({"testo": t, "motivo": m})
                else:
                    s = str(x).strip()
                    if s:
                        rows.append({"testo": s, "motivo": ""})
            return rows
        if isinstance(val, dict):
            t = str(val.get("testo") or "").strip()
            if t:
                return [{"testo": t, "motivo": str(val.get("motivo") or "").strip()}]
        s = str(val).strip()
        return [{"testo": s, "motivo": ""}] if s else []

    raw_facts = step1_parsed.get("facts")
    if not isinstance(raw_facts, list):
        raw_facts = []

    facts_out: List[Dict[str, Any]] = []
    for i, item in enumerate(raw_facts):
        if not isinstance(item, dict):
            continue
        fid = str(item.get("fact_id") or "").strip()
        if not fid:
            fid = f"f{i + 1:04d}"
        testo = str(item.get("testo") or item.get("label") or item.get("text") or "").strip()
        if not testo:
            continue
        tipo = str(item.get("tipo") or item.get("category") or item.get("categoria") or "altro").strip() or "altro"
        fonte = str(item.get("fonte") or item.get("source") or "trascrizione_deidentificata").strip()
        temporalita = str(
            item.get("temporalita") or item.get("temporal_status") or item.get("temporale") or "incerto"
        ).strip()
        sez = str(
            item.get("sezione_soap_probabile")
            or item.get("soap_section_hint")
            or item.get("sezione_soap")
            or ""
        ).strip()
        ev = str(item.get("evidenza_testuale") or item.get("citazione_evidenza") or item.get("evidence") or "").strip()
        conf = str(item.get("confidenza") or item.get("confidence") or "media").strip() or "media"
        dist = str(item.get("distretto") or item.get("anatomical_site") or item.get("sito") or "").strip()
        lat = str(item.get("lateralita") or item.get("laterality") or "").strip()
        rel = item.get("clinicamente_rilevante")
        if rel is None:
            rel = item.get("clinically_relevant", True)
        if isinstance(rel, str):
            rel = rel.strip().lower() in ("1", "true", "sì", "si", "yes")
        else:
            rel = bool(rel)

        facts_out.append(
            {
                "fact_id": fid,
                "testo": testo,
                "tipo": tipo,
                "fonte": fonte,
                "temporalita": temporalita,
                "sezione_soap_probabile": sez,
                "evidenza_testuale": ev,
                "confidenza": conf,
                "distretto": dist,
                "lateralita": lat,
                "clinicamente_rilevante": rel,
            }
        )

    pre_soap = _str_list(
        step1_parsed.get("pre_soap")
        or step1_parsed.get("pre_soap_bullets")
        or step1_parsed.get("pre_soap_grezza")
    )
    uncertain_items = _uncertain(step1_parsed.get("uncertain_items") or step1_parsed.get("dati_incerti"))
    excluded_noise = _str_list(step1_parsed.get("excluded_noise") or step1_parsed.get("elementi_esclusi"))

    doc: Dict[str, Any] = {
        "schema_version": CLINICAL_SOURCE_SCHEMA_VERSION,
        "colloquio_id": colloquio_id,
        "facts": facts_out,
        "pre_soap": pre_soap,
        "uncertain_items": uncertain_items,
        "excluded_noise": excluded_noise,
    }
    tg = step1_parsed.get("tart_gradi_espliciti")
    if isinstance(tg, list) and tg:
        doc["tart_gradi_espliciti"] = [str(x).strip() for x in tg if str(x).strip()]
    rfa = step1_parsed.get("red_flags_analysis")
    if isinstance(rfa, list) and rfa:
        doc["red_flags_analysis"] = rfa
    tx = (transcript or "").strip() or str(
        step1_parsed.get("_testo_colloquio_grezzo")
        or step1_parsed.get("testo_colloquio_grezzo")
        or ""
    ).strip()
    # Copia: sanitize/recovery non deve lasciare il parsed chiamante a metà se fallisce.
    cf_src = copy.deepcopy(step1_parsed) if isinstance(step1_parsed, dict) else {}
    try:
        from core.step1_pipeline import sanitize_step1_parsed_inplace

        sanitize_step1_parsed_inplace(cf_src, transcript=tx)
    except Exception:
        cf_norm: Dict[str, Any] = {"clinical_facts": step1_parsed.get("clinical_facts")}
        _normalize_clinical_facts_in_parsed(cf_norm)
        doc["clinical_facts"] = cf_norm.get("clinical_facts") or []
    else:
        doc["clinical_facts"] = cf_src.get("clinical_facts") or []
        estr = cf_src.get("estratto_strutturato")
        if isinstance(estr, dict) and any(
            isinstance(v, list) and any(str(x).strip() for x in v) for v in estr.values()
        ):
            doc["estratto_strutturato"] = {
                k: [str(x).strip() for x in (v or []) if str(x).strip()]
                for k, v in estr.items()
                if isinstance(v, list)
            }
        for key in ("chiarimenti_lateralita", "chiarimenti_motivazione_intervento"):
            value = cf_src.get(key)
            if isinstance(value, list) and value:
                doc[key] = value
        unc_s = cf_src.get("uncertain_items")
        if isinstance(unc_s, list) and unc_s:
            doc["uncertain_items"] = unc_s
        if isinstance(step1_parsed, dict):
            if isinstance(cf_src.get("estratto_strutturato"), dict):
                step1_parsed["estratto_strutturato"] = cf_src["estratto_strutturato"]
            if isinstance(cf_src.get("clinical_facts"), list):
                step1_parsed["clinical_facts"] = cf_src["clinical_facts"]
            if cf_src.get("_testo_colloquio_grezzo") and not step1_parsed.get(
                "_testo_colloquio_grezzo"
            ):
                step1_parsed["_testo_colloquio_grezzo"] = cf_src["_testo_colloquio_grezzo"]
    cmr = cf_src.get("clinical_medical_reasoning") or step1_parsed.get(
        "clinical_medical_reasoning"
    )
    if isinstance(cmr, dict) and cmr:
        try:
            from core.cmr_supervisione import normalizza_cmr

            doc["clinical_medical_reasoning"] = normalizza_cmr(cmr)
        except Exception:
            doc["clinical_medical_reasoning"] = cmr

    try:
        from core.colloquio_archivio_testi import (
            sync_narrativa_organizzata_da_inventario_inplace,
        )

        sync_narrativa_organizzata_da_inventario_inplace(cf_src)
        if isinstance(step1_parsed, dict):
            sync_narrativa_organizzata_da_inventario_inplace(step1_parsed)
    except Exception:
        pass
    narr_org = str(
        cf_src.get("narrativa_clinica_estratta")
        or step1_parsed.get("narrativa_clinica_estratta")
        or ""
    ).strip()
    if not narr_org:
        try:
            from core.step1_extract_compat import synthesize_narrativa_from_parsed_step1

            narr_org = synthesize_narrativa_from_parsed_step1(cf_src or step1_parsed)
        except Exception:
            narr_org = ""
    if pre_soap:
        pre_block = "\n".join(str(x).strip() for x in pre_soap if str(x).strip())
        if pre_block and pre_block.lower() not in (narr_org or "").lower():
            narr_org = f"{narr_org}\n\n{pre_block}".strip() if narr_org else pre_block
    if narr_org:
        doc["narrativa_organizzata"] = narr_org
    return doc

def _escape_fstring_body(text: str) -> str:
    """Evita che `{`/`}` nel transcript rompano l'f-string del prompt Step 1."""
    return (text or "").replace("{", "{{").replace("}", "}}")


def preprocess_transcript_for_step1(text: str, *, max_chars: int = 95_000) -> str:
    """
    Riduce eco ASR ripetuti nel transcript prima dello Step 1 (meno token, meno latenza).
    """
    t = (text or "").strip()
    if not t:
        return t
    t = _collapse_repetitive_operator_notes(t, max_repeat=6)
    if len(t) > max_chars:
        t = t[:max_chars] + "\n...[trascrizione troncata per limite Step 1]..."
    return t


STEP1_SYSTEM_BRIEF = """Sei un **Medical Clinical Scribe** su dati **de-identificati** (stile referto aNETomy monolitica).
Privacy: non re-identificare; non inventare dati assenti dal transcript.
Compito: JSON Step 1 **denso e completo** — `narrativa_clinica_estratta` (prosa referto obbligatoria),
`estratto_strutturato` (array 1:1 SOAP), `soap_seed` (bozza O/A/P), `clinical_medical_reasoning`.
Italiano clinico impeccabile: se l'ASR è sgrammaticato, **riscrivi** in prosa da referto.
La differenziazione per profilo e i codici ICD/ICF avvengono **dopo**. **Vietato** ICD/ICF e dialogo verbatim lungo."""

def cap_step1_narrativa(text: str, *, max_chars: Optional[int] = None) -> str:
    """Tronca al cap preservando ANAMNESI/Sintomi; rimuove prima NOTE/PLAN/ASSESSMENT."""
    s = (text or "").strip()
    if not s:
        return ""
    try:
        from core.config import Config

        limit = int(max_chars or getattr(Config, "STEP1_MAX_NARRATIVA_CHARS", 6000) or 6000)
    except Exception:
        limit = int(max_chars or 6000)
    if len(s) <= limit:
        return s
    work = s
    for pat in (
        r"(?is)\n\s*NOTE\s+OPERATORE\s*:.*$",
        r"(?is)\n\s*PLAN\s*:.*$",
        r"(?is)\n\s*VALUTAZIONE\s+EVOLUTIVA.*$",
    ):
        work = re.sub(pat, "", work).strip()
        if len(work) <= limit:
            return work
    cut = work[:limit]
    nl = cut.rfind("\n")
    if nl > int(limit * 0.7):
        cut = cut[:nl].rstrip()
    return cut.rstrip() + "\n...[narrativa troncata al limite Step 1]"


def finalize_step1_narrativa_output(
    narr: str,
    parsed: Optional[Dict[str, Any]] = None,
) -> tuple[str, Optional[Dict[str, Any]]]:
    """Sanitizza, applica cap 6k e sincronizza `narrativa_clinica_estratta` nel parsed."""
    out = (narr or "").strip()
    try:
        from core.step1_sanitize import sanitize_step1_narrativa

        cleaned, _ = sanitize_step1_narrativa(out)
        if cleaned:
            out = cleaned
    except Exception:
        pass
    try:
        from core.soap_step1_invariants import apply_narrativa_step1_invariants

        out = apply_narrativa_step1_invariants(out)
    except Exception:
        pass
    out = cap_step1_narrativa(out)
    pdata = dict(parsed) if isinstance(parsed, dict) else {}
    if out:
        pdata["narrativa_clinica_estratta"] = out
    return out, (pdata if pdata else None)


def build_step1_narrativa_only_prompt(testo_anonimizzato: str) -> str:
    """
    Colloquio lungo — una sola chiamata LLM: JSON minimale (solo narrativa).
    Output atteso ~4–6k caratteri. Stile referto monolitico aNETomy.
    """
    from core.step1_monolith_scribe import STEP1_MONOLITH_SCRIBE_BLOCK

    body = _escape_fstring_body(preprocess_transcript_for_step1(testo_anonimizzato or ""))
    return f"""Agisci come **Medical Clinical Scribe** (stile referto aNETomy): distilla la trascrizione
in **`narrativa_clinica_estratta`** densa e completa.

{STEP1_MONOLITH_SCRIBE_BLOCK}

**INPUT (de-identificato; trascrizione completa):**
---
{body}
---

**COMPITO:**
1. Sintetizza in narrativa clinica strutturata (titoli ### come sopra).
2. **SINTESI / Motivo:** solo voce paziente, prosa «Riferisce…», multi-distretto se serve.
3. **ANAMNESI:** remota → comorbidità → esami → sintomi riferiti (un evento/farmaco per riga).
4. **OBIETTIVO:** tutti i reperti in seduta; TART una riga per struttura+grado; ometti O se assente.
5. **VALUTAZIONE:** solo ragionamento clinico (filoni), non ripetere anamnesi/sintomi.
6. **PLAN:** solo indicazioni esplicite del terapista.
7. Elimina filler ASR; **vietato** codici ICD/ICF e dialogo verbatim.

**OUTPUT — SOLO questo JSON (unica chiave):**
{{"narrativa_clinica_estratta": "..."}}

- Narrativa **≤ 6.000 caratteri** totali.
- **Vietato** qualsiasi altro campo (`facts`, `estratto_strutturato`, metadati).

Nient'altro fuori dal JSON."""


def build_step1_user_prompt(
    testo_anonimizzato: str,
    *,
    modalita: str = "primo",
    baseline_step1: Optional[Dict[str, Any]] = None,
    giorni_da_seduta_precedente: Optional[int] = None,
) -> str:
    """Prompt Step 1 ispirato alla SOAP monolitica aNETomy (senza ICD)."""
    from core.step1_monolith_scribe import (
        STEP1_MONOLITH_OUTPUT_SCHEMA,
        STEP1_MONOLITH_SCRIBE_BLOCK,
    )

    body = _escape_fstring_body(preprocess_transcript_for_step1(testo_anonimizzato or ""))
    evolutivo = (modalita or "").strip().lower() == "evolutiva"
    baseline_blocco = ""
    if evolutivo:
        from core.step1_evolutivo import format_baseline_step1_for_prompt

        baseline_blocco = format_baseline_step1_for_prompt(baseline_step1)
    modalita_blocco = ""
    if not evolutivo:
        try:
            from core.prima_visita_pipeline import prima_visita_step1_prompt_block

            _pv = prima_visita_step1_prompt_block()
        except Exception:
            _pv = ""
        modalita_blocco = f"""
MODALITÀ **PRIMO COLLOQUIO** — usa il canovaccio seduta (fasi 1–7) già nel blocco scribe.
- P1 = fase 2; iter/terapie chiuse = fase 3; remota/comorbidità = una riga per fatto;
  referti = fase 4; O = fasi 5–6; P = fase 7.
- `sintomi_invariati_rispetto_baseline` / `evoluzione_rispetto_seduta_precedente`: sempre `[]`.
- `fattori_aggravanti` / `fattori_allevianti`: solo se riferiti dal paziente; altrimenti `[]`.

{_pv}
"""
    elif evolutivo and baseline_blocco.strip():
        try:
            from core.seduta_percorso_clinico import (
                classifica_tipo_seduta_percorso,
                estrai_motivo_baseline_da_step1,
                prompt_blocco_percorso_clinico_s,
            )

            _motivo_base = estrai_motivo_baseline_da_step1(baseline_step1)
            if giorni_da_seduta_precedente is None and isinstance(baseline_step1, dict):
                try:
                    from core.seduta_percorso_clinico import calcola_giorni_da_seduta_precedente

                    giorni_da_seduta_precedente = calcola_giorni_da_seduta_precedente(
                        baseline_step1=baseline_step1,
                    )
                except Exception:
                    pass
            _tipo_seduta = classifica_tipo_seduta_percorso(
                testo_anonimizzato,
                ha_sedute_precedenti=True,
                motivo_baseline=_motivo_base,
                giorni_da_seduta_precedente=giorni_da_seduta_precedente,
            )
            _percorso_blocco = prompt_blocco_percorso_clinico_s(
                _tipo_seduta, motivo_baseline=_motivo_base
            )
        except Exception:
            _percorso_blocco = ""
        modalita_blocco = f"""
MODALITÀ **SEDUTA EVOLUTIVA** (follow-up — stile aNETomy monolitica):
- Documenta il **delta** di questa seduta; non riscrivere tutta l'anamnesi già in baseline.
{_percorso_blocco}
- `evoluzione_rispetto_seduta_precedente`: max 5–8 bullet (migliorato/peggiorato/stabile, beneficio terapia,
  confronto vs seduta precedente). **Vietato** cataloghi mobilità per ogni articolazione.
- `sintomi_invariati_rispetto_baseline`: sintomi identici alla baseline (stesso disturbo/intensità).
- `sintomi_attuali`: solo **nuovi o cambiati** oggi; ciò che è «come prima» → invariati.
- `storia_recente_problema_attuale`: solo iter nuovo; **vietato** duplicare evoluzione o piano.
- `anamnesi_patologica_remota`: solo aggiunte non in baseline; altrimenti `[]`.
- Continuità: se il paziente richiama un trauma già noto → contesto in anamnesi/baseline;
  in sintomi resta **solo** come sta oggi (niente riscrittura del meccanismo come novità).

BASELINE STEP 1 (seduta precedente — non duplicare se invariata):
{baseline_blocco}
"""
    elif evolutivo:
        modalita_blocco = """
MODALITÀ **SEDUTA EVOLUTIVA** (nessuna baseline in archivio): estrai comunque
`evoluzione_rispetto_seduta_precedente` se c'è confronto; sintomi attuali compatti e qualificati.
"""

    return f"""Agisci come Medical Clinical Scribe in stile **referto aNETomy** (versione monolitica):
trasforma la trascrizione de-identificata in un estratto clinico **denso, completo e già smistato**
per popolare la SOAP a valle. **Niente ICD/ICF.**
{modalita_blocco}

INPUT (de-identificato; può contenere errori ASR, dialetto, ripetizioni):
---
{body}
---

PRIORITÀ:
- **P1 — CHI PARLA + prosa referto:** paziente→S, esame→O, indicazioni→P; riscrivi ASR in italiano clinico.
- **P2 — Completezza:** non omettere sintomi secondari, traumi, farmaci, reperti, piano **se presenti** nel testo.
- **P3 — Smistamento:** ogni fatto in una sola chiave corretta; array e narrativa allineati.
- **P4 — Densità:** bullet = clausole cliniche complete; multi-distretto se ≥2 aree; TART riga-per-riga.

CAP ARRAY (hard limit — oltre → sintesi, non inventare):
- `anamnesi_patologica_remota`: max 24
- `sintomi_attuali`: max 16 (primo: cartella completa; evolutiva: solo nuovi/cambiati)
- `sintomi_invariati_rispetto_baseline`: max 12
- `storia_recente_problema_attuale`: max 14 (primo) / 6 (evolutiva senza accertamenti nuovi)
- `evoluzione_rispetto_seduta_precedente`: max 8
- `reperti_obiettivi_terapista`: max 20
- `piano_esplicito`: max 10
- `fattori_aggravanti` / `fattori_allevianti`: max 8 ciascuno
- Altri array: max 35

{STEP1_MONOLITH_SCRIBE_BLOCK}

COMPITO operativo:
1. Estrai solo contenuto clinicamente rilevante; elimina filler, battute, lezioni generiche.
2. Non inventare dati assenti; correggi eponimi/ASR evidenti (Raynaud, Dupuytren, …).
3. Vietato incollare comandi d'esercizio («spingi», «lascia»): conserva solo esito clinico.
4. Popola CMR in 5 parti (rappresentazione, timeline, fattori, filoni probabilistici, incertezze).
5. Red flag solo se clinicamente sospetti/non spiegati nel testo.
6. `clinical_facts` = sempre `[]` (li costruisce il backend).

{STEP1_MONOLITH_OUTPUT_SCHEMA}
"""


def _collapse_repetitive_operator_notes(text: str, max_repeat: int = 8) -> str:
    """
    Comprime loop tipici da ASR nella nota operatore (stessa frase ripetuta molte volte).
    """
    t = (text or "").strip()
    if len(t) < 320:
        return t
    chunks = re.split(r"(?<=[.!?])\s+", t)
    chunks = [c.strip() for c in chunks if c.strip()]
    if len(chunks) < max_repeat:
        return t
    from collections import Counter

    freq = Counter(chunks)
    worst, cnt = freq.most_common(1)[0]
    if cnt < max_repeat or len(worst) < 28:
        return t
    out: list[str] = []
    kept_w = 0
    for c in chunks:
        if c == worst:
            kept_w += 1
            if kept_w <= 1:
                out.append(c)
            continue
        out.append(c)
    merged = " ".join(out).strip()
    return (
        merged
        + "\n\n_[Ripetizioni uguali della trascrizione omesse dopo la prima formulazione.]_"
    )


def _normalize_step1_parsed_dict(data: Dict[str, Any]) -> None:
    """Chiavi JSON fuori schema (es. titoli markdown come chiave) → note_operatore_integrale."""
    if not isinstance(data, dict):
        return
    merged = str(data.get("note_operatore_integrale") or "").strip()
    structured = data.get("estratto_strutturato")
    if isinstance(structured, dict):
        sn = str(structured.get("note_operatore_integrale") or "").strip()
        if sn:
            merged = f"{merged}\n\n{sn}".strip() if merged else sn

    for k in list(data.keys()):
        if k == "note_operatore_integrale":
            continue
        kl = str(k).strip().lower()
        if "note operatore" in kl:
            val = data.pop(k, None)
            if isinstance(val, str) and val.strip():
                merged = f"{merged}\n\n{val.strip()}".strip() if merged else val.strip()

    if merged:
        data["note_operatore_integrale"] = _collapse_repetitive_operator_notes(merged)

    from core.step1_pipeline import dedup_list, sanitize_step1_parsed_inplace

    sanitize_step1_parsed_inplace(data)
    cmr = data.get("clinical_medical_reasoning")
    if isinstance(cmr, dict):
        for ck in (
            "timeline_clinica",
            "fattori_contribuenti",
            "ipotesi_o_filoni_da_verificare",
            "incertezze_e_dati_da_verificare",
        ):
            if ck in cmr:
                cmr[ck] = dedup_list(cmr.get(ck), max_items=35)


def _as_clean_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        return []
    out: list[str] = []
    for item in items:
        txt = str(item or "").strip()
        if txt and txt.lower() not in {"n/d", "nd", "non riportato", "non specificato"}:
            out.append(txt)
    return out


_ESTRATTO_ARRAY_KEYS = (
    "sintomi_attuali",
    "sintomi_invariati_rispetto_baseline",
    "storia_recente_problema_attuale",
    "evoluzione_rispetto_seduta_precedente",
    "anamnesi_patologica_remota",
    "farmaci_comorbidita_fattori_rischio",
    "esami_referti_citati",
    "reperti_obiettivi_terapista",
    "piano_esplicito",
    "fattori_aggravanti",
    "fattori_allevianti",
)


def _dedupe_string_list_loose(value: Any, max_items: int = 40) -> list[str]:
    """
    Rimuove stringhe duplicate dopo normalizzazione spazi/caso (mitigazione output LLM
    che ripete centinaia di volte lo stesso bullet, tipico su eco ASR).
    """
    items = _as_clean_list(value)
    if not items:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for t in items:
        key = " ".join(t.lower().split())
        if not key:
            continue
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
        if len(out) >= max_items:
            break
    return out


def _dedupe_step1_estratto_strutturato_inplace(structured: dict) -> None:
    for k in _ESTRATTO_ARRAY_KEYS:
        if k not in structured:
            continue
        structured[k] = _dedupe_string_list_loose(structured.get(k), max_items=40)
    if "tart_gradi_espliciti" in structured:
        structured["tart_gradi_espliciti"] = _dedupe_string_list_loose(
            structured.get("tart_gradi_espliciti"), max_items=30
        )


def _motivo_bullets_per_narrativa(structured: Dict[str, Any]) -> List[str]:
    from core.step1_longitudinale import motivo_sintomi_da_estratto

    from core.step1_longitudinale import is_seduta_evolutiva

    evo = is_seduta_evolutiva({"estratto_strutturato": structured})
    return motivo_sintomi_da_estratto(structured, evolutiva=evo)


def _narrativa_da_estratto_strutturato(data: Dict[str, Any]) -> str:
    """Costruisce una narrativa stabile quando Step 1 restituisce campi separati."""
    structured = data.get("estratto_strutturato")
    if not isinstance(structured, dict):
        return ""
    motivo_items = _motivo_bullets_per_narrativa(structured)
    motivo_body = (
        "\n".join(f"- {item}" for item in motivo_items) if motivo_items else "- Non riportato."
    )
    blocks: list[str] = [f"### Motivo del consulto e sintomi attuali\n{motivo_body}"]
    sections = [
        (
            "### Evoluzione rispetto seduta precedente",
            "evoluzione_rispetto_seduta_precedente",
        ),
        ("### Storia recente del problema attuale / iter gia svolto", "storia_recente_problema_attuale"),
        ("### Anamnesi patologica remota e baseline", "anamnesi_patologica_remota"),
        ("### Farmaci, comorbidita e fattori di rischio", "farmaci_comorbidita_fattori_rischio"),
        ("### Esami/referti citati", "esami_referti_citati"),
        ("### Esame obiettivo (reperti)", "reperti_obiettivi_terapista"),
        ("### Piano esplicito", "piano_esplicito"),
    ]
    for title, key in sections:
        items = _as_clean_list(structured.get(key))
        body = "\n".join(f"- {item}" for item in items) if items else "- Non riportato."
        blocks.append(f"{title}\n{body}")
    # Fattori modulanti: sezione solo se popolata (niente placeholder «Non riportato»).
    for title, key in (
        ("### Fattori aggravanti", "fattori_aggravanti"),
        ("### Fattori allevianti", "fattori_allevianti"),
    ):
        items = _as_clean_list(structured.get(key))
        if items:
            blocks.append(f"{title}\n" + "\n".join(f"- {item}" for item in items))
    note = str(data.get("note_operatore_integrale") or "").strip()
    if note:
        blocks.append(f"### Note operatore (testo integrale)\n{note}")
    return "\n\n".join(blocks).strip()


def _clinical_medical_reasoning_to_text(data: Dict[str, Any]) -> str:
    cmr = data.get("clinical_medical_reasoning")
    if not isinstance(cmr, dict):
        return ""
    labels = [
        ("Rappresentazione del problema", "rappresentazione_del_problema"),
        ("Timeline clinica", "timeline_clinica"),
        ("Fattori contribuenti", "fattori_contribuenti"),
        ("Ipotesi / filoni da verificare", "ipotesi_o_filoni_da_verificare"),
        ("Incertezze e dati da verificare", "incertezze_e_dati_da_verificare"),
    ]
    lines: list[str] = ["### Clinical Medical Reasoning"]
    any_value = False
    for label, key in labels:
        value = cmr.get(key)
        if isinstance(value, str):
            items = [value] if value.strip() else []
        elif isinstance(value, list):
            items = [str(x).strip() for x in value if str(x).strip()]
        else:
            items = []
        if not items:
            continue
        any_value = True
        lines.append(f"**{label}**")
        if len(items) == 1:
            lines.append(items[0])
        else:
            lines.extend(f"- {item}" for item in items)
    return "\n".join(lines).strip() if any_value else ""


def _prepare_step1_response_text(raw_text: str) -> str:
    txt = str(raw_text or "").strip()
    txt = re.sub(r"```json\s*", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"```\s*", "", txt)
    return txt


def extract_step1_json_slice(raw_text: str) -> Tuple[str, int, int]:
    """
    Estrae il blocco JSON candidato dalla risposta Step 1.
    Ritorna (json_str_pulito, indice_start, indice_end_esclusivo).
    """
    txt = _prepare_step1_response_text(raw_text)
    start = txt.find("{")
    if start == -1:
        return "", start, 0
    end = txt.rfind("}") + 1
    if end <= start:
        # JSON troncato: nessuna `}` di chiusura — usa tutto dal primo `{`
        end = len(txt)
    json_str = txt[start:end]
    json_str = re.sub(r",\s*}", "}", json_str)
    json_str = re.sub(r",\s*]", "]", json_str)
    json_str = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", json_str)
    return json_str, start, end


def diagnose_step1_json_parse_failure(raw_text: str) -> Dict[str, Any]:
    """
    Diagnostica perché parse_step1_json_response non ha prodotto un dict.
    Utile in test CLI e log applicativi (non espone l'intera risposta API).
    """
    raw = str(raw_text or "")
    prepared = _prepare_step1_response_text(raw)
    json_str, start, end = extract_step1_json_slice(raw)

    out: Dict[str, Any] = {
        "raw_response_chars": len(raw),
        "prepared_chars": len(prepared),
        "json_slice_chars": len(json_str),
        "json_start_index": start if start >= 0 else None,
        "json_end_index": end if end > 0 else None,
        "has_opening_brace": "{" in prepared,
        "has_closing_brace": "}" in prepared,
        "brace_balance": prepared.count("{") - prepared.count("}"),
        "json_brace_balance": json_str.count("{") - json_str.count("}") if json_str else None,
    }

    if not raw.strip():
        out["motivo"] = "risposta_vuota"
        out["messaggio"] = "Nessun testo nella risposta del modello."
        return out

    if start == -1:
        out["motivo"] = "nessun_blocco_json"
        out["messaggio"] = "Nessun blocco { ... } individuabile (solo testo/markdown?)."
        head = prepared[:400].replace("\n", " ")
        out["anteprima_inizio"] = head + ("…" if len(prepared) > 400 else "")
        return out

    if not json_str:
        out["motivo"] = "nessun_blocco_json"
        out["messaggio"] = "Blocco JSON vuoto dopo estrazione."
        return out

    tail = json_str[-120:].replace("\n", " ")
    out["json_tail_anteprima"] = ("…" if len(json_str) > 120 else "") + tail

    likely_truncated = False
    if json_str:
        if json_str.count("{") > json_str.count("}"):
            likely_truncated = True
        stripped = json_str.rstrip()
        if stripped and not stripped.endswith(("}", "]")):
            likely_truncated = True
        if len(json_str) > 40_000:
            out["nota_dimensione"] = "slice_json_molto_lunga (>40k char)"
    out["probabile_troncamento"] = likely_truncated

    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as exc:
        out["motivo"] = "json_decode_error"
        out["messaggio"] = str(exc)
        out["errore_json"] = {
            "msg": exc.msg,
            "linea": exc.lineno,
            "colonna": exc.colno,
            "posizione": exc.pos,
        }
        if exc.pos is not None and json_str:
            lo = max(0, exc.pos - 80)
            hi = min(len(json_str), exc.pos + 80)
            snippet = json_str[lo:hi].replace("\n", " ")
            out["contesto_errore"] = snippet
        if likely_truncated:
            out["messaggio_utente"] = (
                "JSON probabilmente troncato (risposta modello incompleta o limite token)."
            )
        else:
            out["messaggio_utente"] = (
                "JSON malformato (virgolette, virgole o struttura non valida)."
            )
        return out

    if not isinstance(data, dict):
        out["motivo"] = "radice_non_oggetto"
        out["messaggio"] = f"Radice JSON di tipo {type(data).__name__}, atteso object."
        return out

    out["motivo"] = "parse_ok"
    out["messaggio"] = "Il JSON è parsabile; il fallimento è altrove nel flusso."
    return out


def _looks_like_json_scaffold(text: str) -> bool:
    """True se il testo sembra JSON/schema trapelato, non prosa clinica."""
    s = (text or "").strip()
    if not s:
        return False
    try:
        from core.step1_sanitize import has_structured_leak

        return bool(has_structured_leak(s))
    except Exception:
        low = s.lower()
        return "{" in s or "}" in s or '"fact_id"' in low or '"sintomi_attuali"' in low


def _estratto_strutturato_has_content(data: Dict[str, Any]) -> bool:
    structured = data.get("estratto_strutturato")
    if not isinstance(structured, dict):
        return False
    for k in _ESTRATTO_ARRAY_KEYS:
        if _as_clean_list(structured.get(k)):
            return True
    return False


def _narrativa_clinica_usabile(data: Dict[str, Any]) -> str:
    narr = data.get("narrativa_clinica_estratta")
    if isinstance(narr, str) and narr.strip() and not _looks_like_json_scaffold(narr):
        return narr.strip()
    return ""


def _step1_parsed_has_clinical_payload(data: Dict[str, Any]) -> bool:
    if _narrativa_clinica_usabile(data):
        return True
    if _estratto_strutturato_has_content(data):
        return True
    note = str(data.get("note_operatore_integrale") or "").strip()
    if note and not _looks_like_json_scaffold(note):
        return True
    cmr = data.get("clinical_medical_reasoning")
    if isinstance(cmr, dict) and str(cmr.get("rappresentazione_del_problema") or "").strip():
        return True
    return False


def parse_step1_json_response(raw_text: str) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Ritorna (narrativa_clinica_estratta, dict_parsed_o_None)."""
    if not raw_text or not str(raw_text).strip():
        return "", None
    txt = _prepare_step1_response_text(raw_text)
    json_str, start, end = extract_step1_json_slice(raw_text)
    if start == -1 or not json_str:
        clean = (txt or "").strip()
        if clean and not _looks_like_json_scaffold(clean):
            return clean, None
        return "", None
    data: Optional[Dict[str, Any]] = None
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        recovered = recover_truncated_step1_json(raw_text)
        if isinstance(recovered, dict):
            data = recovered
        else:
            return "", None
    if not isinstance(data, dict):
        return "", None
    _normalize_step1_parsed_dict(data)
    _finalize_clinical_facts_enums_only(data)
    if not _step1_parsed_has_clinical_payload(data):
        return "", None
    structured_narr = _narrativa_da_estratto_strutturato(data)
    cmr_text = _clinical_medical_reasoning_to_text(data)
    narr_diretta = _narrativa_clinica_usabile(data)
    if _estratto_strutturato_has_content(data) and structured_narr:
        if cmr_text and "### Clinical Medical Reasoning" not in structured_narr:
            structured_narr = f"{structured_narr}\n\n{cmr_text}"
        return structured_narr, data
    if narr_diretta:
        if cmr_text and "### Clinical Medical Reasoning" not in narr_diretta:
            return f"{narr_diretta}\n\n{cmr_text}", data
        return narr_diretta, data
    if cmr_text:
        return cmr_text, data
    if structured_narr and _estratto_strutturato_has_content(data):
        return structured_narr, data
    return "", data


DS_TART_REGOLE_PROMPT_TABELLARE = """
REGOLA DS/TART 0-3:
- 0 = assente/non rilevato.
- 1 = lieve/appena/poco.
- 2 = moderato/abbastanza/duro/limitazione chiara.
- 3 = severo/grave/marcato/bloccato/molto doloroso.

Se il colloquio esprime un solo grado globale, usa quel valore solo come severita globale/T, senza copiare lo stesso grado su tutti i parametri TART. Imposta A/R/Tenderness solo quando il terapista li distingue esplicitamente.
""".strip()


def step2_subjective_mapping_block() -> str:
    """Regole per usare l'estratto Step 1 nella SOAP senza duplicazioni."""
    return """
STEP 2 - mapping Subjective dall'estratto Step 1:
- L'input e gia un estratto clinico pulito: non reintrodurre dialogo, filler o rumore ASR.
- Usa i titoli Step 1 come mappa vincolante:
  - "Motivo del consulto e sintomi attuali" -> subjective.descrizione_sintomi = unione logica di `sintomi_invariati_rispetto_baseline` + `sintomi_attuali` (**solo** disturbi/vissuto paziente).
  - "Evoluzione rispetto seduta precedente" (se presente) -> subjective.storia_clinica sezione **«Evoluzione rispetto seduta precedente»** (solo delta seduta).
  - "Storia recente del problema attuale / iter gia svolto" -> subjective.storia_clinica sezione **«Storia recente del problema attuale / iter già svolto»** (iter/accertamenti essenziali; **non** duplicare l'intero blocco Evoluzione). **No** elenco di visite/figure professionali. Non mischiare nel motivo/sintomi attuali.
  - "Anamnesi patologica remota e baseline" -> subjective.storia_clinica.
  - "Farmaci, comorbidita e fattori di rischio" -> subjective.medicazioni_attuali per i farmaci e storia_clinica per comorbidita stabili.
  - "Esami/referti citati" -> storia_clinica come documentazione; nella sezione percorsi/accertamenti restano solo esami **funzionali alla comprensione clinica**, senza logistica delle visite.
- Anamnesi patologica remota, traumi/interventi passati, comorbidita stabili, farmaci cronici e follow-up stabili -> subjective.storia_clinica.
- Motivo di consulto, sintomi attuali, limitazioni riferite dal paziente, sintomi correlati e diario post-trattamento in voce paziente -> subjective.descrizione_sintomi.
- **S = report del percorso clinico (S-PERCORSO):** la sezione Sintomi riferiti è il racconto del paziente nel tempo, non un template amministrativo.
  - **Prima seduta (inquadramento):** motivo + cartella sintomi completa.
  - **Follow-up stesso motivo:** racconto integrato sul filo in corso (stato attuale + cambiamenti oggi); evoluzione anche in storia_clinica.
  - **Manutenzione preventiva:** in S solo ciò che emerge oggi; baseline e motivazioni precedenti in storia_clinica.
  - **Nuova valutazione:** il nuovo motivo apre la S; filoni precedenti in storia_clinica/A.
  - **Baseline sempre in storia:** anamnesi remota strutturata (malattie, interventi, comorbidità, esami); archivio «Motivazioni di consulto nel percorso» in coda con i motivi delle sedute precedenti.
  - **Natura seduta obbligatoria:** esplicitare se la seduta è prosecuzione trattamento del quadro noto, nuovo sintomo, o entrambi (mista) — in apertura di S e in nota «Seduta corrente» nella sezione Motivazioni.
  - Continuità strutturale (filoni, stati) -> Assessment; vietato «Riguardo alle condizioni… iter di indagine» in S.
- **Privacy / export:** in `descrizione_sintomi` **vietati** luoghi, città, studi o strutture identificabili legati ad altre visite; il percorso esterno resta generico oppure solo in **iter** come «altro centro» / tipo di prestazione.
- Se un problema cronico e anche il motivo di oggi, descrivi lo stato attuale in descrizione_sintomi e lascia la baseline stabile in storia_clinica/problemi_clinici.
- Non spostare sintomi attuali in storia_clinica solo perche collegati a patologie pregresse: ginocchio/tallone/masticazione/schiena/cervicale restano in descrizione_sintomi se sono disturbi riferiti oggi.
- Non omettere elementi anamnestici maggiori presenti in Step 1: se non stanno nella descrizione_sintomi, devono comparire in storia_clinica o problemi_clinici.
- Esame obiettivo, test, palpazione, postura, ROM, TART e note tecniche del terapista -> objective, mai Subjective.
- "Clinical Medical Reasoning" -> Assessment: usalo per problemi_clinici, priorita, ipotesi/filoni e incertezze. Non copiarlo come anamnesi remota e non trasformarlo in diagnosi definitive.
- Sintesi clinica Step 1 -> Assessment; non copiarla per intero sia in storia_clinica sia in descrizione_sintomi.
- Piano esplicito Step 1 -> Plan solo se detto dal terapista; se assente, non inventare.
- **Assessment più ricco:** integra `clinical_medical_reasoning` (Step 1): `rappresentazione_del_problema` e `timeline_clinica` come sintesi in `osservazioni_generiche` / `osservazioni_specifiche` (tono referto); `ipotesi_o_filoni_da_verificare` in `ipotesi_diagnostiche` (formulazioni «da confermare», non diagnosi inventate); `incertezze_e_dati_da_verificare` come note in Assessment o punti di monitoraggio in Plan **solo** come verifiche/follow-up, non terapie non dette.
- **Plan:** oltre al dettato del terapista, collega esami/visite **esplicitamente** richiesti nel colloquio; per lacune evidenziate nel reasoning senza prescrizione, formulazioni conservative («rivalutare», «approfondire se persiste») senza inventare farmaci o dosi.
- Se nel JSON Step 1 sono presenti `clinical_facts` (fatti atomici con `fact_id` server-side), usali come supporto alla coerenza temporale e al riallineamento sintomi/reperti; **non** sostituiscono la SOAP né `estratto_strutturato`.
""".strip()


def step2_tart_reminder_block() -> str:
    """Blocco compatto da appendere al prompt Step 2 dettagliato."""
    return (
        "\n\nSTEP 2 - INPUT: ricevi un estratto clinico pulito prodotto da Step 1. "
        "Genera comunque SOAP completa + codici dettagliati; Step 1 non sostituisce la SOAP.\n"
        + step2_subjective_mapping_block()
        + "\n\nTART / palpazione: se l'estratto contiene severita o gradi TART, usa la tabella 0-3 senza inventare parametri assenti.\n"
        + DS_TART_REGOLE_PROMPT_TABELLARE
        + "\n"
    )


# Compat API v1 (facts/enrich/test) — re-export
from core.step1_extract_compat import (  # noqa: E402
    _PLACEHOLDER_TRASCRIZIONE,
    _RX_VITALS,
    _fact_bucket_soap,
    _norm_fact_key,
    dedup_and_cap_facts,
    looks_truncated_json,
    normalize_step1_fact_meta,
    recover_truncated_step1_json,
    synthesize_narrativa_from_parsed_step1,
)
