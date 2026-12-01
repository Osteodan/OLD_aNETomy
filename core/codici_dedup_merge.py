# -*- coding: utf-8 -*-
"""
De-duplicazione codici nella **stessa analisi**.

Regola generale (una voce per concetto clinico per seduta)
---------------------------------------------------------
Due righe si **uniscono** se condividono almeno una **chiave di equivalenza**
(``chiavi_unificazione``), anche se provengono da fonti diverse:

  - baseline da storia / master / Core Anamnesi
  - codifica Gemini / sintomi_anamnesi
  - ICD o ICF già assegnato

Ordine di unificazione (passate in ``deduplica_codici_sessione_completa``):

  1. stesso stem ICD/ICF/OSIICS
  2. chiave testuale normalizzata (condizione/descrizione)
  3. concetto clinico PAT + regole baseline (union-find su alias)

Restano **distinte** le voci con regole baseline granulari (trauma distinto,
interventi spalla sx/dx, farmaci cronici separati): chiave ``rule:{nome_regola}``.

Non sostituisce la cache paziente longitudinale (``codici_cache_paziente``).
"""
from __future__ import annotations

from typing import Any, Dict, FrozenSet, List, Optional, Set

from core.codici_stem import normalizza_stem_codice_clinico


def _tipo_rank(t: Optional[str]) -> int:
    x = (t or "").strip().lower()
    if x == "attuale":
        return 2
    if x == "pregresso":
        return 1
    return 0


