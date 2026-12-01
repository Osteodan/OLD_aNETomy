# -*- coding: utf-8 -*-
"""
Associazione dato clinico → codice ICD/ICF OMS con vincoli di fedeltà.

Pipeline (staging):
  1) preserva testo originale (separato dal concetto normalizzato);
  2) costruisce elemento contestuale P1/P2/P3 per la ricerca;
  3) valida i candidati OMS (validità codice ≠ appropriatezza clinica);
  4) esito: proposto da confermare | chiarimento necessario | nessuna corrispondenza.

Non inventa diagnosi, cause o coinvolgimenti tissutali assenti dal dato originale.
I log/audit espongono query, candidati e motivi senza dati identificativi.
"""
from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Feature flag (staging): default ON in questa copia; disabilita con =0
# ---------------------------------------------------------------------------
def oms_associazione_strict_enabled() -> bool:
    raw = os.getenv("ANETOMY_OMS_ASSOCIAZIONE_STRICT", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def oms_selection_agent_enabled() -> bool:
    """Proxy al flag del micro-agente (default ON staging)."""
    try:
        from core.codici_oms_selezione_agente import oms_selection_agent_enabled as _en

        return bool(_en())
    except Exception:
        raw = os.getenv("ANETOMY_OMS_SELECTION_AGENT", "1").strip().lower()
        return raw not in ("0", "false", "no", "off")


ESITO_PROPOSTO = "codice_proposto_da_confermare"
ESITO_CHIARIMENTO = "chiarimento_necessario"
ESITO_NESSUNA = "nessuna_corrispondenza_adeguata"

FONTE_RIFERITO = "riferito"
FONTE_DOCUMENTATO = "documentato"
FONTE_RILEVATO = "rilevato_esame"

_STATI_PIPELINE_OMS = {
    ESITO_PROPOSTO: "da_verificare_operatore",
    ESITO_CHIARIMENTO: "chiarimento_necessario",
    ESITO_NESSUNA: "nessuna_corrispondenza_adeguata",
}

# Titoli / stem ICD che richiedono diagnosi o patologia non giustificata da
# sola sensazione di tensione / sintomo aspecifico.
_RX_DIAGNOSI_MUSCOLARE = re.compile(
    r"(?i)\b("
    r"disorders?\s+of\s+muscles?|"
    r"myalgia|myositis|myopathy|"
    r"muscle\s+strain|strain\s+of\s+muscle|"
    r"contracture|hypertonia|spasticity|"
    r"fibromyalgia|"
    r"FB3Z|FB32|FB33|FB34|FB35"
    r")\b"
)

_RX_NEUROPATIA = re.compile(
    r"(?i)\b("
    r"neuropathy|neuritis|radiculopathy|"
    r"lesion\s+of\s+(?:ulnar|median|radial)\s+nerve|"
    r"ulnar\s+nerve\s+entrapment|cubital\s+tunnel|"
    r"carpal\s+tunnel\s+syndrome|"
    r"8C1[0-9]|8C8[0-9]|8B60"
    r")\b"
)

_RX_TENSIONE = re.compile(
    r"(?i)\b(tension[ei]?|tensione|tensioni|sensazione\s+di\s+tension)\w*\b"
)
_RX_DOLORE = re.compile(
    r"(?i)\b(dolor[ei]?|algia|pain|cervicalgia|lombalgia|gonalgia)\b"
)
_RX_SENZA_DOLORE = re.compile(
    r"(?i)\b(senza\s+dolor|no\s+pain|without\s+pain|non\s+riferisce\s+dolor)\w*"
)


def _ha_dolore_attestato(testo: str) -> bool:
    """True se c’è dolore riferito, escludendo negazioni («senza dolore»)."""
    t = _s(testo)
    if not t or not _RX_DOLORE.search(t):
        return False
    # Rimuovi span di negazione prima del match
    cleaned = _RX_SENZA_DOLORE.sub(" ", t)
    return bool(_RX_DOLORE.search(cleaned))
_RX_RIGIDITA = re.compile(r"(?i)\b(rigidit[aà]|stiffness|stiff)\b")
_RX_COSTRIZIONE = re.compile(r"(?i)\b(costriz|stretta|stringe|tightness)\b")
_RX_FORMICOLIO = re.compile(
    r"(?i)\b(formicol\w*|parestes\w*|tingling|pins\s+and\s+needles|intorpid\w*|numbness)\b"
)
_RX_INTERVENTO = re.compile(
    r"(?i)\b(intervento|operat\w*|chirurg\w*|surgery|surgical|artroscop\w*|protesi)\b"
)
_RX_TRAUMA = re.compile(
    r"(?i)\b(trauma|frattur\w*|contusion\w*|distorsion\w*|incident[ei]?|caduta)\b"
)
_RX_CUBITALE = re.compile(r"(?i)\bcubital[ei]?\b")
_RX_ULNARE = re.compile(r"(?i)\bulnar[ei]?\b|\bulnare\b")
_RX_SENSIBILITA = re.compile(
    r"(?i)\b(sensibilit[aà]|sensory|ipoestes\w*|hypoesthes\w*|riduzione\s+della\s+sensibil)\w*\b"
)

_SINONIMI_NORM: Tuple[Tuple[re.Pattern, str], ...] = (
    (_RX_CUBITALE, "ulnare"),
    (re.compile(r"(?i)\bATM\b|\bATM\b|\bmaxillo[-\s]?mandibolar\w*"), "maxillo-mandibolare"),
    (re.compile(r"(?i)\bmandibol\w*"), "mandibolare"),
)


def _s(v: Any) -> str:
    return str(v or "").strip()


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", _s(s).lower())


def _hash_corto(testo: str) -> str:
    raw = _norm(testo).encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:12] if raw else ""


