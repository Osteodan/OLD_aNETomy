# -*- coding: utf-8 -*-
"""Problema principale del check-in: etichetta breve per il paziente (sito + disfunzione)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

CHECKIN_PROBLEMA_PLACEHOLDER = "{problema_principale}"
GENERIC_PROBLEMA = "il problema per cui è in cura"

_RX_DOMANDA_LIBERA_PROBLEMA = re.compile(
    r"(?i)qual\s+[eè]\s+il\s+problema\s+principale"
)
_RX_DOMANDA_VAS_CHECKIN = re.compile(
    r"(?i)quanto\s+[eè]\s+intens[oa].*problema"
)
_RX_MOTIVO_PREFIX = re.compile(
    r"(?i)^(motivo\s+di\s+consulto(?:\s+primario)?|problema\s+dominante)\s*:\s*"
)

_RX_NARRATIVA = re.compile(
    r"(?i)^\s*(?:"
    r"(?:la|il)\s+pazient[ea]\s+(?:riferisce|dice|riporta|descrive|sostiene)\s+(?:che\s+)?"
    r"|riferisce\s+(?:che\s+)?"
    r"|dice\s+(?:che\s+)?"
    r"|riporta\s+(?:che\s+)?"
    r"|secondo\s+(?:il|la)\s+pazient[ea]\s*"
    r")"
)
_RX_CITAZIONE = re.compile(r"[«»\"''„“”]")
_RX_ELLISSI = re.compile(r"…|\.{2,}")
_RX_VERBO_FRASE = re.compile(
    r"(?i)\b(è|sono|riferisce|dice|ha|hanno|funzion|c['\u2019]?ha)\b"
)

_SITI: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"(?i)\balluce\s+valg"), "alluce valgo"),
    (re.compile(r"(?i)(?:l['\u2019])?alluce\b|hallux|metatarso[\s-]?falange"), "alluce"),
    (re.compile(r"(?i)\bavampied"), "avampiede"),
    (re.compile(r"(?i)\bretropied|tallone|calcagn|achill"), "tallone"),
    (re.compile(r"(?i)\bcavigli"), "caviglia"),
    (re.compile(r"(?i)\bginocchi|gonalgi"), "ginocchio"),
    (re.compile(r"(?i)\banc[ae]\b|\bhip\b"), "anca"),
    (re.compile(r"(?i)\bcoccig"), "coccige"),
    (re.compile(r"(?i)\blombalg|\blombare\b|\brachide\s+lomb"), "lombare"),
    (re.compile(r"(?i)\bcervicalg|\bcervical|\brachide\s+cervic|\bcollo\b|\bnuca\b"), "collo"),
    (re.compile(r"(?i)\bdorsal|\btoracic|\bschien[ae]\b"), "schiena"),
    (re.compile(r"(?i)\bspall[ae]\b|\bshoulder"), "spalla"),
    (re.compile(r"(?i)\bgomit"), "gomito"),
    (re.compile(r"(?i)\bpolso\b|\bmano\b|\bpollice"), "mano/polso"),
    (re.compile(r"(?i)\batm\b|temporomandibol|mandibol|trigemin"), "ATM"),
    (re.compile(r"(?i)\bcefale|emicran|mal\s+di\s+testa"), "testa"),
    (re.compile(r"(?i)\bpied[ei]\b|\bplantar|\bpodalic"), "piede"),
)

_SINTOMI: Tuple[Tuple[re.Pattern, str], ...] = (
    # Solo sostantivi clinici (non aggettivi del discorso: «rigido», «doloroso»).
    (re.compile(r"(?i)\brigidit[aà]\b|\bstiffness\b"), "rigidità"),
    (re.compile(r"(?i)\blimitazion[ei]\b|\bipomobilit"), "limitazione"),
    (re.compile(r"(?i)\blombalgia\b|\bcervicalgia\b|\bgonalgia\b|\bcefalea\b"), "dolore"),
    (re.compile(r"(?i)\bdolore\b|\bpain\b"), "dolore"),
    (re.compile(r"(?i)\bformicolio\b|\bparestes"), "formicolio"),
    (re.compile(r"(?i)\bgonfiore\b|\bedema\b"), "gonfiore"),
    (re.compile(r"(?i)\btensione\b|\btiraggio\b"), "tensione"),
)

# Code colloquiali dopo congiunzione (non utili al paziente).
_RX_CODA_COLLOQUIALE = re.compile(
    r"(?i)\s+(?:e|ed)\s+(?:['\u2019\"]?\s*)?(?:non\s+c['\u2019]?ha|non\s+funzion|non\s+riesco).*$"
)

# Siti femminili (per lateralità e articolo della preposizione).
_SITI_FEM = frozenset({"spalla", "caviglia", "anca", "schiena", "testa", "mano/polso"})


def _norm_spazi(testo: str) -> str:
    return " ".join(str(testo or "").split()).strip()


def _is_narrativa(testo: str) -> bool:
    t = _norm_spazi(testo)
    if not t:
        return False
    if _RX_NARRATIVA.search(t):
        return True
    if _RX_CITAZIONE.search(t) and len(t) > 40:
        return True
    if _RX_ELLISSI.search(t):
        return True
    if re.search(r"(?i)\bnon\s+c['\u2019]?ha\b", t):
        return True
    return False


def _sito_da_testo(testo: str) -> str:
    t = _norm_spazi(testo)
    for rx, lab in _SITI:
        if rx.search(t):
            return lab
    return ""


def _sintomo_da_testo(testo: str) -> str:
    t = _norm_spazi(testo)
    for rx, lab in _SINTOMI:
        if rx.search(t):
            return lab
    return ""


def _lateralita(testo: str, sito: str = "") -> str:
    """Lateralità dal testo; se entrambi i lati, preferisce il primario (non sempre destro)."""
    try:
        from core.sintomo_principale import lato_da_testo

        lato = lato_da_testo(testo)
        if not lato:
            return ""
        fem = (sito or "").lower() in _SITI_FEM
        if lato == "destro":
            return "destra" if fem else "destro"
        return "sinistra" if fem else "sinistro"
    except Exception:
        t = _norm_spazi(testo).lower()
        fem = (sito or "").lower() in _SITI_FEM
        if re.search(r"\b(destro|destra|dx|right)\b", t) and not re.search(
            r"\b(sinistro|sinistra|sx|left)\b", t
        ):
            return "destra" if fem else "destro"
        if re.search(r"\b(sinistro|sinistra|sx|left)\b", t) and not re.search(
            r"\b(destro|destra|dx|right)\b", t
        ):
            return "sinistra" if fem else "sinistro"
        return ""


def _compone_etichetta(sintomo: str, sito: str, lat: str = "") -> str:
    """Es. rigidità dell'alluce · dolore lombare · limitazione del ginocchio destro."""
    sito = (sito or "").strip().lower()
    sintomo = (sintomo or "").strip().lower()
    lat = (lat or "").strip().lower()
    if not sito and not sintomo:
        return ""

    if sito == "lombare":
        if sintomo:
            return f"{sintomo} lombare"
        return "problema lombare"

    if sito == "collo":
        if sintomo == "dolore":
            return "dolore cervicale"
        if sintomo in ("rigidità", "limitazione", "tensione"):
            return f"{sintomo} cervicale"
        if sintomo:
            return f"{sintomo} al collo"
        return "problema al collo"

    if sito and lat:
        sito_l = f"{sito} {lat}"
    else:
        sito_l = sito

    if sintomo and sito_l:
        if sito.startswith(("a", "e", "i", "o", "u", "alluce", "anca", "atm", "avampiede")):
            return f"{sintomo} dell'{sito_l}"
        if sito in _SITI_FEM:
            art = "della"
            return f"{sintomo} {art} {sito_l}"
        return f"{sintomo} del {sito_l}"

    if sito_l:
        if sito.startswith(("a", "e", "i", "o", "u", "alluce", "anca", "atm", "avampiede")):
            return f"problema all'{sito_l}"
        if sito in _SITI_FEM:
            return f"problema alla {sito_l}"
        return f"problema al {sito_l}"

    return sintomo