def _merge_due_righe(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Preferisci voce «più forte» (attuale > pregresso), testo condizione più lungo."""
    ra, rb = _tipo_rank(a.get("tipo")), _tipo_rank(b.get("tipo"))
    primary, secondary = (a, b) if ra >= rb else (b, a)
    out = dict(primary)
    ca = str(primary.get("condizione") or "")
    cs = str(secondary.get("condizione") or "")
    if len(cs) > len(ca) and cs.strip():
        out["condizione"] = cs
    mot_a = str(primary.get("motivazione") or "")
    mot_s = str(secondary.get("motivazione") or "")
    if len(mot_s) > len(mot_a) and mot_s.strip():
        out["motivazione"] = mot_s
    # Ruoli temporali coerenti: se una sola era attuale, mantieni attuale
    if ra != rb:
        out["tipo"] = primary.get("tipo") if ra >= rb else secondary.get("tipo")
    out.pop("correzione_problema_n_auto", None)
    return out


def deduplica_codici_stesso_stem_sessione(codici: Any) -> Any:
    """Unisce righe con stesso stem codice nella lista corrente."""
    if not isinstance(codici, list) or len(codici) < 2:
        return codici
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    order: List[str] = []
    loose: List[Dict[str, Any]] = []
    _ORIGINI_DS = frozenset(
        {"accorpato_nodo_regione", "disfunzione_somatica", "ds_strutturata"}
    )
    for row in codici:
        if not isinstance(row, dict):
            continue
        st = normalizza_stem_codice_clinico(row)
        if not st or st.startswith("TXT:"):
            loose.append(row)
            continue
        # Stesso codice ICF (es. b710) su distretti O diversi → non unire.
        dist = str(row.get("distretto_icf") or "").strip().lower()
        orig = str(row.get("origine_codifica") or "").strip().lower()
        if dist and (orig in _ORIGINI_DS or str(row.get("fonte_codifica") or "").lower() in (
            "icf_terapista",
            "esame_obiettivo",
        )):
            st = f"{st}|d:{dist}"
        if st not in buckets:
            order.append(st)
            buckets[st] = []
        buckets[st].append(row)
    out: List[Dict[str, Any]] = []
    for st in order:
        grp = buckets[st]
        if len(grp) == 1:
            out.append(grp[0])
            continue
        merged = grp[0]
        for other in grp[1:]:
            merged = _merge_due_righe(merged, other)
        out.append(merged)
    out.extend(loose)
    return out


def _deduplica_per_chiave_norm(codici: Any) -> Any:
    """Seconda passata: stessa chiave testuale normalizzata (condizione/motivazione)."""
    from core.codici_cache_paziente import _norm_chiave_codice

    if not isinstance(codici, list) or len(codici) < 2:
        return codici
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    order: List[str] = []
    loose: List[Dict[str, Any]] = []
    for row in codici:
        if not isinstance(row, dict):
            continue
        k = _norm_chiave_codice(row)
        if len(k) < 14:
            loose.append(row)
            continue
        if k not in buckets:
            order.append(k)
            buckets[k] = []
        buckets[k].append(row)
    out: List[Dict[str, Any]] = []
    for k in order:
        grp = buckets[k]
        if len(grp) == 1:
            out.append(grp[0])
            continue
        merged = grp[0]
        for other in grp[1:]:
            merged = _merge_due_righe(merged, other)
        out.append(merged)
    out.extend(loose)
    return out


def deduplica_codici_sessione_completa(codici: Any) -> Any:
    """Stem ufficiale + chiave testuale + concetto clinico (catalogo PAT)."""
    c1 = deduplica_codici_stesso_stem_sessione(codici)
    c2 = _deduplica_per_chiave_norm(c1)
    return deduplica_codici_per_concetto_clinico(c2)


# ---------------------------------------------------------------------------
# De-duplicazione per **concetto clinico** (catalogo PAT-P1/P2/P3)
# ---------------------------------------------------------------------------

_PATTERN_P2_GENERICI = frozenset(
    {
        "PAT-P2-FONTE-01",
        "PAT-P2-TEMP-01",
        "PAT-P2-ICD-Z-01",
        "PAT-P2-ICD-FA-01",
    }
)


def _pattern_group(pid: str) -> str:
    parts = pid.rsplit("-", 1)
    if len(parts) == 2 and parts[1].isdigit():
        return parts[0]
    return pid


def _pattern_p2_primario(matches: list) -> Any:
    from core.codici_pattern_clinici_catalog import ClinPattern

    specific = [p for p in matches if p.pid not in _PATTERN_P2_GENERICI]
    if not specific:
        specific = list(matches)
    with_icd = [p for p in specific if p.icd_stems]
    pool: list = with_icd or specific
    # Preferisci pattern più specifico (es. FR-03 scafoide vs FR-01 frattura generica)
    return sorted(pool, key=lambda p: (p.pid.count("-"), p.pid))[-1]


_CATEGORIE_CHIAVE_PID_COMPLETO = frozenset(
    {
        "frattura_storica",
        "trauma_cranico_storico",
        "intervento_chirurgico",
        "protesi_dispositivo",
        "tendinopatia_storica",
        "patologia_piede_cronica",
    }
)

# Regole baseline: una voce per nome (non unire spalla sx con dx, fratture diverse, ecc.)
_BASELINE_REGOLE_DISTINTE = frozenset(
    {
        "frattura_omero",
        "frattura_scafoide_polso",
        "distacco_epifisario_radio",
        "trauma_craniofacciale",
        "frattura_naso",
        "ematoma_intradurale_extradurale",
        "intervento_spalla_sinistra",
        "intervento_spalla_destra",
        "epicondilite_gomito",
        "interventi_addominali",
        "terapia_cardioaspirina",
        "terapia_dimagrante",
    }
)

# Regole baseline comorbidità/protesi: unificabili con ICD/Gemini via gruppo PAT
_BASELINE_REGOLA_A_GRUPPO_PAT: Dict[str, str] = {
    "diabete": "PAT-P2-DM",
    "ipertensione": "PAT-P2-HTN",
    "ipercolesterolemia": "PAT-P2-CHOL",
    "aritmia": "PAT-P2-ARR",
    "psa": "PAT-P2-PSA",
    "calcificazioni_coronarie": "PAT-P2-COR",
    "coxartrosi": "PAT-P2-ART",
    "protesi_anca_bilaterale": "PAT-P2-PRO",
    "protesi_anca_sinistra": "PAT-P2-PRO",
    "protesi_anca_destra": "PAT-P2-PRO",
}


def _baseline_rule_name_da_codice(codice: dict) -> str:
    brn = str(codice.get("baseline_rule_name") or "").strip()
    if brn:
        return brn
    try:
        from core.codici_anamnesi_baseline import _regola_per_codice_baseline

        rule = _regola_per_codice_baseline(codice)
        if rule:
            return str(rule.get("name") or "").strip()
    except Exception:
        pass
    return ""


def _chiavi_da_baseline_rule(rname: str) -> Set[str]:
    keys: Set[str] = set()
    if not rname:
        return keys
    if rname.startswith("intervento_libero:"):
        keys.add(f"rule:{rname}")
        return keys
    keys.add(f"rule:{rname}")
    if rname in _BASELINE_REGOLE_DISTINTE:
        return keys
    grp = _BASELINE_REGOLA_A_GRUPPO_PAT.get(rname)
    if grp:
        keys.add(f"p2:{grp}")
    return keys


def _codice_per_match_pat(codice: dict) -> dict:
    """Per righe baseline, evita che la citazione lunga da S confonda il concetto PAT."""
    if not isinstance(codice, dict):
        return codice
    brn = str(codice.get("baseline_rule_name") or "").strip()
    if not brn or brn.startswith("intervento_libero:"):
        return codice
    slim = dict(codice)
    slim.pop("motivazione", None)
    slim.pop("citazione_colloquio", None)
    return slim


def chiave_concetto_clinico(codice: dict) -> Optional[str]:
    """
    Chiave primaria per concetto nosologico (catalogo PAT / regola baseline).
    Per deduplicazione robusta preferire ``chiavi_unificazione`` (alias multipli).
    """
    if not isinstance(codice, dict):
        return None

    brn = _baseline_rule_name_da_codice(codice)
    if brn.startswith("intervento_libero:"):
        return f"rule:{brn}"
    if brn in _BASELINE_REGOLE_DISTINTE:
        return f"rule:{brn}"

    from core.codici_pattern_clinici_catalog import codici_match_blocco

    pat_row = _codice_per_match_pat(codice)

    if codici_match_blocco(pat_row, "escluso_p2"):
        p = codici_match_blocco(pat_row, "escluso_p2")[0]
        return f"ex:{_pattern_group(p.pid)}"

    p2 = codici_match_blocco(pat_row, "p2")
    if p2:
        specific = [p for p in p2 if p.pid not in _PATTERN_P2_GENERICI]
        pool = specific or list(p2)
        if pool and all(p.pid in _PATTERN_P2_GENERICI for p in pool):
            grp = _BASELINE_REGOLA_A_GRUPPO_PAT.get(brn)
            if grp:
                return f"p2:{grp}"
            if brn:
                return f"rule:{brn}"
            from core.codici_cache_paziente import _norm_chiave_codice

            nk = _norm_chiave_codice(pat_row)
            if len(nk) >= 10:
                return f"p2txt:{nk[:100]}"
            return None
        p = _pattern_p2_primario(pool)
        if p.categoria in _CATEGORIE_CHIAVE_PID_COMPLETO:
            return f"p2:{p.pid}"
        return f"p2:{_pattern_group(p.pid)}"

    p3 = codici_match_blocco(pat_row, "p3")
    if p3:
        dist = str(
            codice.get("distretto_icf")
            or codice.get("regione_anatomica")
            or ""
        ).strip().lower()
        icf = str(codice.get("codice_icf") or codice.get("codice") or "").strip().lower()
        orig = str(codice.get("origine_codifica") or "").lower()
        if dist and orig in ("accorpato_nodo_regione", "disfunzione_somatica", "ds_strutturata"):
            return f"p3:ds:{dist}:{icf or 'b710'}"
        if dist:
            return f"p3:{dist}:{icf or 'icf'}"
        p = p3[0]
        return f"p3:{_pattern_group(p.pid)}"

    p1 = codici_match_blocco(pat_row, "p1")
    if p1:
        from core.codici_problema_n_geo import region_labels_da_testo

        dist = str(codice.get("regione_anatomica") or "").strip().lower()
        blob = " ".join(
            str(codice.get(k) or "")
            for k in (
                "condizione",
                "motivazione",
                "citazione_colloquio",
                "descrizione_codice",
                "descrizione",
            )
        )
        regs = region_labels_da_testo(blob)
        p = sorted(p1, key=lambda x: x.pid)[0]
        grp = _pattern_group(p.pid)
        if dist:
            return f"p1:{grp}:{dist}"
        if regs:
            reg_key = "+".join(sorted(regs))
            return f"p1:{grp}:{reg_key}"
        stem = normalizza_stem_codice_clinico(codice)
        if stem and not str(stem).startswith("TXT:"):
            return f"p1:{grp}:{stem}"
        pn = codice.get("problema_n")
        if pn is not None:
            return f"p1:{grp}:pn{pn}"
        return f"p1:{grp}"

    if brn:
        grp = _BASELINE_REGOLA_A_GRUPPO_PAT.get(brn)
        if grp:
            return f"p2:{grp}"
        return f"rule:{brn}"

    return None


def chiavi_unificazione(codice: dict) -> FrozenSet[str]:
    """
    Insieme di alias per la regola «un concetto = una voce».

    Due righe si fondono se l'intersezione degli alias è non vuota.
    """
    keys: Set[str] = set()
    if not isinstance(codice, dict):
        return frozenset()

    brn = _baseline_rule_name_da_codice(codice)
    keys.update(_chiavi_da_baseline_rule(brn))

    k = chiave_concetto_clinico(codice)
    if k:
        keys.add(k)
        if k.startswith("p2:PAT-P2-"):
            keys.add(f"p2:{_pattern_group(k.split(':', 1)[1])}")

    stem = normalizza_stem_codice_clinico(codice)
    if stem and not str(stem).startswith("TXT:"):
        dist = str(codice.get("distretto_icf") or "").strip().lower()
        orig = str(codice.get("origine_codifica") or "").strip().lower()
        # Stesso b710 su ATM vs ginocchio: non unificare via stem nudo.
        if dist and orig in (
            "accorpato_nodo_regione",
            "disfunzione_somatica",
            "ds_strutturata",
        ):
            keys.add(f"stem:{stem}|d:{dist}")
        else:
            keys.add(f"stem:{stem}")

    if not keys:
        from core.codici_cache_paziente import _norm_chiave_codice

        nk = _norm_chiave_codice(_codice_per_match_pat(codice))
        if len(nk) >= 12:
            keys.add(f"txt:{nk[:100]}")

    return frozenset(keys)


def concetto_clinico_gia_presente(codici: Any, candidato: dict) -> bool:
    """True se un codice equivalente (stesso concetto / alias) è già in lista."""
    if not isinstance(candidato, dict):
        return False
    k_new = chiavi_unificazione(candidato)
    if not k_new:
        return False
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        if chiavi_unificazione(c) & k_new:
            return True
    return False


def _qualita_riga_codice(c: Dict[str, Any]) -> int:
    score = 0
    stem = str(
        c.get("codice_icd11") or c.get("codice_icf") or c.get("codice") or ""
    ).strip().upper()
    if stem and stem not in ("N/D", "N/A", "—", "-"):
        score += 200
    fc = str(c.get("fonte_codifica") or "").lower()
    if fc == "sintomi_anamnesi":
        score += 80
    elif fc == "icf_paziente":
        score += 60
    elif fc == "icf_terapista":
        score += 55
    elif fc == "prima_seduta_anamnesi":
        score += 20
    elif fc == "baseline_master":
        score += 5
    if c.get("confermato_umano"):
        score += 100
    score += min(len(str(c.get("condizione") or "")), 100)
    return score


def _merge_concetto_clinico(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Unisce duplicati dello stesso concetto; preferisce ICD reale e fonte seduta."""
    qa, qb = _qualita_riga_codice(a), _qualita_riga_codice(b)
    primary, secondary = (a, b) if qa >= qb else (b, a)
    out = dict(primary)
    for field in ("condizione", "motivazione", "descrizione_codice", "descrizione"):
        pa = str(primary.get(field) or "")
        sb = str(secondary.get(field) or "")
        if len(sb) > len(pa) and sb.strip():
            out[field] = sb
    # Codice WHO: preferisci stem valido
    for field in ("codice_icd11", "codice_icf", "codice"):
        pv = str(primary.get(field) or "").strip().upper()
        sv = str(secondary.get(field) or "").strip().upper()
        if (not pv or pv in ("N/D", "N/A")) and sv and sv not in ("N/D", "N/A"):
            out[field] = secondary.get(field)
    if not str(out.get("baseline_rule_name") or "").strip():
        brn_s = str(secondary.get("baseline_rule_name") or "").strip()
        if brn_s:
            out["baseline_rule_name"] = brn_s
    if not str(out.get("baseline_tipologia") or "").strip():
        bt_s = str(secondary.get("baseline_tipologia") or "").strip()
        if bt_s:
            out["baseline_tipologia"] = bt_s
    key = chiave_concetto_clinico(out) or ""
    keys = chiavi_unificazione(out)
    if key.startswith("p2:") or key.startswith("rule:") or any(
        k.startswith("p2:") or k.startswith("rule:") for k in keys
    ):
        out["tipo"] = "pregresso"
        out["tipo_problema_suggested"] = "pregresso"
        out["ambito_ui"] = "p2_baseline"
    out.pop("correzione_problema_n_auto", None)
    return out


def deduplica_codici_per_concetto_clinico(codici: Any) -> Any:
    """
    Passata concetto: al più **una voce per concetto clinico** (union-find su alias).

    Unisce righe con alias sovrapposti (baseline + ICD + Gemini + master).
    """
    if not isinstance(codici, list) or len(codici) < 2:
        return codici

    rows: List[Dict[str, Any]] = [c for c in codici if isinstance(c, dict)]
    if len(rows) < 2:
        return codici

    n = len(rows)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    alias_sets = [chiavi_unificazione(r) for r in rows]
    key_to_idx: Dict[str, int] = {}
    for i, aliases in enumerate(alias_sets):
        if not aliases:
            continue
        peers: Set[int] = set()
        for key in aliases:
            if key in key_to_idx:
                peers.add(key_to_idx[key])
            key_to_idx[key] = i
        for j in peers:
            union(i, j)

    buckets: Dict[int, List[Dict[str, Any]]] = {}
    for i, row in enumerate(rows):
        buckets.setdefault(find(i), []).append(row)

    out: List[Any] = [c for c in codici if not isinstance(c, dict)]
    for grp in buckets.values():
        if len(grp) == 1:
            out.append(grp[0])
            continue
        merged = grp[0]
        for other in grp[1:]:
            merged = _merge_concetto_clinico(merged, other)
        out.append(merged)
    return out