# ---------------------------------------------------------------------------
# Contesto P1 / P2 / P3
# ---------------------------------------------------------------------------
def categoria_p_da_voce(row: Optional[dict]) -> str:
    """Restituisce ``p1`` | ``p2`` | ``p3`` (default p1)."""
    if not isinstance(row, dict):
        return "p1"
    try:
        from core.codici_termine_who_strato import voce_is_icf_p3

        if voce_is_icf_p3(row):
            return "p3"
    except Exception:
        pass
    amb = _norm(row.get("ambito_ui"))
    if amb.startswith("p3") or amb in ("valutazione_o",):
        return "p3"
    if amb.startswith("p2") or amb in ("baseline", "pregresso"):
        return "p2"
    tipo = _norm(row.get("tipo"))
    if tipo in ("pregresso", "baseline", "cronico"):
        return "p2"
    fonte = _norm(row.get("fonte_codifica"))
    if fonte in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
        return "p3"
    if fonte in ("anamnesi_remota", "baseline", "apr", "storia_clinica"):
        return "p2"
    # Intervento/trauma pregresso nel testo → P2 anche se tipo AI era «attuale»
    blob_early = _norm(
        " ".join(
            _s(row.get(k))
            for k in (
                "testo_originale",
                "motivazione",
                "citazione_colloquio",
                "condizione",
                "evidenza_testuale",
            )
        )
    )
    if _RX_INTERVENTO.search(blob_early) and not _RX_FORMICOLIO.search(blob_early):
        return "p2"
    try:
        from core.codici_distribuzione_regole import AMBITO_P1, AMBITO_P2, AMBITO_P3, inferisci_blocco_target

        blocco = inferisci_blocco_target(row, {})
        if blocco == AMBITO_P3:
            return "p3"
        if blocco == AMBITO_P2:
            return "p2"
        if blocco == AMBITO_P1:
            return "p1"
    except Exception:
        pass
    return "p1"


def sottotipo_da_voce(row: dict, categoria: str, testo: str) -> str:
    blob = _norm(f"{testo} {_s(row.get('baseline_tipologia'))} {_s(row.get('condizione'))}")
    if categoria == "p2":
        tip = _norm(row.get("baseline_tipologia"))
        if tip in ("chirurgico", "intervento"):
            return "intervento_pregresso"
        if tip in ("traumatologico", "trauma"):
            return "trauma_pregresso"
        try:
            from core.codici_baseline_tipologia import (
                TIPO_CHIRURGICO,
                TIPO_TRAUMATOLOGICO,
                _infer_tipologia_da_testo,
            )

            inferred = _norm(_infer_tipologia_da_testo(row))
            if inferred == _norm(TIPO_CHIRURGICO) or _RX_INTERVENTO.search(blob):
                return "intervento_pregresso"
            if inferred == _norm(TIPO_TRAUMATOLOGICO) or _RX_TRAUMA.search(blob):
                return "trauma_pregresso"
        except Exception:
            if _RX_INTERVENTO.search(blob):
                return "intervento_pregresso"
            if _RX_TRAUMA.search(blob):
                return "trauma_pregresso"
        return "condizione_remota"
    if categoria == "p3":
        if _RX_SENSIBILITA.search(blob):
            return "reperto_sensoriale"
        if re.search(r"(?i)\b(mobilit|rom|limitaz|attivita|funzion)", blob):
            return "limitazione_funzionale"
        return "alterazione_funzionale"
    # P1
    if _RX_FORMICOLIO.search(blob):
        return "parestesia"
    if _RX_TENSIONE.search(blob) and not _ha_dolore_attestato(blob):
        return "sensazione_tensione"
    if _ha_dolore_attestato(blob):
        return "sintomo_dolore"
    if _RX_RIGIDITA.search(blob):
        return "sintomo_rigidita"
    return "sintomo_riferito"


def fonte_evidenza_da_voce(row: dict, categoria: str) -> str:
    fonte = _norm(row.get("fonte_codifica"))
    if categoria == "p3" or fonte in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
        return FONTE_RILEVATO
    if fonte in ("anamnesi_remota", "baseline", "apr") or _norm(row.get("tipo")) == "pregresso":
        return FONTE_DOCUMENTATO
    return FONTE_RIFERITO


def sede_da_voce(row: dict, testo: str) -> str:
    for k in ("localizzazione_distretto", "regione_anatomica", "distretto_icf"):
        v = _s(row.get(k))
        if v:
            return v
    try:
        from core.codici_problema_n_geo import region_labels_da_testo

        labs = sorted(region_labels_da_testo(testo) or [])
        if labs:
            return ", ".join(labs)
    except Exception:
        pass
    return ""