def _etichetta_da_blob(blob: str) -> str:
    """Da testo grezzo → etichetta paziente corta (mai narrativa mozzata)."""
    t = _norm_spazi(blob)
    if not t:
        return ""
    t = _RX_MOTIVO_PREFIX.sub("", t).strip()
    t = _RX_NARRATIVA.sub("", t).strip()
    t = _RX_CITAZIONE.sub("", t).strip()
    t = _RX_ELLISSI.sub(" ", t).strip()
    t = _RX_CODA_COLLOQUIALE.sub("", t).strip()
    t = _norm_spazi(t)

    sito = _sito_da_testo(t)
    sintomo = _sintomo_da_testo(t)
    lat = _lateralita(t, sito)
    lab = _compone_etichetta(sintomo, sito, lat)
    if lab:
        return lab

    # Titolo già corto e non narrativo (es. "Hallux rigidus", "Lombalgia")
    if (
        not _is_narrativa(t)
        and 3 <= len(t) <= 48
        and not _RX_VERBO_FRASE.search(t)
    ):
        out = t
        if out and out[0].isupper() and not out.isupper():
            out = out[0].lower() + out[1:]
        return out
    return ""


def _campo(codice: Dict[str, Any], *keys: str) -> str:
    for k in keys:
        v = codice.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def etichetta_paziente_da_codice(codice: Dict[str, Any]) -> str:
    """
    Etichetta per il paziente: titolo clinico / sito, senza inventare il sintomo
    da aggettivi della citazione («è rigido» ≠ «rigidità»).
    """
    if not isinstance(codice, dict):
        return ""

    # 1) Titolo clinico ufficiale (condizione WHO / descrizione codice)
    for key in ("condizione", "descrizione_codice", "descrizione", "diagnosis"):
        raw = _campo(codice, key)
        if not raw or _is_narrativa(raw):
            continue
        lab = _etichetta_da_blob(raw)
        if lab:
            return lab

    # 2) Motivazione se già formulata come titolo (non discorso)
    motiv = _campo(codice, "motivazione")
    if motiv and not _is_narrativa(motiv) and len(motiv) <= 72:
        lab = _etichetta_da_blob(motiv)
        if lab:
            return lab

    # 3) Distretto anatomico → solo sito (niente sintomo inventato)
    distretto = _campo(codice, "localizzazione_distretto", "distretto", "sede")
    if distretto and not _is_narrativa(distretto) and len(distretto) <= 40:
        sito = _sito_da_testo(distretto) or distretto.lower()
        lat = _lateralita(distretto, sito)
        lab = _compone_etichetta("", sito, lat)
        if lab:
            return lab

    # 4) Citazione/evidenza: solo sito anatomico (+ lateralità), mai tipo sintomo da aggettivi
    for key in ("citazione_colloquio", "citazione_trascrizione", "evidenza_testuale", "motivazione"):
        raw = _campo(codice, key)
        if not raw:
            continue
        t = _norm_spazi(raw)
        t = _RX_NARRATIVA.sub("", t).strip()
        t = _RX_CITAZIONE.sub("", t).strip()
        t = _RX_ELLISSI.sub(" ", t).strip()
        t = _RX_CODA_COLLOQUIALE.sub("", t).strip()
        sito = _sito_da_testo(t)
        if not sito:
            continue
        lat = _lateralita(t, sito)
        lab = _compone_etichetta("", sito, lat)
        if lab:
            return lab

    return ""


