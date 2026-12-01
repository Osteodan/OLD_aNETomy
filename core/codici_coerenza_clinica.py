# -*- coding: utf-8 -*-
"""
Coerenza clinica codici SOAP: ``condizione`` (titolo WHO) vs evidenza italiana.

Gemini spesso assegna ICD-11/ICF il cui titolo EN/IT **non** corrisponde a
``motivazione`` / ``problemi_clinici[].descrizione`` (es. «Post-chirurgico addominale»
su irritazione trigeminale, «Dolore alla schiena» su gonalgia).

Regole deterministiche:
  1) riallinea ``condizione`` all'evidenza se i distretti anatomici divergono;
  2) integra motivi P1 mancanti da ``subjective.descrizione_sintomi``.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

from core.codici_problema_n_geo import region_labels_da_testo

_CAMPI_EVIDENZA = (
    "motivazione",
    "citazione_colloquio",
    "citazione_trascrizione",
    "evidenza_testuale",
    "riferimento_colloquio",
    "localizzazione_distretto",
)

_LABEL_IT_PER_REGIONE: Dict[str, str] = {
    "collo": "Dolore/limitazione cervicale",
    "lombare": "Dolore/lombare",
    "torace": "Dolore dorsale/toracico",
    "dorso": "Dolore alla schiena/dorsale",
    "ginocchio": "Dolore/disfunzione ginocchio",
    "tallone": "Dolore tallone / tendine Achille",
    "spalla": "Dolore/limitazione spalla",
    "gomito": "Dolore/limitazione gomito",
    "mano_polso": "Sintomi mano/polso",
    "anca": "Limitazione/dolore anca",
    "caviglia": "Dolore/limitazione caviglia",
    "piede": "Sintomi piede",
    "atm_trigemino": "Irritazione trigeminale / disfunzione ATM",
    "masticazione": "Disagio alla masticazione",
    "addome": "Condizione addominale",
    "voce": "Problema di voce/fonazione",
}

# Inventario sintomatico S (corpus-general) → etichetta regione usata in Codici P1.
_INVENTORY_DOMAIN_TO_REGIONE: Dict[str, str] = {
    "cervicale": "collo",
    "lombare": "lombare",
    "ginocchio": "ginocchio",
    "spalla": "spalla",
    "mano": "mano_polso",
    "piede": "piede",
    "anca": "anca",
    "masticazione": "masticazione",
    "mandibolare": "masticazione",
    "coscia": "anca",
    "voce": "voce",
}

_REGIONE_TO_INVENTORY_LAT: Dict[str, str] = {
    "collo": "cervicale",
    "lombare": "lombare",
    "ginocchio": "ginocchio",
    "spalla": "spalla",
    "mano_polso": "mano",
    "piede": "piede",
    "anca": "anca",
    "masticazione": "masticazione",
}

_RX_LATO_VOCE = re.compile(
    r"(?i)\b(?:a\s+)?(?P<s>destr[oaie]|sinistr[oaie]|dx|sx)\b"
)

_RX_DOLORE = re.compile(r"(?i)\b(dolore|pain|algia|cervicalgia|lombalgia|gonalgia)\b")
_RX_LIMITAZ = re.compile(
    r"(?i)\b(limitazione|limitazioni|limitaz|stiffness|stiff|rigidit[aà]?|"
    r"rigid|ipomobil|mobilit[aà]\s+limit|non\s+riesco\s+a)\b"
)

# Terminatori frase: solo . ! — non «?» (placeholder clinici tipo «(lato?)»).
_RX_FRASE_PER_LAB: Dict[str, re.Pattern] = {
    "collo": re.compile(
        r"[^.!]*(?:rachide\s+cervic|cervic|collo|nuca|neck)[^.!]*[.!]?",
        re.I,
    ),
    "ginocchio": re.compile(
        r"[^.!]*(?:ginocchio|gonalgia|knee|quadricipite)[^.!]*[.!]?",
        re.I,
    ),
    "spalla": re.compile(
        r"[^.!]*(?:spalla|shoulder)[^.!]*[.!]?",
        re.I,
    ),
    "lombare": re.compile(
        r"[^.!]*(?:lombalg|lombare|lombosacr|lumbago|low\s+back|\blomb\b)[^.!]*[.!]?",
        re.I,
    ),
    "masticazione": re.compile(
        r"[^.!]*(?:mastic|chewing|cibi\s+duri)[^.!]*[.!]?",
        re.I,
    ),
    "atm_trigemino": re.compile(
        r"[^.!]*(?:trigemin|atm|mandibol|mastic)[^.!]*[.!]?",
        re.I,
    ),
    # Non usare «lomb» qui: altrimenti lombalgia → riga dorso e overlap blocca P1 lombare.
    "dorso": re.compile(
        r"[^.!]*(?:schien|dorsal|dorsalg|thoracic\s+spine|back\s+pain)[^.!]*[.!]?",
        re.I,
    ),
    "anca": re.compile(
        r"[^.!]*(?:anca|hip|bacin)[^.!]*[.!]?",
        re.I,
    ),
    "piede": re.compile(
        r"[^.!]*(?:pied[ei]\b|alluce|metatars|plantare|hallux|"
        r"dito\s+del\s+piede|primo\s+dito\s+del\s+piede|"
        r"capsulite.{0,48}(?:pied|alluce|metatars))[^.!]*[.!]?",
        re.I,
    ),
    "caviglia": re.compile(
        r"[^.!]*(?:caviglia|ankle)[^.!]*[.!]?",
        re.I,
    ),
    "tallone": re.compile(
        r"[^.!]*(?:tallone|calcagn|heel|achill)[^.!]*[.!]?",
        re.I,
    ),
    "mano_polso": re.compile(
        r"[^.!]*(?:polso|mano|wrist|scafoide|scaphoid)[^.!]*[.!]?",
        re.I,
    ),
    "gomito": re.compile(
        r"[^.!]*(?:gomito|elbow|epicondil)[^.!]*[.!]?",
        re.I,
    ),
    "voce": re.compile(
        r"[^.!]*(?:voce|fonazion|doppiator|parlato)[^.!]*[.!]?",
        re.I,
    ),
}

_RX_PREFIX_PRESENTAZIONE = re.compile(
    r"(?i)^(?:il\s+|la\s+)?paziente\s+si\s+presenta\s+per\s+(?:una?\s+|un\s+)?"
)
_RX_PREFIX_VIENE_PER = re.compile(r"(?i)^viene\s+per\s+(?:una?\s+|un\s+)?")

_RX_SEGMENTO_MIGLIORATO = re.compile(
    r"\([^)]*(?:migliorat|non\s+pi[uù]\s+present|risolt|passato|scomparso)[^)]*\)",
    re.I,
)
_RX_FRASE_SINTOMO_RISOLTO = re.compile(
    r"(?i)[^.!?]*(?:addorment|formicol|parestes|intorpid)[^.!?]*(?:miglior|passato|risolt|pregress)[^.!?]*[.!?]?"
)
_RX_FRASE_SECONDARIA_RIFERITA = re.compile(
    r"(?i)[^.!?]*(?:riferisce\s+(?:inoltre|anche)|addorment(?:ava|a|amento)|formicol|parestes|intorpid)[^.!?]*[.!?]?"
)


def _testo_motivi_attuali_subjective(text: str) -> str:
    """Esclude frasi parentetiche «migliorato / non più presente» dal motivo di consulto."""
    t = str(text or "").strip()
    if not t:
        return ""
    t = _RX_SEGMENTO_MIGLIORATO.sub(" ", t)
    t = _RX_FRASE_SINTOMO_RISOLTO.sub(" ", t)
    t = _RX_FRASE_SECONDARIA_RIFERITA.sub(" ", t)
    return " ".join(t.split())


_RX_BASELINE_TITOLO = re.compile(
    r"(?i)\b(?:post[-\s]?chirurgic|history\s+of|pregress|comorbid|"
    r"hypertens|hypercholesterol|diabetes|arrhythmia|elevated\s+prostate|"
    r"fracture|hematoma|concussion)\b"
)


def _parse_assessment(soap: Any) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return {}
    ass = soap.get("assessment")
    if isinstance(ass, str):
        try:
            ass = json.loads(ass)
        except (json.JSONDecodeError, TypeError):
            return {}
    return ass if isinstance(ass, dict) else {}


def _problemi_by_n(soap: Any) -> Dict[Any, dict]:
    pc = _parse_assessment(soap).get("problemi_clinici")
    if not isinstance(pc, list):
        return {}
    return {
        p.get("problema_n"): p
        for p in pc
        if isinstance(p, dict) and p.get("problema_n") is not None
    }


def _subjective_campo_testo(sub: dict, key: str) -> str:
    """Normalizza un campo subjective str|list|dict → testo piano."""
    if not isinstance(sub, dict):
        return ""
    val = sub.get(key)
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, list):
        parts = []
        for x in val:
            if isinstance(x, str) and x.strip():
                parts.append(x.strip())
            elif isinstance(x, dict):
                t = str(x.get("testo") or x.get("text") or "").strip()
                if t:
                    parts.append(t)
        return " ".join(parts)
    if isinstance(val, dict):
        return str(val.get("testo") or val.get("text") or "").strip()
    return ""


def _subjective_motivo_testo(soap: Any) -> str:
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return ""
    return _subjective_campo_testo(sub, "descrizione_sintomi")


def _subjective_storia_testo(soap: Any) -> str:
    """Anamnesi in S: diagnostiche tipizzate (es. capsulite) spesso vivono qui, non in DS."""
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return ""
    return _subjective_campo_testo(sub, "storia_clinica")


def _normalizza_bullets_anamnesi_a_frasi(text: str) -> str:
    """Bullet APR senza «.» → frasi separate (altrimenti regex [^.!]* mangia tutto)."""
    t = str(text or "").strip()
    if not t:
        return ""
    t = re.sub(r"(?m)^\s*[-•*]\s+", "", t)
    # Separatori inline tipici della storia mash: « … - Distorsione … - Consulto … »
    t = re.sub(r"\s+[-•]\s+", ". ", t)
    t = re.sub(r"\n+", ". ", t)
    return " ".join(t.split())


def _testo_subjective_per_riallinea_lemma(soap: Any) -> str:
    """
    Evidenza S per upgrade lemma su P1 già presenti: sintomi attuali + storia.

    ``integra_motivi`` continua a creare P1 solo da ``descrizione_sintomi``;
    il riallineamento lemma deve vedere anche APR/consulti in ``storia_clinica``
    (SOAP 465: capsulite in storia, dolore piede in DS, riga Metatarsalgia).
    """
    ds = _testo_motivi_attuali_subjective(_subjective_motivo_testo(soap))
    sc = _normalizza_bullets_anamnesi_a_frasi(_subjective_storia_testo(soap))
    if ds and sc:
        return f"{ds}. {sc}".strip()
    return (ds or sc).strip()


def evidenza_testo_codice(item: dict, probl_by_n: Dict[Any, dict]) -> str:
    """Testo clinico «vero» (IT): motivazione, citazioni, descrizione problema."""
    if not isinstance(item, dict):
        return ""
    parts = [str(item.get(k) or "").strip() for k in _CAMPI_EVIDENZA]
    pn = item.get("problema_n")
    if pn is not None and pn in probl_by_n:
        parts.append(str(probl_by_n[pn].get("descrizione") or "").strip())
    return " ".join(p for p in parts if p)


def regioni_evidenza_codice(item: dict, probl_by_n: Dict[Any, dict]) -> Set[str]:
    return region_labels_da_testo(evidenza_testo_codice(item, probl_by_n))


def regioni_condizione_codice(item: dict) -> Set[str]:
    if not isinstance(item, dict):
        return set()
    blob = " ".join(
        str(item.get(k) or "")
        for k in ("condizione", "diagnosis", "descrizione_codice", "descrizione")
    )
    return region_labels_da_testo(blob)


def _prima_frase_significativa(text: str, max_len: int = 120) -> str:
    t = " ".join(str(text or "").split()).strip()
    if not t:
        return ""
    m = re.match(r"^[^.!?]+[.!?]?", t)
    frase = (m.group(0) if m else t).strip()
    if len(frase) > max_len:
        try:
            from core.clinical_text_truncation import tronca_a_parola

            return tronca_a_parola(frase, max_len, ellipsis=True)
        except Exception:
            frase = frase[: max_len - 1].rsplit(" ", 1)[0].rstrip(" -–—:;,.") + "…"
    return frase


def _punteggio_frase_clinica(frase: str) -> int:
    """Preferisce frasi con dolore **e** limitazione quando entrambi sono in S."""
    t = str(frase or "")
    score = 0
    if _RX_DOLORE.search(t):
        score += 3
    if _RX_LIMITAZ.search(t):
        score += 3
    score += min(len(t.strip()) // 25, 4)
    return score


def _punteggio_frase_con_lemma(frase: str) -> int:
    """Come ``_punteggio_frase_clinica`` + boost se c'è lemma tipizzato (capsulite…)."""
    score = _punteggio_frase_clinica(frase)
    try:
        from core.codici_associazione_regole import lemma_dominante_da_testo

        fam = lemma_dominante_da_testo(frase)
        if fam and fam.get("specific_diag"):
            score += 20
        elif fam:
            score += 10
    except Exception:
        pass
    return score


def condizione_sottorappresenta_evidenza(condizione: str, evidenza: str) -> bool:
    """
    True se ``condizione`` omette elementi clinici presenti in ``evidenza``
    (es. solo «limitazione» quando S cita «dolore e limitazione»).
    """
    co = str(condizione or "").strip()
    ev = str(evidenza or "").strip()
    if not co or not ev:
        return False
    ev_d = bool(_RX_DOLORE.search(ev))
    ev_l = bool(_RX_LIMITAZ.search(ev))
    co_d = bool(_RX_DOLORE.search(co))
    co_l = bool(_RX_LIMITAZ.search(co))
    if ev_d and ev_l and co_l and not co_d:
        return True
    if ev_d and not co_d and (co_l or re.search(r"(?i)\blimitation\b", co)):
        return True
    return False


def _condizione_preferita_per_regione(lab: str, frase: str, fallback: str = "") -> str:
    """Etichetta P1: titolo corto stabile; la frase lunga resta in ``motivazione``.

    Frasi narrative troncate a 120 char con ellissi venivano classificate
    ``spazzatura`` (codice N/D + coda troncata) e il post-polish cancellava i P1.
    Preferisci lemma clinico attestato (capsulite, lombalgia…) alla sola label distretto.
    """
    label = str(_LABEL_IT_PER_REGIONE.get(lab) or "").strip()
    f = _prima_frase_significativa(frase, max_len=120)
    try:
        from core.codici_associazione_regole import etichetta_breve_da_lemma

        lem = etichetta_breve_da_lemma(f"{f} {fallback}")
        if lem:
            return lem
    except Exception:
        pass
    # Titolo breve evidence-gated OK; evita ellissi / prosa lunga come condizione.
    if (
        f
        and len(f) <= 72
        and not f.endswith(("…", "..."))
        and region_labels_da_testo(f)
        and not re.match(
            r"(?i)^(?:la\s+paziente|il\s+paziente|questi\s+sintomi|riferisce)\b",
            f,
        )
    ):
        return f
    if label:
        return label
    fb = str(fallback or "").strip()
    if fb:
        short = _prima_frase_significativa(fb, max_len=72)
        if short and not short.endswith(("…", "...")):
            return short
    return f or label or ""


def _etichetta_da_regioni(
    regioni: Set[str],
    evidenza: str,
    *,
    citazione_s: str = "",
) -> str:
    cit = _prima_frase_significativa(citazione_s, max_len=120)
    if cit and region_labels_da_testo(cit):
        rc = region_labels_da_testo(cit)
        if not regioni or (rc & regioni):
            return cit
    if not regioni:
        return _prima_frase_significativa(evidenza)
    for lab in (
        "collo",
        "ginocchio",
        "atm_trigemino",
        "masticazione",
        "anca",
        "lombare",
        "dorso",
        "torace",
        "spalla",
        "mano_polso",
    ):
        if lab in regioni:
            frase = _estrai_frase_per_regione(evidenza, lab)
            if frase:
                return _condizione_preferita_per_regione(lab, frase, evidenza)
            return _LABEL_IT_PER_REGIONE.get(lab, _prima_frase_significativa(evidenza))
    lab0 = sorted(regioni)[0]
    frase0 = _estrai_frase_per_regione(evidenza, lab0)
    if frase0:
        return _condizione_preferita_per_regione(lab0, frase0, evidenza)
    return _LABEL_IT_PER_REGIONE.get(lab0, _prima_frase_significativa(evidenza))


def condizione_incoerente_con_evidenza(item: dict, probl_by_n: Dict[Any, dict]) -> bool:
    """True se titolo WHO e evidenza IT indicano distretti anatomici incompatibili."""
    if not isinstance(item, dict):
        return False
    evidenza = evidenza_testo_codice(item, probl_by_n)
    if not evidenza.strip():
        return False
    rc = regioni_condizione_codice(item)
    re_ = regioni_evidenza_codice(item, probl_by_n)
    if not rc or not re_:
        return False
    if rc & re_:
        return False
    return True