def lateralita_da_voce(row: dict, testo: str) -> str:
    for k in ("lateralita", "lato", "side"):
        v = _s(row.get(k))
        if v:
            return v
    m = re.search(r"(?i)\b(destra|destro|sinistra|sinistro|bilaterale|dx|sx|right|left)\b", testo)
    return m.group(1) if m else ""


def temporalita_da_voce(row: dict, testo: str) -> str:
    for k in ("temporalita", "stato_temporale", "stato_evolutivo"):
        v = _s(row.get(k))
        if v:
            return v
    blob = _norm(testo)
    if re.search(r"(?i)\b(pregress|remoto|anni\s+fa|in\s+passato|history\s+of)\b", blob):
        return "pregresso"
    if re.search(r"(?i)\b(cronico|da\s+anni|pluriennale)\b", blob):
        return "cronico"
    if re.search(r"(?i)\b(acuto|da\s+pochi|questa\s+settimana|oggi)\b", blob):
        return "attuale"
    return ""


# ---------------------------------------------------------------------------
# Preserva originale + normalizzazione senza diagnosi
# ---------------------------------------------------------------------------
def estrai_testo_originale(row: Optional[dict]) -> str:
    """Testo clinico originale (paziente/esame), mai sostituito dal titolo WHO."""
    if not isinstance(row, dict):
        return ""
    for k in (
        "testo_originale",
        "frase_paziente",
        "citazione_colloquio",
        "citazione_trascrizione",
        "evidenza_testuale",
        "motivazione",
        "citazione_esame",
        "riferimento_colloquio",
    ):
        v = _s(row.get(k))
        if len(v) >= 3:
            return v
    # Fallback: condizione solo se sembra IT / non titolo WHO patogenetico
    cond = _s(row.get("condizione"))
    if cond and not _RX_DIAGNOSI_MUSCOLARE.search(cond):
        try:
            from core.classification_card_search import _sembra_italiano

            if _sembra_italiano(cond):
                return cond
        except Exception:
            if re.search(r"[àèéìòù]", cond) or re.search(
                r"(?i)\b(tension|dolor|formicol|intervento|sensibilit)", cond
            ):
                return cond
    return cond


def normalizza_concetto(testo: str, *, categoria: str = "p1", sottotipo: str = "") -> str:
    """
    Normalizza sinonimi/terminologia senza introdurre diagnosi.

    Esempi:
      - cubitale → ulnare
      - tensioni multi-distretto → sensazione di tensione (non disorder of muscles)
      - formicolio → formicolio/parestesia (non neuropatia)
    """
    t = _s(testo)
    if not t:
        return ""
    out = t
    for rx, repl in _SINONIMI_NORM:
        out = rx.sub(repl, out)
    out = re.sub(r"(?i)\bnervo\s+cubitale\b", "nervo ulnare", out)
    out = re.sub(r"(?i)\bcubital\s+nerve\b", "ulnar nerve", out)

    n = _norm(out)
    if categoria == "p1" and (
        sottotipo == "sensazione_tensione"
        or (_RX_TENSIONE.search(n) and not _ha_dolore_attestato(n))
    ):
        # Concetto sintomatologico; non «disorders of muscles»
        return "sensazione di tensione muscolare"
    if categoria == "p1" and (_RX_FORMICOLIO.search(n) or sottotipo == "parestesia"):
        return "formicolio / parestesia"
    if categoria == "p2" and (_RX_INTERVENTO.search(n) and (_RX_ULNARE.search(n) or "ulnar" in n)):
        return "intervento pregresso sul nervo ulnare"
    if categoria == "p3" and _RX_SENSIBILITA.search(n):
        return "riduzione della sensibilità (reperto d'esame)"
    # Rimuovi eventuale titolo WHO patogenetico se era finito nel testo
    if _RX_DIAGNOSI_MUSCOLARE.search(out) and _RX_TENSIONE.search(_norm(testo)):
        return "sensazione di tensione muscolare"
    return " ".join(out.split())[:240]