def _motivo_consulto_soap(soap: Any) -> str:
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective") or soap.get("S") or {}
    if not isinstance(sub, dict):
        return ""
    raw = (
        sub.get("motivo_consulto")
        or sub.get("motivo_di_consulto")
        or sub.get("motivo")
        or ""
    )
    ds = str(sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or "")
    try:
        from core.attribuzione_s_o_reperti import rimuovi_reperti_o_da_testo_s

        raw = rimuovi_reperti_o_da_testo_s(str(raw)) if raw else raw
        ds = rimuovi_reperti_o_da_testo_s(ds) if ds else ds
    except Exception:
        pass
    # Priorità: dolore plantare / fascite riferiti (non reperto alluce).
    try:
        from core.sintomo_principale import etichetta_piede_principale

        for blob in (str(raw), ds):
            if blob and re.search(r"(?i)\b(piede|plantare|fascit|vescicola|pianta)\b", blob):
                piede = etichetta_piede_principale(blob)
                if piede:
                    return piede
    except Exception:
        pass
    # Regola generale: etichetta corta da sede±lato (piede incluso), non narrativa grezza
    try:
        from core.sintomo_principale import etichetta_problema_corta

        corta = etichetta_problema_corta(str(raw))
        if corta and not re.search(r"(?i)\brigidit|hallux\s+rigid|alluce\s+rigid", corta):
            return corta
    except Exception:
        pass
    lab = _etichetta_da_blob(str(raw))
    if lab and not re.search(r"(?i)\brigidit|hallux\s+rigid|alluce\s+rigid", lab):
        return lab
    if not ds:
        return ""
    prima = re.split(r"[\n•\-]+", ds, maxsplit=1)[0].strip()
    if len(prima) > 100:
        prima = prima[:100]
    lab2 = _etichetta_da_blob(prima)
    if lab2 and re.search(r"(?i)\brigidit|hallux\s+rigid|alluce\s+rigid", lab2):
        return ""
    return lab2