def _titolo_sembrerebbe_baseline(item: dict) -> bool:
    blob = " ".join(
        str(item.get(k) or "")
        for k in ("condizione", "diagnosis", "descrizione_codice")
    )
    return bool(_RX_BASELINE_TITOLO.search(blob))


def riallinea_condizione_codice(
    item: dict,
    probl_by_n: Dict[Any, dict],
    soap: Any = None,
) -> bool:
    """
    Sostituisce ``condizione`` con etichetta coerente all'evidenza se necessario.
    Restituisce True se modificato.
    """
    if not isinstance(item, dict):
        return False
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return False
    except Exception:
        pass
    if item.get("confermato_umano") or str(item.get("stato_pipeline") or "").strip().lower() == "confermato_umano":
        return False
    evidenza = evidenza_testo_codice(item, probl_by_n)
    cit_s = ""
    if isinstance(soap, dict):
        cit_s = citazione_da_subjective_per_codice(soap, item, probl_by_n)
    evidenza_r = evidenza
    if cit_s and not condizione_incoerente_con_evidenza(item, probl_by_n):
        evidenza_r = f"{cit_s} {evidenza}".strip()
    if not evidenza_r.strip():
        return False

    vecchia = str(item.get("condizione") or "").strip()
    incoerente = condizione_incoerente_con_evidenza(item, probl_by_n)
    baseline_su_attuale = (
        _titolo_sembrerebbe_baseline(item)
        and str(item.get("tipo") or "").strip().lower() == "attuale"
        and regioni_evidenza_codice(item, probl_by_n)
        and not regioni_condizione_codice(item) & regioni_evidenza_codice(item, probl_by_n)
    )
    sottorappresentata = condizione_sottorappresenta_evidenza(
        vecchia, cit_s or evidenza_r
    )
    if not incoerente and not baseline_su_attuale and not sottorappresentata:
        return False

    regioni = regioni_evidenza_codice(item, probl_by_n)
    if cit_s:
        regioni |= region_labels_da_testo(cit_s)
    nuova = _etichetta_da_regioni(regioni, evidenza_r, citazione_s=cit_s)
    if not nuova or nuova.lower() == vecchia.lower():
        return False

    item["condizione"] = nuova
    item["condizione_correzione_auto"] = (
        f"evidenza_clinica: «{vecchia[:60]}{'…' if len(vecchia) > 60 else ''}» → «{nuova}»"
    )
    return True


def riallinea_codici_coerenza_clinica(soap: Any, codici: Any) -> Any:
    """Applica riallineamento condizione su tutte le righe codice."""
    if not isinstance(codici, list):
        return codici
    probl_by_n = _problemi_by_n(soap)
    for item in codici:
        if isinstance(item, dict):
            riallinea_condizione_codice(item, probl_by_n, soap)
    return codici


def _regioni_coperte_p1(codici: List[dict], soap: Any) -> Set[str]:
    from core.codici_ambito_clinico import AMBITO_DINAMICO, classifica_ambito_codice_soap

    probl_by_n = _problemi_by_n(soap)
    out: Set[str] = set()
    for c in codici:
        if not isinstance(c, dict):
            continue
        if classifica_ambito_codice_soap(c, probl_by_n) != AMBITO_DINAMICO:
            continue
        explicit = str(c.get("regione_anatomica") or "").strip().lower()
        if explicit:
            out.add(explicit)
            continue
        cond_regs = regioni_condizione_codice(c)
        mot = str(c.get("motivazione") or "")
        mot_regs = region_labels_da_testo(mot) if mot else set()
        # Mashup motivazione (A, B e C): non marcare tutti i distretti come già coperti.
        if len(mot_regs) >= 2 and cond_regs:
            out |= cond_regs
            continue
        out |= regioni_evidenza_codice(c, probl_by_n)
        out |= cond_regs
    return out


def _atomizza_motivazioni_mashup_in_codici(codici: List[dict]) -> None:
    """Riduce motivazioni «A, B e C» al solo distretto della riga (evidence-gated)."""
    for item in codici:
        if not isinstance(item, dict):
            continue
        try:
            from core.codici_lock_operatore import voce_lock_operatore

            if voce_lock_operatore(item):
                continue
        except Exception:
            pass
        if item.get("confermato_umano") or str(
            item.get("stato_pipeline") or ""
        ).strip().lower() == "confermato_umano":
            continue
        mot = str(item.get("motivazione") or "").strip()
        if not mot or len(_segmenti_elenco_clinico(mot)) < 2:
            continue
        lab = str(item.get("regione_anatomica") or "").strip().lower()
        if not lab:
            regs = regioni_condizione_codice(item)
            if len(regs) == 1:
                lab = next(iter(regs))
        if not lab:
            continue
        atom = _atomizza_frase_per_lab(mot, lab)
        if atom and atom != mot:
            item["motivazione"] = atom


def _segmento_sembra_sindrome(seg: str) -> bool:
    """True se il segmento ha ancora ancoraggio anatomico/nosologico (non «dolore e…»)."""
    s = str(seg or "").strip()
    if len(s) < 6:
        return False
    if region_labels_da_testo(s):
        return True
    try:
        from core.codici_selezione_da_soap import _IT_EN_CLINICA

        tl = s.lower()
        return any(kw in tl for kw in _IT_EN_CLINICA)
    except Exception:
        return False


def _segmenti_elenco_clinico(frase: str) -> List[str]:
    """Spezza lead mashup «A, B e C» in segmenti sindrome (senza inventare fatti).

    Non spezza «dolore e limitazione del rachide…» (stesso filone, congiunzione «e»).
    """
    t = str(frase or "").strip()
    if not t:
        return []
    t = _RX_PREFIX_PRESENTAZIONE.sub("", t)
    t = _RX_PREFIX_VIENE_PER.sub("", t)
    t = t.strip(" .;")
    if not t:
        return []
    parts: List[str] = []
    for chunk in re.split(r"\s*,\s*", t):
        chunk = chunk.strip(" .;")
        if not chunk:
            continue
        sub = re.split(r"\s+e\s+|\s+ed\s+", chunk, flags=re.I)
        sub = [s.strip(" .;") for s in sub if len(s.strip()) >= 4]
        if len(sub) >= 2 and all(_segmento_sembra_sindrome(s) for s in sub):
            parts.extend(sub)
        else:
            parts.append(chunk)
    return parts if len(parts) >= 2 else [t]


def _atomizza_frase_per_lab(frase: str, lab: str) -> str:
    """Se la frase elenca più distretti, tiene solo il segmento del ``lab`` target."""
    raw = str(frase or "").strip()
    if not raw or not lab:
        return raw
    segs = _segmenti_elenco_clinico(raw)
    if len(segs) < 2:
        return raw
    matched = [s for s in segs if lab in region_labels_da_testo(s)]
    if len(matched) == 1:
        return matched[0]
    if matched:
        # Preferisci il segmento più «pulito» (meno distretti alieni).
        matched.sort(
            key=lambda s: (
                len(region_labels_da_testo(s) - {lab}),
                -_punteggio_frase_clinica(s),
            )
        )
        return matched[0]
    return raw


def _estrai_frase_per_regione(
    testo: str, lab: str, *, preferisci_lemma: bool = False
) -> str:
    rx = _RX_FRASE_PER_LAB.get(lab)
    if not rx or not testo:
        return ""
    matches = list(rx.finditer(testo))
    if not matches:
        return ""
    scored: List[Tuple[int, str]] = []
    for m in matches:
        raw = str(m.group(0) or "").strip()
        # Match lunghi (storia a bullet): spezza e valuta i pezzi, senno il troncamento
        # a 200 char taglia «capsulite» in coda.
        candidati = [raw]
        if preferisci_lemma and len(raw) > 140:
            pezzi = [
                p.strip(" .;")
                for p in re.split(r"(?:\s+[-•]\s+|[;|]|\n+)", raw)
                if p and p.strip(" .;")
            ]
            if pezzi:
                candidati = pezzi + [raw]
        for cand in candidati:
            atom = _atomizza_frase_per_lab(cand, lab)
            regs = region_labels_da_testo(atom)
            score = (
                _punteggio_frase_con_lemma(atom)
                if preferisci_lemma
                else _punteggio_frase_clinica(atom)
            )
            if regs == {lab}:
                score += 12
            elif lab in regs and len(regs) <= 2:
                score += 4
            elif lab not in regs:
                score -= 6
            # Frasi dedicate post-lead (es. «La lombalgia si manifesta…») battono il mashup.
            if not _RX_PREFIX_PRESENTAZIONE.match(cand) and not re.match(
                r"(?i)^(?:il\s+|la\s+)?paziente\b", cand
            ):
                score += 5
            # Penalizza mashup lunghi senza lemma tipizzato.
            if preferisci_lemma and len(atom) > 160 and score < 25:
                score -= 8
            scored.append((score, atom or cand))
    if not scored:
        return ""
    best = max(scored, key=lambda x: x[0])[1]
    return _prima_frase_significativa(best, max_len=200)


def _prossimo_problema_n(soap: Any, codici: List[dict]) -> int:
    nums: List[int] = []
    for p in _parse_assessment(soap).get("problemi_clinici") or []:
        if isinstance(p, dict):
            try:
                nums.append(int(p.get("problema_n")))
            except (TypeError, ValueError):
                pass
    for c in codici:
        if isinstance(c, dict):
            try:
                nums.append(int(c.get("problema_n")))
            except (TypeError, ValueError):
                pass
    return (max(nums) if nums else 0) + 1


def _voce_p1_copre_regione(row: dict, lab: str, soap: Any) -> bool:
    """True se la riga P1/dinamica copre già il distretto ``lab``."""
    if not isinstance(row, dict) or not lab:
        return False
    try:
        from core.codici_ambito_clinico import AMBITO_DINAMICO, classifica_ambito_codice_soap

        if classifica_ambito_codice_soap(row, _problemi_by_n(soap)) != AMBITO_DINAMICO:
            return False
    except Exception:
        pass
    explicit = str(row.get("regione_anatomica") or "").strip().lower()
    if explicit == lab:
        return True
    regs = set(regioni_condizione_codice(row) or set())
    mot = str(row.get("motivazione") or "")
    if mot:
        regs |= region_labels_da_testo(mot)
    return lab in regs


def _voce_bloccata_sync_lemma(row: dict) -> bool:
    """Lock / conferma operatore: non riscrivere lemma/codice da S."""
    if not isinstance(row, dict):
        return True
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(row):
            return True
    except Exception:
        pass
    if row.get("confermato_umano"):
        return True
    if str(row.get("stato_pipeline") or "").strip().lower() == "confermato_umano":
        return True
    return False


def riallinea_lemma_p1_da_subjective(soap: Any, codici: Any) -> Any:
    """
    Su P1 già presenti: se S attesta un lemma tipizzato (es. capsulite) e il codice
    della riga è un near-pain/distretto (es. Metatarsalgia FB54.4), aggiorna
    ``condizione``/``motivazione`` dal grezzo S e svuota il codice mismatch.

    Necessario per **S → Codici** / ``normalizza``: ``sanitizza_*`` da sola guarda
    solo i campi riga; se Gemini ha già scritto «Metatarsalgia» il lemma S non entra.
    Legge ``descrizione_sintomi`` + ``storia_clinica`` (diagnosi in anamnesi).
    """
    if not isinstance(codici, list) or not isinstance(soap, dict):
        return codici

    testo = _testo_subjective_per_riallinea_lemma(soap)
    if not testo.strip():
        return codici

    # Solo distretti già coperti da P1: non “agganciare” APR orfani senza riga.
    coperte_p1 = _regioni_coperte_p1(codici, soap)
    regioni_s = region_labels_da_testo(testo)
    if not regioni_s:
        return codici
    regioni_s = set(regioni_s) & set(coperte_p1)
    if "lombare" in regioni_s:
        regioni_s.discard("dorso")
    if not regioni_s:
        return codici

    try:
        from core.codici_associazione_regole import (
            blob_codice_voce,
            blob_condizione_per_lemma,
            lemma_dominante_da_testo,
            sanitizza_voce_per_regole_associazione,
            valida_lemma_condizione_vs_codice,
        )
    except Exception:
        return codici

    out = list(codici)
    for lab in sorted(regioni_s):
        # preferisci_lemma: capsulite in storia batte «dolore/gonfiore» in DS.
        frase = _estrai_frase_per_regione(testo, lab, preferisci_lemma=True)
        if not frase:
            continue
        # Solo segmento del distretto: il fallback=testo intero farebbe vincere
        # «capsulite» (prima in catalogo) anche su lombare/collo in lead mashup.
        frase_atom = _atomizza_frase_per_lab(frase, lab) or frase
        fam_s = lemma_dominante_da_testo(frase_atom)
        if not fam_s:
            continue
        preferred = _condizione_preferita_per_regione(lab, frase_atom, frase_atom)
        lemma_s_blob = f"{preferred} {frase_atom}".strip()

        for idx, row in enumerate(out):
            if not _voce_p1_copre_regione(row, lab, soap):
                continue
            if _voce_bloccata_sync_lemma(row):
                continue

            fam_row = lemma_dominante_da_testo(blob_condizione_per_lemma(row))
            code_blob = blob_codice_voce(row)
            ok_code, why = valida_lemma_condizione_vs_codice(lemma_s_blob, code_blob)
            stem_s = str(fam_s.get("stem") or "")
            stem_row = str((fam_row or {}).get("stem") or "")
            lemma_assente_in_riga = bool(stem_s) and stem_s != stem_row
            if ok_code and not lemma_assente_in_riga:
                continue

            fixed = dict(row)
            if preferred:
                fixed["condizione"] = preferred
            if frase_atom and (
                lemma_assente_in_riga
                or "capsul" in frase_atom.lower()
                or len(str(fixed.get("motivazione") or "")) < 12
            ):
                fixed["motivazione"] = frase_atom[:500]
            if not str(fixed.get("regione_anatomica") or "").strip():
                fixed["regione_anatomica"] = lab
            # Forza traccia sync anche se origine era già valorizzata (gemini/…):
            # così si vede che S→Codici ha riallineato, non un reintegro cieco.
            if lemma_assente_in_riga or not ok_code:
                fixed["origine_codifica"] = "riallineato_lemma_da_subjective"
            else:
                fixed["origine_codifica"] = (
                    fixed.get("origine_codifica") or "riallineato_lemma_da_subjective"
                )
            fixed["pipeline_nota"] = (
                f"Lemma S «{stem_s}» vs codice riga: aggiornato da subjective "
                f"({why if not ok_code else 'LEMMA_UPGRADE'})."
            )
            if code_blob and not ok_code:
                fixed = sanitizza_voce_per_regole_associazione(fixed)
            elif code_blob and lemma_assente_in_riga:
                # Condizione era near-pain (Metatarsalgia) senza lemma S → rivaluta
                ok2, _ = valida_lemma_condizione_vs_codice(
                    blob_condizione_per_lemma(fixed), code_blob
                )
                if not ok2:
                    fixed = sanitizza_voce_per_regole_associazione(fixed)
            out[idx] = fixed
    return out


def _inventario_domini_da_testo_s(testo: str) -> Set[str]:
    """Domini inventario sintomatici attestati in ``descrizione_sintomi`` (corpus-general)."""
    t = str(testo or "").strip()
    if not t:
        return set()
    try:
        from core.s_clinical_inventory import inventario_domini_sintomatici

        return set(inventario_domini_sintomatici(t) or [])
    except Exception:
        return set()


def _regioni_da_inventario_domini(domini: Set[str]) -> Set[str]:
    out: Set[str] = set()
    for d in domini or set():
        lab = _INVENTORY_DOMAIN_TO_REGIONE.get(str(d or "").strip().lower())
        if lab:
            out.add(lab)
    return out


def _frase_solo_migliorata_o_risolta(frase: str) -> bool:
    f = str(frase or "").strip()
    if not f:
        return True
    if _RX_SEGMENTO_MIGLIORATO.search(f):
        return True
    if _RX_FRASE_SINTOMO_RISOLTO.search(f):
        return True
    if re.search(
        r"(?i)\b(?:sintomo\s+miglior|migliorat\w*\s+dopo|non\s+pi[uù]\s+present|"
        r"risolt\w*|scompars\w*|passat\w*\s+dopo)\b",
        f,
    ):
        return True
    return False


def _norm_lato_token(tok: str) -> str:
    t = str(tok or "").lower()
    if t.startswith("sinistr") or t in ("sx",):
        return "sinistra"
    if t.startswith("destr") or t in ("dx",):
        return "destra"
    return ""