def query_oms_da_concetto(
    concetto: str,
    *,
    categoria: str,
    sottotipo: str = "",
    sede: str = "",
    testo_originale: str = "",
) -> str:
    """Query EN per ricerca OMS, vincolata allo strato P1/P2/P3."""
    c = _norm(concetto)
    orig = _norm(testo_originale or concetto)
    sede_l = _norm(sede)

    if categoria == "p3":
        if _RX_SENSIBILITA.search(orig) or sottotipo == "reperto_sensoriale":
            return "sensory functions"
        if re.search(r"(?i)\bmobilit|joint", orig):
            return "mobility of joint functions"
        if _RX_TENSIONE.search(orig):
            return "muscle tone functions"
        return "body functions"

    if categoria == "p2":
        if "ulnar" in c or "ulnare" in c:
            # Intervento: non «lesion of ulnar nerve» (diagnosi attuale)
            if _RX_INTERVENTO.search(orig) or sottotipo == "intervento_pregresso":
                return "history of ulnar nerve surgery"
            return "ulnar nerve"
        if _RX_INTERVENTO.search(orig):
            return "history of surgical procedure"
        if _RX_TRAUMA.search(orig):
            return "history of injury"
        # Condizione remota: usa concetto senza forzare «resolved»
        en = concetto if not re.search(r"[àèéìòù]", concetto) else c
        return en[:120]

    # P1 — lemma clinico attestato prima del fallback per solo distretto/dolore generico
    try:
        from core.codici_associazione_regole import query_oms_da_lemma_attestato

        q_lemma = query_oms_da_lemma_attestato(
            f"{orig} {c}", sede=sede_l, lateralita=""
        )
        if q_lemma:
            return q_lemma
    except Exception:
        pass

    # P1 — sintomatologico
    if sottotipo == "sensazione_tensione" or (
        _RX_TENSIONE.search(orig) and not _ha_dolore_attestato(orig)
    ):
        # Non cercare «disorders of muscles»; lascia query sintomo → validazione/chiarimento
        if "cervic" in sede_l or "cervic" in orig:
            return "sensation of tension neck"
        if "lomb" in sede_l or "lomb" in orig or "low back" in orig:
            return "sensation of tension low back"
        return "sensation of muscle tension"
    if _RX_FORMICOLIO.search(orig) or sottotipo == "parestesia":
        return "tingling"
    if _ha_dolore_attestato(orig):
        if "cervic" in orig or "neck" in orig:
            return "cervical spine pain"
        if "lomb" in orig or "low back" in orig:
            return "low back pain"
        return "pain"
    return concetto[:120]


def elemento_clinico_da_voce(row: Optional[dict]) -> Dict[str, Any]:
    """Elemento contestuale completo per ricerca/validazione OMS."""
    if not isinstance(row, dict):
        return {
            "categoria": "p1",
            "sottotipo": "sintomo_riferito",
            "testo_originale": "",
            "concetto_normalizzato": "",
            "sede": "",
            "lateralita": "",
            "temporalita_stato": "",
            "fonte_evidenza": FONTE_RIFERITO,
            "query_oms": "",
        }
    testo = estrai_testo_originale(row)
    if _s(row.get("testo_originale")):
        testo = _s(row.get("testo_originale"))
    cat = categoria_p_da_voce(row)
    sub = sottotipo_da_voce(row, cat, testo)
    concetto = _s(row.get("concetto_normalizzato")) or normalizza_concetto(
        testo, categoria=cat, sottotipo=sub
    )
    sede = sede_da_voce(row, testo)
    lat = lateralita_da_voce(row, testo)
    temp = temporalita_da_voce(row, testo)
    fonte = fonte_evidenza_da_voce(row, cat)
    query = query_oms_da_concetto(
        concetto,
        categoria=cat,
        sottotipo=sub,
        sede=sede,
        testo_originale=testo,
    )
    return {
        "categoria": cat,
        "sottotipo": sub,
        "testo_originale": testo,
        "concetto_normalizzato": concetto,
        "sede": sede or "",
        "lateralita": lat or "",
        "temporalita_stato": temp or "",
        "fonte_evidenza": fonte,
        "query_oms": query,
    }


def arricchisci_voce_contesto_oms(row: Dict[str, Any]) -> Dict[str, Any]:
    """Scrive campi contesto sulla voce senza sovrascrivere lock/testo_originale esistente."""
    if not isinstance(row, dict):
        return row
    out = dict(row)
    el = elemento_clinico_da_voce(out)
    if not _s(out.get("testo_originale")) and el["testo_originale"]:
        out["testo_originale"] = el["testo_originale"][:500]
    out["concetto_normalizzato"] = el["concetto_normalizzato"][:240]
    out.setdefault("oms_categoria", el["categoria"])
    out.setdefault("oms_sottotipo", el["sottotipo"])
    if el["sede"] and not _s(out.get("localizzazione_distretto")):
        out["localizzazione_distretto"] = el["sede"][:120]
    if el["lateralita"] and not _s(out.get("lateralita")):
        out["lateralita"] = el["lateralita"][:40]
    if el["temporalita_stato"] and not _s(out.get("temporalita_stato")):
        out["temporalita_stato"] = el["temporalita_stato"][:40]
    out["fonte_evidenza_oms"] = el["fonte_evidenza"]
    # Se condizione/codice è un titolo patogenetico spurio su tensione → ripristina
    cond = _s(out.get("condizione"))
    code_blob = " ".join(_s(out.get(k)) for k in ("codice", "codice_icd11", "descrizione_codice"))
    if el["sottotipo"] == "sensazione_tensione" and (
        _RX_DIAGNOSI_MUSCOLARE.search(cond) or _RX_DIAGNOSI_MUSCOLARE.search(code_blob)
    ):
        out["condizione"] = el["concetto_normalizzato"][:200]
        for k in ("codice", "codice_icd11", "descrizione_codice", "descrizione"):
            val = _s(out.get(k))
            if _RX_DIAGNOSI_MUSCOLARE.search(val) or val.upper() == "FB3Z":
                out.pop(k, None)
        out["oms_esito"] = ESITO_CHIARIMENTO
        out["stato_pipeline"] = _STATI_PIPELINE_OMS[ESITO_CHIARIMENTO]
        out["oms_motivo"] = "chiarire_se_dolore_rigidita_o_costrizione"
        out["pipeline_nota"] = (
            "Condizione ripristinata: titolo OMS patogenetico non giustificato "
            "dal testo originale (sensazione di tensione)."
        )
    return out