def _problema_da_assessment(soap: Any) -> str:
    if not isinstance(soap, dict):
        return ""
    ass = soap.get("assessment") or soap.get("A") or {}
    if not isinstance(ass, dict):
        return ""
    problemi = ass.get("problemi_clinici") or []
    if not isinstance(problemi, list):
        return ""
    for p in problemi:
        if not isinstance(p, dict):
            continue
        tipo = str(p.get("tipo") or "").strip().lower()
        if tipo and tipo not in ("attuale", "corrente", "in corso"):
            continue
        raw = str(p.get("descrizione") or p.get("titolo") or p.get("problema") or "").strip()
        if not raw or _is_narrativa(raw):
            continue
        lab = _etichetta_da_blob(raw)
        if lab:
            return lab
    return ""


def _vas(codice: Dict[str, Any]) -> float:
    from core.metriche_vas_scc import _float_vas

    v = _float_vas(codice)
    return float(v) if v is not None else -1.0


def problema_principale_da_analisi(analisi: Optional[Dict[str, Any]]) -> str:
    """
    Sintomatologia / problema per il paziente, in ordine:
    1) motivo di consulto SOAP (sintomatologia riferita)
    2) problemi clinici attuali in assessment
    3) titolo/condizione del codice attuale a VAS più alto
    4) solo sito anatomico da citazione (senza inventare il tipo di sintomo)
    """
    pack = sintomi_checkin_da_analisi(analisi)
    return str(pack.get("primario") or "")


def _norm_etichetta_key(lab: str) -> str:
    t = _norm_spazi(lab).lower()
    t = re.sub(r"[^\wàèéìòù\s]+", " ", t, flags=re.I)
    return _norm_spazi(t)


def _etichette_da_assessment_attuali(soap: Any) -> List[str]:
    if not isinstance(soap, dict):
        return []
    ass = soap.get("assessment") or soap.get("A") or {}
    if not isinstance(ass, dict):
        return []
    out: List[str] = []
    for p in ass.get("problemi_clinici") or []:
        if not isinstance(p, dict):
            continue
        tipo = str(p.get("tipo") or "").strip().lower()
        if tipo and tipo not in ("attuale", "corrente", "in corso"):
            continue
        raw = str(p.get("descrizione") or p.get("titolo") or p.get("problema") or "").strip()
        if not raw or _is_narrativa(raw):
            continue
        # Solo parte S, non coda «| O: …»
        raw = raw.split("| O:")[0].strip()
        try:
            from core.attribuzione_s_o_reperti import e_reperto_o_non_voce_paziente

            if e_reperto_o_non_voce_paziente(raw):
                continue
        except Exception:
            pass
        lab = _etichetta_da_blob(raw)
        if lab and not re.search(r"(?i)\brigidit|hallux\s+rigid|alluce\s+rigid", lab):
            out.append(lab)
    return out