def _lato_in_testo_ancorato(blob: str, lab: str) -> str:
    """
    Lato solo se attestato nel blob atomico del distretto.

    Se compaiono sia dx sia sx nel blob (mashup lead), non inventare:
    prendi il lato più vicino al token anatomico del ``lab``.
    """
    t = str(blob or "")
    if not t or not lab:
        return ""
    hits = list(_RX_LATO_VOCE.finditer(t))
    if not hits:
        return ""
    if len(hits) == 1:
        return _norm_lato_token(hits[0].group("s"))
    # Più lati: ancora al token regione se presente nel blob.
    rx = _RX_FRASE_PER_LAB.get(lab)
    anchors = list(rx.finditer(t)) if rx else []
    if not anchors:
        return ""  # mashup ambiguo senza ancora → niente lato
    best = None
    best_dist = 10**9
    for am in anchors:
        a_mid = (am.start() + am.end()) // 2
        for hm in hits:
            d = abs(((hm.start() + hm.end()) // 2) - a_mid)
            if d < best_dist:
                best_dist = d
                best = hm
    if best is None or best_dist > 48:
        return ""
    return _norm_lato_token(best.group("s"))


def _lato_per_regione_da_s(testo: str, lab: str) -> str:
    """Lateralità evidence-gated (destra/sinistra) per distretto; mai inventata.

    Solo atomi del distretto (frase dedicata / segmento lead). Niente finestra
    larga sul testo intero né inventario a window 80 (spillover «piede destro»
    → lombare).
    """
    t = str(testo or "")
    if not t or not lab:
        return ""
    frase = _estrai_frase_per_regione(t, lab) or ""
    lato = _lato_in_testo_ancorato(frase, lab)
    if lato:
        return lato
    # Atom del lead mashup «A, B e C» se la frase dedicata non ha lato.
    lead0 = t.split(".")[0].strip() if t else ""
    if lead0:
        atom = _atomizza_frase_per_lab(lead0, lab)
        if atom and lab in region_labels_da_testo(atom):
            return _lato_in_testo_ancorato(atom, lab)
    return ""


def regioni_sintomatiche_da_subjective(soap: Any) -> Set[str]:
    """
    Gate deterministico: distretti sintomatici attuali in ``descrizione_sintomi``.

    Unione di ``region_labels_da_testo`` (su testo filtrato anti-risolti) e
    inventario domini corpus-general mappato a regioni Codici. ICD non richiesto.
    """
    raw = _subjective_motivo_testo(soap)
    if not str(raw or "").strip():
        return set()
    attuali = _testo_motivi_attuali_subjective(raw)
    regioni: Set[str] = set(region_labels_da_testo(attuali) or [])
    # Inventario sul grezzo S (anche frasi con formicolio/parestesia attuali
    # che il filtro anti-secondarie potrebbe aver tagliato).
    inv_regs = _regioni_da_inventario_domini(_inventario_domini_da_testo_s(raw))
    for lab in inv_regs:
        frase_a = _estrai_frase_per_regione(attuali, lab) if attuali else ""
        frase_r = _estrai_frase_per_regione(raw, lab) if not frase_a else ""
        frase = frase_a or frase_r
        if frase and _frase_solo_migliorata_o_risolta(frase):
            continue
        if not frase and lab not in regioni:
            # Inventario ha visto il dominio ma regex frase fallisce: tieni se
            # non è chiaramente solo «migliorato» nel raw.
            if _frase_solo_migliorata_o_risolta(raw) and lab not in region_labels_da_testo(
                attuali or ""
            ):
                continue
        regioni.add(lab)
    if "lombare" in regioni:
        regioni.discard("dorso")
    return regioni


def gap_domini_p1_da_subjective(soap: Any, codici: Any) -> Set[str]:
    """Regioni in S senza ≥1 voce P1 Attuale (condizione+distretto; ICD null ok)."""
    if not isinstance(soap, dict):
        return set()
    needed = regioni_sintomatiche_da_subjective(soap)
    if not needed:
        return set()
    coperte = _regioni_coperte_p1(list(codici or []), soap) if isinstance(codici, list) else set()
    return {lab for lab in needed if lab not in coperte}


def _candidati_icd_per_regione(testo: str, lab: str, frase: str) -> List[str]:
    """Solo atomi ancorati al distretto target — vietato fallback lead alieno."""
    out: List[str] = []
    seen: Set[str] = set()

    def _add(cand: str) -> None:
        c = str(cand or "").strip()
        if not c:
            return
        key = c.lower()
        if key in seen:
            return
        regs = region_labels_da_testo(c)
        if regs and lab not in regs:
            return
        seen.add(key)
        out.append(c)

    _add(frase)
    lead0 = testo.split(".")[0].strip() if testo else ""
    if lead0:
        atom_lead = _atomizza_frase_per_lab(lead0, lab)
        if atom_lead and lab in region_labels_da_testo(atom_lead):
            _add(atom_lead)
    return out


def _applica_lato_a_voce(voce: dict, lato: str) -> None:
    if not lato or not isinstance(voce, dict):
        return
    voce["lato"] = lato
    voce["laterality"] = lato
    if not str(voce.get("localizzazione_distretto") or "").strip():
        lab = str(voce.get("regione_anatomica") or "").strip()
        voce["localizzazione_distretto"] = f"{lab} {lato}".strip() if lab else lato


def integra_motivi_p1_da_subjective(soap: Any, codici: Any) -> Any:
    """
    Gate deterministico P1: ogni dominio sintomatico in ``descrizione_sintomi``
    → ≥1 voce Attuale (condizione + distretto + lato se attestato; ICD null ok).

    Usa inventario domini corpus-general (stesso di S) oltre a
    ``region_labels_da_testo``. Non riscrive S/O.

    In coda: ``riallinea_lemma_p1_da_subjective`` corregge righe già presenti
    con codice near-pain ≠ lemma attestato in S (path Sync S→Codici).
    """
    if not isinstance(codici, list) or not isinstance(soap, dict):
        return codici

    raw = _subjective_motivo_testo(soap)
    testo = _testo_motivi_attuali_subjective(raw)
    if not str(raw or "").strip() and not testo.strip():
        return codici

    regioni_s = regioni_sintomatiche_da_subjective(soap)
    if not regioni_s:
        return codici

    out = list(codici)
    _atomizza_motivazioni_mashup_in_codici(out)
    coperte = _regioni_coperte_p1(out, soap)
    next_pn = _prossimo_problema_n(soap, out)
    probl_by_n = _problemi_by_n(soap)
    # Testo per frase/lato: preferisci filtrato; fallback raw per domini inventario
    # (es. formicolio mano attuale) non presenti nel filtro anti-secondarie.
    testo_frasi = testo if testo.strip() else raw

    for lab in sorted(regioni_s):
        if lab in coperte:
            continue
        # Non inventare voci da regioni solo baseline (addome chirurgico) se non in S attuale
        if lab == "addome" and not re.search(
            r"(?i)\b(addom|addome|addominal|intervento\s+addom|chirurgia\s+addom)\b",
            testo_frasi,
        ):
            continue

        frase = _estrai_frase_per_regione(testo_frasi, lab)
        if not frase and raw and raw != testo_frasi:
            frase_raw = _estrai_frase_per_regione(raw, lab)
            if frase_raw and not _frase_solo_migliorata_o_risolta(frase_raw):
                frase = frase_raw
        if not frase:
            # Inventario attesta il dominio ma regex frase fallisce → label stabile.
            inv_ok = lab in _regioni_da_inventario_domini(
                _inventario_domini_da_testo_s(raw or testo_frasi)
            )
            if not inv_ok:
                continue
            frase = str(_LABEL_IT_PER_REGIONE.get(lab) or lab)
        if _frase_solo_migliorata_o_risolta(frase):
            continue

        lato = _lato_per_regione_da_s(raw or testo_frasi, lab)

        # fallback=frase (non testo intero): evita lemma dominante alieno da mashup S.
        voce = {
            "condizione": _condizione_preferita_per_regione(lab, frase, frase),
            "motivazione": frase,
            "fonte_codifica": "sintomi_anamnesi",
            "tipo": "attuale",
            "tipo_problema_suggested": "attuale",
            "problema_n": next_pn,
            "origine_codifica": "integrato_da_subjective",
            "stato_temporale": "nuovo",
            "regione_anatomica": lab,
        }
        _applica_lato_a_voce(voce, lato)
        # ICD best-effort; null ok — mai risolvere da atomo di altro distretto.
        try:
            from core.codici_selezione_da_soap import risolvi_codice_icd

            resolved = None
            for cand in _candidati_icd_per_regione(testo_frasi or raw, lab, frase):
                resolved = risolvi_codice_icd(
                    cand, contesto=cand, tipo="attuale", vas=None
                )
                if resolved and str(resolved.get("codice") or "").strip():
                    break
            if resolved and str(resolved.get("codice") or "").strip():
                for k in (
                    "codice",
                    "codice_icd11",
                    "descrizione_codice",
                    "descrizione",
                    "codice_candidati",
                    "verificato_lookup_locale",
                    "salta_verifica_who",
                ):
                    if resolved.get(k) is not None:
                        voce[k] = resolved[k]
                # Fonte resta sintomi_anamnesi (non tabella_icd_locale): è un motivo S.
        except Exception:
            pass
        # Controller overlap: non append cieco se distretto/concetto già in Codici
        # (anche se riga esistente è «sintomo risolto»).
        # ICF/P3 (esame O) non sostituisce un motivo S → ICD mancante.
        try:
            from core.codici_ambito_clinico import (
                AMBITO_VALUTAZIONE_O,
                classifica_ambito_codice_soap,
            )
            from core.codici_overlap_controller import trova_sovrapposizione_in_codici

            hit = trova_sovrapposizione_in_codici(out, voce)
            if hit:
                row_hit = hit.get("voce") if isinstance(hit.get("voce"), dict) else {}
                if classifica_ambito_codice_soap(row_hit, probl_by_n) == AMBITO_VALUTAZIONE_O:
                    hit = None
                # Stesso stem ICD da lead alieno non deve bloccare un altro distretto:
                # se hit è «stesso codice» ma regioni disgiunte → ignora e tieni P1 senza ICD.
                elif hit and lab not in (
                    set(region_labels_da_testo(str(row_hit.get("motivazione") or "")))
                    | set(region_labels_da_testo(str(row_hit.get("condizione") or "")))
                    | (
                        {str(row_hit.get("regione_anatomica") or "").strip().lower()}
                        - {""}
                    )
                ):
                    # Svuota codice spurio e riprova senza overlap-per-codice.
                    for k in (
                        "codice",
                        "codice_icd11",
                        "descrizione_codice",
                        "descrizione",
                        "codice_candidati",
                    ):
                        voce.pop(k, None)
                    hit = trova_sovrapposizione_in_codici(out, voce)
                    if hit:
                        row_hit = hit.get("voce") if isinstance(hit.get("voce"), dict) else {}
                        if classifica_ambito_codice_soap(row_hit, probl_by_n) == AMBITO_VALUTAZIONE_O:
                            hit = None
            if hit:
                coperte.add(lab)
                continue
        except Exception:
            pass
        out.append(voce)
        coperte.add(lab)
        next_pn += 1

    # Vestibolare / sballo attestato in S ma senza P1 dedicato
    out, next_pn = _integra_p1_vestibolare_da_subjective(
        soap, out, testo=testo_frasi or raw, next_pn=next_pn, probl_by_n=probl_by_n
    )

    # Righe già presenti (es. Metatarsalgia su distretto piede): lemma S → svuota mismatch.
    out = riallinea_lemma_p1_da_subjective(soap, out)
    # Riempi lato mancante su P1 già presenti se S lo attesta.
    for row in out:
        if not isinstance(row, dict):
            continue
        if str(row.get("lato") or row.get("laterality") or "").strip():
            continue
        lab = str(row.get("regione_anatomica") or "").strip().lower()
        if not lab:
            regs = regioni_condizione_codice(row) or region_labels_da_testo(
                str(row.get("motivazione") or "")
            )
            if len(regs) == 1:
                lab = next(iter(regs))
        if not lab:
            continue
        lato = _lato_per_regione_da_s(raw or testo_frasi, lab)
        if lato:
            _applica_lato_a_voce(row, lato)
    return out


_RX_VESTIBOLARE_S = re.compile(
    r"(?i)\b(?:sballo|sbarello|vertigin\w*|ubriac\w*)\b|"
    r"instabilit\w*.{0,50}(?:intern|ubriac|vestibol|sballo|cervic)|"
    r"(?:sballo|vertigin|ubriac).{0,60}instabilit|"
    r"pressione\s+alla\s+testa.{0,60}(?:sballo|instabil|vertigin)|"
    r"ritardo\s+(?:nella\s+)?vista"
)


def _p1_copre_vestibolare(codici: List[dict]) -> bool:
    for c in codici:
        if not isinstance(c, dict):
            continue
        blob = " ".join(
            str(c.get(k) or "")
            for k in (
                "condizione",
                "motivazione",
                "descrizione_codice",
                "descrizione",
                "diagnosis",
            )
        )
        if _RX_VESTIBOLARE_S.search(blob):
            return True
    return False


def _integra_p1_vestibolare_da_subjective(
    soap: Any,
    codici: List[dict],
    *,
    testo: str,
    next_pn: int,
    probl_by_n: Dict[Any, dict],
) -> Tuple[List[dict], int]:
    """Aggiunge P1 evidence-gated per sballo/vestibolare se presente in S e assente nei P1."""
    if not _RX_VESTIBOLARE_S.search(testo):
        return codici, next_pn
    if _p1_copre_vestibolare(codici):
        return codici, next_pn
    m = _RX_VESTIBOLARE_S.search(testo)
    # Frase breve intorno al marker
    start = max(0, (m.start() if m else 0) - 40)
    end = min(len(testo), (m.end() if m else 0) + 120)
    frase = _prima_frase_significativa(testo[start:end], max_len=160)
    if not frase or len(frase) < 12:
        frase = (
            "Sensazione di instabilità/sballo con componenti vestibolari "
            "riferite dal paziente."
        )
    voce = {
        "condizione": "Instabilità/sballo vestibolare",
        "motivazione": frase,
        "fonte_codifica": "sintomi_anamnesi",
        "tipo": "attuale",
        "tipo_problema_suggested": "attuale",
        "problema_n": next_pn,
        "origine_codifica": "integrato_da_subjective_vestibolare",
        "stato_temporale": "nuovo",
        # Non usare «collo»: overlap controller collasserebbe su cervicalgia già presente.
        "localizzazione_distretto": "cervico-vestibolare",
    }
    # Copertura già verificata da ``_p1_copre_vestibolare`` (lemma, non solo distretto).
    out = list(codici)
    out.append(voce)
    return out, next_pn + 1


_RX_ASR_TIMESTAMP = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
_RX_ASR_BRACKET_TS = re.compile(r"\[[\d:]+\]")
_RX_ASR_SPEAKER = re.compile(
    r"(?m)^(?:Operatore|Paziente|Speaker|Medico|Fisioterapista|Terapista)\s*:",
    re.I,
)

_ORDINE_REGIONI_S: Tuple[str, ...] = (
    "collo",
    "ginocchio",
    "atm_trigemino",
    "masticazione",
    "anca",
    "lombare",
    "dorso",
    "torace",
    "spalla",
    "mano_polso",
    "caviglia",
    "piede",
    "tallone",
    "gomito",
    "addome",
)


def sembrerebbe_trascrizione_grezza(text: str) -> bool:
    """True se il testo sembra ASR grezzo (timestamp, speaker, bracket time)."""
    t = str(text or "").strip()
    if not t:
        return False
    ts = _RX_ASR_TIMESTAMP.findall(t)
    if len(ts) >= 2:
        return True
    if _RX_ASR_BRACKET_TS.search(t):
        return True
    if _RX_ASR_SPEAKER.search(t) and _RX_ASR_TIMESTAMP.search(t):
        return True
    return False


def estratto_sintomi_riferiti_subjective(soap: Any) -> str:
    """Testo S (motivo/sintomi attuali) depurato da segmenti risolti o secondari."""
    return _testo_motivi_attuali_subjective(_subjective_motivo_testo(soap))


def _regioni_codice_dinamico(item: dict, probl_by_n: Dict[Any, dict]) -> Set[str]:
    from core.codici_ambito_clinico import AMBITO_DINAMICO, classifica_ambito_codice_soap

    if not isinstance(item, dict):
        return set()
    if classifica_ambito_codice_soap(item, probl_by_n) != AMBITO_DINAMICO:
        return set()
    regioni = regioni_evidenza_codice(item, probl_by_n) | regioni_condizione_codice(item)
    pn = item.get("problema_n")
    if pn is not None and pn in probl_by_n:
        regioni |= region_labels_da_testo(str(probl_by_n[pn].get("descrizione") or ""))
    return regioni


def _regioni_per_allineamento_s(item: dict, probl_by_n: Dict[Any, dict]) -> Set[str]:
    """Distretti target per citazione da S: evidenza IT, non titolo WHO discordante."""
    if not isinstance(item, dict):
        return set()
    rc = regioni_condizione_codice(item)
    re_: Set[str] = set()
    mot = str(item.get("motivazione") or "").strip()
    if mot and not sembrerebbe_trascrizione_grezza(mot):
        re_ |= region_labels_da_testo(mot)
    pn = item.get("problema_n")
    if pn is not None and pn in probl_by_n:
        re_ |= region_labels_da_testo(str(probl_by_n[pn].get("descrizione") or ""))
    if rc and re_ and not (rc & re_):
        return re_
    out = rc | re_
    if out:
        return out
    ev = evidenza_testo_codice(item, probl_by_n)
    if ev and not sembrerebbe_trascrizione_grezza(ev):
        return region_labels_da_testo(ev)
    return set()


def citazione_da_subjective_per_codice(
    soap: Any, item: dict, probl_by_n: Dict[Any, dict]
) -> str:
    """Frase da ``descrizione_sintomi`` (S) per il distretto della voce codice."""
    testo = estratto_sintomi_riferiti_subjective(soap)
    if not testo.strip() or not isinstance(item, dict):
        return ""
    regioni_item = _regioni_per_allineamento_s(item, probl_by_n)
    if not regioni_item:
        return ""
    regioni_s = region_labels_da_testo(testo)
    matched = regioni_item & regioni_s
    if not matched:
        return ""
    for lab in _ORDINE_REGIONI_S:
        if lab in matched:
            frase = _estrai_frase_per_regione(testo, lab)
            if frase:
                return frase
    for lab in sorted(matched):
        frase = _estrai_frase_per_regione(testo, lab)
        if frase:
            return frase
    return ""


def citazione_da_storia_per_codice(
    soap: Any, item: dict, probl_by_n: Dict[Any, dict]
) -> str:
    """Frase da storia clinica / baseline (S) per voci P2."""
    try:
        from core.codici_anamnesi_baseline import anamnesi_baseline_testo_da_soap
    except Exception:
        return ""
    testo = anamnesi_baseline_testo_da_soap(soap)
    if not testo.strip() or not isinstance(item, dict):
        return ""
    regioni_item = _regioni_per_allineamento_s(item, probl_by_n) | regioni_condizione_codice(item)
    if not regioni_item:
        blob_item = " ".join(
            str(item.get(k) or "")
            for k in ("condizione", "descrizione_codice", "motivazione")
        )
        if _overlap_semantico_baseline(blob_item, testo):
            return _estrai_frase_semantica_baseline(blob_item, testo)
        return ""
    regioni_s = region_labels_da_testo(testo)
    matched = regioni_item & regioni_s
    if not matched:
        return ""
    for lab in _ORDINE_REGIONI_S:
        if lab in matched:
            frase = _estrai_frase_per_regione(testo, lab)
            if frase:
                return frase
    for lab in sorted(matched):
        frase = _estrai_frase_per_regione(testo, lab)
        if frase:
            return frase
    return ""


def _overlap_semantico_baseline(testo_codice: str, testo_storia: str) -> bool:
    try:
        from core.codici_sync_soap_s_o import _overlap_semantico

        return _overlap_semantico(testo_codice, testo_storia)
    except Exception:
        return False


def _estrai_frase_semantica_baseline(blob_codice: str, storia: str) -> str:
    from core.codici_anamnesi_baseline import _frasi_storia

    kw = {
        w.lower()
        for w in re.findall(r"[a-zàèéìòù]{5,}", blob_codice, flags=re.I)
        if w.lower() not in ("history", "pregresso", "baseline", "condizione")
    }
    if not kw:
        return ""
    for frase in _frasi_storia(storia):
        if sum(1 for w in kw if w in frase.lower()) >= min(2, len(kw)):
            try:
                from core.clinical_text_truncation import tronca_a_parola

                return tronca_a_parola(frase, 220, ellipsis=False)
            except Exception:
                return frase[:220].rsplit(" ", 1)[0].strip()
    return ""


def etichetta_sezione_citazione_codice(item: dict, probl_by_n: Dict[Any, dict]) -> str:
    """Etichetta UI per la sezione SOAP da cui proviene la citazione."""
    try:
        from core.codici_anamnesi_baseline import codice_e_voce_baseline_p2

        if codice_e_voce_baseline_p2(item, probl_by_n):
            return "Da Storia clinica / baseline (SOAP S)"
        from core.codici_ambito_clinico import AMBITO_VALUTAZIONE_O, classifica_ambito_codice_soap

        if classifica_ambito_codice_soap(item, probl_by_n) == AMBITO_VALUTAZIONE_O:
            return "Da Esame obiettivo (SOAP O)"
    except Exception:
        pass
    return "Da Sintomi riferiti (SOAP S)"


def preferisci_evidenza_da_subjective(
    soap: Any, item: dict, probl_by_n: Dict[Any, dict]
) -> str:
    """Evidenza italiana per UI: priorità S (storia per P2 baseline, sintomi per P1), poi campi codice."""
    try:
        from core.codici_anamnesi_baseline import (
            citazione_baseline_da_storia_clinica,
            codice_e_voce_baseline_p2,
        )

        if codice_e_voce_baseline_p2(item, probl_by_n):
            cit_b = citazione_baseline_da_storia_clinica(
                soap, item, problemi_by_n=probl_by_n
            )
            if cit_b:
                return cit_b
            for k in _CAMPI_EVIDENZA:
                v = item.get(k)
                if isinstance(v, str) and v.strip() and not sembrerebbe_trascrizione_grezza(v):
                    return v.strip()
            return ""
    except Exception:
        pass
    cit_s = citazione_da_subjective_per_codice(soap, item, probl_by_n)
    if cit_s:
        return cit_s
    if not isinstance(item, dict):
        return ""
    for k in _CAMPI_EVIDENZA:
        v = item.get(k)
        if isinstance(v, str) and v.strip() and not sembrerebbe_trascrizione_grezza(v):
            return v.strip()
    return ""


def _motivazione_va_riallineata(item: dict, nuova: str, probl_by_n: Dict[Any, dict]) -> bool:
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return False
    except Exception:
        pass
    if item.get("confermato_umano") or str(item.get("stato_pipeline") or "").strip().lower() == "confermato_umano":
        return False
    vecchia = str(item.get("motivazione") or "").strip()
    if not vecchia:
        return True
    if vecchia == nuova:
        return False
    if sembrerebbe_trascrizione_grezza(vecchia):
        return True
    for k in ("citazione_colloquio", "citazione_trascrizione", "riferimento_colloquio"):
        v = item.get(k)
        if isinstance(v, str) and v.strip() and sembrerebbe_trascrizione_grezza(v):
            return True
    if condizione_incoerente_con_evidenza(item, probl_by_n):
        return True
    if condizione_sottorappresenta_evidenza(vecchia, nuova):
        return True
    regioni_s_vecchia = region_labels_da_testo(vecchia)
    regioni_nuova = region_labels_da_testo(nuova)
    if regioni_nuova and regioni_s_vecchia and not (regioni_s_vecchia & regioni_nuova):
        return True
    return False


def riallinea_motivazioni_da_subjective(soap: Any, codici: Any) -> Any:
    """
    Allinea ``motivazione`` (e rimuove citazioni ASR) alle frasi in ``descrizione_sintomi``.
    Solo voci dinamiche P1 / sintomi_anamnesi — non tocca baseline né ICF terapista.
    """
    if not isinstance(codici, list) or not isinstance(soap, dict):
        return codici
    probl_by_n = _problemi_by_n(soap)
    for item in codici:
        if not isinstance(item, dict):
            continue
        if not _regioni_codice_dinamico(item, probl_by_n):
            continue
        nuova = citazione_da_subjective_per_codice(soap, item, probl_by_n)
        if not nuova:
            continue
        if not _motivazione_va_riallineata(item, nuova, probl_by_n):
            continue
        item["motivazione"] = nuova
        item["evidenza_allineata_da_subjective"] = True
        for k in ("citazione_colloquio", "citazione_trascrizione", "riferimento_colloquio"):
            v = item.get(k)
            if isinstance(v, str) and sembrerebbe_trascrizione_grezza(v):
                item.pop(k, None)
    return codici


# --- Diversità Motivazione (IT): un fatto clinico distinto per riga -----------------

_RX_MOTIV_APR_PREFIX = re.compile(
    r"(?i)^Da\s+(?:anamnesi\s+patologica|storia\s+clinica|interventi\s+chirurgici)"
    r"\s*\(SOAP\s*S\)\s*:\s*"
)
_RX_MOTIV_MED_DUMP = re.compile(
    r"(?i)\b(?:"
    r"medicazion\w*|terapia\s+farmacologic\w*|"
    r"euthyrox|eutirox|autorox|brufen|voltaren|nopurolo|"
    r"cardioaspirin\w*|aspirina|statine?|farmac\w*"
    r")\b"
)
_RX_MOTIV_APR_ATOM = re.compile(
    r"(?i)\b(?:"
    r"frattur\w*|intervent\w*\s+chirurg|protesi|trauma\w*|contusion\w*|"
    r"distorsion\w*|incidente\s+(?:auto|in\s+macchina|stradal)|"
    r"anamnesi\s+patologic|storia\s+clinica|psa\s+elevat|"
    r"ipertension\w*|ipercolesterol\w*|diabet\w*"
    r")\b"
)

_SYMPTOM_FACT_TYPES: Tuple[Tuple[str, re.Pattern], ...] = (
    ("masticazione", re.compile(r"(?i)\b(?:mastic|brux|digrign|mandibol|atm|lingua|mordersi)\b")),
    ("parestesia", re.compile(r"(?i)\b(?:parestes|addorment|formicol|intorpid|ulnar)\b")),
    ("rigidita", re.compile(r"(?i)\b(?:rigid|blocco|stiff|ipomobil)\b")),
    ("limitazione", re.compile(r"(?i)\b(?:limitaz|difficolt|imped|non\s+riesco)\b")),
    ("instabilita", re.compile(r"(?i)\b(?:instab|scricch|scrosc|sballo|vestibol)\b")),
    ("capsulite", re.compile(r"(?i)\b(?:capsulit|tendinit|metatars|alluce|primo\s+dito)\b")),
    ("dolore", re.compile(r"(?i)\b(?:dolor|algia|pain|fastid|tirare)\b")),
)

_HISTORY_FACT_TYPES: Tuple[Tuple[str, re.Pattern], ...] = (
    ("frattura", re.compile(r"(?i)\b(?:frattur|fracture|distacco\s+epifis)\b")),
    ("intervento", re.compile(r"(?i)\b(?:intervent\w*|chirurg|protesi|trasposizion|artroscop)\b")),
    ("trauma", re.compile(r"(?i)\b(?:trauma|incident|contusion|distorsion|botte)\b")),
    ("farmaco", re.compile(r"(?i)\b(?:farmac|medicaz|euthyr|brufen|aspirin|statin|voltaren)\b")),
    ("bite", re.compile(r"(?i)\b(?:\bbite\b|brux|digrign|paradenti)\b")),
    ("malattia", re.compile(r"(?i)\b(?:ipertens|diabet|colesterol|tiroide|psa|comorbid)\b")),
    ("imaging", re.compile(r"(?i)\b(?:risonanza|rmn?|radiograf|\brx\b|discopat)\b")),
)


def _voce_motivazione_bloccata(item: dict) -> bool:
    if not isinstance(item, dict):
        return True
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return True
    except Exception:
        pass
    if item.get("confermato_umano"):
        return True
    if str(item.get("stato_pipeline") or "").strip().lower() == "confermato_umano":
        return True
    if item.get("focus_griglia_operatore"):
        return True
    return False


def _codice_e_history_per_motivazione(item: dict, probl_by_n: Dict[Any, dict]) -> bool:
    """History/P2 solo da segnali strutturali — mai dalla sola motivazione (dump APR)."""
    if not isinstance(item, dict):
        return False
    tipo = str(item.get("tipo") or "").strip().lower()
    if tipo == "pregresso":
        return True
    if tipo == "attuale":
        # P1 dichiarato: non promuovere a history solo perché motivazione cita trauma/farmaci.
        return False
    amb = str(item.get("ambito_ui") or "").strip().lower()
    if amb in ("p1_attuali", "motivo_seduta") or amb.startswith("p1"):
        return False
    if amb in ("p2_baseline", "baseline_cronica", "p2") or amb.startswith("p2"):
        return True
    fc = str(item.get("fonte_codifica") or "").strip().lower()
    orig = str(item.get("origine_codifica") or "").strip().lower()
    if fc in (
        "anamnesi_remota_intervento",
        "anamnesi_patologica_remota",
        "core_anamnesi_baseline",
    ) or orig in (
        "core_anamnesi_baseline",
        "core_anamnesi_primo_colloquio",
        "integrato_da_storia_clinica",
        "intervento_chirurgico_da_anamnesi",
        "integrato_da_anamnesi_patologica",
    ):
        return True
    # Catalogo/regola baseline sulla condizione (non motivazione dump).
    try:
        from core.codici_anamnesi_baseline import codice_e_regola_baseline_structural

        probe = {
            "condizione": item.get("condizione"),
            "descrizione_codice": item.get("descrizione_codice"),
            "codice_icd11": item.get("codice_icd11") or item.get("codice"),
            "baseline_rule_name": item.get("baseline_rule_name"),
            "fonte_codifica": item.get("fonte_codifica"),
            "origine_codifica": item.get("origine_codifica"),
            "tipo": item.get("tipo"),
        }
        if codice_e_regola_baseline_structural(probe):
            return True
    except Exception:
        pass
    pn = item.get("problema_n")
    if pn is not None and pn in (probl_by_n or {}):
        if str((probl_by_n or {}).get(pn, {}).get("tipo") or "").strip().lower() == "pregresso":
            return True
    return False


def _codice_e_sintomo_per_motivazione(item: dict, probl_by_n: Dict[Any, dict]) -> bool:
    """P1 / sintomi attuali (non history, non ICF terapista puro)."""
    if not isinstance(item, dict) or _codice_e_history_per_motivazione(item, probl_by_n):
        return False
    fc = str(item.get("fonte_codifica") or "").strip().lower()
    if fc in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
        return False
    tipo = str(item.get("tipo") or "").strip().lower()
    if tipo == "attuale" or fc in ("sintomi_anamnesi", "icf_paziente"):
        return True
    amb = str(item.get("ambito_ui") or "").strip().lower()
    if amb in ("p1_attuali", "motivo_seduta") or amb.startswith("p1"):
        return True
    try:
        from core.codici_ambito_clinico import AMBITO_DINAMICO, classifica_ambito_codice_soap

        return classifica_ambito_codice_soap(item, probl_by_n) == AMBITO_DINAMICO
    except Exception:
        return tipo in ("", "attuale")


def _subtype_da_patterns(text: str, patterns: Tuple[Tuple[str, re.Pattern], ...]) -> str:
    t = str(text or "")
    if not t.strip():
        return "vuoto"
    for name, rx in patterns:
        if rx.search(t):
            return name
    return "altro"


def _regioni_voce_motivazione(item: dict, probl_by_n: Dict[Any, dict]) -> Set[str]:
    regs: Set[str] = set()
    explicit = str(item.get("regione_anatomica") or "").strip().lower()
    if explicit:
        regs.add(explicit)
    regs |= regioni_condizione_codice(item)
    mot = str(item.get("motivazione") or "")
    if mot:
        regs |= region_labels_da_testo(mot)
    try:
        regs |= _regioni_per_allineamento_s(item, probl_by_n)
    except Exception:
        pass
    return {r for r in regs if r}


def _fact_key_motivazione(item: dict, probl_by_n: Dict[Any, dict]) -> Tuple[Any, ...]:
    """Chiave clinica invariante a lingua: (kind, regioni, subtype|lemmas).

    Collisione = stesso cluster sintomo/storia anche se IT vs EN / parafrasi.
    Regola baseline catalogo solo su **history/P2** (non su P1 sintomo).
    """
    if not isinstance(item, dict):
        return ("other", frozenset(), "vuoto")
    is_hist = _codice_e_history_per_motivazione(item, probl_by_n)
    is_sym = _codice_e_sintomo_per_motivazione(item, probl_by_n)
    # Catalogo baseline → stesso fatto solo per history (evita DA0E.7→brux su P1).
    if is_hist:
        try:
            rname = _baseline_rule_name_canonica(item)
        except Exception:
            rname = str(item.get("baseline_rule_name") or "").strip()
        if rname and not rname.startswith(("apr_atom:", "intervento_libero:")):
            return ("history", frozenset({"rule:" + rname}), rname)
    mot = str(item.get("motivazione") or "").strip()
    cond = str(item.get("condizione") or "").strip()
    try:
        blob = _blob_clinico_voce(item)
        regs = frozenset(_regioni_canoniche_voce(item, probl_by_n))
        lemmas = _clinical_lemmas_da_testo(blob)
    except Exception:
        blob = f"{mot} {cond}".strip()
        regs = frozenset(_regioni_voce_motivazione(item, probl_by_n))
        lemmas = frozenset()
    if is_hist:
        sub = _subtype_da_patterns(blob, _HISTORY_FACT_TYPES)
        if lemmas:
            return ("history", regs, frozenset({sub}) | lemmas)
        return ("history", regs, sub)
    if is_sym:
        sub = _subtype_da_patterns(blob, _SYMPTOM_FACT_TYPES)
        # Diversità P1: subtype sintomo (masticazione vs dolore) — lemmi solo refine.
        return ("symptom", regs, sub)
    # ICF / altro: fingerprint su attività + distretto
    fc = str(item.get("fonte_codifica") or "").strip().lower()
    code = str(
        item.get("codice_icf") or item.get("codice_icd11") or item.get("codice") or ""
    ).strip().upper()
    return (
        "icf" if fc.startswith("icf") or code.startswith("D") else "other",
        regs,
        code or _subtype_da_patterns(blob, _SYMPTOM_FACT_TYPES),
    )


def _motivazione_e_dump_apr_med(mot: str) -> bool:
    """True se la motivazione è dump APR/farmaci (non un fatto sintomatico atomico)."""
    t = str(mot or "").strip()
    if not t:
        return False
    if _RX_MOTIV_APR_PREFIX.match(t):
        return True
    if _RX_MOTIV_MED_DUMP.search(t) and (
        _RX_MOTIV_APR_ATOM.search(t) or len(_RX_MOTIV_MED_DUMP.findall(t)) >= 2
    ):
        return True
    # Mash multi-atomo APR in una sola riga (intervento + frattura + trauma…)
    atoms = _RX_MOTIV_APR_ATOM.findall(t)
    if len(atoms) >= 3:
        return True
    # Elenco bullet / newline = dump, non citazione singola
    if t.count("\n") >= 2 and _RX_MOTIV_APR_ATOM.search(t):
        return True
    return False


def _strip_prefisso_soap_motivazione(mot: str) -> str:
    return _RX_MOTIV_APR_PREFIX.sub("", str(mot or "")).strip()


def _atomi_clinici_testo(testo: str) -> List[str]:
    """Spezza S/storia in atomi clinici (frasi / bullet) senza inventare."""
    raw = str(testo or "").strip()
    if not raw:
        return []
    # Bullet «- …» (anche in testa riga) + frasi.
    parts = re.split(r"(?:(?:^|\n)\s*[-•]\s+)|(?<=[.!;])\s+|\n+", raw)
    out: List[str] = []
    seen: Set[str] = set()
    for p in parts:
        s = " ".join(str(p or "").strip(" -–—;").split())
        if len(s) < 8:
            continue
        # Scarta mash multi-evento residuo
        if len(_RX_MOTIV_APR_ATOM.findall(s)) >= 3:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


def _condizione_assente_in_motivazione(item: dict, mot_body: str) -> bool:
    """True se il distretto della condizione non compare nella motivazione."""
    cond_regs = regioni_condizione_codice(item)
    body = str(mot_body or "").lower()
    if not cond_regs or not body:
        return False
    if cond_regs & region_labels_da_testo(body):
        return False
    # Token lab grezzi (cavigl, radio, …) se region_labels non marca la motivazione.
    for lab in cond_regs:
        tok = str(lab or "").strip().lower()
        if not tok:
            continue
        if tok in body or tok[:5] in body:
            return False
        # sinonimi minimi
        if tok == "caviglia" and re.search(r"(?i)\b(?:cavigl|ankle|malleol)\b", body):
            return False
        if tok == "mano_polso" and re.search(r"(?i)\b(?:polso|radio|ulna|scafoide|mano)\b", body):
            return False
    return True


def _ricita_motivazione_sintomo(
    soap: Any, item: dict, probl_by_n: Dict[Any, dict], *, avoid_keys: Set[Tuple[Any, ...]]
) -> str:
    """Citazione da descrizione_sintomi distinta dagli avoid_keys."""
    testo = estratto_sintomi_riferiti_subjective(soap)
    if not testo.strip():
        return ""
    regs = _regioni_per_allineamento_s(item, probl_by_n) | regioni_condizione_codice(item)
    cond_blob = " ".join(
        str(item.get(k) or "")
        for k in ("condizione", "motivazione", "regione_anatomica", "localizzazione_distretto")
    )
    candidates: List[str] = []
    # Se distretto noto: solo frasi di quel distretto (no spill cervicale→voce).
    labs = list(regs) if regs else list(_ORDINE_REGIONI_S)
    for lab in labs:
        fr = _estrai_frase_per_regione(testo, lab)
        if fr:
            candidates.append(fr)
    if not regs:
        candidates.extend(_atomi_clinici_testo(testo))
    # Preferisci atomi che citano il distretto della riga
    ranked: List[Tuple[int, str]] = []
    for cand in candidates:
        c = cand.strip()
        if len(c) < 8:
            continue
        probe = dict(item)
        probe["motivazione"] = c
        key = _fact_key_motivazione(probe, probl_by_n)
        if key in avoid_keys:
            continue
        score = 0
        c_regs = region_labels_da_testo(c)
        if regs and (regs & c_regs):
            score += 10
        elif regs and c_regs and not (regs & c_regs):
            continue  # distretto alieno: non candidare
        if regioni_condizione_codice(item) & c_regs:
            score += 5
        # Overlap lessicale con condizione/label (mal di testa, voce…)
        cond_toks = {
            w
            for w in re.findall(r"[a-zàèéìòù]{4,}", cond_blob.lower())
            if w
            not in {
                "dolore",
                "problema",
                "disturbo",
                "limitazione",
                "paziente",
                "storia",
            }
        }
        c_toks = set(re.findall(r"[a-zàèéìòù]{4,}", c.lower()))
        if cond_toks & c_toks:
            score += 6
        ranked.append((score, c))
    if not ranked:
        return ""
    ranked.sort(key=lambda x: (-x[0], -len(x[1])))
    # Con distretto noto richiedi score > 0 (match regione o lemma)
    if regs and ranked[0][0] <= 0:
        return ""
    return ranked[0][1][:500]


def _ricita_motivazione_history(
    soap: Any, item: dict, probl_by_n: Dict[Any, dict], *, avoid_keys: Set[Tuple[Any, ...]]
) -> str:
    """Citazione da storia clinica distinta e allineata al distretto/titolo."""
    try:
        from core.codici_anamnesi_baseline import anamnesi_baseline_testo_da_soap
    except Exception:
        return ""
    storia = anamnesi_baseline_testo_da_soap(soap)
    if not storia.strip():
        return ""
    # Preferisci atomi bullet; citazione grezza solo se già atomica.
    atoms = _atomi_clinici_testo(storia)
    cit = citazione_da_storia_per_codice(soap, item, probl_by_n)
    cit_clean = _strip_prefisso_soap_motivazione(cit).strip() if cit else ""
    candidates: List[str] = list(atoms)
    if cit_clean and len(_RX_MOTIV_APR_ATOM.findall(cit_clean)) < 3 and "\n" not in cit_clean:
        candidates.insert(0, cit_clean)
    cond_regs = regioni_condizione_codice(item) | {
        str(item.get("regione_anatomica") or "").strip().lower()
    }
    cond_regs = {r for r in cond_regs if r}
    ranked: List[Tuple[int, str]] = []
    for cand in candidates:
        c = _strip_prefisso_soap_motivazione(cand).strip()
        if len(c) < 8 or len(c) > 280:
            continue
        if c.count("\n") >= 1 or len(_RX_MOTIV_APR_ATOM.findall(c)) >= 3:
            continue
        probe = dict(item)
        probe["motivazione"] = c
        key = _fact_key_motivazione(probe, probl_by_n)
        if key in avoid_keys:
            continue
        c_regs = region_labels_da_testo(c)
        score = 0
        if cond_regs and (cond_regs & c_regs):
            score += 12
        elif cond_regs and not _condizione_assente_in_motivazione(item, c):
            score += 8  # token lab presente anche senza region_labels
        elif cond_regs and c_regs and not (cond_regs & c_regs):
            score -= 8  # mismatch anatomico
        elif cond_regs and _condizione_assente_in_motivazione(item, c):
            score -= 6
        ranked.append((score, c))
    if not ranked:
        return ""
    ranked.sort(key=lambda x: (-x[0], -len(x[1])))
    best = ranked[0][1][:220]
    if ranked[0][0] <= 0:
        return ""
    # Motivazione (IT): atomo attestato; EN catalogo → Termine WHO, non qui.
    if best and not str(item.get("citazione_anamnesi") or "").strip():
        item["citazione_anamnesi"] = best[:220]
    if _testo_sembra_inglese_clinico(best):
        it = _motivazione_it_da_etichetta_en(item, best)
        return it[:220] if it else best
    return best


def _fallback_motivazione_da_condizione(item: dict) -> str:
    """Prefer IT atom / catalog IT label for Motivazione (IT) column."""
    it = _motivazione_it_canonica_voce(item)
    if it:
        return it[:220]
    cond = str(item.get("condizione") or "").strip()
    if cond and not _testo_sembra_inglese_clinico(cond):
        return cond[:220]
    return cond[:220] if cond else ""


# --- Motivazione IT + Termine WHO EN + taxonomy (region × event) dedupe ----------

# Event lemmas (bilingual) — tipo di evento clinico (fine → cascade family).
_EVENT_LEMMA_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    # Surgery cascade (fine lemmas first; family collapses prosthesis/arthroscopy/surgery)
    ("prosthesis", re.compile(
        r"(?i)\b(?:protesi|prosthes\w*|arthroplast\w*|artroplastic\w*)\b"
    )),
    ("arthroscopy", re.compile(
        r"(?i)\b(?:artroscop\w*|arthroscop\w*|meniscectom\w*)\b"
    )),
    ("surgery", re.compile(
        r"(?i)\b(?:intervent\w*|chirurg\w*|operat\w*|surgery|surgeries|"
        r"fixation|fissazion\w*|sintesi|ricostruzion\w*|reconstruction)\b"
    )),
    ("tendon", re.compile(r"(?i)\b(?:tendin\w*|tendon\w*)\b")),
    ("epiphyseal", re.compile(
        r"(?i)\b(?:epifis\w*|epiphys\w*|salter[\s-]?harris)\b"
    )),
    ("detach", re.compile(
        r"(?i)\b(?:distacc\w*|detach\w*|ruptur\w*|avulsion\w*|sfilacciament\w*)\b"
    )),
    ("fracture", re.compile(r"(?i)\b(?:frattur\w*|fractur\w*|broken\s+nose)\b")),
    ("hematoma", re.compile(
        r"(?i)\b(?:ematoma|hematoma|haematoma|intradural\w*|extradural\w*)\b"
    )),
    ("protrusion", re.compile(
        r"(?i)\b(?:protrusion\w*|protrus\w*|ernia\s+discale|disc\s+herniat\w*|"
        r"herniated\s+disc|bulging\s+disc)\b"
    )),
    ("sprain", re.compile(r"(?i)\b(?:distorsion\w*|sprain\w*)\b")),
    ("trauma", re.compile(
        r"(?i)\b(?:trauma\w*|contusion\w*|bruise|incident\w*|botte|concussion|"
        r"commozion\w*|cadut\w*)\b"
    )),
    # Diagnosis/disease (≠ surgery/prosthesis): coxartrosi / osteoarthritis.
    ("disease", re.compile(
        r"(?i)\b(?:coxartros\w*|gonartros\w*|osteoarthr\w*|osteoartros\w*)\b"
    )),
    ("pain", re.compile(r"(?i)\b(?:dolor\w*|pain|algia|fastid\w*|ache)\b")),
    ("stiffness", re.compile(r"(?i)\b(?:rigidit\w*|stiff\w*|blocco|ipomobil\w*)\b")),
    ("paresthesia", re.compile(
        r"(?i)\b(?:parestes\w*|formicol\w*|addorment\w*|intorpid\w*|numbness|tingling)\b"
    )),
    ("mastication", re.compile(
        r"(?i)\b(?:mastic\w*|brux\w*|digrign\w*|mandibol\w*|\batm\b|jaw)\b"
    )),
    ("drug", re.compile(
        r"(?i)\b(?:farmac\w*|medicaz\w*|euthyr\w*|eutirox|drug|therapy|"
        r"antiaggregant\w*|aspirin\w*|statin\w*|"
        r"metformin\w*|metformina|jardiance|ozempic|semaglutide|"
        r"liraglutide|gliflozin\w*|bulldog)\b"
    )),
    ("bite", re.compile(r"(?i)\b(?:\bbite\b|paradenti|occlusal\s+splint)\b")),
    ("imaging", re.compile(
        r"(?i)\b(?:risonanza|\brmn?\b|radiograf\w*|\brx\b|mri|x-?ray)\b"
    )),
    ("hypertension", re.compile(r"(?i)\b(?:ipertension\w*|hypertens\w*)\b")),
    ("diabetes", re.compile(r"(?i)\b(?:diabet\w*)\b")),
    ("cholesterol", re.compile(
        r"(?i)\b(?:ipercolesterol\w*|hypercholesterol\w*|hyperlipid\w*|colesterol\w*)\b"
    )),
)

# Diabetes-class drugs → same systemic×diabetes cascade even without «diabete» word.
_RX_DIABETES_DRUG = re.compile(
    r"(?i)\b(?:metformin\w*|metformina|jardiance|ozempic|semaglutide|"
    r"liraglutide|gliflozin\w*)\b"
)

# Anatomy lemmas (bilingual) — sede; alimentano le famiglie di regione.
_ANATOMY_LEMMA_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("face", re.compile(
        r"(?i)\b(?:faccial\w*|facial\w*|face|viso|cranio[-\s]?faccial\w*)\b"
    )),
    ("nasal", re.compile(r"(?i)\b(?:nas[oi]|nasal\w*|nose)\b")),
    ("cranio", re.compile(
        r"(?i)\b(?:cranic\w*|cranio\b|skull|cephalic|intracranial|"
        r"cerebr\w*|\bbrain\b)\b"
    )),
    ("shoulder", re.compile(
        r"(?i)\b(?:spalla|shoulder|cuffia|rotator\s+cuff|scapola|scapula)\b"
    )),
    ("humerus", re.compile(r"(?i)\b(?:omer\w*|humerus)\b")),
    ("elbow", re.compile(r"(?i)\b(?:gomito|elbow|epicondil)\b")),
    ("wrist", re.compile(r"(?i)\b(?:polso|wrist|mano|hand)\b")),
    ("scaphoid", re.compile(r"(?i)\b(?:scafoide|scaphoid)\b")),
    ("radius", re.compile(r"(?i)\b(?:\bradio\b|radius)\b")),
    ("ulna", re.compile(r"(?i)\b(?:\bulna\b)\b")),
    ("hip", re.compile(r"(?i)\b(?:anca|hip|coxartros\w*)\b")),
    ("knee", re.compile(
        r"(?i)\b(?:ginocch\w*|knee|menisc\w*|gonalgia)\b"
    )),
    ("ankle", re.compile(r"(?i)\b(?:cavigl\w*|ankle|malleol)\b")),
    ("foot", re.compile(r"(?i)\b(?:piede|foot|metatars|alluce|plantar)\b")),
    ("spine_cervical", re.compile(r"(?i)\b(?:cervic\w*|collo|neck|nuca)\b")),
    ("spine_thoracic", re.compile(
        r"(?i)\b(?:dorsal\w*|torac\w*|thoracic|rachide\s+dorsal)\b"
    )),
    ("spine_lumbar", re.compile(
        r"(?i)\b(?:lomb\w*|lumb\w*|low\s+back|rachide\s+lomb)\b"
    )),
    ("abdomen", re.compile(r"(?i)\b(?:addom\w*|abdomin\w*|abdomen)\b")),
)

