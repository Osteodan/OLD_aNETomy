# -*- coding: utf-8 -*-
"""Selezione **deterministica** dei codici a partire da S/O della SOAP.

Principio (vedi richiesta utente): il **codice non lo sceglie l'LLM**. Si estraggono i
*concetti clinici* da S (problemi/diagnosi) e O (disfunzioni somatiche) e il **codice**
viene risolto dall'**autorità**:

  - ICF (asse funzionale)  → regole deterministiche da O/DS (modulo ds/codici).
  - ICD-11 (standard)      → tabella locale MMS (offline) → fallback API WHO.
  - OSICS (sportiva)       → tabella locale OSIICS (offline).

L'LLM, se usato a monte, serve solo a normalizzare il *termine clinico* (anche in EN) e il
*distretto*; qui non si generano stringhe-codice arbitrarie.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# Mappa IT→EN (estendibile) verso i termini che la tabella MMS locale indicizza bene.
# Le voci puntano a descrizioni realmente presenti nell'export MMS (es. ME84.2 Low back pain).
_IT_EN_CLINICA: Dict[str, str] = {
    "lombalgia": "low back pain",
    "lombosacrale": "low back pain",
    "mal di schiena": "low back pain",
    "dolore lombare": "low back pain",
    "low back pain": "low back pain",
    "sciatica": "sciatica",
    "sciatalgia": "sciatica",
    "lombosciatalgia": "sciatica",
    "radicolopatia": "radiculopathy",
    "radicolopatica": "radiculopathy",
    "ernia discale": "intervertebral disc",
    "ernia del disco": "intervertebral disc",
    "ernia discale lombare": "intervertebral disc",
    "protrusione discale": "intervertebral disc",
    "protrusione": "intervertebral disc",
    "discopatia": "intervertebral disc degeneration",
    "degenerazione discale": "intervertebral disc degeneration",
    "stenosi spinale": "spinal stenosis",
    "stenosi vertebrale": "spinal stenosis",
    "stenosi del canale": "spinal stenosis",
    "rigidita articolare": "stiffness of joint",
    "rigidita": "stiffness of joint",
    "coccigodinia": "coccyx",
    "coccige": "coccyx",
    "colpo di frusta": "whiplash",
    # Cervicalgia: nessun codice "neck pain/cervicalgia" pulito nell'export MMS locale
    # (i match locali sono fuorvianti). Usiamo un termine che manca in locale → fallback WHO
    # (ME84.0) oppure nessun codice, evitando una codifica errata.
    "cervicalgia": "cervical pain",
    "cervicale": "cervical pain",
    "cervicobrachialgia": "cervical pain",
    # --- Rachide ---
    "dorsalgia": "thoracic spine pain",
    "dolore dorsale": "thoracic spine pain",
    "dolore toracico vertebrale": "thoracic spine pain",
    # --- Dolore articolare aspecifico (ginocchio/anca/spalla/generico) ---
    "dolore articolare": "pain in joint",
    "artralgia": "pain in joint",
    "gonalgia": "pain in joint",
    "dolore al ginocchio": "pain in joint",
    "coxalgia": "pain in joint",
    "dolore all'anca": "pain in joint",
    "limitazione/dolore anca": "pain in joint",
    "limitazione dolore anca": "pain in joint",
    "dolore anca": "pain in joint",
    "omalgia": "pain in joint",
    "dolore alla spalla": "pain in joint",
    "dolore all'arto": "pain in limb",
    # --- Baseline APR (IT etichette ripopola / griglia) ---
    "ipertensione arteriosa": "hypertension",
    "ipertensione": "hypertension",
    "ipercolesterolemia": "hypercholesterolaemia",
    "diabete mellito": "diabetes mellitus",
    "diabete": "diabetes mellitus",
    "coxartrosi": "osteoarthritis of hip",
    "osteoartrosi dell'anca": "osteoarthritis of hip",
    "osteoartrosi anca": "osteoarthritis of hip",
    "hip osteoarthritis": "osteoarthritis of hip",
    "artroplastica/intervento anca sinistra": "left hip arthroplasty",
    "artroplastica bilaterale d'anca": "bilateral hip arthroplasty",
    "terapia antiaggregante preventiva": "antiplatelet therapy",
    "frattura dell'omero sinistro": "fracture of left humerus",
    "frattura del naso": "nasal fracture",
    "ematoma intracranico": "intracranial hematoma",
    "trauma cranio-facciale / commozione": "craniofacial trauma",
    "trauma cranio-facciale": "craniofacial trauma",
    # --- Ginocchio (specifico) ---
    "lesione meniscale": "internal derangement of knee",
    "menisco": "internal derangement of knee",
    "condropatia": "chondromalacia",
    "condromalacia": "chondromalacia",
    "sindrome femoro-rotulea": "patellofemoral",
    "femoro-rotulea": "patellofemoral",
    "gonartrosi": "osteoarthritis of knee",
    # --- Piede/caviglia ---
    "fascite plantare": "plantar fasciitis",
    "metatarsalgia": "metatarsalgia",
    "tallonite": "calcaneal spur",
    "sperone calcaneare": "calcaneal spur",
    "alluce valgo": "hallux valgus",
    "alluce rigido": "hallux rigidus",
    "deficit estensione 1 raggio": "hallux rigidus",
    "deficit estensione/rigidita 1 raggio": "hallux rigidus",
    "1 raggio - alluce": "hallux rigidus",
    "primo raggio - alluce": "hallux rigidus",
    "rigidita 1 raggio": "hallux rigidus",
    # --- Spalla / tessuti molli / tendini ---
    "capsulite": "adhesive capsulitis",
    "capsulite adesiva": "adhesive capsulitis",
    "spalla congelata": "adhesive capsulitis",
    "cuffia dei rotatori": "rotator cuff",
    "sindrome della cuffia dei rotatori": "rotator cuff",
    "borsite": "bursitis",
    "tendinite": "tendinitis",
    "tendinopatia": "tendinitis",
    "tendinosi": "tendinitis",
    "tenosinovite": "tenosynovitis",
    "epicondilite": "lateral epicondylitis",
    "epicondilite laterale": "lateral epicondylitis",
    "epicondilite mediale": "medial epicondylitis",
    "epitrocleite": "medial epicondylitis",
    # --- Distorsioni / lesioni muscolari ---
    "distorsione": "sprain",
    "stiramento": "strain",
    "strappo muscolare": "muscle strain",
    # --- Nervi / intrappolamenti ---
    "tunnel carpale": "carpal tunnel",
    "sindrome del tunnel carpale": "carpal tunnel",
    "nevralgia del trigemino": "trigeminal neuralgia",
    "torcicollo": "torticollis",
    # --- Cefalee ---
    "cefalea": "headache",
    "cefalea tensiva": "tension-type headache",
    "mal di testa": "headache",
    "emicrania": "migraine",
    # --- Voce / fonazione (P1) ---
    "problema di voce/fonazione": "voice disorder",
    "problema di voce": "voice disorder",
    "voce/fonazione": "voice disorder",
    "voce fonazione": "voice disorder",
    "fonazione": "phonation disorder",
    "disfonia": "dysphonia",
    "afonia": "aphonia",
    # --- Vestibolare / vertigine ---
    "instabilità/sballo vestibolare": "vertigo",
    "instabilita/sballo vestibolare": "vertigo",
    "instabilità vestibolare": "vertigo",
    "instabilita vestibolare": "vertigo",
    "sballo vestibolare": "vertigo",
    "vertigine": "vertigo",
    "vertigini": "vertigo",
    "vestibolare": "vestibular disorder",
    # --- Incidenti / trauma da strada (APR) ---
    "incidente automobilistico": "motor vehicle accident",
    "incidente in macchina": "motor vehicle accident",
    "incidente stradale": "transport accident",
    "incidente auto": "motor vehicle accident",
}

# Codici/righe ICD escluse: TART/regione (non nosologiche).
_RX_NON_NOSOLOGICO = re.compile(r"(?i)\b(tart|disfunzione somatica|trigger\s*point|modulo)\b")

# --- Risoluzione distretto-dipendente -------------------------------------------------
# Alcuni termini IT sono ambigui sul distretto: la sola "capsulite" in tabella locale è
# `FB53.0 Adhesive capsulitis of shoulder`, quindi mapparla a "adhesive capsulitis"
# **senza** contesto la forza erroneamente alla spalla (es. capsulite del primo dito del
# piede → frozen shoulder). Si risolve l'EN in base al distretto rilevato nel contesto.
#
# SOAP 465: capsulite+piede era mappata a «metatarsalgia» → first-hit FB54.4. Vietato:
# stesso distretto ≠ stesso lemma (NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO).
_RX_DISTR_SPALLA = re.compile(
    r"(?i)\b(spalla|gleno[-\s]?omeral|scapolo[-\s]?omeral|cuffia dei rotatori|sovraspinato|sottospinato)\b"
)
_RX_DISTR_PIEDE = re.compile(
    r"(?i)\b(piede|avampiede|mesopiede|dito del piede|dita del piede|alluce|metatars|metatarsofalang|falang)\b"
)
# Keyword IT la cui mappatura EN dipende dal distretto (non inherentemente di un distretto).
_TERMINI_DISTRETTO_SENSIBILE = {"capsulite", "capsulite adesiva"}


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _resolve_en_distretto(it_kw: str, ctx: str) -> Optional[str]:
    """EN per la keyword, condizionato al distretto del contesto (None = non codificare)."""
    if it_kw in _TERMINI_DISTRETTO_SENSIBILE:
        if _RX_DISTR_SPALLA.search(ctx):
            return "adhesive capsulitis"
        if _RX_DISTR_PIEDE.search(ctx):
            # Nessun ICD locale fedele a «capsulite MTP/1° dito»: meglio N/D che
            # Metatarsalgia / hallux (lemma diverso, stesso distretto).
            return None
        return None  # distretto ignoto → meglio nessun codice che un codice errato (spalla)
    return _IT_EN_CLINICA.get(it_kw)


def _sensibile_non_risolto(termine_it: str, contesto: str = "") -> bool:
    """True se è presente un termine distretto-sensibile ma il distretto non è determinabile."""
    t = _norm(termine_it)
    ctx = _norm(f"{termine_it} {contesto}")
    if any(kw in t for kw in _TERMINI_DISTRETTO_SENSIBILE):
        return not (_RX_DISTR_SPALLA.search(ctx) or _RX_DISTR_PIEDE.search(ctx))
    return False


def _termini_ricerca(termine_it: str, contesto: str = "") -> List[str]:
    """Termini EN candidati per la ricerca in tabella, dal termine clinico IT.

    ``contesto`` (testo circostante, es. distretto) disambigua i termini distretto-sensibili.
    Non mappa «tensioni» → disorders of muscles; non deduce neuropatia da solo formicolio.
    """
    t = _norm(termine_it)
    ctx = _norm(f"{termine_it} {contesto}")
    out: List[str] = []
    # Sensazione di tensione (P1): non cercare patologie muscolari nonspecificate.
    if re.search(r"(?i)\btension", t) and not re.search(
        r"(?i)\b(dolor|pain|algia|myalgia|strain|disorder)\b", t + " " + ctx
    ):
        # Query sintomatologiche deboli → nessun hit MMS forzato a FB3Z
        out.append("sensation of muscle tension")
        return list(dict.fromkeys(out))
    # Formicolio senza menzione di nervo: solo sintomo
    if re.search(r"(?i)\b(formicol|tingling|parestes)", t) and not re.search(
        r"(?i)\b(nervo|nerve|neuropat|tunnel|ulnare|cubitale|mediano)\b", t + " " + ctx
    ):
        out.append("tingling")
        return list(dict.fromkeys(out))
    # match per keyword (più specifiche prima: ordina per lunghezza)
    sensibile_senza_en = False
    for it_kw in sorted(_IT_EN_CLINICA.keys(), key=len, reverse=True):
        if it_kw in t:
            en = _resolve_en_distretto(it_kw, ctx)
            if en:
                out.append(en)
            elif it_kw in _TERMINI_DISTRETTO_SENSIBILE:
                # Distretto noto ma nessun EN fedele (es. capsulite piede ≠ metatarsalgia)
                sensibile_senza_en = True
    if not out and sensibile_senza_en:
        # Query lemma primaria (per ricerca/dedup concetti); non Metatarsalgia.
        try:
            from core.codici_associazione_regole import query_oms_da_lemma_attestato

            q_lem = query_oms_da_lemma_attestato(ctx)
            if q_lem:
                return [q_lem]
        except Exception:
            pass
        return []
    # Alias EN → forma indicizzata meglio in MMS locale (ordine = priorità)
    _EN_ALIASES: Dict[str, Tuple[str, ...]] = {
        "hip osteoarthritis": ("osteoarthritis of hip",),
        "history of hip osteoarthritis": ("osteoarthritis of hip",),
        "hypertension": ("essential hypertension", "hypertension"),
        "ankle sprain": ("strain or sprain of ankle", "sprain of ankle"),
        "history of ankle sprain": ("strain or sprain of ankle", "sprain of ankle"),
        "cervical pain": ("cervical spine pain",),
        "shoulder trauma/contusion": (
            "contusion of shoulder or upper arm",
            "contusion of shoulder",
        ),
        "shoulder trauma contusion": (
            "contusion of shoulder or upper arm",
            "contusion of shoulder",
        ),
        "history of shoulder trauma/contusion": (
            "contusion of shoulder or upper arm",
            "contusion of shoulder",
        ),
        "radius/ulna fracture": ("fracture of forearm",),
        "radius ulna fracture": ("fracture of forearm",),
        "history of radius/ulna fracture": ("fracture of forearm",),
        # Intervento ≠ lesione/neuropatia attuale: non mappare a lesion of ulnar nerve.
        "ulnar nerve surgery": ("ulnar nerve",),
        "history of ulnar nerve surgery": ("ulnar nerve", "history of surgical procedure"),
        "dentofacial parafunctional disorder / bruxism (history)": (
            "bruxism",
            "sleep-related bruxism",
        ),
        "dentofacial parafunctional disorder bruxism": (
            "bruxism",
            "sleep-related bruxism",
        ),
    }
    if not out and len(t) >= 3 and not _sensibile_non_risolto(termine_it, contesto):
        out.append(t)
        # Varianti slash / History of → utili per alias e MMS token-search
        t_noslash = re.sub(r"[\/|]+", " ", t)
        t_noslash = re.sub(r"\s+", " ", t_noslash).strip()
        if t_noslash and t_noslash != t:
            out.append(t_noslash)
        t_hist = re.sub(r"^history of\s+", "", t_noslash or t, flags=re.I).strip()
        if t_hist and t_hist not in out:
            out.append(t_hist)
    final: List[str] = []
    for term in out:
        tl = term.lower()
        als = _EN_ALIASES.get(tl)
        if als:
            final.extend(als)
        else:
            final.append(term)
            for src, als2 in _EN_ALIASES.items():
                if src == tl or src in tl:
                    final.extend(als2)
    for src, als in _EN_ALIASES.items():
        if src in t:
            final.extend(als)
    return list(dict.fromkeys(final))


def _riga_codice(
    *,
    code: str,
    descrizione: str,
    fonte: str,
    termine_it: str,
    problema_n: Optional[int],
    tipo: str,
    vas: Any,
    candidati: Optional[List[dict]] = None,
) -> dict:
    return {
        "codice": code,
        "codice_icd11": code,
        "condizione": termine_it or descrizione,
        "descrizione_codice": descrizione,
        "tipo": tipo or "attuale",
        "fonte_codifica": fonte,
        "sezione_ui": "codici_soap",
        "problema_n": problema_n,
        "vas_condizione": vas if vas is not None else 5,
        "stato_rilevazione": "🤖 Automatica",
        "codice_candidati": candidati or [],
    }


def risolvi_codice_icd(
    termine_it: str,
    *,
    problema_n: Optional[int] = None,
    tipo: str = "attuale",
    vas: Any = None,
    usa_who: bool = False,
    api_key: Optional[str] = None,
    contesto: str = "",
) -> Optional[dict]:
    """Risolve un codice ICD-11 dal termine clinico: tabella locale → fallback WHO.

    ``contesto`` disambigua i termini distretto-sensibili (es. capsulite spalla vs piede).
    """
    from core.icd11_mms_local_lookup import get_icd11_mms_local_lookup

    L = get_icd11_mms_local_lookup()
    cond_blob = _norm(f"{termine_it} {contesto}")
    try:
        from core.codici_associazione_regole import (
            query_oms_da_lemma_attestato,
            valida_lemma_condizione_vs_codice,
        )
    except Exception:
        query_oms_da_lemma_attestato = None  # type: ignore
        valida_lemma_condizione_vs_codice = None  # type: ignore

    termini: List[str] = []
    if query_oms_da_lemma_attestato is not None:
        q_lem = query_oms_da_lemma_attestato(cond_blob) or ""
        if q_lem:
            termini.append(q_lem)
            q_no_side = re.sub(r"\b(right|left)\b", "", q_lem, flags=re.I)
            q_no_side = re.sub(r"\s+", " ", q_no_side).strip()
            if q_no_side and q_no_side not in termini:
                termini.append(q_no_side)
    for en in _termini_ricerca(termine_it, contesto):
        if en and en not in termini:
            termini.append(en)

    hits_accum: List[dict] = []
    lemma_ok_hits: List[dict] = []
    if L.is_available():
        for en in termini:
            hits = L.search(en, limit=5)
            hits = [h for h in hits if not _RX_NON_NOSOLOGICO.search(str(h.get("descrizione") or ""))]
            for h in hits:
                code = str(h.get("codice") or "").strip()
                desc = str(h.get("descrizione") or "").strip()
                if not code:
                    continue
                entry = {"codice": code, "descrizione": desc, "title": desc}
                # dedupe
                if not any(
                    str(x.get("codice") or "").upper() == code.upper() for x in hits_accum
                ):
                    hits_accum.append(entry)
                ok_lem = True
                if valida_lemma_condizione_vs_codice is not None:
                    ok_lem, _why = valida_lemma_condizione_vs_codice(
                        cond_blob, _norm(f"{code} {desc}")
                    )
                if ok_lem:
                    lemma_ok_hits.append(entry)

            # Short-circuit legacy: primo batch con esattamente 1 lemma-ok e agente non richiesto
            if lemma_ok_hits and len(lemma_ok_hits) == 1:
                try:
                    from core.codici_oms_selezione_agente import deve_invocare_agente_selezione

                    if not deve_invocare_agente_selezione(
                        n_candidati=len(hits_accum), n_lemma_ok=1
                    ):
                        h0 = lemma_ok_hits[0]
                        return _riga_codice(
                            code=str(h0.get("codice") or "").strip(),
                            descrizione=str(h0.get("descrizione") or "").strip(),
                            fonte="tabella_icd_locale",
                            termine_it=termine_it,
                            problema_n=problema_n,
                            tipo=tipo,
                            vas=vas,
                            candidati=hits_accum[:5],
                        )
                except Exception:
                    h0 = lemma_ok_hits[0]
                    return _riga_codice(
                        code=str(h0.get("codice") or "").strip(),
                        descrizione=str(h0.get("descrizione") or "").strip(),
                        fonte="tabella_icd_locale",
                        termine_it=termine_it,
                        problema_n=problema_n,
                        tipo=tipo,
                        vas=vas,
                        candidati=hits_accum[:5],
                    )

        # Micro-agente: ambiguità (>1 ok) o tutti i hit falliscono lemma
        try:
            from core.codici_oms_selezione_agente import (
                applica_scelta_agente_con_veto,
                deve_invocare_agente_selezione,
                scegli_codice_oms_con_agente,
            )

            _can_agent = bool(str(api_key or "").strip())
            if not _can_agent:
                try:
                    from core.api_key_manager import APIKeyManager

                    _can_agent = bool(str(APIKeyManager.get_gemini_api_key() or "").strip())
                except Exception:
                    _can_agent = False
            if _can_agent and deve_invocare_agente_selezione(
                n_candidati=len(hits_accum), n_lemma_ok=len(lemma_ok_hits)
            ):
                pool = lemma_ok_hits if len(lemma_ok_hits) > 1 else hits_accum
                scelta = scegli_codice_oms_con_agente(
                    condizione=termine_it,
                    distretto="",
                    lato="",
                    candidati=pool,
                    transcript_snippet=contesto[:280],
                    api_key=api_key,
                )
                post = applica_scelta_agente_con_veto(
                    condizione_blob=cond_blob,
                    scelta=scelta,
                    candidati_raw=pool,
                )
                if post.get("accettato") and post.get("candidato"):
                    cand = post["candidato"]
                    row = _riga_codice(
                        code=str(cand.get("codice") or "").strip(),
                        descrizione=str(
                            cand.get("descrizione") or cand.get("title") or ""
                        ).strip(),
                        fonte="tabella_icd_locale_agente",
                        termine_it=termine_it,
                        problema_n=problema_n,
                        tipo=tipo,
                        vas=vas,
                        candidati=hits_accum[:5],
                    )
                    row["oms_selection_agent"] = post.get("agent") or {}
                    row["oms_query"] = (termini[0] if termini else termine_it)[:160]
                    row["oms_esito"] = "codice_proposto_da_confermare"
                    return row
                # Defer/veto: mai first-hit lemma-fail. Se esistono hit lemma-ok e
                # l'agente non ha scelto, fallback al primo lemma-ok (sicuro).
                if not lemma_ok_hits:
                    return None
        except Exception:
            pass

        if lemma_ok_hits:
            h0 = lemma_ok_hits[0]
            return _riga_codice(
                code=str(h0.get("codice") or "").strip(),
                descrizione=str(h0.get("descrizione") or "").strip(),
                fonte="tabella_icd_locale",
                termine_it=termine_it,
                problema_n=problema_n,
                tipo=tipo,
                vas=vas,
                candidati=hits_accum[:5],
            )

    # Termine distretto-sensibile senza distretto: niente fallback WHO (eviterebbe la spalla).
    if _sensibile_non_risolto(termine_it, contesto):
        return None
    # Capsulite+piede (o simile): mapping EN assente → N/D, non WHO first-hit distretto.
    if not termini and any(kw in cond_blob for kw in _TERMINI_DISTRETTO_SENSIBILE):
        return None

    if usa_who and api_key:
        try:
            from services.who_service import WHOService

            svc = WHOService()
            who_q = termini[0] if termini else termine_it
            res = svc.search_icd11(who_q, api_key)
            code, desc = _estrai_code_desc_who(res, svc)
            if code:
                if valida_lemma_condizione_vs_codice is not None:
                    ok_lem, _why = valida_lemma_condizione_vs_codice(
                        cond_blob, _norm(f"{code} {desc}")
                    )
                    if not ok_lem:
                        return None
                return _riga_codice(
                    code=code,
                    descrizione=desc,
                    fonte="who_api",
                    termine_it=termine_it,
                    problema_n=problema_n,
                    tipo=tipo,
                    vas=vas,
                )
        except Exception:
            pass
    return None


def risolvi_codice_osics(
    termine_it: str,
    *,
    problema_n: Optional[int] = None,
    tipo: str = "attuale",
    vas: Any = None,
    contesto: str = "",
) -> Optional[dict]:
    """Risolve un codice OSICS dal termine clinico via tabella locale."""
    from core.osiics_local_lookup import get_osiics_local_lookup

    L = get_osiics_local_lookup()
    if not L.is_available():
        return None
    for en in _termini_ricerca(termine_it, contesto):
        hits = L.search(en, limit=5)
        if hits:
            h = hits[0]
            row = _riga_codice(
                code=str(h.get("codice") or "").strip(),
                descrizione=str(h.get("descrizione") or "").strip(),
                fonte="tabella_osics_locale",
                termine_it=termine_it,
                problema_n=problema_n,
                tipo=tipo,
                vas=vas,
                candidati=hits[:5],
            )
            row["codice_osics"] = row["codice"]
            row["tipo"] = "OSICS"
            return row
    return None


def _pulisci_titolo_who(raw: Any) -> str:
    """Titolo WHO leggibile: unwrap scalare + rimozione tag di evidenziazione (<em>…)."""
    from services.who_service import WHOService

    s = WHOService._unwrap_who_scalar(raw) if raw is not None else ""
    if not s and isinstance(raw, dict):
        s = str(raw.get("@value") or raw.get("value") or "").strip()
    s = re.sub(r"<[^>]+>", "", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()


def _estrai_code_desc_who(res: Any, svc: Any = None) -> tuple[str, str]:
    """Estrae (codice, titolo) dalla risposta WHO ``search_icd11``.

    La risposta è ``{"destinationEntities": [ {theCode/id, title, ...}, ... ]}``: il codice
    va risolto dall'entità (non dal top-level), preferendo il resolver canonico del servizio.
    """
    if not isinstance(res, dict):
        return "", ""
    entities = res.get("destinationEntities")
    if isinstance(entities, list) and entities:
        for ent in entities:
            if not isinstance(ent, dict):
                continue
            code = ""
            if svc is not None:
                try:
                    code = svc._risolvi_codice_who_per_entita(ent, False) or ""
                except Exception:
                    code = ""
            if not code:
                for k in ("theCode", "code", "@code"):
                    if ent.get(k):
                        code = str(ent.get(k)).strip()
                        break
            if code:
                desc = _pulisci_titolo_who(ent.get("title") or ent.get("label") or ent.get("name"))
                return code.strip(), desc
    # Fallback: alcune risposte (codeinfo) sono già piatte.
    code = ""
    for k in ("codice", "code", "theCode", "codice_icd11", "icd_code"):
        if res.get(k):
            code = str(res.get(k)).strip()
            break
    desc = _pulisci_titolo_who(
        next((res.get(k) for k in ("titolo", "title", "descrizione", "label", "name") if res.get(k)), "")
    )
    return code, desc


def _en_noti(termine: str, contesto: str = "") -> List[str]:
    """Mappature EN nosologiche note per un termine (vuoto se nessuna mappatura nota).

    ``contesto`` disambigua termini distretto-sensibili (es. capsulite piede vs spalla).
    """
    ens = _termini_ricerca(termine, contesto)
    if ens == [_norm(termine)]:
        return []
    return ens


def concetti_nosologici_da_soap(soap: Dict[str, Any]) -> List[dict]:
    """Concetti nosologici da A.problemi_clinici **uniti** ai sintomi di S.

    Unione (non più esclusione): si parte dai problemi strutturati e si aggiungono i
    sintomi dichiarati in S **solo** se hanno una mappatura nosologica nota (es.
    lombalgia→low back pain, cervicalgia→cervical) e non sono già coperti. Così un
    sintomo attuale presente in S produce sempre il suo codice/problema, anche se lo
    Step 1 non l'aveva promosso a `problemi_clinici`.
    """
    if not isinstance(soap, dict):
        return []
    out: List[dict] = []
    en_coperti: set[str] = set()
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    for p in ass.get("problemi_clinici") or []:
        if not isinstance(p, dict):
            continue
        if str(p.get("stato_evolutivo") or "").strip().lower() == "risolto":
            continue
        desc = str(p.get("descrizione") or "").strip()
        if not desc:
            continue
        try:
            from core.attribuzione_s_o_reperti import (
                condizione_e_hallux_rigidus_da_esame,
                e_reperto_o_non_voce_paziente,
            )

            # «Paziente riferisce rigidità all'alluce» = leak O in A: non codificare come S.
            if e_reperto_o_non_voce_paziente(desc) or (
                condizione_e_hallux_rigidus_da_esame(desc)
                and not re.search(r"(?i)\bdolor", desc)
            ):
                continue
        except Exception:
            pass
        try:
            from core.sintomi_negazione_risoluzione import descrive_sintomo_risolto_o_negato

            if descrive_sintomo_risolto_o_negato(desc.split("| O:")[0]):
                continue
        except Exception:
            pass
        try:
            from core.assessment_problemi_blob import (
                concetti_distinti_da_frase,
                descrizione_e_blob,
                split_problema_blob,
            )

            if descrizione_e_blob(desc):
                for sp in split_problema_blob(p):
                    seg = str(sp.get("descrizione") or "").strip()
                    if not seg:
                        continue
                    try:
                        from core.sintomi_negazione_risoluzione import (
                            descrive_sintomo_risolto_o_negato,
                        )

                        if descrive_sintomo_risolto_o_negato(seg):
                            continue
                    except Exception:
                        pass
                    out.append(
                        {
                            "termine": seg,
                            "problema_n": sp.get("problema_n"),
                            "tipo": (sp.get("tipo") or "attuale"),
                            "vas": sp.get("vas") or sp.get("vas_condizione"),
                        }
                    )
                    for en in _en_noti(seg):
                        en_coperti.add(en)
                continue
        except Exception:
            pass
        out.append(
            {
                "termine": desc,
                "problema_n": p.get("problema_n"),
                "tipo": (p.get("tipo") or "attuale"),
                "vas": p.get("vas") or p.get("vas_condizione"),
            }
        )
        for en in _en_noti(desc):
            en_coperti.add(en)

    # Unione con i sintomi di S (solo termini attivi, non risolti/negati).
    subj = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    blob = subj.get("sintomi_attuali") or subj.get("descrizione_sintomi") or ""
    if isinstance(blob, list):
        frasi = [str(x) for x in blob]
    else:
        frasi = re.split(r"[.;\n]", str(blob))
    try:
        from core.sintomi_negazione_risoluzione import clausole_attive_per_codifica
    except Exception:
        clausole_attive_per_codifica = lambda t: [t]  # type: ignore
    for f in frasi:
        f = f.strip()
        if len(f) < 4:
            continue
        try:
            from core.attribuzione_s_o_reperti import e_reperto_o_non_voce_paziente

            if e_reperto_o_non_voce_paziente(f):
                continue
        except Exception:
            pass
        for clausola in clausole_attive_per_codifica(f):
            try:
                from core.attribuzione_s_o_reperti import e_reperto_o_non_voce_paziente

                if e_reperto_o_non_voce_paziente(clausola):
                    continue
            except Exception:
                pass
            try:
                from core.assessment_problemi_blob import concetti_distinti_da_frase

                termini_kw = concetti_distinti_da_frase(clausola)
                if len(termini_kw) >= 2:
                    for t in termini_kw:
                        ens = _en_noti(t, clausola)
                        if not ens or any(en in en_coperti for en in ens):
                            continue
                        out.append(
                            {
                                "termine": t,
                                "contesto": clausola,
                                "problema_n": None,
                                "tipo": "attuale",
                                "vas": None,
                            }
                        )
                        for en in ens:
                            en_coperti.add(en)
                    continue
            except Exception:
                pass
            ens = _en_noti(clausola, clausola)
            if not ens or any(en in en_coperti for en in ens):
                continue
            out.append(
                {
                    "termine": clausola,
                    "contesto": clausola,
                    "problema_n": None,
                    "tipo": "attuale",
                    "vas": None,
                }
            )
            for en in ens:
                en_coperti.add(en)

    # Baseline da storia clinica (P2): protesi, comorbidità, interventi in anamnesi patologica.
    try:
        from core.codici_anamnesi_baseline import _frasi_storia, anamnesi_baseline_testo_da_soap

        storia = anamnesi_baseline_testo_da_soap(soap)
        for frase in _frasi_storia(storia):
            if len(frase) < 6:
                continue
            for clausola in clausole_attive_per_codifica(frase):
                try:
                    from core.assessment_problemi_blob import concetti_distinti_da_frase

                    termini_kw = concetti_distinti_da_frase(clausola)
                    if len(termini_kw) >= 2:
                        for t in termini_kw:
                            ens = _en_noti(t, clausola)
                            if not ens or any(en in en_coperti for en in ens):
                                continue
                            out.append(
                                {
                                    "termine": t,
                                    "contesto": clausola,
                                    "problema_n": None,
                                    "tipo": "pregresso",
                                    "vas": None,
                                }
                            )
                            for en in ens:
                                en_coperti.add(en)
                        continue
                except Exception:
                    pass
                ens = _en_noti(clausola, frase)
                if not ens or any(en in en_coperti for en in ens):
                    continue
                out.append(
                    {
                        "termine": clausola,
                        "problema_n": None,
                        "tipo": "pregresso",
                        "vas": None,
                    }
                )
                for en in ens:
                    en_coperti.add(en)
    except Exception:
        pass
    return out


def unisci_concetti(*gruppi: Optional[List[dict]]) -> List[dict]:
    """Unione di liste di concetti, dedup per mappatura EN nota (preserva l'ordine).

    Le voci senza mappatura EN nota (es. problemi specifici già strutturati) non vengono
    deduplicate tra loro: si conservano. Quelle con EN noto compaiono una sola volta.
    """
    out: List[dict] = []
    en_coperti: set[str] = set()
    for gruppo in gruppi:
        for c in gruppo or []:
            if not isinstance(c, dict):
                continue
            term = str(c.get("termine") or "").strip()
            if not term:
                continue
            try:
                from core.sintomi_negazione_risoluzione import termine_attivo_per_codifica

                ctx = str(c.get("contesto") or "")
                if not termine_attivo_per_codifica(term, ctx):
                    continue
            except Exception:
                pass
            ens = _en_noti(term, str(c.get("contesto") or ""))
            if ens and any(en in en_coperti for en in ens):
                continue
            out.append(c)
            for en in ens:
                en_coperti.add(en)
    return out


def concetti_da_testo(testo: str) -> List[dict]:
    """Concetti nosologici da testo libero (narrativa/CMR), via keyword note della mappa IT→EN.

    Deterministico: una voce per ciascuna keyword clinica distinta riconosciuta nel testo.
    Utile quando A non ha ancora `problemi_clinici` strutturati.
    """
    t = _norm(testo)
    out: List[dict] = []
    visti_en: set = set()
    try:
        from core.sintomi_negazione_risoluzione import termine_attivo_per_codifica
    except Exception:
        termine_attivo_per_codifica = lambda _t, _c="": True  # type: ignore
    for it_kw in sorted(_IT_EN_CLINICA.keys(), key=len, reverse=True):
        idx = t.find(it_kw)
        if idx < 0:
            continue
        ctx = t[max(0, idx - 40) : idx + len(it_kw) + 40]
        en = _resolve_en_distretto(it_kw, ctx)
        if not en:
            if it_kw in _TERMINI_DISTRETTO_SENSIBILE:
                # Sede nota (piede) ma senza ICD fedele: tieni il concetto/lemma per
                # associazione (query capsulitis…); non droppare né mappare a Metatarsalgia.
                if not (_RX_DISTR_SPALLA.search(ctx) or _RX_DISTR_PIEDE.search(ctx)):
                    continue
                try:
                    from core.codici_associazione_regole import query_oms_da_lemma_attestato

                    en = query_oms_da_lemma_attestato(ctx) or f"lemma:{it_kw}"
                except Exception:
                    en = f"lemma:{it_kw}"
            else:
                en = _IT_EN_CLINICA[it_kw]
        if en in visti_en:
            continue
        if not termine_attivo_per_codifica(it_kw, ctx):
            continue
        visti_en.add(en)
        out.append(
            {
                "termine": it_kw,
                "contesto": ctx,
                "problema_n": None,
                "tipo": "attuale",
                "vas": None,
            }
        )
    return out


def _testo_anamnesi_da_soap(soap: Dict[str, Any]) -> str:
    """Corpus anamnestico da S per il rilevamento interventi (storia clinica + sintomi)."""
    subj = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    parti = [
        subj.get("storia_clinica"),
        subj.get("descrizione_sintomi"),
        subj.get("sintomi_attuali"),
    ]
    return "\n".join(str(p) for p in parti if p)


def _blob_objective_per_codifica(soap: Dict[str, Any]) -> str:
    """Testo O rilevante per nosologia strutturale (limitazioni / segni / osservazioni)."""
    if not isinstance(soap, dict):
        return ""
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    parts: List[str] = []
    for key in ("limitazioni_funzionali", "segni_clinici", "osservazioni_esame"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
        elif isinstance(val, list):
            parts.extend(str(x).strip() for x in val if str(x).strip())
    ds = obj.get("disfunzioni_somatiche")
    if isinstance(ds, list):
        for d in ds:
            if isinstance(d, dict):
                parts.append(
                    " ".join(
                        str(d.get(k) or "")
                        for k in ("note", "nodo_specifico", "distretto_osservazione", "nodo")
                    )
                )
    return "\n".join(parts)


def concetti_strutturali_da_objective(soap: Dict[str, Any]) -> List[dict]:
    """Nosologia strutturale da O (es. alluce rigido) → ICD con fonte esame_obiettivo.

    Stacca il reperto biomeccanico dal dolore plantare in S: il mapper ICD (FA30.1 /
    equivalente M20.2) parte dal campo O, non dalla prosa soggettiva.
    """
    blob = _blob_objective_per_codifica(soap)
    if not blob.strip():
        return []
    try:
        from core.attribuzione_s_o_reperti import e_reperto_alluce_rigido
    except Exception:
        return []
    if not e_reperto_alluce_rigido(blob) and not re.search(
        r"(?i)\b(?:deficit\s+(?:di\s+)?estension|1[°º.]?\s*raggio|primo\s+raggio).{0,48}alluce|"
        r"alluce.{0,48}(?:rigid|deficit\s+estension|1[°º.]?\s*raggio)",
        blob,
    ):
        return []
    # Citazione preferita dalla riga dedicata in limitazioni/segni.
    cit = "Deficit estensione/rigidità 1° raggio - alluce"
    for line in blob.splitlines():
        ln = line.strip()
        if e_reperto_alluce_rigido(ln) or re.search(
            r"(?i)1[°º.]?\s*raggio|alluce\s+rigid|hallux\s+rigid|deficit\s+estension",
            ln,
        ):
            cit = ln[:180]
            break
    return [
        {
            "termine": "alluce rigido",
            "contesto": cit,
            "problema_n": None,
            "tipo": "attuale",
            "vas": None,
            "fonte_codifica": "esame_obiettivo",
            "citazione_o": cit,
        }
    ]


def righe_icf_da_alluce_objective(soap: Dict[str, Any]) -> List[dict]:
    """ICF da reperto alluce in O: mobilità articolare (b7100) + struttura piede (s75002)."""
    concetti = concetti_strutturali_da_objective(soap)
    if not concetti:
        return []
    cit = str(concetti[0].get("citazione_o") or concetti[0].get("contesto") or "")
    rows = [
        {
            "condizione": f"b7100 — Mobilità di una singola articolazione (alluce / 1° raggio). {cit}"[:900],
            "codice_icf": "b7100",
            "codice": "b7100",
            "tipo": "ICF",
            "fonte_codifica": "icf_terapista",
            "origine_codifica": "esame_obiettivo_alluce",
            "sezione_ui": "codici_soap",
            "regione_anatomica": "piede",
            "distretto_icf": "piede",
            "stato_rilevazione": "🤖 Automatica",
            "tipo_problema_suggested": "attuale",
        },
        {
            "condizione": f"s75002 — Struttura della caviglia e del piede (1° raggio / alluce). {cit}"[:900],
            "codice_icf": "s75002",
            "codice": "s75002",
            "tipo": "ICF",
            "fonte_codifica": "icf_terapista",
            "origine_codifica": "esame_obiettivo_alluce",
            "sezione_ui": "codici_soap",
            "regione_anatomica": "piede",
            "distretto_icf": "piede",
            "stato_rilevazione": "🤖 Automatica",
            "tipo_problema_suggested": "attuale",
        },
    ]
    try:
        from core.codici_termine_who_strato import arricchisci_voce_icf_termine_who

        return [arricchisci_voce_icf_termine_who(r) for r in rows]
    except Exception:
        return rows


def integra_codici_strutturali_da_objective(
    soap: Dict[str, Any],
    codici: List[dict],
    *,
    usa_who: bool = False,
    api_key: Optional[str] = None,
) -> List[dict]:
    """Reintegra ICD hallux (FA30.1) + ICF da O se assenti; fonte esame_obiettivo / icf_terapista."""
    if not isinstance(soap, dict):
        return list(codici or [])
    out = [c for c in (codici or []) if isinstance(c, dict)]
    try:
        from core.attribuzione_s_o_reperti import condizione_e_hallux_rigidus_da_esame
    except Exception:
        condizione_e_hallux_rigidus_da_esame = lambda _t: False  # type: ignore

    ha_hallux_icd = any(
        condizione_e_hallux_rigidus_da_esame(
            " ".join(
                str(c.get(k) or "")
                for k in ("condizione", "descrizione_codice", "codice", "codice_icd11")
            )
        )
        or str(c.get("codice") or c.get("codice_icd11") or "").upper().startswith("FA30")
        for c in out
    )
    if not ha_hallux_icd:
        for c in concetti_strutturali_da_objective(soap):
            row = risolvi_codice_icd(
                str(c.get("termine") or ""),
                problema_n=c.get("problema_n"),
                tipo=c.get("tipo") or "attuale",
                vas=c.get("vas"),
                usa_who=usa_who,
                api_key=api_key,
                contesto=str(c.get("contesto") or ""),
            )
            if not row or not row.get("codice"):
                continue
            row["fonte_codifica"] = "esame_obiettivo"
            row["origine_codifica"] = "esame_obiettivo_alluce"
            if c.get("citazione_o"):
                row["motivazione"] = f"Reperto O: {c['citazione_o']}"
                row["citazione_esame"] = c["citazione_o"]
            out.append(row)

    icf_presenti = {
        str(c.get("codice_icf") or c.get("codice") or "").strip().lower()
        for c in out
        if str(c.get("tipo") or "").upper() == "ICF"
        or str(c.get("codice_icf") or "").strip()
    }
    for r in righe_icf_da_alluce_objective(soap):
        k = str(r.get("codice_icf") or "").strip().lower()
        if k and k not in icf_presenti:
            out.append(r)
            icf_presenti.add(k)
    return out


def seleziona_codici_da_soap(
    soap: Dict[str, Any],
    *,
    modalita: str = "standard",
    concetti: Optional[List[dict]] = None,
    usa_who: bool = False,
    api_key: Optional[str] = None,
    testo_anamnesi: Optional[str] = None,
) -> List[dict]:
    """
    Costruisce i codici in modo deterministico:
      - asse nosologico (ICD standard / OSICS sportiva) dai concetti S/A via tabella (→ WHO);
      - asse funzionale ICF da O/DS (regole deterministiche già esistenti);
      - nosologia strutturale da O (hallux → FA30.1, fonte esame_obiettivo);
      - **interventi chirurgici** in anamnesi remota → righe `pregresso` (N/D, da verificare).

    ``testo_anamnesi`` (opzionale) estende il corpus per il rilevamento interventi
    (es. narrativa Step 1); se assente si usa ``subjective.storia_clinica``.
    """
    if not isinstance(soap, dict):
        return []
    sportiva = (modalita or "standard").strip().lower() == "sportiva"
    if concetti is None:
        concetti = concetti_nosologici_da_soap(soap)

    out: List[dict] = []
    visti: set = set()
    for c in concetti:
        termine = str(c.get("termine") or "").strip()
        if not termine:
            continue
        contesto = str(c.get("contesto") or "")
        fonte_override = str(c.get("fonte_codifica") or "").strip()
        if sportiva:
            row = risolvi_codice_osics(
                termine, problema_n=c.get("problema_n"), tipo=c.get("tipo") or "attuale",
                vas=c.get("vas"), contesto=contesto,
            )
        else:
            row = risolvi_codice_icd(
                termine,
                problema_n=c.get("problema_n"),
                tipo=c.get("tipo") or "attuale",
                vas=c.get("vas"),
                usa_who=usa_who,
                api_key=api_key,
                contesto=contesto,
            )
        if row and row.get("codice"):
            if fonte_override:
                row["fonte_codifica"] = fonte_override
            k = (str(row.get("codice")).upper(), row.get("problema_n"))
            if k in visti:
                continue
            visti.add(k)
            out.append(row)

    # Asse funzionale ICF da O/DS (sempre attivo, in entrambe le modalità).
    try:
        from core.codici_da_disfunzioni_somatiche import estrai_righe_icf_da_disfunzioni_somatiche

        out.extend(estrai_righe_icf_da_disfunzioni_somatiche(soap))
    except Exception:
        pass

    # Hallux / deficit 1° raggio da O → ICD FA30.1 + ICF b7100/s75002.
    try:
        out = integra_codici_strutturali_da_objective(
            soap, out, usa_who=usa_who, api_key=api_key
        )
    except Exception:
        pass

    # Interventi chirurgici in anamnesi remota → righe `pregresso` (N/D, deterministiche).
    try:
        from core.interventi_chirurgici_estrazione import righe_codici_interventi

        corpus = testo_anamnesi if testo_anamnesi is not None else _testo_anamnesi_da_soap(soap)
        cond_viste = {_norm(c.get("condizione")) for c in out if isinstance(c, dict)}
        for r in righe_codici_interventi(corpus):
            if _norm(r.get("condizione")) in cond_viste:
                continue
            cond_viste.add(_norm(r.get("condizione")))
            out.append(r)
    except Exception:
        pass

    return out