def _etichette_da_codici_p1(codici: List[Any]) -> List[str]:
    from core.metriche_vas_scc import TIPO_ATTUALE, classifica_tipo_codice

    rows = [c for c in codici if isinstance(c, dict) and classifica_tipo_codice(c) == TIPO_ATTUALE]
    rows = rows or [c for c in codici if isinstance(c, dict)]
    scored: List[Tuple[float, str]] = []
    for c in rows:
        try:
            from core.strati_clinici import voce_ammessa_in_checkin_vas

            if not voce_ammessa_in_checkin_vas(c):
                continue
        except Exception:
            pass
        lab = etichetta_paziente_da_codice(c)
        if not lab or re.search(r"(?i)\brigidit|hallux\s+rigid|alluce\s+rigid", lab):
            continue
        scored.append((_vas(c), lab))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [lab for _, lab in scored]


def _etichette_da_profilo_monitoraggio(analisi: Dict[str, Any]) -> List[str]:
    """Etichette da ``_profilo_sintomi_seduta`` (Step1 / clinical_source)."""
    blobs: List[Any] = []
    soap = analisi.get("analisi_soap") or {}
    if isinstance(soap, dict):
        blobs.append(soap.get("_profilo_sintomi_seduta"))
        meta = soap.get("_meta") if isinstance(soap.get("_meta"), dict) else {}
        blobs.append(meta.get("_profilo_sintomi_seduta") if isinstance(meta, dict) else None)
    cs = analisi.get("clinical_source_json") or analisi.get("clinical_source")
    if isinstance(cs, str):
        try:
            import json

            cs = json.loads(cs)
        except Exception:
            cs = {}
    if isinstance(cs, dict):
        blobs.append(cs.get("_profilo_sintomi_seduta"))
        step1 = cs.get("step1_parsed") or cs.get("estratto") or {}
        if isinstance(step1, dict):
            blobs.append(step1.get("_profilo_sintomi_seduta"))
    out: List[str] = []
    for prof in blobs:
        if not isinstance(prof, dict):
            continue
        for lab in prof.get("etichette_monitoraggio") or []:
            s = _norm_spazi(str(lab or ""))
            if s:
                out.append(s)
        prim = _norm_spazi(str(prof.get("primario") or ""))
        if prim:
            out.append(prim)
        for e in prof.get("emergenti") or []:
            if isinstance(e, dict):
                s = _norm_spazi(str(e.get("etichetta") or e.get("etichetta_corta") or ""))
            else:
                s = _norm_spazi(str(e or ""))
            if s:
                out.append(s)
    return out


def _dedupe_etichette(labels: List[str], *, exclude: str = "", max_n: int = 8) -> List[str]:
    seen = set()
    excl = _norm_etichetta_key(exclude)
    if excl:
        seen.add(excl)
    out: List[str] = []
    for lab in labels:
        k = _norm_etichetta_key(lab)
        if not k or k in seen:
            continue
        # Evita quasi-duplicati (stesso sito)
        if any(k in s or s in k for s in seen if len(s) >= 6 and len(k) >= 6):
            continue
        seen.add(k)
        out.append(_norm_spazi(lab))
        if len(out) >= max_n:
            break
    return out