# Famiglie anatomiche: più sedi/lemmi → un bucket (corpus-general).
# Ordine = priorità (face/nasal prima di cranial nudo).
_REGION_FAMILIES: Tuple[Tuple[str, FrozenSet[str]], ...] = (
    ("face_nasal", frozenset({
        "face", "nasal", "faccia", "naso",  # cranio-facciale via face lemma
    })),
    ("cranial", frozenset({
        "cranio", "skull", "cephalic", "intracranial",
    })),
    ("shoulder", frozenset({
        "shoulder", "spalla", "humerus", "omero", "scapola",
    })),
    ("elbow", frozenset({"elbow", "gomito"})),
    ("wrist_hand", frozenset({
        "wrist", "mano_polso", "mano", "hand",
        "radio", "ulna", "radius", "scaphoid", "scafoide",
    })),
    ("hip", frozenset({"hip", "anca"})),
    ("knee", frozenset({"knee", "ginocchio", "meniscus"})),
    ("ankle", frozenset({"ankle", "caviglia"})),
    ("foot", frozenset({"foot", "piede"})),
    ("cervical", frozenset({"spine_cervical", "collo"})),
    ("thoracic", frozenset({"spine_thoracic", "dorso", "torace"})),
    ("lumbar", frozenset({"spine_lumbar", "lombare"})),
    ("abdomen", frozenset({"abdomen", "addome"})),
)