# ---------------------------------------------------------------------------
# Validazione candidati (post-ricerca OMS)
# ---------------------------------------------------------------------------
def _candidato_blob(candidato: dict) -> str:
    return " ".join(
        _s(candidato.get(k))
        for k in ("codice", "theCode", "code", "title", "descrizione", "descrizione_codice")
    )


def _codice_candidato(candidato: dict) -> str:
    for k in ("codice", "theCode", "code", "codice_icd11", "codice_icf"):
        v = _s(candidato.get(k))
        if v:
            return v
    return ""


def valida_appropriatezza_clinica(
    elemento: Dict[str, Any],
    candidato: dict,
) -> Tuple[bool, str]:
    """
    Appropriatezza clinica del candidato rispetto al dato originale.

    Distinto dalla sola esistenza/validità del codice OMS.
    """
    if not isinstance(candidato, dict):
        return False, "candidato_non_valido"
    blob = _candidato_blob(candidato)
    code = _codice_candidato(candidato)
    cat = elemento.get("categoria") or "p1"
    sub = elemento.get("sottotipo") or ""
    orig = _norm(elemento.get("testo_originale") or "")
    conc = _norm(elemento.get("concetto_normalizzato") or "")

    # P1 tensione: vietato FB3Z / disorders of muscles / mialgia / contrattura / ipertono
    if cat == "p1" and (
        sub == "sensazione_tensione"
        or (_RX_TENSIONE.search(orig) and not _ha_dolore_attestato(orig))
    ):
        if _RX_DIAGNOSI_MUSCOLARE.search(blob) or code.upper() in ("FB3Z", "FB32", "FB33"):
            return False, "p1_tensione_non_giustifica_diagnosi_muscolare"
        # Senza dolore/rigidità espliciti non accettare pain codes aggressivi da sola tensione
        if re.search(r"(?i)\bunspecified\b", blob) and "muscle" in blob.lower():
            return False, "p1_tensione_unspecified_muscle_disorder"

    # P1 formicolio: non dedurre neuropatia ulnare
    if cat == "p1" and (sub == "parestesia" or _RX_FORMICOLIO.search(orig)):
        if _RX_NEUROPATIA.search(blob):
            # Accetta solo se il testo originale menziona già nervo/diagnosi
            if not re.search(r"(?i)\b(nervo|neuropat|tunnel|ulnare|cubitale|mediano)\b", orig):
                return False, "p1_parestesia_non_giustifica_neuropatia"

    # P2 intervento ulnare: non dedurre neuropatia attuale / tipo procedura / complicanza
    if cat == "p2" and (
        sub == "intervento_pregresso"
        or (_RX_INTERVENTO.search(orig) and (_RX_ULNARE.search(orig) or _RX_CUBITALE.search(orig)))
    ):
        if re.search(r"(?i)\b(complicat|entrapment|neuropathy|current)\b", blob):
            return False, "p2_intervento_non_giustifica_complicanza_o_neuropatia_attuale"
        if re.search(r"(?i)\blesion\s+of\s+ulnar\s+nerve\b", blob):
            # Lesione ≠ intervento documentato; scarta come deduzione
            return False, "p2_intervento_non_e_lesione_nervo"

    # P3: non accettare ICD nosologici; preferire ICF
    if cat == "p3":
        if code and not re.match(r"(?i)^[bsde]\d", code):
            if re.match(r"(?i)^[A-Z][A-Z0-9.]+$", code):
                return False, "p3_richiede_icf_non_icd_nosologico"
        if _RX_DIAGNOSI_MUSCOLARE.search(blob) and elemento.get("fonte_evidenza") == FONTE_RILEVATO:
            if not _RX_TENSIONE.search(orig) and not re.search(r"(?i)\btono|tone\b", orig):
                return False, "p3_diagnosi_muscolare_non_in_reperto"

    # Relazioni causali assenti
    if re.search(r"(?i)\bdue\s+to\b|\bsecondary\s+to\b|\bcaused\s+by\b", blob):
        if not re.search(r"(?i)\b(dovut|secondar|causat|da\s+)", orig):
            return False, "relazione_causale_assente_nel_dato"

    # P1: privilegia sintomatologia — scarta «disorder/disease» se originale è solo sintomo
    if cat == "p1" and re.search(r"(?i)\b(disorder|disease|syndrome)\b", blob):
        if not re.search(r"(?i)\b(disturb|malatt|sindrom|diagnos|patolog)\b", orig + " " + conc):
            # Eccezione: headache syndromes noti se cefalea nel testo
            if not re.search(r"(?i)\b(headache|cefalea|emicrania|migraine)\b", blob + " " + orig):
                return False, "p1_sintomo_non_giustifica_disorder"

    # Lemma clinico ↔ titolo codice (corpus-general: niente first-hit per solo distretto)
    try:
        from core.codici_associazione_regole import valida_lemma_condizione_vs_codice

        ok_lem, why_lem = valida_lemma_condizione_vs_codice(
            f"{orig} {conc}",
            f"{blob} {code}",
        )
        if not ok_lem:
            return False, why_lem
    except Exception:
        pass

    return True, "ok"