def sintomi_checkin_da_analisi(
    analisi: Optional[Dict[str, Any]],
    *,
    max_altri: int = 3,
) -> Dict[str, Any]:
    """
    Problema principale + altri sintomi monitorabili (P1 / emergenti), per il check-in.

    Returns
    -------
    ``{"primario": str, "altri": [str, ...]}`` — max ``max_altri`` secondari.
    """
    empty: Dict[str, Any] = {"primario": "", "altri": []}
    if not isinstance(analisi, dict):
        return empty

    soap = analisi.get("analisi_soap") or analisi.get("soap_analysis") or {}
    codici = analisi.get("codici_icd") or []
    if isinstance(codici, str):
        try:
            import json

            codici = json.loads(codici)
        except Exception:
            codici = []
    if not isinstance(codici, list):
        codici = []

    primario = ""
    for lab in (_motivo_consulto_soap(soap), _problema_da_assessment(soap)):
        if lab:
            primario = lab
            break
    if not primario:
        for lab in _etichette_da_codici_p1(codici):
            primario = lab
            break

    candidati: List[str] = []
    candidati.extend(_etichette_da_profilo_monitoraggio(analisi))
    candidati.extend(_etichette_da_assessment_attuali(soap))
    candidati.extend(_etichette_da_codici_p1(codici))
    altri = _dedupe_etichette(candidati, exclude=primario, max_n=max(0, int(max_altri)))
    return {"primario": primario, "altri": altri}


def _articolo_per_etichetta(label: str) -> Tuple[str, str]:
    """Restituisce (intenso|intensa, frase_con_articolo) per la domanda VAS."""
    lab = _norm_spazi(label)
    if not lab:
        return "intenso", GENERIC_PROBLEMA
    low = lab.lower()
    if low.startswith(("il ", "la ", "lo ", "l'", "l’")):
        intens = "intensa" if low.startswith("la ") else "intenso"
        return intens, lab
    if low.startswith(("rigidità", "limitazione", "tensione", "cefalea")):
        return "intensa", f"la {lab}"
    if low.startswith(("dolore", "formicolio", "gonfiore", "problema")):
        return "intenso", f"il {lab}"
    return "intenso", f"il problema ({lab})"


def formatta_domanda_vas_checkin(problema: str) -> str:
    intens, frase = _articolo_per_etichetta(problema)
    return (
        f"Quanto è {intens}, in questo momento, {frase}? "
        "(0 = assente, 10 = massimo)"
    )


def _domanda_vas_extra(idx: int, etichetta: str) -> Dict[str, Any]:
    return {
        "id": f"checkin_vas_{idx}",
        "testo": formatta_domanda_vas_checkin(etichetta),
        "tipo": "slider",
        "opzioni": None,
        "range_min": 0,
        "range_max": 10,
        "step": 1.0,
        "valore_default": 5.0,
        "componente": f"VAS_{idx}",
        "etichetta_sintomo": etichetta,
    }


def is_domanda_problema_libera(testo: str) -> bool:
    return bool(_RX_DOMANDA_LIBERA_PROBLEMA.search(testo or ""))


def personalizza_testo_domanda_checkin(testo: str, problema: str) -> Optional[str]:
    """None = non mostrare (vecchia domanda libera). Altrimenti testo, eventualmente con problema."""
    t = testo or ""
    if is_domanda_problema_libera(t):
        return None
    if CHECKIN_PROBLEMA_PLACEHOLDER in t or _RX_DOMANDA_VAS_CHECKIN.search(t):
        return formatta_domanda_vas_checkin(problema)
    return t