# Famiglie evento (cascade): fine lemmas → chiave stabile per merge IT/EN.
# Surgery prima di injury (operato+tendini ≠ solo trauma).
# Disease/diagnosis (coxartrosi/OA) ≠ surgery/prosthesis — devono coesistere.
_EVENT_FAMILIES: Tuple[Tuple[str, FrozenSet[str]], ...] = (
    ("surgery", frozenset({
        "surgery", "prosthesis", "arthroscopy",
    })),
    ("disease", frozenset({"disease"})),
    ("injury_trauma", frozenset({
        "trauma", "fracture", "sprain", "detach", "epiphyseal",
        "hematoma", "protrusion",
    })),
    ("comorbidity", frozenset({"hypertension", "diabetes", "cholesterol", "drug"})),
    ("parafunction", frozenset({"mastication", "bite"})),
    ("symptom", frozenset({"pain", "stiffness", "paresthesia"})),
)

# Regole baseline che condividono la stessa famiglia disturbo (oltre al nome regola).
_BASELINE_RULE_FAMILIES: Dict[str, str] = {
    "frattura_naso": "face_nasal|injury_trauma",
    "trauma_craniofacciale": "face_nasal|injury_trauma",
    "ematoma_intradurale_extradurale": "cranial|injury_trauma",
    "intervento_spalla_destra": "shoulder|surgery|right",
    "intervento_spalla_sinistra": "shoulder|surgery|left",
    "trauma_contusione_spalla": "shoulder|injury_trauma",
    "frattura_scafoide_polso": "wrist_hand|injury_trauma",
    "frattura_radio_ulna": "wrist_hand|injury_trauma",
    "distacco_epifisario_radio": "wrist_hand|injury_trauma",
    "distorsione_caviglia": "ankle|injury_trauma",
    "frattura_omero": "shoulder|injury_trauma",  # omero proximal ~ shoulder girdle
    "epicondilite_gomito": "elbow|injury_trauma",
    "interventi_addominali": "abdomen|surgery",
    "protesi_anca_bilaterale": "hip|surgery|bilateral",
    "protesi_anca_sinistra": "hip|surgery|left",
    "protesi_anca_destra": "hip|surgery|right",
    # Diagnosis ≠ prosthesis (coexist on same hip).
    "coxartrosi": "hip|disease",
    # Systemic comorbidity (no anatomy) — lemma specifico, non lumped.
    "diabete": "systemic|diabetes",
    "ipertensione": "systemic|hypertension",
    "ipercolesterolemia": "systemic|cholesterol",
    "aritmia": "systemic|comorbidity",
    "calcificazioni_coronarie": "systemic|comorbidity",
    "psa": "systemic|comorbidity",
    "terapia_cardioaspirina": "systemic|drug",
}