def richiede_chiarimento(elemento: Dict[str, Any]) -> Tuple[bool, str]:
    """True se il dato è ambiguo e non va forzata un'assegnazione codice."""
    orig = _norm(elemento.get("testo_originale") or "")
    cat = elemento.get("categoria") or "p1"
    sub = elemento.get("sottotipo") or ""
    if cat == "p1" and (
        sub == "sensazione_tensione"
        or (_RX_TENSIONE.search(orig) and not _ha_dolore_attestato(orig))
    ):
        if not (
            _ha_dolore_attestato(orig)
            or _RX_RIGIDITA.search(orig)
            or _RX_COSTRIZIONE.search(orig)
        ):
            return True, "chiarire_se_dolore_rigidita_o_costrizione"
    if cat == "p2" and sub == "intervento_pregresso":
        # Intervento senza tipo procedura: ok registrare senza codice forzato
        if not re.search(r"(?i)\b(decompress|trasposiz|neurolis|release|trasposition)\b", orig):
            # Non è chiarimento bloccante se possiamo lasciare senza codice;
            # chiarimento solo se si tenta forzatura diagnosi
            return False, ""
    return False, ""


def seleziona_candidato_oms(
    elemento: Dict[str, Any],
    candidati: List[dict],
    *,
    api_key: Optional[str] = None,
    transcript_snippet: str = "",
    agent_fn: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Seleziona (o rifiuta) un candidato dopo la ricerca OMS.

    Con ``ANETOMY_OMS_SELECTION_AGENT=1``: se ambiguità (>1 lemma-ok) o nessun
    lemma-ok con candidati presenti, invoca il micro-agente; post-scelta i veto
    hard lemma restano. Short-circuit: 1 lemma-ok → nessun LLM.

    Ritorna dict con: esito, candidato|None, motivo, candidati_valutati, oms_selection_agent.
    """
    valutati: List[dict] = []
    accettabili: List[Tuple[dict, str]] = []
    agent_meta: Optional[Dict[str, Any]] = None

    chiarire, motivo_ch = richiede_chiarimento(elemento)
    if chiarire:
        for c in candidati or []:
            ok, why = valida_appropriatezza_clinica(elemento, c)
            valutati.append(
                {
                    "codice": _codice_candidato(c),
                    "title": _s(c.get("title") or c.get("descrizione") or c.get("descrizione_codice"))[:120],
                    "accettato": False,
                    "motivo": why if not ok else "scartato_per_chiarimento_richiesto",
                }
            )
        return {
            "esito": ESITO_CHIARIMENTO,
            "candidato": None,
            "motivo": motivo_ch,
            "candidati_valutati": valutati,
            "query_oms": elemento.get("query_oms") or "",
            "oms_selection_agent": {"invoked": False, "reason": "chiarimento_richiesto"},
        }

    for c in candidati or []:
        ok, why = valida_appropriatezza_clinica(elemento, c)
        entry = {
            "codice": _codice_candidato(c),
            "title": _s(c.get("title") or c.get("descrizione") or c.get("descrizione_codice"))[:120],
            "accettato": ok,
            "motivo": why,
        }
        valutati.append(entry)
        if ok:
            accettabili.append((c, why))

    n_cand = len([c for c in (candidati or []) if isinstance(c, dict)])
    n_ok = len(accettabili)

    # Short-circuit: un solo candidato lemma-ok → proposta diretta, no agente.
    if n_ok == 1:
        best, why = accettabili[0]
        return {
            "esito": ESITO_PROPOSTO,
            "candidato": best,
            "motivo": why,
            "candidati_valutati": valutati,
            "query_oms": elemento.get("query_oms") or "",
            "oms_selection_agent": {"invoked": False, "reason": "short_circuit_un_lemma_ok"},
        }

    # Micro-agente su ambiguità o codice vuoto post-veto (candidati presenti).
    try:
        from core.codici_oms_selezione_agente import (
            applica_scelta_agente_con_veto,
            deve_invocare_agente_selezione,
            scegli_codice_oms_con_agente,
        )

        # Senza mock né API key: nessun LLM (fallback motore lemma-ok / N/D).
        can_call_agent = agent_fn is not None or bool(_s(api_key))
        if not can_call_agent:
            try:
                from core.api_key_manager import APIKeyManager

                can_call_agent = bool(_s(APIKeyManager.get_gemini_api_key()))
            except Exception:
                can_call_agent = False
        if can_call_agent and deve_invocare_agente_selezione(
            n_candidati=n_cand, n_lemma_ok=n_ok
        ):
            cond_blob = " ".join(
                _s(elemento.get(k))
                for k in (
                    "testo_originale",
                    "concetto_normalizzato",
                    "sede",
                    "lateralita",
                )
            )
            scelta = scegli_codice_oms_con_agente(
                condizione=_s(elemento.get("concetto_normalizzato") or elemento.get("testo_originale")),
                distretto=_s(elemento.get("sede")),
                lato=_s(elemento.get("lateralita")),
                candidati=list(candidati or []),
                transcript_snippet=transcript_snippet
                or _s(elemento.get("testo_originale"))[:280],
                api_key=api_key,
                agent_fn=agent_fn,
            )
            post = applica_scelta_agente_con_veto(
                condizione_blob=cond_blob,
                scelta=scelta,
                candidati_raw=list(candidati or []),
            )
            agent_meta = post.get("agent") or scelta.to_audit()
            # Ri-valida appropriatezza clinica completa (non solo lemma).
            if post.get("accettato") and post.get("candidato"):
                ok_c, why_c = valida_appropriatezza_clinica(elemento, post["candidato"])
                if ok_c:
                    return {
                        "esito": ESITO_PROPOSTO,
                        "candidato": post["candidato"],
                        "motivo": why_c or "scelta_agente",
                        "candidati_valutati": valutati,
                        "query_oms": elemento.get("query_oms") or "",
                        "oms_selection_agent": agent_meta,
                    }
                agent_meta = {
                    **agent_meta,
                    "veto_hard": why_c,
                    "esito": "defer",
                }
            # Defer/veto: mai promuovere candidati lemma-fail.
            # Se restano accettabili lemma-ok e l'agente non ha chiuso, fallback first-ok.
            if accettabili:
                best, why = accettabili[0]
                return {
                    "esito": ESITO_PROPOSTO,
                    "candidato": best,
                    "motivo": why,
                    "candidati_valutati": valutati,
                    "query_oms": elemento.get("query_oms") or "",
                    "oms_selection_agent": {
                        **(agent_meta or {}),
                        "fallback_first_lemma_ok": True,
                    },
                }
            return {
                "esito": ESITO_NESSUNA,
                "candidato": None,
                "motivo": _s(post.get("motivo_veto")) or "agente_defer_o_veto",
                "candidati_valutati": valutati,
                "query_oms": elemento.get("query_oms") or "",
                "oms_selection_agent": agent_meta,
            }
    except Exception:
        agent_meta = {"invoked": False, "reason": "agente_non_disponibile"}

    if not accettabili:
        return {
            "esito": ESITO_NESSUNA,
            "candidato": None,
            "motivo": "nessun_candidato_clinicamente_appropriato",
            "candidati_valutati": valutati,
            "query_oms": elemento.get("query_oms") or "",
            "oms_selection_agent": agent_meta
            or {"invoked": False, "reason": "flag_off_o_nessun_ok"},
        }

    # Flag OFF o agente non invocato con >1 ok: first accettabile (comportamento legacy)
    best, why = accettabili[0]
    return {
        "esito": ESITO_PROPOSTO,
        "candidato": best,
        "motivo": why,
        "candidati_valutati": valutati,
        "query_oms": elemento.get("query_oms") or "",
        "oms_selection_agent": agent_meta
        or {"invoked": False, "reason": "legacy_first_accettabile"},
    }


def applica_esito_oms_a_voce(row: dict, selezione: Dict[str, Any]) -> dict:
    """Applica esito sulla voce: conserva originale; codice solo se proposto."""
    out = arricchisci_voce_contesto_oms(row)
    esito = selezione.get("esito") or ESITO_NESSUNA
    out["oms_esito"] = esito
    out["oms_query"] = _s(selezione.get("query_oms"))[:160]
    out["oms_motivo"] = _s(selezione.get("motivo"))[:240]
    out["oms_candidati_valutati"] = list(selezione.get("candidati_valutati") or [])[:8]
    if isinstance(selezione.get("oms_selection_agent"), dict):
        out["oms_selection_agent"] = selezione["oms_selection_agent"]
    out["oms_audit"] = audit_associazione_oms(out, selezione)

    # Non obbligare assegnazione
    if esito != ESITO_PROPOSTO:
        # Svuota qualsiasi codice spurio da first-hit precedente (non solo FB3Z)
        for k in ("codice", "codice_icd11"):
            code = _s(out.get(k))
            if code and code.upper() not in ("N/D", "N/A", "—", "-"):
                out.pop(k, None)
        # Se condizione è titolo patogenetico, ripristina
        if _RX_DIAGNOSI_MUSCOLARE.search(_s(out.get("condizione"))):
            out["condizione"] = _s(out.get("concetto_normalizzato") or out.get("testo_originale"))[:200]
        try:
            from core.codici_associazione_regole import sanitizza_voce_per_regole_associazione

            out = sanitizza_voce_per_regole_associazione(out)
        except Exception:
            pass
        out["stato_pipeline"] = _STATI_PIPELINE_OMS.get(esito, esito)
        out["verificato_who"] = False
        out.pop("verificato_lookup_locale", None)
        if esito == ESITO_CHIARIMENTO:
            out["pipeline_nota"] = (
                f"Chiarimento necessario: {out['oms_motivo']}. "
                "Dato clinico conservato; nessun codice assegnato automaticamente."
            )
        else:
            out["pipeline_nota"] = (
                "Nessuna corrispondenza OMS adeguata. "
                "Dato clinico conservato; codice non assegnato."
            )
        return out

    cand = selezione.get("candidato") or {}
    code = _codice_candidato(cand)
    title = _s(cand.get("title") or cand.get("descrizione") or cand.get("descrizione_codice"))
    if code:
        out["codice"] = code
        if categoria_p_da_voce(out) == "p3" or re.match(r"(?i)^[bsde]\d", code):
            out["codice_icf"] = code
        else:
            out["codice_icd11"] = code
    if title:
        out["descrizione_codice"] = title[:200]
        out["descrizione"] = title[:200]
        # Termine WHO = titolo ufficiale; condizione clinica resta sul concetto/originale
        out["termine_who_operatore"] = title[:140]
    # NON sovrascrivere condizione con titolo WHO se abbiamo originale/concetto
    if _s(out.get("concetto_normalizzato")):
        # Mantieni condizione come concetto normalizzato (non diagnosi WHO)
        if not _s(out.get("condizione")) or _RX_DIAGNOSI_MUSCOLARE.search(_s(out.get("condizione"))):
            out["condizione"] = out["concetto_normalizzato"][:200]
    out["stato_pipeline"] = _STATI_PIPELINE_OMS[ESITO_PROPOSTO]
    out["pipeline_nota"] = f"Codice OMS proposto da confermare ({code}). Motivo: {out['oms_motivo']}"
    return out


def audit_associazione_oms(row: dict, selezione: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Audit ispezionabile senza dati identificativi (hash del testo, non il testo)."""
    el = elemento_clinico_da_voce(row)
    sel = selezione or {}
    return {
        "categoria": el.get("categoria"),
        "sottotipo": el.get("sottotipo"),
        "fonte_evidenza": el.get("fonte_evidenza"),
        "sede": el.get("sede") or "",
        "lateralita": el.get("lateralita") or "",
        "temporalita_stato": el.get("temporalita_stato") or "",
        "testo_originale_hash": _hash_corto(el.get("testo_originale") or ""),
        "concetto_normalizzato": (el.get("concetto_normalizzato") or "")[:120],
        "query_oms": _s(sel.get("query_oms") or el.get("query_oms") or row.get("oms_query"))[:160],
        "esito": sel.get("esito") or row.get("oms_esito") or "",
        "motivo": _s(sel.get("motivo") or row.get("oms_motivo"))[:240],
        "n_candidati": len(sel.get("candidati_valutati") or row.get("oms_candidati_valutati") or []),
        "candidati": list(sel.get("candidati_valutati") or row.get("oms_candidati_valutati") or [])[:5],
        "oms_selection_agent": sel.get("oms_selection_agent")
        or row.get("oms_selection_agent")
        or {"invoked": False},
    }


def sanitizza_condizione_ai_spuria(row: dict) -> dict:
    """
    Post-AI / defer: se Gemini ha messo un titolo patogenetico in ``condizione``
    ma l'evidenza è solo tensione/sintomo, ripristina il concetto.
    """
    if not isinstance(row, dict):
        return row
    # arricchisci già ripristina condizione e può impostare chiarimento su tensione+FB3Z
    out = arricchisci_voce_contesto_oms(row)
    cond = _s(out.get("condizione"))
    orig = _norm(out.get("testo_originale") or "")
    code_blob = " ".join(
        _s(out.get(k)) for k in ("codice", "codice_icd11", "descrizione_codice", "descrizione")
    )
    if _RX_TENSIONE.search(orig) and (
        _RX_DIAGNOSI_MUSCOLARE.search(cond)
        or _RX_DIAGNOSI_MUSCOLARE.search(code_blob)
        or "FB3Z" in code_blob.upper()
    ):
        out["condizione"] = _s(out.get("concetto_normalizzato"))[:200]
        for k in ("codice", "codice_icd11", "descrizione_codice", "descrizione"):
            val = _s(out.get(k))
            if _RX_DIAGNOSI_MUSCOLARE.search(val) or val.upper() == "FB3Z":
                out.pop(k, None)
        out["oms_esito"] = ESITO_CHIARIMENTO
        out["stato_pipeline"] = _STATI_PIPELINE_OMS[ESITO_CHIARIMENTO]
        out["oms_motivo"] = "chiarire_se_dolore_rigidita_o_costrizione"
        out["pipeline_nota"] = (
            "AI aveva normalizzato la tensione in diagnosi muscolare OMS; "
            "dato originale preservato, codice non assegnato."
        )
    if _RX_FORMICOLIO.search(orig) and (
        _RX_NEUROPATIA.search(cond) or _RX_NEUROPATIA.search(code_blob)
    ):
        if not re.search(r"(?i)\b(nervo|neuropat|tunnel)\b", orig):
            out["condizione"] = _s(out.get("concetto_normalizzato"))[:200]
            for k in ("codice", "codice_icd11"):
                if _RX_NEUROPATIA.search(_s(out.get(k))):
                    out.pop(k, None)
            out["oms_esito"] = ESITO_NESSUNA
            out["stato_pipeline"] = _STATI_PIPELINE_OMS[ESITO_NESSUNA]
            out["oms_motivo"] = "p1_parestesia_non_giustifica_neuropatia"
    try:
        from core.codici_associazione_regole import sanitizza_voce_per_regole_associazione

        out = sanitizza_voce_per_regole_associazione(out)
    except Exception:
        pass
    return out