def personalizza_domande_checkin_scale(
    domande: List[Dict[str, Any]],
    problema: str,
    *,
    altri_sintomi: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Personalizza il check-in: VAS sul problema principale + VAS sugli altri sintomi (max 3).
    """
    out: List[Dict[str, Any]] = []
    altri = [ _norm_spazi(x) for x in (altri_sintomi or []) if _norm_spazi(x) ]
    altri = _dedupe_etichette(altri, exclude=problema or "", max_n=3)
    inserted_extra = False
    for d in domande or []:
        if not isinstance(d, dict):
            continue
        if (d.get("id") or "") == "checkin_problema":
            continue
        # Evita doppioni se già presenti da una sessione precedente
        did = str(d.get("id") or "")
        if did.startswith("checkin_vas_") and did != "checkin_vas":
            continue
        testo = personalizza_testo_domanda_checkin(str(d.get("testo") or ""), problema)
        if testo is None:
            continue
        row = dict(d)
        row["testo"] = testo
        out.append(row)
        if did == "checkin_vas" and altri and not inserted_extra:
            for i, lab in enumerate(altri, start=2):
                out.append(_domanda_vas_extra(i, lab))
            inserted_extra = True
    if altri and not inserted_extra:
        # Nessun checkin_vas in template: aggiungi principale implicito già personalizzato + extra
        for i, lab in enumerate(altri, start=2):
            out.append(_domanda_vas_extra(i, lab))
    return out


def espandi_domande_checkin_portale(
    domande: List[Dict[str, Any]],
    *,
    primario: str,
    altri_sintomi: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Adatta le domande DB del portale (testo_domanda / tipo_risposta) con VAS extra.
    """
    altri = _dedupe_etichette(
        [str(x) for x in (altri_sintomi or [])],
        exclude=primario or "",
        max_n=3,
    )
    out: List[Dict[str, Any]] = []
    inserted = False
    for d in domande or []:
        if not isinstance(d, dict):
            continue
        row = dict(d)
        testo = str(row.get("testo_domanda") or row.get("testo") or "")
        did = str(row.get("id") or row.get("codice_domanda") or "")
        if did.startswith("checkin_vas_") and did != "checkin_vas":
            continue
        era_vas_principale = (
            did == "checkin_vas"
            or CHECKIN_PROBLEMA_PLACEHOLDER in testo
            or bool(_RX_DOMANDA_VAS_CHECKIN.search(testo))
        )
        nuovo = personalizza_testo_domanda_checkin(testo, primario)
        if nuovo is None:
            continue
        if "testo_domanda" in row:
            row["testo_domanda"] = nuovo
        row["testo"] = nuovo
        out.append(row)
        if era_vas_principale and altri and not inserted:
            for i, lab in enumerate(altri, start=2):
                out.append(
                    {
                        "id": f"checkin_vas_{i}",
                        "testo_domanda": formatta_domanda_vas_checkin(lab),
                        "testo": formatta_domanda_vas_checkin(lab),
                        "tipo_risposta": "slider",
                        "tipo": "slider",
                        "opzioni": [0, 10, 1],
                        "etichetta_sintomo": lab,
                    }
                )
            inserted = True
    if altri and not inserted:
        for i, lab in enumerate(altri, start=2):
            out.append(
                {
                    "id": f"checkin_vas_{i}",
                    "testo_domanda": formatta_domanda_vas_checkin(lab),
                    "testo": formatta_domanda_vas_checkin(lab),
                    "tipo_risposta": "slider",
                    "tipo": "slider",
                    "opzioni": [0, 10, 1],
                    "etichetta_sintomo": lab,
                }
            )
    # Campo libero: se assente nel questionario DB, aggiungilo dopo i VAS.
    if not any(str(d.get("id") or "") == "checkin_altri_libero" for d in out):
        # Inserisci dopo l'ultimo VAS (principale o extra)
        libero = {
            "id": "checkin_altri_libero",
            "testo_domanda": (
                "Ci sono altri sintomi o disturbi che vuole segnalare oggi? "
                "(facoltativo — es. formicolio, gonfiore, dolore in un’altra sede)"
            ),
            "testo": (
                "Ci sono altri sintomi o disturbi che vuole segnalare oggi? "
                "(facoltativo — es. formicolio, gonfiore, dolore in un’altra sede)"
            ),
            "tipo_risposta": "testo_libero",
            "tipo": "text_area",
            "opzioni": [],
            "placeholder": "Scriva qui eventuali altri sintomi…",
        }
        insert_at = len(out)
        for i, d in enumerate(out):
            did = str(d.get("id") or "")
            if did == "checkin_vas" or did.startswith("checkin_vas_"):
                insert_at = i + 1
        out.insert(insert_at, libero)
    return out