_CLINICAL_LEMMA_PATTERNS = _EVENT_LEMMA_PATTERNS  # alias per fingerprint legacy

_RX_MOTIV_IT_PREFIX = re.compile(
    r"(?i)^(?:Da\s+(?:anamnesi\s+patologica|storia\s+clinica|interventi\s+chirurgici)"
    r"\s*\(SOAP\s*S\)\s*:\s*|"
    r"Riporto\s+deterministico\s+da\s+anamnesi\s+remota:\s*|"
    r"Prima\s+documentazione\s+in\s+seduta[^:]*:\s*)"
)
_RX_COND_EN_IN_PARENS = re.compile(r"\(([^)]+)\)\s*$")


def _blob_clinico_voce(item: dict) -> str:
    if not isinstance(item, dict):
        return ""
    return " ".join(
        str(item.get(k) or "")
        for k in (
            "condizione",
            "motivazione",
            "descrizione_codice",
            "descrizione",
            "citazione_anamnesi",
            "citazione_colloquio",
            "regione_anatomica",
        )
    ).strip()


def _clinical_lemmas_da_testo(text: str) -> FrozenSet[str]:
    """Event + anatomy lemmas (bilingual) da testo clinico."""
    t = str(text or "")
    if not t.strip():
        return frozenset()
    found = {name for name, rx in _EVENT_LEMMA_PATTERNS if rx.search(t)}
    found |= {name for name, rx in _ANATOMY_LEMMA_PATTERNS if rx.search(t)}
    return frozenset(found)


def _event_lemmas_da_testo(text: str) -> FrozenSet[str]:
    t = str(text or "")
    if not t.strip():
        return frozenset()
    found = {name for name, rx in _EVENT_LEMMA_PATTERNS if rx.search(t)}
    # Metformina/Jardiance/… senza «diabete» → stesso cascade diabetes±drug.
    if _RX_DIABETES_DRUG.search(t):
        found.add("diabetes")
    return frozenset(found)


def _anatomy_lemmas_da_testo(text: str) -> FrozenSet[str]:
    t = str(text or "")
    if not t.strip():
        return frozenset()
    return frozenset(name for name, rx in _ANATOMY_LEMMA_PATTERNS if rx.search(t))


def _regioni_canoniche_voce(item: dict, probl_by_n: Dict[Any, dict]) -> Set[str]:
    regs = set(_regioni_voce_motivazione(item, probl_by_n))
    blob = _blob_clinico_voce(item)
    if blob:
        regs |= region_labels_da_testo(blob)
        # Anatomy lemmas come token di sede (face/nasal/…)
        regs |= set(_anatomy_lemmas_da_testo(blob))
    return {r for r in regs if r}


def _laterality_canonica_da_testo(text: str) -> str:
    t = str(text or "").lower()
    if not t.strip():
        return ""
    if re.search(r"(?i)\b(?:bilater|both\s+sides?)\b", t):
        return "bilateral"
    has_r = bool(
        re.search(r"(?i)\b(?:destr\w*|\bdx\b|right)\b", t)
    )
    has_l = bool(
        re.search(r"(?i)\b(?:sinistr\w*|\bsx\b|left)\b", t)
    )
    if has_r and has_l:
        return "bilateral"
    if has_r:
        return "right"
    if has_l:
        return "left"
    return ""


def _region_family_da_tokens(tokens: Set[str]) -> str:
    if not tokens:
        return ""
    for fam, members in _REGION_FAMILIES:
        if tokens & set(members):
            return fam
    # Fallback: singolo token anatomico già canonico
    for t in sorted(tokens):
        if t in {m for _f, mem in _REGION_FAMILIES for m in mem}:
            continue
        if t and not t.startswith("_"):
            return f"reg:{t}"
    return ""


def _event_family_da_lemmas(event_lemmas: FrozenSet[str]) -> str:
    if not event_lemmas:
        return ""
    # Surgery cascade: prosthesis / arthroscopy / intervento generico.
    if event_lemmas & {"surgery", "prosthesis", "arthroscopy"}:
        return "surgery"
    # Diagnosis/disease (coxartrosi/OA) — mai fondere con protesi/surgery.
    if "disease" in event_lemmas:
        return "disease"
    # Tendon+detach senza surgery → injury (non inventare chirurgia).
    # Comorbidità sistemiche: lemma specifico (diabete ≠ ipertensione).
    for specific in ("diabetes", "hypertension", "cholesterol"):
        if specific in event_lemmas:
            return specific
    for fam, members in _EVENT_FAMILIES:
        if event_lemmas & members:
            return fam
    return ""


def _laterality_compatibile(a: str, b: str) -> bool:
    aa = str(a or "").strip()
    bb = str(b or "").strip()
    if not aa or not bb:
        return True
    return aa == bb


_SYSTEMIC_EVENT_KEYS = frozenset({
    "diabetes", "hypertension", "cholesterol", "comorbidity", "drug",
})


def _taxonomy_key_da_lemmas(
    anat_tokens: Set[str],
    event_lemmas: FrozenSet[str],
    text_for_lat: str = "",
) -> Optional[Tuple[str, str, str]]:
    """
    Chiave (region_family|systemic, event_key, laterality) da lemmi bilingui.

    Anatomici: hip×surgery×left, face_nasal×injury_trauma, …
    Disease: coxartrosi → hip×disease (≠ prosthesis/surgery).
    Sistemici senza sede: systemic×diabetes / hypertension / cholesterol.
    """
    anat = set(anat_tokens or set())
    # Coxartrosi / gonartrosi imply region even without «anca»/«ginocchio».
    tlat = str(text_for_lat or "")
    if re.search(r"(?i)\bcoxartros\w*\b", tlat):
        anat.add("hip")
    if re.search(r"(?i)\bgonartros\w*\b", tlat):
        anat.add("knee")
    reg_fam = _region_family_da_tokens(anat)
    ev_key = _event_family_da_lemmas(event_lemmas or frozenset())
    if not ev_key:
        return None
    if not reg_fam:
        if ev_key in _SYSTEMIC_EVENT_KEYS:
            # Solo «drug» nudo → troppo debole per merge aggressivo.
            if ev_key == "drug" and not (
                event_lemmas & {"diabetes", "hypertension", "cholesterol"}
            ):
                return None
            reg_fam = "systemic"
        else:
            return None
    lat = _laterality_canonica_da_testo(text_for_lat)
    return (reg_fam, ev_key, lat or "")


def taxonomy_key_apr_testo(text: str) -> Optional[Tuple[str, str, str]]:
    """
    Tassonomia region×event per bullet APR/comorbidità (testo libero IT/EN).

    Copertura ampia corpus-general: wrist/radius/ulna/humerus/shoulder/knee/
    spine/cranial × fracture/epiphyseal/arthroscopy/prosthesis/hematoma/
    protrusion/trauma cascade/diabetes±drug. Preferisci EN in merge a valle.
    """
    t = str(text or "").strip()
    if not t:
        return None
    # Strip bullet / WHO coda — non devono spostare la chiave.
    core = re.sub(r"^[-•*]\s*", "", t).strip()
    core = re.sub(r"\s*\[who:[^\]]*\]\s*$", "", core, flags=re.I).strip()
    anat: Set[str] = set(_anatomy_lemmas_da_testo(core))
    try:
        anat |= set(region_labels_da_testo(core))
    except Exception:
        pass
    events = _event_lemmas_da_testo(core)
    return _taxonomy_key_da_lemmas(anat, events, core)


def apr_line_is_en_catalog(text: str) -> bool:
    """True se la riga sembra condition EN di catalogo / History of …."""
    t = str(text or "").strip()
    if not t:
        return False
    try:
        from core.storia_clinica_da_codici_apr import _looks_english_clinical

        if _looks_english_clinical(t):
            return True
    except Exception:
        pass
    if re.search(
        r"(?i)\b(?:history\s+of|arthroplasty|arthroscop\w*|fracture\s+of|"
        r"epiphyseal|diabetes\s+mellitus|tendon\s+surgery|"
        r"nasal\s+(?:bone\s+)?fracture|intracranial\s+hematoma|"
        r"(?:cervical|lumbar|thoracic)\s+disc|disc\s+(?:herniat|protrus)|"
        r"herniated\s+disc|meniscectom\w*|hip\s+osteoarthritis|"
        r"osteoarthritis\s+of\s+hip|"
        r"fracture\s+of\s+(?:left|right)?\s*(?:humerus|radius|ulna|scaphoid))\b",
        t,
    ):
        return True
    # EN clinical lemmas without Italian morphology (no accents / IT stems).
    if re.search(r"[àèéìòù]", t):
        return False
    if re.search(
        r"(?i)\b(?:frattur|intervent|protesi|ginocch|discale|protrusione|"
        r"omero|scafoide|commozione|ematoma\b|cervicale|lombare|coxartros)\b",
        t,
    ):
        return False
    return bool(
        re.search(
            r"(?i)\b(?:fracture|surgery|tendon|humerus|radius|ulna|scaphoid|"
            r"hematoma|haematoma|epiphyseal|arthroscopy|meniscectomy|"
            r"diabetes|mellitus|protrusion|herniation|arthroplasty|"
            r"osteoarthritis)\b",
            t,
        )
    )


def apr_line_preference_score(text: str) -> Tuple[Any, ...]:
    """
    Ordine di preferenza al merge APR: più ricca, poi EN/catalog.

    (not_hanging, has_detail_markers, is_en_catalog, has_lato, length)
    """
    t = str(text or "").strip()
    hanging = bool(
        re.search(r"(?i)\b(?:riportando|portando|con|per|di|a|e)\s*\.?$", t)
        or re.search(r"(?i)\b(?:reporting|with|for)\s*\.?$", t)
    )
    detail = bool(
        re.search(
            r"(?i)\b(?:history\s+of|arthroplast|arthroscop|intervention|fracture|"
            r"epiphyseal|hematoma|haematoma|protrus|herniat|surgery|prosthes|"
            r"osteoarthr|coxartros|mellitus|metformin|meniscectom|"
            r"bilater|sinistr|destr|left|right|"
            r"\[who:|—)\b",
            t,
        )
    )
    lato = bool(
        re.search(
            r"(?i)\b(?:sinistr\w*|destr\w*|\bsx\b|\bdx\b|left|right|bilater)\b",
            t,
        )
    )
    return (
        0 if hanging else 1,
        1 if detail else 0,
        1 if apr_line_is_en_catalog(t) else 0,
        1 if lato else 0,
        len(t),
    )


def prefer_apr_line(a: str, b: str) -> str:
    """Tra due gemelli APR, tieni la riga preferita (ricca / EN catalog)."""
    aa, bb = str(a or "").strip(), str(b or "").strip()
    if not aa:
        return bb
    if not bb:
        return aa
    return aa if apr_line_preference_score(aa) >= apr_line_preference_score(bb) else bb


def stesso_fatto_apr_taxonomy(a: str, b: str) -> bool:
    """True se due bullet APR condividono la stessa chiave region×event×lato."""
    ka, kb = taxonomy_key_apr_testo(a), taxonomy_key_apr_testo(b)
    if not ka or not kb:
        return False
    return (
        ka[0] == kb[0]
        and ka[1] == kb[1]
        and _laterality_compatibile(ka[2], kb[2])
    )


def _taxonomy_key_voce(
    item: dict, probl_by_n: Dict[Any, dict]
) -> Optional[Tuple[str, str, str]]:
    """
    Chiave tassonomica corpus-general: (region_family, event_family, laterality).

    Es. trauma facciale → (face_nasal, injury_trauma, '')
        History of nasal fracture → (face_nasal, injury_trauma, '')
        right shoulder tendon surgery → (shoulder, surgery, right)
        Type 2 diabetes → (systemic, diabetes, '')
    """
    if not isinstance(item, dict):
        return None
    # Preferisci famiglia da regola baseline quando nota
    rname = ""
    try:
        rname = _baseline_rule_name_canonica(item)
    except Exception:
        rname = str(item.get("baseline_rule_name") or "").strip()
    if rname and rname in _BASELINE_RULE_FAMILIES:
        parts = _BASELINE_RULE_FAMILIES[rname].split("|")
        reg = parts[0] if parts else ""
        ev = parts[1] if len(parts) > 1 else ""
        lat = parts[2] if len(parts) > 2 else ""
        if not lat:
            lat = _laterality_canonica_da_testo(_blob_clinico_voce(item))
        if reg and ev:
            return (reg, ev, lat or "")
    blob = _blob_clinico_voce(item)
    regs = _regioni_canoniche_voce(item, probl_by_n)
    anat = set(_anatomy_lemmas_da_testo(blob)) | set(regs)
    events = _event_lemmas_da_testo(blob)
    return _taxonomy_key_da_lemmas(anat, events, blob)


def _baseline_rule_name_canonica(item: dict) -> str:
    if not isinstance(item, dict):
        return ""
    stored = str(item.get("baseline_rule_name") or "").strip()
    if stored and not stored.startswith(("apr_atom:", "intervento_libero:")):
        return stored
    try:
        from core.codici_anamnesi_baseline import _regola_per_codice_baseline

        # Prima condizione/regione (no motivazione): evita dump alieno → regola sbagliata.
        slim = {
            k: item.get(k)
            for k in (
                "condizione",
                "descrizione_codice",
                "descrizione",
                "regione_anatomica",
                "codice_icd11",
                "codice",
                "baseline_rule_name",
            )
        }
        rule = _regola_per_codice_baseline(slim)
        if rule:
            return str(rule.get("name") or "").strip()
        # Fallback blob completo: solo se la rx matcha anche senza motivazione
        # aliena (es. caviglia con mot radio/ulna non diventa frattura_radio_ulna).
        rule = _regola_per_codice_baseline(item)
        if not rule:
            return ""
        import re as _re

        rx = str(rule.get("rx") or "").strip()
        cond_blob = " ".join(
            str(item.get(k) or "")
            for k in (
                "condizione",
                "descrizione_codice",
                "descrizione",
                "regione_anatomica",
                "citazione_anamnesi",
            )
        )
        if rx and cond_blob.strip() and _re.search(rx, cond_blob, _re.I):
            return str(rule.get("name") or "").strip()
        cond_regs = regioni_condizione_codice(item) | {
            str(item.get("regione_anatomica") or "").strip().lower()
        }
        cond_regs = {r for r in cond_regs if r}
        # Condizione ha già un distretto: non fidarti di regola vista solo in motivazione.
        if cond_regs:
            return ""
        return str(rule.get("name") or "").strip()
    except Exception:
        pass
    return ""


def _testo_sembra_inglese_clinico(text: str) -> bool:
    t = str(text or "").strip()
    if not t:
        return False
    try:
        from core.classification_card_search import _sembra_italiano

        if _sembra_italiano(t):
            return False
    except Exception:
        pass
    try:
        from core.storia_clinica_da_codici_apr import _looks_english_clinical

        if _looks_english_clinical(t):
            return True
    except Exception:
        pass
    return bool(
        re.search(
            r"(?i)\b(?:history of|fracture of|surgery|pain|shoulder|ankle|"
            r"hypertension|diabetes|arthroplasty|tendon|"
            r"mobility of|joint functions|low back|neck pain|"
            r"cervical spine|headache|migraine|voice|phonation|dysphonia|"
            r"aphonia|disorder|spine pain|knee pain|hip pain|foot pain|"
            r"capsulitis|sprain|bruxism|mastication|temporomandibular|"
            r"vertigo|vestibular|motor vehicle|transport accident|hoarseness)\b",
            t,
        )
    )


def _estrai_en_da_condizione_mista(cond: str) -> str:
    """Da «Label IT (English label)» → English label se presente."""
    t = str(cond or "").strip()
    if not t:
        return ""
    m = _RX_COND_EN_IN_PARENS.search(t)
    if m:
        inner = m.group(1).strip()
        if inner and _testo_sembra_inglese_clinico(inner):
            return inner[:220]
    if _testo_sembra_inglese_clinico(t):
        return t[:220]
    return ""


def _motivazione_it_da_etichetta_en(item: dict, en_or_raw: str = "") -> str:
    """IT label for Motivazione from baseline rule / EN→IT catalog / humanize."""
    try:
        from core.storia_clinica_da_codici_apr import (
            _WHO_IT_DA_RULE,
            _humanizza_condition_en,
            _traduci_condition_en,
        )
    except Exception:
        _WHO_IT_DA_RULE = {}
        _traduci_condition_en = lambda _t: ""  # type: ignore
        _humanizza_condition_en = lambda _t: ""  # type: ignore
    rname = _baseline_rule_name_canonica(item) if isinstance(item, dict) else ""
    if rname and rname in _WHO_IT_DA_RULE:
        return str(_WHO_IT_DA_RULE[rname]).strip()
    for raw in (
        en_or_raw,
        str((item or {}).get("condizione") or "") if isinstance(item, dict) else "",
        str((item or {}).get("descrizione_codice") or "") if isinstance(item, dict) else "",
        str((item or {}).get("motivazione") or "") if isinstance(item, dict) else "",
    ):
        t = str(raw or "").strip()
        if not t:
            continue
        mapped = _traduci_condition_en(t)
        if mapped:
            return mapped.strip()
        human = _humanizza_condition_en(t)
        if human and not _testo_sembra_inglese_clinico(human):
            return human.strip()
    return ""


def _motivazione_it_canonica_voce(
    item: dict, *, probl_by_n: Optional[Dict[Any, dict]] = None
) -> str:
    """
    Atom IT for **Motivazione (IT)** — evidence-gated, no EN catalog dump.

    Preferisci citazione/motivazione già IT; altrimenti mappa regola/condizione EN→IT.
    """
    if not isinstance(item, dict):
        return ""
    for field in ("citazione_anamnesi", "citazione_colloquio", "motivazione"):
        raw = _RX_MOTIV_IT_PREFIX.sub("", str(item.get(field) or "")).strip()
        if len(raw) < 4:
            continue
        if _motivazione_e_dump_apr_med(raw) and field == "motivazione":
            continue
        if not _testo_sembra_inglese_clinico(raw):
            return raw[:220]
    it = _motivazione_it_da_etichetta_en(item)
    if it:
        return it[:220]
    cond = str(item.get("condizione") or "").strip()
    if cond and not _testo_sembra_inglese_clinico(cond):
        return cond[:220]
    return ""


# Regione anatomica canonica → termine ricerca WHO EN (P1 symptom fallback).
_REGIONE_WHO_EN: Dict[str, str] = {
    "collo": "cervical spine pain",
    "lombare": "low back pain",
    "dorso": "thoracic spine pain",
    "torace": "thoracic spine pain",
    "ginocchio": "knee pain",
    "spalla": "shoulder pain",
    "anca": "hip pain",
    "caviglia": "ankle pain",
    "piede": "foot pain",
    "mano_polso": "wrist pain",
    "gomito": "elbow pain",
    "tallone": "heel pain",
    "masticazione": "mastication disorder",
    "atm_trigemino": "temporomandibular joint disorder",
    "voce": "voice disorder",
}


def _termine_who_en_canonico_voce(
    item: dict, *, probl_by_n: Optional[Dict[Any, dict]] = None
) -> str:
    """**Termine WHO (EN)** — catalogo / ricerca auto; mai Motivazione IT."""
    if not isinstance(item, dict):
        return ""

    def _ok_en(s: str) -> bool:
        t = str(s or "").strip()
        if len(t) < 3:
            return False
        if not _testo_sembra_inglese_clinico(t):
            return False
        try:
            from core.classification_card_search import _sembra_italiano

            if _sembra_italiano(t):
                return False
        except Exception:
            pass
        return True

    # 1) Catalog EN da regola / condizione mista
    en = _etichetta_en_canonica_voce(item, probl_by_n=probl_by_n)
    if en and _ok_en(en):
        return en[:140]
    # 2) termine_who già EN (non IT latinato / non = Mot)
    two = str(item.get("termine_who_operatore") or "").strip()
    mot = _RX_MOTIV_IT_PREFIX.sub("", str(item.get("motivazione") or "")).strip()
    if two and _ok_en(two) and two.lower() != mot.lower():
        return two[:140]
    # 3) Ricerca WHO auto (lessico + catalogo) — mai accettare IT residuale
    try:
        from core.classification_card_search import termine_ricerca_who_auto

        q = str(termine_ricerca_who_auto(item) or "").strip()
        if q and _ok_en(q) and q.lower() != mot.lower():
            return q[:140]
    except Exception:
        pass
    # 4) Lessico IT→EN diretto su campi IT (cervicalgia / mal di testa / voce)
    try:
        from core.codici_selezione_da_soap import _termini_ricerca

        ctx = " ".join(
            str(item.get(k) or "")
            for k in (
                "condizione",
                "motivazione",
                "termine_who_operatore",
                "regione_anatomica",
                "localizzazione_distretto",
            )
        )
        for field in (
            "termine_who_operatore",
            "condizione",
            "motivazione",
            "descrizione_codice",
        ):
            raw = str(item.get(field) or "").strip()
            if len(raw) < 3:
                continue
            for cand in _termini_ricerca(raw, ctx or raw):
                if (
                    cand
                    and _ok_en(cand)
                    and cand.lower() != raw.lower()
                    and cand.lower() != mot.lower()
                ):
                    return cand[:140]
    except Exception:
        pass
    # 5) IT termine_who / condizione → catalogo EN
    try:
        from core.storia_clinica_da_codici_apr import en_condition_da_termine_who_it

        for field in ("termine_who_operatore", "condizione", "motivazione"):
            raw = str(item.get(field) or "").strip()
            if len(raw) < 3:
                continue
            mapped = en_condition_da_termine_who_it(raw)
            if mapped and _ok_en(mapped):
                return mapped[:140]
    except Exception:
        pass
    # 6) Fallback regione anatomica → termine ricerca EN
    reg = str(item.get("regione_anatomica") or "").strip().lower()
    if reg in _REGIONE_WHO_EN:
        return _REGIONE_WHO_EN[reg][:140]
    return ""


def _etichetta_en_canonica_voce(
    item: dict, *, probl_by_n: Optional[Dict[Any, dict]] = None
) -> str:
    """
    Condition EN canonica evidence-gated (per Termine WHO / merge taxonomy).

    Catalogo baseline **solo** su history/P2 (mai su P1 sintomo — evita
    DA0E.7/masticazione → «Bruxism history» o dump APR → frattura EN).
    Non scrivere questa etichetta in Motivazione (IT).
    """
    if not isinstance(item, dict):
        return ""
    pb = probl_by_n or {}
    is_hist = _codice_e_history_per_motivazione(item, pb)
    # 1) Regola baseline → condition EN (solo history)
    if is_hist:
        try:
            from core.codici_anamnesi_baseline import baseline_condition_en_da_rule

            rname = _baseline_rule_name_canonica(item)
            if rname:
                en = baseline_condition_en_da_rule(rname)
                if en:
                    return en[:220]
            en_cond = _estrai_en_da_condizione_mista(str(item.get("condizione") or ""))
            if en_cond:
                return en_cond
        except Exception:
            pass
    # 2) Condizione già EN / mista con parentesi EN (P1 e P2)
    for field in ("condizione", "descrizione_codice"):
        en = _estrai_en_da_condizione_mista(str(item.get(field) or ""))
        if en:
            return en
    # Motivazione EN solo se non è dump APR e sembra già inglese
    mot = _RX_MOTIV_IT_PREFIX.sub("", str(item.get("motivazione") or "")).strip()
    if mot and _testo_sembra_inglese_clinico(mot) and not _motivazione_e_dump_apr_med(
        str(item.get("motivazione") or "")
    ):
        return mot[:220]
    # 3) Catalogo IT → EN (termine WHO) — history o condizione corta
    if is_hist:
        try:
            from core.storia_clinica_da_codici_apr import en_condition_da_termine_who_it

            for field in ("condizione", "descrizione_codice"):
                raw = str(item.get(field) or "").strip()
                if len(raw) < 4:
                    continue
                mapped = en_condition_da_termine_who_it(raw)
                if mapped and _testo_sembra_inglese_clinico(mapped):
                    return mapped[:220]
        except Exception:
            pass
    return ""


def _canonical_disorder_key(
    item: dict, probl_by_n: Dict[Any, dict]
) -> Tuple[Any, ...]:
    """
    Chiave disturbo invariante a lingua/parafrasi.

    History: tassonomia (region_family × event_family × laterality) prima;
    poi regola baseline; altrimenti (kind, regions, lemmas).
    Symptom: mai regola history — solo (symptom, regions, subtype).
    """
    if not isinstance(item, dict):
        return ("empty", frozenset(), frozenset())
    is_hist = _codice_e_history_per_motivazione(item, probl_by_n)
    is_sym = _codice_e_sintomo_per_motivazione(item, probl_by_n)
    if is_hist:
        tax = _taxonomy_key_voce(item, probl_by_n)
        if tax:
            return ("tax", tax[0], tax[1], tax[2])
        rname = _baseline_rule_name_canonica(item)
        if rname and not rname.startswith("apr_atom:") and not rname.startswith(
            "intervento_libero:"
        ):
            return ("rule", rname)
    blob = _blob_clinico_voce(item)
    lemmas = _clinical_lemmas_da_testo(blob)
    regs = frozenset(_regioni_canoniche_voce(item, probl_by_n))
    if is_hist:
        kind = "history"
    elif is_sym:
        kind = "symptom"
    else:
        kind = "other"
    # Senza lemma clinico → non unificare aggressivamente
    if not lemmas:
        return (kind, regs, frozenset({"_raw:" + (blob.lower()[:48] if blob else "")}))
    return (kind, regs, lemmas)


def _regioni_compatibili_disturbo(a: Set[str], b: Set[str]) -> bool:
    if not a or not b:
        return True  # distretto assente su una riga → non blocca overlap lemma
    return bool(a & b)


def _lemmi_disturbo_sovrapposti(a: FrozenSet[str], b: FrozenSet[str]) -> bool:
    """True se stesso cluster clinico (intersezione significativa o contenimento)."""
    if not a or not b:
        return False
    # Scarta chiavi raw-only
    a2 = frozenset(x for x in a if not str(x).startswith("_raw:"))
    b2 = frozenset(x for x in b if not str(x).startswith("_raw:"))
    if not a2 or not b2:
        return False
    inter = a2 & b2
    if not inter:
        return False
    # Un solo lemma generico (pain/drug) non basta senza altro overlap
    if inter <= {"pain", "drug", "imaging"} and len(a2 | b2) > len(inter) + 1:
        return False
    if a2 <= b2 or b2 <= a2:
        return True
    # Almeno un lemma «forte» condiviso (surgery/fracture/tendon/…)
    strong = inter - {"pain", "drug", "imaging", "stiffness"}
    return bool(strong) or len(inter) >= 2


def _disturbi_equivalenti_canonicamente(
    a: dict, b: dict, probl_by_n: Dict[Any, dict]
) -> bool:
    """Stesso disturbo anche se IT vs EN / parafrasi diverse."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    # P1 sintomo non si fonde via catalogo history (solo lemma+distretto sotto).
    ha = _codice_e_history_per_motivazione(a, probl_by_n)
    hb = _codice_e_history_per_motivazione(b, probl_by_n)
    if ha != hb:
        return False
    ka, kb = _canonical_disorder_key(a, probl_by_n), _canonical_disorder_key(
        b, probl_by_n
    )
    # Tassonomia region×event×lato (prima di regola/lemma grezzo)
    if ha and ka[0] == "tax" and kb[0] == "tax":
        return (
            ka[1] == kb[1]
            and ka[2] == kb[2]
            and _laterality_compatibile(str(ka[3]), str(kb[3]))
        )
    if ha and (ka[0] == "tax" or kb[0] == "tax"):
        tax = ka[1:] if ka[0] == "tax" else kb[1:]
        other = b if ka[0] == "tax" else a
        other_tax = _taxonomy_key_voce(other, probl_by_n)
        if other_tax and other_tax[0] == tax[0] and other_tax[1] == tax[1]:
            return _laterality_compatibile(other_tax[2], tax[2])
        # tax vs rule: confronta famiglia regola
        if ka[0] == "rule" or kb[0] == "rule":
            rname = ka[1] if ka[0] == "rule" else kb[1]
            fam = _BASELINE_RULE_FAMILIES.get(str(rname) or "")
            if fam:
                parts = fam.split("|")
                while len(parts) < 3:
                    parts.append("")
                return parts[0] == tax[0] and parts[1] == tax[1] and _laterality_compatibile(
                    parts[2], tax[2]
                )
        return False
    if ha and ka[0] == "rule" and kb[0] == "rule":
        if ka[1] == kb[1]:
            return True
        fa = _BASELINE_RULE_FAMILIES.get(str(ka[1]) or "")
        fb = _BASELINE_RULE_FAMILIES.get(str(kb[1]) or "")
        if not fa or not fb:
            return False
        pa, pb = fa.split("|"), fb.split("|")
        while len(pa) < 3:
            pa.append("")
        while len(pb) < 3:
            pb.append("")
        return pa[0] == pb[0] and pa[1] == pb[1] and _laterality_compatibile(pa[2], pb[2])
    # Una riga catalogo history + altra parafrasi history
    if ha and (ka[0] == "rule" or kb[0] == "rule"):
        rule_item, other = (a, b) if ka[0] == "rule" else (b, a)
        try:
            from core.codici_anamnesi_baseline import _regola_per_codice_baseline

            rule = _regola_per_codice_baseline(rule_item) or (
                {"name": ka[1], "condition": "", "description": "", "rx": ""}
                if ka[0] == "rule"
                else {"name": kb[1], "condition": "", "description": "", "rx": ""}
            )
        except Exception:
            rule = None
        if rule:
            other_blob = _blob_clinico_voce(other)
            rname = str(rule.get("name") or "")
            # Stesso nome regola sul other (match condizione/regione, non mot aliena)
            other_rname = _baseline_rule_name_canonica(other)
            if other_rname and other_rname == rname:
                return True
            rx = str(rule.get("rx") or "").strip()
            if rx and other_blob and re.search(rx, other_blob, re.I):
                regs_o = _regioni_canoniche_voce(other, probl_by_n)
                other_slim = " ".join(
                    str(other.get(k) or "")
                    for k in (
                        "condizione",
                        "descrizione_codice",
                        "regione_anatomica",
                        "citazione_anamnesi",
                    )
                )
                # Match solo via motivazione aliena (caviglia←radio) → non equivalenti
                if regs_o and not (other_slim.strip() and re.search(rx, other_slim, re.I)):
                    return False
                rule_blob = " ".join(
                    str(rule.get(k) or "")
                    for k in ("condition", "description", "rx", "name")
                )
                regs_r = region_labels_da_testo(rule_blob) | _regioni_canoniche_voce(
                    rule_item, probl_by_n
                )
                if regs_o and regs_r and not (regs_o & regs_r):
                    return False
                return True
            # Lemma+regione: richiedi intersezione distretti non vuota (no empty↔caviglia)
            rule_blob = " ".join(
                str(rule.get(k) or "")
                for k in ("condition", "description", "rx", "name")
            )
            lemmas_r = _clinical_lemmas_da_testo(rule_blob)
            lemmas_o = _clinical_lemmas_da_testo(other_blob)
            regs_r = _regioni_canoniche_voce(rule_item, probl_by_n) | region_labels_da_testo(
                rule_blob
            )
            regs_o = _regioni_canoniche_voce(other, probl_by_n)
            if (
                regs_r
                and regs_o
                and (regs_r & regs_o)
                and _lemmi_disturbo_sovrapposti(lemmas_r, lemmas_o)
            ):
                return True
        return False
    if ka[0] != kb[0]:
        return False
    _kind, regs_a, lem_a = ka
    _kind2, regs_b, lem_b = kb
    if not _lemmi_disturbo_sovrapposti(lem_a, lem_b):
        return False
    # Sintomi P1: merge solo parafrasi cross-lang (IT↔EN); due righe IT stesso
    # distretto restano per diversifica_motivazioni (fatti distinti da citare).
    if _kind == "symptom":
        if not regs_a or not regs_b or not (set(regs_a) & set(regs_b)):
            return False
        blob_a = f"{a.get('condizione') or ''} {a.get('motivazione') or ''}"
        blob_b = f"{b.get('condizione') or ''} {b.get('motivazione') or ''}"
        return _testo_sembra_inglese_clinico(blob_a) != _testo_sembra_inglese_clinico(
            blob_b
        )
    return _regioni_compatibili_disturbo(set(regs_a), set(regs_b))


def _qualita_voce_en_preferita(item: dict) -> Tuple[int, int, int]:
    """Più alto = da tenere in merge (catalogo WHO + codice + lock; non EN Motivazione)."""
    score = 0
    if item.get("confermato_umano") or item.get("focus_griglia_operatore"):
        score += 1000
    en = _etichetta_en_canonica_voce(item)
    cond = str(item.get("condizione") or "")
    mot = str(item.get("motivazione") or "")
    if en and (cond == en or _testo_sembra_inglese_clinico(cond)):
        score += 200
    # Preferisci Motivazione già IT (colonna lingua)
    if mot and not _testo_sembra_inglese_clinico(mot):
        score += 80
    if _baseline_rule_name_canonica(item):
        score += 60
    code = str(
        item.get("codice_icd11") or item.get("codice_icf") or item.get("codice") or ""
    ).strip().upper()
    if code and code not in ("N/D", "N/A", "", "-", "—"):
        score += 40
    two = str(item.get("termine_who_operatore") or "")
    if two and _testo_sembra_inglese_clinico(two):
        score += 30
    score += min(len(en or cond), 80)
    return (score, len(en), len(cond))


def _motivazione_sottile_etichetta(item: dict, mot: str) -> bool:
    """True se Motivazione è solo label corta (= condizione/WHO), da arricchire da S."""
    body = _RX_MOTIV_IT_PREFIX.sub("", str(mot or "")).strip()
    if len(body) < 6:
        return True
    if len(body) > 90:
        return False
    cond = str(item.get("condizione") or "").strip()
    who = str(item.get("termine_who_operatore") or "").strip()
    bl = body.lower()
    if cond and bl == cond.lower():
        return True
    if who and bl == who.lower():
        return True
    # Label distretto / lemma corto senza prosa narrativa
    if len(body.split()) <= 5 and not re.search(
        r"(?i)\b(?:riferisce|dopo|durante|quando|ha\s+|per\s+una?\b|dal\b|dalla\b|"
        r"anni\s+fa|in\s+seguito|progressiv)\b",
        body,
    ):
        return True
    return False


def _applica_etichette_en_voce(
    item: dict, *, probl_by_n: Optional[Dict[Any, dict]] = None
) -> None:
    """
    Colonne lingua griglia (reverse #82 Motivazione→EN):

    - **Motivazione (IT)** sempre italiano (citazione / catalogo IT)
    - **Termine WHO (EN)** sempre inglese (catalogo / ricerca auto)
    - Condizione history: EN catalogo se noto (identità WHO); Motivazione resta IT

    Non tocca lock/conferme operatore.
    """
    if not isinstance(item, dict) or _voce_motivazione_bloccata(item):
        return
    pb = probl_by_n or {}
    is_hist = _codice_e_history_per_motivazione(item, pb)
    en = _etichetta_en_canonica_voce(item, probl_by_n=pb)
    mot = str(item.get("motivazione") or "").strip()
    body = _RX_MOTIV_IT_PREFIX.sub("", mot).strip()

    def _who_is_real_en(s: str) -> bool:
        t = str(s or "").strip()
        if not t or not _testo_sembra_inglese_clinico(t):
            return False
        try:
            from core.classification_card_search import _sembra_italiano

            if _sembra_italiano(t):
                return False
        except Exception:
            pass
        return True

    # --- Motivazione (IT) ---
    if body and _testo_sembra_inglese_clinico(body):
        cit = str(item.get("citazione_anamnesi") or "").strip()
        if cit and not _testo_sembra_inglese_clinico(cit):
            item["motivazione"] = cit[:220]
            item["motivazione_lingua_norm"] = "citazione_it"
        else:
            it = _motivazione_it_canonica_voce(item, probl_by_n=pb)
            if it and not _testo_sembra_inglese_clinico(it):
                if not cit:
                    item["citazione_anamnesi"] = it[:220]
                item["motivazione"] = it[:220]
                item["motivazione_lingua_norm"] = "canonical_it"
    elif body and body != mot:
        item["motivazione"] = body
        item["motivazione_lingua_norm"] = "strip_soap_prefix"
    elif not body:
        it = _motivazione_it_canonica_voce(item, probl_by_n=pb)
        if it:
            item["motivazione"] = it[:220]
            item["motivazione_lingua_norm"] = "fill_it"

    # --- Termine WHO (EN) ---
    who_en = _termine_who_en_canonico_voce(item, probl_by_n=pb)
    cur_who = str(item.get("termine_who_operatore") or "").strip()
    mot_now = _RX_MOTIV_IT_PREFIX.sub(
        "", str(item.get("motivazione") or "")
    ).strip()
    # Riscrivi se vuoto, IT residuale, uguale a Mot (IT→IT), o history catalog mismatch.
    needs_who = bool(who_en) and (
        not cur_who
        or not _who_is_real_en(cur_who)
        or (mot_now and cur_who.lower() == mot_now.lower())
        or (is_hist and en and who_en == en and cur_who != who_en)
    )
    if needs_who:
        item["termine_who_operatore"] = who_en
        item["termine_who_lingua_norm"] = (
            "catalog_en" if (is_hist and en and who_en == en) else "canonical_en"
        )

    # History: condizione EN catalogo (identità), Motivazione resta IT sopra.
    if is_hist and en:
        cond = str(item.get("condizione") or "").strip()
        if not cond or not _testo_sembra_inglese_clinico(cond):
            item["condizione"] = en
            item["condizione_en_norm"] = True
    elif not is_hist:
        cond = str(item.get("condizione") or "").strip()
        en_cond = _estrai_en_da_condizione_mista(cond)
        if en_cond and en_cond != cond:
            # P1: condizione mista → EN in parentesi ok per WHO; Motivazione IT sopra.
            item["condizione"] = en_cond
            item["condizione_en_norm"] = True


def _merge_voci_disturbo_equivalente(primary: dict, secondary: dict) -> dict:
    out = dict(primary)
    for field in (
        "codice_icd11",
        "codice_icf",
        "codice",
        "baseline_rule_name",
        "baseline_tipologia",
        "descrizione_codice",
        "regione_anatomica",
        "citazione_anamnesi",
        "termine_who_operatore",
    ):
        pv = str(out.get(field) or "").strip()
        sv = str(secondary.get(field) or "").strip()
        if (not pv or pv.upper() in ("N/D", "N/A")) and sv:
            out[field] = secondary.get(field)
    # Condizione/Termine WHO = EN catalogo; Motivazione = IT
    en = _etichetta_en_canonica_voce(out) or _etichetta_en_canonica_voce(secondary)
    if en:
        out["condizione"] = en
        out["termine_who_operatore"] = en
    it = _motivazione_it_canonica_voce(out) or _motivazione_it_canonica_voce(secondary)
    if it and not _testo_sembra_inglese_clinico(it):
        out["motivazione"] = it[:220]
    else:
        # Preferisci citazione IT da secondary se primary aveva EN
        for src in (out, secondary):
            cit = str(src.get("citazione_anamnesi") or "").strip()
            if cit and not _testo_sembra_inglese_clinico(cit):
                out["motivazione"] = cit[:220]
                break
    out["motivazione_disturbo_dedup"] = True
    return out


def normalizza_motivazioni_en_e_dedupe_disturbo(soap: Any, codici: Any) -> Any:
    """
    1) Colonne lingua: **Motivazione IT** + **Termine WHO EN** (reverse #82).
    2) Unisce righe stesso disturbo anche se IT vs EN / parafrasi diverse
       (lemma clinico bilingue + distretto compatibile / stessa regola baseline).

    Va **prima** della diversità: altrimenti IT+EN sullo stesso disturbo
    verrebbero trattati come fatti distinti da «diversificare».
    Seconda passata post-polish riusa questa stessa funzione.
    """
    if not isinstance(codici, list) or not isinstance(soap, dict):
        return codici
    probl_by_n = _problemi_by_n(soap)
    out: List[dict] = [c for c in codici if isinstance(c, dict)]
    others = [c for c in codici if not isinstance(c, dict)]

    for item in out:
        _applica_etichette_en_voce(item, probl_by_n=probl_by_n)

    if len(out) < 2:
        return out + others

    # Union-find su equivalenza canonica (history+symptom, mai cross P1↔P2)
    n = len(out)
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

    for i in range(n):
        if _voce_motivazione_bloccata(out[i]):
            continue
        for j in range(i + 1, n):
            if _voce_motivazione_bloccata(out[j]):
                continue
            hi = _codice_e_history_per_motivazione(out[i], probl_by_n)
            hj = _codice_e_history_per_motivazione(out[j], probl_by_n)
            si = _codice_e_sintomo_per_motivazione(out[i], probl_by_n)
            sj = _codice_e_sintomo_per_motivazione(out[j], probl_by_n)
            if not ((hi and hj) or (si and sj)):
                continue
            if _disturbi_equivalenti_canonicamente(out[i], out[j], probl_by_n):
                union(i, j)

    groups: Dict[int, List[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    merged: List[dict] = []
    seen_root: Set[int] = set()
    for i in range(n):
        r = find(i)
        if r in seen_root:
            continue
        seen_root.add(r)
        idxs = groups[r]
        if len(idxs) == 1:
            merged.append(out[idxs[0]])
            continue
        primary = max((out[k] for k in idxs), key=_qualita_voce_en_preferita)
        acc = dict(primary)
        for k in idxs:
            if out[k] is primary:
                continue
            if _voce_motivazione_bloccata(out[k]):
                merged.append(out[k])
                continue
            acc = _merge_voci_disturbo_equivalente(acc, out[k])
        _applica_etichette_en_voce(acc, probl_by_n=probl_by_n)
        merged.append(acc)

    return merged + others


def diversifica_motivazioni_codici(soap: Any, codici: Any) -> Any:
    """
    Post-process deterministico Motivazione / Termine WHO:

    0) **Motivazione IT + Termine WHO EN** + dedupe stesso disturbo (IT/EN/parafrasi);
    1) su voci **sintomo** (P1): togli dump APR/farmaci dalla motivazione
       (restano solo su history/P2);
    2) riallinea history con motivazione su distretto alieno alla condizione;
    3) diversifica: ogni riga un fatto clinico distinto
       (distretto + tipo sintomo/storia), no cluster «stesso sintomo» ripetuto.

    Non tocca lock/conferme operatore. Non inventa fatti: solo citazioni da S /
    catalogo IT (Motivazione) + EN (Termine WHO). Seconda passata post-polish inclusa.
    """
    if not isinstance(codici, list) or not isinstance(soap, dict):
        return codici

    probl_by_n = _problemi_by_n(soap)
    # Pass 0: colonne lingua (IT/EN) + unione stesso disturbo (prima della diversità).
    out = normalizza_motivazioni_en_e_dedupe_disturbo(soap, list(codici))
    if not isinstance(out, list):
        return codici

    # --- Pass 1: strip APR/med dump + arricchisci Motivazione sottile (label-only) ---
    for item in out:
        if not isinstance(item, dict) or _voce_motivazione_bloccata(item):
            continue
        if not _codice_e_sintomo_per_motivazione(item, probl_by_n):
            continue
        mot = str(item.get("motivazione") or "").strip()
        thin = _motivazione_sottile_etichetta(item, mot)
        dump = bool(mot) and _motivazione_e_dump_apr_med(mot)
        if not mot:
            thin = True
        if not dump and not thin:
            continue
        nuova = _ricita_motivazione_sintomo(soap, item, probl_by_n, avoid_keys=set())
        if not nuova:
            nuova = _fallback_motivazione_da_condizione(item)
        if nuova and nuova != mot and (
            dump or len(nuova) > len(mot) + 6 or thin
        ):
            # Thin Mot: preferisci citazione S più ricca; tieni IT label se nulla di meglio.
            if thin and not dump and len(nuova) <= len(mot) + 2:
                continue
            item["motivazione"] = nuova
            item["motivazione_diversificata"] = (
                "strip_apr_med_dump" if dump else "enrich_thin_it"
            )

    # --- Pass 2: history con mismatch anatomico condizione↔motivazione ---
    for item in out:
        if not isinstance(item, dict) or _voce_motivazione_bloccata(item):
            continue
        if not _codice_e_history_per_motivazione(item, probl_by_n):
            continue
        mot = str(item.get("motivazione") or "").strip()
        if not mot:
            continue
        mot_body = _strip_prefisso_soap_motivazione(mot)
        cond_regs = regioni_condizione_codice(item)
        mot_regs = region_labels_da_testo(mot_body)
        mismatch = bool(cond_regs and mot_regs and not (cond_regs & mot_regs))
        missing_lab = _condizione_assente_in_motivazione(item, mot_body)
        multi_apr = mot.count("\n") >= 1 or len(_RX_MOTIV_APR_ATOM.findall(mot_body)) >= 3
        # Alien anatomy senza region_labels (es. radio/ulna su codice caviglia).
        alien_hint = bool(
            missing_lab
            and re.search(
                r"(?i)\b(?:radio|ulna|omero|scafoide|ginocch|spalla|anca|naso|"
                r"tiroide|euthyr|farmac|medicaz)\b",
                mot_body,
            )
        )
        if not (mismatch or alien_hint or (multi_apr and missing_lab)):
            continue
        nuova = _ricita_motivazione_history(soap, item, probl_by_n, avoid_keys=set())
        if nuova and nuova != mot:
            item["motivazione"] = nuova
            item["motivazione_diversificata"] = "history_realign"

    # --- Pass 3: diversità fingerprint tra righe ---
    # Ordine: history prima (atomi APR scarssi), poi sintomo con WHO, poi resto.
    def _prio(it: dict) -> Tuple[int, int, int]:
        hist = 0 if _codice_e_history_per_motivazione(it, probl_by_n) else 1
        code = str(
            it.get("codice_icd11") or it.get("codice_icf") or it.get("codice") or ""
        ).strip()
        has_code = 0 if code and code.upper() not in ("N/D", "N/A", "") else 1
        return (hist, has_code, -len(str(it.get("motivazione") or "")))

    claimed: Set[Tuple[Any, ...]] = set()
    indexed = [(i, c) for i, c in enumerate(out) if isinstance(c, dict)]
    for _, item in sorted(indexed, key=lambda pair: _prio(pair[1])):
        if _voce_motivazione_bloccata(item):
            key = _fact_key_motivazione(item, probl_by_n)
            claimed.add(key)
            continue
        key = _fact_key_motivazione(item, probl_by_n)
        # Chiavi troppo generiche (no regioni + altro/vuoto) non monopolizzano
        generic = (
            key[0] in ("symptom", "history")
            and not key[1]
            and key[2] in ("altro", "vuoto")
        )
        if key not in claimed or generic:
            claimed.add(key)
            continue

        # Collisione stesso fatto clinico → prova citazione alternativa
        if key[0] == "history":
            alt = _ricita_motivazione_history(
                soap, item, probl_by_n, avoid_keys=claimed
            )
        elif key[0] == "symptom":
            alt = _ricita_motivazione_sintomo(
                soap, item, probl_by_n, avoid_keys=claimed
            )
        else:
            alt = ""
        if not alt:
            alt = _fallback_motivazione_da_condizione(item)
        if alt and alt != str(item.get("motivazione") or "").strip():
            item["motivazione"] = alt
            item["motivazione_diversificata"] = "dedupe_fact"
            key2 = _fact_key_motivazione(item, probl_by_n)
            claimed.add(key2)
        else:
            claimed.add(key)

    # Seal colonne lingua dopo diversità (Motivazione IT / Termine WHO EN).
    for item in out:
        if isinstance(item, dict):
            _applica_etichette_en_voce(item, probl_by_n=probl_by_n)

    return out
