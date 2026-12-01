# -*- coding: utf-8 -*-
"""
Modello di aggiornamento pagina Codici & VAS (post-import deterministico):

1. **Import iniziale** — Gemini, Core Anamnesi, regole baseline (colloquio / master).
2. **Sync con SOAP validata** — fonte di verità **S** (storia + sintomi attuali) e **O** (esame / DS):
   - rimuove voci **non confermate** senza evidenza in S o O;
   - **preserva** voci già confermate dall'operatore (e lock griglia) senza mutarle;
   - **corregge** motivazione/condizione delle sole voci non protette se disallineate;
   - **reintegra** voci presenti in S/O ma assenti in lista.

Non usa mai la trascrizione grezza del colloquio.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.codici_problema_n_geo import region_labels_da_testo

_FONTI_S = frozenset(
    {
        "sintomi_anamnesi",
        "subjective",
        "icf_paziente",
        "prima_seduta_anamnesi",
    }
)

_FONTI_S_BASELINE = frozenset(
    {
        "baseline_master",
        "prima_seduta_anamnesi",
        "core_anamnesi_baseline",
        "core_anamnesi_primo_colloquio",
    }
)

_FONTI_O = frozenset(
    {
        "icf_terapista",
        "funzionamento_o_a",
        "esame_obiettivo",
    }
)

_ORIGINI_O = frozenset(
    {
        "accorpato_nodo_regione",
        "disfunzione_somatica",
        "ds_strutturata",
        "componente_o",
        "esame_obiettivo_componente",
    }
)

_RX_KEYWORD_MIN = re.compile(r"[a-zàèéìòù]{4,}", re.I)


def _norm(s: Any) -> str:
    return str(s or "").strip().lower()


def testo_sezione_s(soap: Any) -> Tuple[str, str]:
    """(storia_clinica, descrizione_sintomi attuali) depurati."""
    if not isinstance(soap, dict):
        return "", ""
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return "", ""
    try:
        from core.codici_coerenza_clinica import estratto_sintomi_riferiti_subjective
        from core.codici_anamnesi_baseline import anamnesi_baseline_testo_da_soap

        storia = anamnesi_baseline_testo_da_soap(soap)
        sintomi = estratto_sintomi_riferiti_subjective(soap)
    except Exception:
        storia = str(sub.get("storia_clinica") or "").strip()
        ds = sub.get("descrizione_sintomi")
        if isinstance(ds, str):
            sintomi = ds.strip()
        elif isinstance(ds, list):
            sintomi = " ".join(str(x) for x in ds if x)
        else:
            sintomi = ""
    return storia, sintomi


def testo_sezione_o(soap: Any) -> str:
    """Blob O: osservazioni esame, segni, disfunzioni somatiche."""
    if not isinstance(soap, dict):
        return ""
    parts: List[str] = []
    obj = soap.get("objective")
    if isinstance(obj, dict):
        for key in ("osservazioni_esame", "segni_clinici", "limitazioni_funzionali", "fattori_rischio"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip())
            elif isinstance(val, list):
                parts.extend(str(x).strip() for x in val if str(x).strip())
        ds = obj.get("disfunzioni_somatiche")
        if isinstance(ds, list):
            for d in ds:
                if not isinstance(d, dict):
                    continue
                parts.append(
                    " ".join(
                        str(d.get(k) or "")
                        for k in (
                            "regione",
                            "nodo_specifico",
                            "nodo",
                            "modulo",
                            "distretto_osservazione",
                            "note",
                        )
                    )
                )
    return "\n".join(parts)


def _keywords_significative(blob: str, min_len: int = 5) -> Set[str]:
    return {m.group(0).lower() for m in _RX_KEYWORD_MIN.finditer(blob or "") if len(m.group(0)) >= min_len}


def _overlap_semantico(testo_codice: str, testo_sezione: str) -> bool:
    """Match debole per voci senza distretto anatomico mappato."""
    kw_c = _keywords_significative(testo_codice)
    kw_s = _keywords_significative(testo_sezione)
    if not kw_c:
        return False
    stop = frozenset(
        {
            "history",
            "storia",
            "baseline",
            "anamnesi",
            "remota",
            "pregresso",
            "attuale",
            "condizione",
            "riporto",
            "deterministico",
            "dolore",
            "pain",
            "fastidio",
            "rigidità",
            "rigidita",
            "limitazione",
            "disturbo",
            "sintomo",
            "sintomi",
            "persistent",
            "persistente",
        }
    )
    kw_c -= stop
    if not kw_c:
        return False
    overlap = kw_c & kw_s
    if not overlap:
        return False
    # Evita match deboli su una sola parola generica residua.
    return len(overlap) >= max(1, min(2, len(kw_c) // 3))


def _voce_e_sintomo_o_limitazione_attuale(item: dict) -> bool:
    """
    True per voci P1-like (dolore/limitazione/rigidità riferiti): l'evidenza
    va cercata in sintomi attuali / O, non solo in Storia clinica (baseline).

    Serve quando ``tipo`` o ``ambito_ui`` sono erroneamente «pregresso»/P2
    (es. «Dolore/limitazione spalla» da sintomi_anamnesi).
    """
    if not isinstance(item, dict):
        return False
    try:
        from core.codici_pattern_clinici_catalog import codice_e_attuale_sintomo_catalogo

        if codice_e_attuale_sintomo_catalogo(item):
            return True
    except Exception:
        pass
    blob = " ".join(
        str(item.get(k) or "")
        for k in ("condizione", "descrizione_codice", "descrizione")
    )
    if not re.search(
        r"(?i)\b(?:dolore|limitaz|rigidit|fastid|pain|stiffness|algia)\b",
        blob,
    ):
        return False
    # Etiquette di storia chirurgica / remota: restano baseline.
    if re.search(
        r"(?i)\b(?:intervento|protesi|chirurg|artroplast|history\s+of|"
        r"anamnesi\s+remot|in\s+et[aà]\s)\b",
        blob,
    ):
        return False
    return True


def _classifica_sync_ambito(item: dict, soap: Any) -> str:
    from core.codici_ambito_clinico import (
        AMBITO_COSTANTE,
        AMBITO_VALUTAZIONE_O,
        classifica_ambito_codice_soap,
    )

    ass = soap.get("assessment") if isinstance(soap, dict) else {}
    if isinstance(ass, str):
        try:
            ass = json.loads(ass)
        except (json.JSONDecodeError, TypeError):
            ass = {}
    probl = {}
    if isinstance(ass, dict):
        pc = ass.get("problemi_clinici")
        if isinstance(pc, list):
            probl = {
                p.get("problema_n"): p
                for p in pc
                if isinstance(p, dict) and p.get("problema_n") is not None
            }
    fc = _norm(item.get("fonte_codifica"))
    orig = _norm(item.get("origine_codifica"))
    tipo = _norm(item.get("tipo"))
    amb_ui = _norm(item.get("ambito_ui"))
    if fc in _FONTI_O or orig in _ORIGINI_O:
        return "o"
    if fc in _FONTI_S_BASELINE or orig in ("core_anamnesi_baseline", "core_anamnesi_primo_colloquio"):
        return "s_baseline"
    # Dolore/limitazione attuale anche se tipo/ambito sono erroneamente P2 (regressione 406)
    if _voce_e_sintomo_o_limitazione_attuale(item) or fc in _FONTI_S:
        return "s_attuale"
    # Griglia P2 / pregresso: evidenza SOLO in Storia clinica
    if amb_ui in ("p2_baseline", "baseline_cronica", "p2", "costante") or tipo == "pregresso":
        return "s_baseline"
    if item.get("baseline_rule_name") and amb_ui not in (
        "p1_attuali",
        "motivo_seduta",
        "p3_valutazione_o",
        "valutazione_o",
    ):
        return "s_baseline"
    if tipo == "attuale":
        return "s_attuale"
    amb = classifica_ambito_codice_soap(item, probl)
    if amb == AMBITO_VALUTAZIONE_O:
        return "o"
    if amb == AMBITO_COSTANTE:
        return "s_baseline"
    return "s_attuale"


def _evidenza_in_storia_baseline(item: dict, storia: str) -> bool:
    if not storia.strip():
        return False
    cit = str(item.get("citazione_anamnesi") or "").strip()
    if cit and len(cit) >= 15:
        if cit.lower() in storia.lower():
            return True
        if _overlap_semantico(cit, storia):
            return True
    try:
        from core.codici_anamnesi_baseline import (
            _regola_per_codice_baseline,
            _regole_che_matchano_storia,
        )

        rule = _regola_per_codice_baseline(item)
        if rule and re.search(str(rule.get("rx") or ""), storia, flags=re.IGNORECASE):
            return True
        hits = _regole_che_matchano_storia(storia)
        if not rule:
            blob = " ".join(
                str(item.get(k) or "")
                for k in ("condizione", "descrizione_codice", "motivazione")
            )
            for r, _ in hits:
                rcond = str(r.get("condition") or "").lower()
                if rcond and rcond in blob.lower():
                    return True
        elif rule:
            rname = str(rule.get("name") or "")
            if any(str(r.get("name") or "") == rname for r, _ in hits):
                return True
            # Dopo Ripopola: etichetta IT in storia (es. «Chirurgia addominale»)
            # mentre condizione griglia è titolo WHO EN (PK80.3Z…).
            try:
                from core.storia_clinica_da_codici_apr import _WHO_IT_DA_RULE

                it_lab = str(_WHO_IT_DA_RULE.get(rname) or "").strip()
                if it_lab and len(it_lab) >= 8 and it_lab.lower() in storia.lower():
                    return True
            except Exception:
                pass
            # Regola ICD stem ambiguo (es. DA0E.*) senza hit in storia → non escludere
            # overlap semantico / regioni sotto.
    except Exception:
        pass
    from core.codici_coerenza_clinica import regioni_condizione_codice

    regioni = regioni_condizione_codice(item)
    if regioni & region_labels_da_testo(storia):
        return True
    blob = " ".join(str(item.get(k) or "") for k in ("condizione", "motivazione", "descrizione_codice"))
    return _overlap_semantico(blob, storia)


def _evidenza_in_sintomi_attuali(item: dict, sintomi: str) -> bool:
    if not sintomi.strip():
        return False
    from core.codici_coerenza_clinica import (
        regioni_condizione_codice,
        regioni_evidenza_codice,
    )

    regioni_c = regioni_evidenza_codice(item, {}) | regioni_condizione_codice(item)
    regioni_s = region_labels_da_testo(sintomi)
    if regioni_c and regioni_s and (regioni_c & regioni_s):
        return True
    blob = " ".join(str(item.get(k) or "") for k in ("condizione", "motivazione", "descrizione_codice"))
    return _overlap_semantico(blob, sintomi)


def _evidenza_in_objective(item: dict, testo_o: str) -> bool:
    if not testo_o.strip():
        return False
    from core.codici_coerenza_clinica import regioni_condizione_codice

    regioni_c = regioni_condizione_codice(item)
    loc = str(item.get("localizzazione_distretto") or item.get("distretto") or "")
    regioni_c |= region_labels_da_testo(loc)
    regioni_o = region_labels_da_testo(testo_o)
    if regioni_c and regioni_o and (regioni_c & regioni_o):
        return True
    blob = " ".join(str(item.get(k) or "") for k in ("condizione", "motivazione", "descrizione_codice", "modulo"))
    return _overlap_semantico(blob, testo_o)


def _voce_hallux_solo_reperto_o(item: dict, soap: Any) -> bool:
    """Hallux rigidus attribuito a S ma supportato solo da O / senza dolore alluce in S."""
    try:
        from core.attribuzione_s_o_reperti import (
            condizione_e_hallux_rigidus_da_esame,
            e_reperto_alluce_rigido,
        )
    except Exception:
        return False
    blob = " ".join(
        str(item.get(k) or "")
        for k in (
            "condizione",
            "descrizione_codice",
            "descrizione",
            "motivazione",
            "citazione_colloquio",
        )
    )
    if not (
        condizione_e_hallux_rigidus_da_esame(blob)
        or e_reperto_alluce_rigido(blob)
    ):
        return False
    _, sintomi = testo_sezione_s(soap)
    if re.search(
        r"(?i)\b(?:dolor\w*|fastid\w*)\s+(?:all['\u2019]?\s*)?alluce\b",
        sintomi or "",
    ):
        return False
    testo_o = testo_sezione_o(soap)
    if not testo_o:
        # Anche senza O esplicito: etichetta hallux rigidus non è voce paziente.
        return condizione_e_hallux_rigidus_da_esame(blob)
    return bool(
        e_reperto_alluce_rigido(testo_o)
        or re.search(r"(?i)\balluce|hallux", testo_o)
        or _evidenza_in_objective(item, testo_o)
    )


def _corregge_voce_da_soap(item: dict, soap: Any, ambito: str) -> dict:
    """Aggiorna motivazione/condizione/tipo dalla sezione SOAP di riferimento."""
    if _voce_protetta_ricalcola_da_s(item):
        return copy.deepcopy(item)
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return copy.deepcopy(item)
    except Exception:
        pass
    out = copy.deepcopy(item)
    # Fascite / dolore plantare in sintomi attuali → non lasciare «pregresso».
    if ambito == "s_attuale" or _norm(out.get("tipo")) in ("pregresso", "attuale", ""):
        _, sintomi = testo_sezione_s(soap)
        blob = " ".join(
            str(out.get(k) or "")
            for k in ("condizione", "descrizione_codice", "descrizione", "motivazione")
        )
        if re.search(r"(?i)\bplantar\s+fasc|fascite\s+plant|m72\.?2\b", blob) and re.search(
            r"(?i)\b(?:plantare|pianta|fascit|vescicola|piede)\b",
            sintomi or "",
        ):
            if _norm(out.get("tipo")) == "pregresso":
                out["tipo"] = "attuale"
        # Domini sintomatici attuali (cervicale/lombare/…) con VAS>0 → restano Attuale
        out = _allinea_tipo_codice_a_sintomi_attuali(out, soap)
    try:
        if ambito == "s_baseline":
            from core.codici_anamnesi_baseline import riallinea_codici_baseline_da_storia_clinica

            fixed = riallinea_codici_baseline_da_storia_clinica(soap, [out])
            if fixed:
                out = fixed[0]
        elif ambito == "s_attuale":
            from core.codici_coerenza_clinica import riallinea_motivazioni_da_subjective

            fixed = riallinea_motivazioni_da_subjective(soap, [out])
            if fixed:
                out = fixed[0]
        elif ambito == "o":
            testo_o = testo_sezione_o(soap)
            if testo_o.strip():
                from core.codici_coerenza_clinica import regioni_condizione_codice

                regioni = regioni_condizione_codice(out)
                for lab in regioni:
                    m = re.search(
                        rf"[^.!?]*(?:{lab}|{lab[:4]})[^.!?]*[.!?]?",
                        testo_o,
                        flags=re.IGNORECASE,
                    )
                    if m:
                        frase = m.group(0).strip()
                        try:
                            from core.clinical_text_truncation import tronca_a_parola

                            frase = tronca_a_parola(frase, 220, ellipsis=False)
                        except Exception:
                            frase = frase[:220].rsplit(" ", 1)[0].strip()
                        if frase:
                            out["motivazione"] = frase
                            out["evidenza_allineata_da_objective"] = True
                            break
    except Exception:
        pass
    return out


def _vas_num(item: dict) -> Optional[float]:
    v = item.get("vas_condizione")
    if v is None:
        v = item.get("vas")
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _allinea_tipo_codice_a_sintomi_attuali(item: dict, soap: Any) -> dict:
    """
    Rettifica tipo:
    - cervicale/lombare (ecc.) presenti in sintomi_attuali con VAS>0 → Attuale
    - intrappolamento nervoso / chirurgia risolta con VAS 0 e non in sintomi → Pregresso
    """
    out = item if isinstance(item, dict) else {}
    if not out:
        return out
    _, sintomi = testo_sezione_s(soap)
    blob = " ".join(
        str(out.get(k) or "")
        for k in (
            "condizione",
            "descrizione_codice",
            "descrizione",
            "motivazione",
            "localizzazione_distretto",
        )
    )
    sint = sintomi or ""
    vas = _vas_num(out)

    # Nerve entrapment / ulnar surgery resolved (VAS0) → pregresso se non in sintomi attuali
    if re.search(
        r"(?i)nerve\s+entrapment|intrappolament\w*\s+nerv|ulnar|nervo\s+ulnare|"
        r"canalicolare|cubital\s+tunnel",
        blob,
    ):
        in_sintomi = bool(
            re.search(
                r"(?i)(?:parestes|addorment|formicol|ulnar|intrappol|dita).{0,40}"
                r"(?:attual|oggi|ancora|persist)|"
                r"(?:attual|oggi|ancora).{0,40}(?:parestes|ulnar|dita)",
                sint,
            )
        )
        if (vas is not None and vas <= 0) and not in_sintomi:
            out["tipo"] = "pregresso"
            return out

    # Distretti sintomatici odierni → Attuale se VAS positivo o dominio in S
    distretto_rx = (
        (
            re.compile(r"(?i)\b(?:neck|cervical\w*|collo)\b"),
            re.compile(r"(?i)\b(?:cervical\w*|collo|capo|neck)\b"),
        ),
        (
            re.compile(r"(?i)\b(?:low\s+back|lombalg\w*|lumbago|dorso[\s\-]?lomb\w*|back\s+pain)\b"),
            re.compile(r"(?i)\b(?:lomb\w*|schiena|dorso)\b"),
        ),
        (
            re.compile(r"(?i)\b(?:capsulit\w*|hallux|toe|pied\w*|alluce|mtp)\b"),
            re.compile(r"(?i)\b(?:pied\w*|alluce|capsul\w*|mtp)\b"),
        ),
    )
    for rx_cod, rx_sint in distretto_rx:
        if not rx_cod.search(blob):
            continue
        if rx_sint.search(sint) and (vas is None or vas > 0):
            if _norm(out.get("tipo")) == "pregresso":
                out["tipo"] = "attuale"
            elif not _norm(out.get("tipo")):
                out["tipo"] = "attuale"
            break
    return out


def _integra_mancanti_da_soap(
    soap: Any,
    codici: List[dict],
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> List[dict]:
    """Dopo la pulizia, reintegra voci deducibili da S/O (senza master grezzo)."""
    out = list(codici)
    try:
        from core.codici_coerenza_clinica import integra_motivi_p1_da_subjective

        out = integra_motivi_p1_da_subjective(soap, out)
    except Exception:
        pass
    try:
        from core.codici_p1_icd_agente import arricchisci_codici_p1_icd_con_agente

        out = arricchisci_codici_p1_icd_con_agente(soap, out)
    except Exception:
        pass
    try:
        from core.codici_anamnesi_baseline import (
            integra_baseline_da_storia_clinica,
            integra_interventi_chirurgici_da_soap,
            riallinea_codici_baseline_da_storia_clinica,
        )

        out = integra_baseline_da_storia_clinica(soap, out, db=db, paziente_id=paziente_id)
        out = riallinea_codici_baseline_da_storia_clinica(
            soap, out, db=db, paziente_id=paziente_id
        )
        out = integra_interventi_chirurgici_da_soap(soap, out)
    except Exception:
        pass
    try:
        from core.codici_da_disfunzioni_somatiche import integra_codici_da_disfunzioni_somatiche

        out = integra_codici_da_disfunzioni_somatiche(out, soap)
    except Exception:
        pass
    try:
        from core.codici_selezione_da_soap import integra_codici_strutturali_da_objective

        out = integra_codici_strutturali_da_objective(soap, out)
    except Exception:
        pass
    return out


# Alias pubblico (post-Gemini / MODE_INFERENZA senza purge).
integra_mancanti_da_soap = _integra_mancanti_da_soap


def _voce_protetta_ricalcola_da_s(item: Any) -> bool:
    """True se Ricalcola da S non deve cancellare né riscrivere la riga.

    - Confermata operatore (``confermato_umano`` / stato pipeline)
    - Lock modifica griglia (edit operatore accettato)
    - Sintomo risolto / ruolo percorso risolto (storia evolutiva P1/P3)
    - P1/P3 trasferiti da seduta N-1 (default: restano finché chiusi dal terapista)
    """
    if not isinstance(item, dict):
        return False
    if _voce_marcata_confermata(item):
        return True
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return True
    except Exception:
        pass
    try:
        from core.codici_overlap_controller import voce_e_sintomo_risolto

        if voce_e_sintomo_risolto(item):
            return True
    except Exception:
        if _norm(item.get("stato_clinico_voce")) == "risolto":
            return True
        if _norm(item.get("ruolo_percorso")) == "sintomo_risolto":
            return True
    # Carry-forward P1/P3: non droppare solo perché S odierna non li ristate
    if voce_continuita_esplicita_griglia(item):
        try:
            from core.codici_anchor_evolutivi import voce_e_p1_o_p3

            if voce_e_p1_o_p3(item):
                return True
        except Exception:
            amb = _norm(item.get("ambito_ui"))
            if amb.startswith("p1") or amb.startswith("p3") or amb in (
                "motivo_seduta",
                "valutazione_o",
            ):
                return True
            if _norm(item.get("tipo")) in ("attuale", "corrente", "valutazione_o"):
                return True
    return False


def pulisci_e_allinea_codici_con_soap_s_o(
    soap: Any,
    codici: Any,
    *,
    reintegra: bool = True,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Tuple[List[dict], Dict[str, int]]:
    """
    Rimuove voci non supportate da S/O e corregge quelle disallineate.

    Le voci **confermate** / con lock operatore restano invariate (storia evolutiva).

    Returns
    -------
    (codici_out, stats) con chiavi ``rimossi``, ``corretti``, ``conservati``, ``reintegrati``.
    """
    if not isinstance(codici, list):
        return [], {"rimossi": 0, "corretti": 0, "conservati": 0, "reintegrati": 0}
    if not isinstance(soap, dict):
        return [copy.deepcopy(c) for c in codici if isinstance(c, dict)], {
            "rimossi": 0,
            "corretti": 0,
            "conservati": len(codici),
            "reintegrati": 0,
        }

    out: List[dict] = []
    stats = {"rimossi": 0, "corretti": 0, "conservati": 0, "reintegrati": 0}

    for item in codici:
        if not isinstance(item, dict):
            continue

        # Storia evolutiva: non droppare/riscrivere conferme o lock operatore.
        if _voce_protetta_ricalcola_da_s(item):
            out.append(copy.deepcopy(item))
            stats["conservati"] += 1
            continue

        ambito = _classifica_sync_ambito(item, soap)
        # ICD Hallux rigidus da esame O non va in Codici come sintomi paziente.
        if _voce_hallux_solo_reperto_o(item, soap) and _norm(item.get("fonte_codifica")) in (
            *_FONTI_S,
            "",
        ):
            stats["rimossi"] += 1
            continue
        if not voce_ha_evidenza_in_soap_s_o(soap, item):
            stats["rimossi"] += 1
            continue

        corrected = _corregge_voce_da_soap(item, soap, ambito)
        if corrected != item:
            stats["corretti"] += 1
        out.append(corrected)
        stats["conservati"] += 1

    if reintegra:
        n_mid = len(out)
        out = _integra_mancanti_da_soap(soap, out, db=db, paziente_id=paziente_id)
        stats["reintegrati"] = max(0, len(out) - n_mid)

    return out, stats


def voce_ha_evidenza_in_soap_s_o(soap: Any, item: dict) -> bool:
    """True se la voce ha testo corrispondente nella sezione SOAP di riferimento (S storia/sintomi o O)."""
    if not isinstance(soap, dict) or not isinstance(item, dict):
        return False
    storia, sintomi = testo_sezione_s(soap)
    testo_o = testo_sezione_o(soap)
    ambito = _classifica_sync_ambito(item, soap)
    if ambito == "o":
        return _evidenza_in_objective(item, testo_o)
    if ambito == "s_baseline":
        return _evidenza_in_storia_baseline(item, storia)
    # Sintomi attuali / P1-like: sintomi riferiti, poi O (limitazioni/segni),
    # poi baseline (comorbidità tipo ipertensione spesso vivono in Storia).
    if _evidenza_in_sintomi_attuali(item, sintomi):
        return True
    if _evidenza_in_objective(item, testo_o):
        return True
    return _evidenza_in_storia_baseline(item, storia)


def voce_continuita_esplicita_griglia(item: Any) -> bool:
    """True se la riga è carry-forward / ripporto baseline già in griglia (seduta evolutiva)."""
    if not isinstance(item, dict):
        return False
    try:
        from core.codici_anchor_evolutivi import _continuita_esplicita_da_seduta_precedente

        if _continuita_esplicita_da_seduta_precedente(item):
            return True
    except Exception:
        pass
    if item.get("ripreso_da_seduta_precedente") or item.get("riporto_baseline_storico"):
        return True
    if item.get("ripreso_da_rianalisi_stesso_colloquio"):
        return True
    oc = _norm(item.get("origine_continuita"))
    return oc in ("seduta_precedente", "baseline_storico", "rianalisi")


def _stem_icd_norm(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    try:
        from core.codici_stem import normalizza_stem_codice_clinico

        st = normalizza_stem_codice_clinico(item)
        if st:
            return str(st).strip().upper().replace(" ", "")
    except Exception:
        pass
    raw = str(
        item.get("codice_icd11")
        or item.get("codice_icf")
        or item.get("codice")
        or ""
    ).strip()
    return raw.upper().replace(" ", "")


def _baseline_rule_name(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    return str(item.get("baseline_rule_name") or "").strip().lower()


def voce_match_in_codici_storico(item: dict, codici_storico: Any) -> bool:
    """True se stem ICD / regola baseline / condizione matchano una riga di sedute precedenti."""
    if not isinstance(item, dict) or not isinstance(codici_storico, list):
        return False
    stem = _stem_icd_norm(item)
    rule = _baseline_rule_name(item)
    cond = _norm(item.get("condizione") or item.get("termine_who_operatore") or "")
    for prev in codici_storico:
        if not isinstance(prev, dict):
            continue
        pst = _stem_icd_norm(prev)
        if stem and pst and stem == pst:
            return True
        if len(stem) >= 4 and pst and (stem.startswith(pst) or pst.startswith(stem)):
            # PK80.3Z ↔ PK80.3 / stesso ramo chirurgico
            if stem[:5] == pst[:5]:
                return True
        prule = _baseline_rule_name(prev)
        if rule and prule and rule == prule:
            return True
        pcond = _norm(prev.get("condizione") or prev.get("termine_who_operatore") or "")
        if cond and pcond and len(cond) >= 8 and (cond in pcond or pcond in cond):
            return True
        if cond and pcond and _overlap_semantico(cond, pcond):
            return True
    return False


def _iter_soap_storico(soap_storico: Any) -> List[dict]:
    if isinstance(soap_storico, dict):
        return [soap_storico]
    if isinstance(soap_storico, list):
        return [s for s in soap_storico if isinstance(s, dict)]
    return []


def voce_ha_evidenza_per_conferma(
    soap: Any,
    item: dict,
    *,
    soap_storico: Any = None,
    codici_storico: Any = None,
) -> bool:
    """Evidenza per Conferma: S/O corrente **oppure** continuità / storico paziente.

    Su colloqui evolutivi le voci P2 già in griglia (ripreso / ripporto / match
    su Codici o Storia di sedute precedenti) non richiedono di riscrivere la
    Storia corrente. Un codice nuovo senza evidenza corrente né storica resta bloccato.
    """
    if not isinstance(item, dict):
        return False
    if voce_ha_evidenza_in_soap_s_o(soap, item):
        return True
    if voce_continuita_esplicita_griglia(item):
        return True
    if voce_match_in_codici_storico(item, codici_storico):
        return True
    for sp in _iter_soap_storico(soap_storico):
        if voce_ha_evidenza_in_soap_s_o(sp, item):
            return True
    return False


def messaggio_regola_so_prima_codici(soap: Any, item: dict) -> str:
    """Istruzione operatore: dove documentare l'evidenza S/O prima di proporre/confermare.

    Non invita a **Ricalcola da S** né a Ripopola come «fix» tipico di colloqui
    evolutivi (l'evidenza può vivere in sedute precedenti / carry-forward).
    """
    ambito = _classifica_sync_ambito(item, soap) if isinstance(item, dict) else "s_attuale"
    if ambito == "s_baseline":
        return (
            "Manca evidenza in **S → Storia clinica (baseline)** nella seduta corrente "
            "e non risulta nello storico paziente (Codici/S di sedute precedenti). "
            "Documentala in Storia clinica prima di confermare un codice **nuovo**."
        )
    if ambito == "o":
        return (
            "Manca evidenza in **O → Esame obiettivo / disfunzioni somatiche**. "
            "Documentala lì e salva O."
        )
    return (
        "Manca evidenza in **S → Sintomi riferiti** (o in **O** per reperti/limitazioni) "
        "nella seduta corrente e nello storico paziente. "
        "Documentala lì prima di confermare un codice **nuovo**."
    )


def _voce_marcata_confermata(item: dict) -> bool:
    if not isinstance(item, dict):
        return False
    if item.get("confermato_umano"):
        return True
    return _norm(item.get("stato_pipeline")) == "confermato_umano"


def valida_conferme_codici_richiedono_soap(
    soap: Any,
    codici: Any,
    *,
    soap_storico: Any = None,
    codici_storico: Any = None,
) -> List[str]:
    """Errori per voci confermate senza evidenza in S/O corrente né nello storico paziente."""
    if not isinstance(codici, list):
        return []
    errori: List[str] = []
    for i, c in enumerate(codici):
        if not isinstance(c, dict) or not _voce_marcata_confermata(c):
            continue
        if voce_e_inserimento_manuale_operatore(c):
            continue
        if voce_ha_evidenza_per_conferma(
            soap,
            c,
            soap_storico=soap_storico,
            codici_storico=codici_storico,
        ):
            continue
        label = str(c.get("condizione") or c.get("codice") or f"voce {i + 1}").strip()
        code = str(c.get("codice_icd11") or c.get("codice") or "").strip()
        prefix = f"**{label}**"
        if code and code.lower() not in label.lower():
            prefix = f"**{label}** (`{code}`)"
        errori.append(f"{prefix}: {messaggio_regola_so_prima_codici(soap, c)}")
    return errori


def voce_e_inserimento_manuale_operatore(item: Any) -> bool:
    """True se la voce è un inserimento manuale operatore / ricerca WHO (non auto da anamnesi)."""
    if not isinstance(item, dict):
        return False
    orig = _norm(item.get("origine_codifica"))
    fc = _norm(item.get("fonte_codifica"))
    if orig in ("manuale_who", "manuale", "operatore_griglia"):
        return True
    if fc in ("operatore", "manuale_who"):
        return True
    return False


def append_evidenza_manuale_lista(
    soap: Any,
    codici: Any,
) -> Tuple[dict, int]:
    """
    Per ogni voce manuale/operatore senza evidenza in S/O, appende riga minima in S/O.

    Returns
    -------
    (soap_out, n_appended)
    """
    out = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    n = 0
    if not isinstance(codici, list):
        return out, 0
    for item in codici:
        if not isinstance(item, dict):
            continue
        if not voce_e_inserimento_manuale_operatore(item):
            continue
        out, appended = append_evidenza_manuale_a_soap(out, item)
        if appended:
            n += 1
    return out, n


def togli_conferme_senza_evidenza_soap(
    soap: Any,
    codici: Any,
) -> Tuple[List[dict], List[str]]:
    """
    Toglie ``confermato_umano`` dalle voci ancora senza evidenza S/O
    (dopo eventuale append minima). Così Salva/Aggiungi non falliscono in silenzio.

    Returns
    -------
    (codici_out, labels_sconfermate)
    """
    out: List[dict] = []
    labels: List[str] = []
    if not isinstance(codici, list):
        return [], []
    for i, c in enumerate(codici):
        if not isinstance(c, dict):
            continue
        row = dict(c)
        if _voce_marcata_confermata(row) and not voce_e_inserimento_manuale_operatore(row):
            if not voce_ha_evidenza_in_soap_s_o(soap, row):
                label = str(
                    row.get("condizione") or row.get("codice") or f"voce {i + 1}"
                ).strip()
                code = str(
                    row.get("codice_icd11") or row.get("codice") or ""
                ).strip()
                if code and code.lower() not in label.lower():
                    label = f"{label} (`{code}`)"
                labels.append(label)
                row["confermato_umano"] = False
                row["stato_pipeline"] = "da_verificare_operatore"
                row.pop("data_conferma_umana", None)
        out.append(row)
    return out, labels


def prepara_persistenza_codici_con_evidenza_soap(
    soap: Any,
    codici: Any,
) -> Tuple[dict, List[dict], Dict[str, Any]]:
    """
    Prepara SOAP + codici per Salva griglia / Aggiungi:

    1. Append evidenza minima in S/O per voci manuali/operatore senza match.
    2. Toglie conferme auto senza evidenza (evita fail silenzioso sul gate S/O).

    Returns
    -------
    (soap_out, codici_out, info) con ``n_evidenze``, ``labels_sconfermate``.
    """
    soap_out, n_ev = append_evidenza_manuale_lista(soap, codici)
    codici_out, labels = togli_conferme_senza_evidenza_soap(soap_out, codici)
    # Dopo sconferma: eventuali manuali ancora senza evidenza (edge) → altro append
    soap_out, n_ev2 = append_evidenza_manuale_lista(soap_out, codici_out)
    return soap_out, codici_out, {
        "n_evidenze": int(n_ev) + int(n_ev2),
        "labels_sconfermate": labels,
    }


_RX_MOTIVAZIONE_DA_SOAP_S = re.compile(
    r"(?i)^Da\s+(?:anamnesi\s+patologica|storia\s+clinica|interventi\s+chirurgici)"
    r"\s*\(SOAP\s*S\)\s*:\s*"
)


def _motivazione_provenienza_anamnesi_soap(item: dict) -> bool:
    """True se la motivazione è citazione da anamnesi/storia SOAP (non HPI attuale)."""
    mot = str((item or {}).get("motivazione") or "").strip()
    return bool(_RX_MOTIVAZIONE_DA_SOAP_S.match(mot))


def _pulisci_testo_evidenza_clinica(testo: str) -> str:
    """Toglie prefissi meta SOAP e coda tecnica da motivazione/etichetta."""
    t = " ".join(str(testo or "").split()).strip()
    if not t:
        return ""
    t = _RX_MOTIVAZIONE_DA_SOAP_S.sub("", t).strip()
    t = re.sub(
        r"(?i)\s*(?:—|-)?\s*inserito\s+da\s+(?:operatore|ricerca\s+who)\s*$",
        "",
        t,
    ).strip(" -–—:;,.")
    t = re.sub(
        r"(?i)\s*\(\s*[A-Z]{1,3}\d{1,4}(?:\.[A-Z0-9]+)?(?:&[A-Z0-9]+)?\s*\)\s*$",
        "",
        t,
    ).strip(" -–—:;,.")
    return t


def _riga_evidenza_manuale_base(item: dict) -> Tuple[str, str]:
    """(label, code) per evidenza minima da inserimento WHO manuale.

    Se l'operatore ha digitato una **motivazione**, quella è l'evidenza primaria
    (allineato all'edit griglia: motivazione = giustificazione clinica).
    """
    mot = str(item.get("motivazione") or "").strip()
    label = str(
        mot
        or item.get("condizione")
        or item.get("descrizione_codice")
        or item.get("descrizione")
        or item.get("termine_who_operatore")
        or ""
    ).strip()
    code = str(
        item.get("codice_icd11")
        or item.get("codice_icf")
        or item.get("codice_osics")
        or item.get("codice")
        or ""
    ).strip()
    return label, code


def riga_evidenza_manuale_per_s(item: dict, *, per_sintomi: bool = False) -> str:
    """Riga breve da appendere in S come evidenza di un codice aggiunto a mano.

    - ``per_sintomi=True`` (P1/HPI): solo prosa clinica, **senza** codice WHO né
      meta «inserito da…» / «Da anamnesi (SOAP S)».
    - Storia/APR (default): etichetta + codice per tracciabilità in anamnesi.
    """
    label, code = _riga_evidenza_manuale_base(item)
    mot = str(item.get("motivazione") or "").strip()
    if per_sintomi:
        clean = _pulisci_testo_evidenza_clinica(mot) or _pulisci_testo_evidenza_clinica(
            str(
                item.get("condizione")
                or item.get("descrizione_codice")
                or item.get("termine_who_operatore")
                or ""
            )
        )
        if clean:
            return f"- {clean}"
        if code:
            return f"- Condizione clinica codificata"
        return "- Condizione clinica"
    # Storia / APR: codice ok (tracciabilità), ma non dumpare prefisso SOAP grezzo
    body = _pulisci_testo_evidenza_clinica(mot) if mot else ""
    if not body:
        body = _pulisci_testo_evidenza_clinica(label) or label
    if body and code and code.upper() not in body.upper():
        return f"- {body} ({code}) — inserito da operatore" if mot else (
            f"- {body} ({code}) — inserito da ricerca WHO"
        )
    if body:
        return f"- {body} — inserito da operatore" if mot else (
            f"- {body} — inserito da ricerca WHO"
        )
    if code:
        return f"- Codice {code} — inserito da ricerca WHO"
    return "- Condizione clinica — inserito da ricerca WHO"


def riga_evidenza_manuale_per_o(item: dict) -> str:
    """Riga breve da appendere in O (P3 / valutazione) per codice WHO manuale."""
    label, code = _riga_evidenza_manuale_base(item)
    if label and code and code.upper() not in label.upper():
        return f"- {label} ({code}) — codice WHO in griglia"
    if label:
        return f"- {label} — codice WHO in griglia"
    if code:
        return f"- Codice {code} — codice WHO in griglia"
    return "- Reperto/valutazione — codice WHO in griglia"


def _append_riga_testo_campo(
    contenuto: str,
    line: str,
    *,
    probe_split: str = " —",
) -> Tuple[str, bool]:
    """Append ``line`` a ``contenuto`` se il probe non è già presente."""
    text = str(contenuto or "").rstrip()
    probe = line.lstrip("- ").split(probe_split)[0].strip().lower()
    if probe and probe in text.lower():
        return text, False
    return ((text + "\n" + line).strip() if text else line), True


def append_evidenza_manuale_a_soap(soap: Any, item: dict) -> Tuple[dict, bool]:
    """
    Se la voce non ha ancora evidenza in S/O, appende una riga minima in S
    (storia per P2/pregresso, sintomi per P1/attuale) o in O (P3/valutazione).
    Non inventa clinica oltre etichetta/codice/motivazione WHO.

    Returns
    -------
    (soap_out, appended)
    """
    out = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    if not isinstance(item, dict):
        return out, False
    if not voce_e_inserimento_manuale_operatore(item):
        return out, False
    if voce_ha_evidenza_in_soap_s_o(out, item):
        return out, False
    ambito = _classifica_sync_ambito(item, out)
    # P2/APR (griglia anamnesi): SEMPRE solo in storia_clinica — mai in descrizione_sintomi
    try:
        from core.storia_clinica_da_codici_apr import _is_p2_apr_row

        if _is_p2_apr_row(item):
            ambito = "s_baseline"
    except Exception:
        tipo = _norm(item.get("tipo"))
        amb_ui = _norm(item.get("ambito_ui"))
        if tipo == "pregresso" or amb_ui in ("p2_baseline", "baseline_cronica", "p2"):
            ambito = "s_baseline"
    # Motivazione «Da anamnesi/storia (SOAP S):…» = fatto stabile → storia, anche se tipo=attuale
    if _motivazione_provenienza_anamnesi_soap(item):
        ambito = "s_baseline"
    if ambito == "o":
        line = riga_evidenza_manuale_per_o(item)
        obj = out.get("objective")
        if not isinstance(obj, dict):
            obj = {}
            out["objective"] = obj
        updated, appended = _append_riga_testo_campo(
            str(obj.get("osservazioni_esame") or ""), line
        )
        if appended:
            obj["osservazioni_esame"] = updated
            return out, True
        return out, False
    sub = out.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
        out["subjective"] = sub
    if ambito == "s_baseline":
        line = riga_evidenza_manuale_per_s(item, per_sintomi=False)
        updated, appended = _append_riga_testo_campo(
            str(sub.get("storia_clinica") or ""), line
        )
        if appended:
            sub["storia_clinica"] = updated
            return out, True
        return out, False
    # P1 / sintomi attuali: prosa clinica senza dump WHO/codici
    line = riga_evidenza_manuale_per_s(item, per_sintomi=True)
    sintomi = sub.get("descrizione_sintomi")
    if isinstance(sintomi, list):
        blob = " ".join(str(x) for x in sintomi if x)
        probe = line.lstrip("- ").split(" —")[0].strip().lower()
        if probe and probe in blob.lower():
            return out, False
        sub["descrizione_sintomi"] = list(sintomi) + [line]
        return out, True
    updated, appended = _append_riga_testo_campo(str(sintomi or ""), line)
    if appended:
        sub["descrizione_sintomi"] = updated
        return out, True
    return out, False


def voce_proposta_consentita_in_codici(soap: Any, item: dict) -> Tuple[bool, str]:
    """
    Nuova voce in Codici.

    - Inserimenti **manuali** (ricerca WHO / operatore): sempre consentiti; l'UI può
      appendere evidenza minima in S via ``append_evidenza_manuale_a_soap``.
    - Proposte auto / altre fonti: richiedono evidenza già presente in S/O
      (legacy: Codici rispecchia ciò che è documentato in S/O).
    """
    if voce_e_inserimento_manuale_operatore(item):
        return True, ""
    if voce_ha_evidenza_in_soap_s_o(soap, item):
        return True, ""
    return False, messaggio_regola_so_prima_codici(soap, item)


# --- Sync O ↔ Codici (P3): evidenza da griglia P3 → componenti O -----------------

_RX_LIMITAZIONE_FUNZIONALE_O = re.compile(
    r"(?i)\b(?:"
    r"limitazion\w*|rom\b|range\s+of\s+motion|"
    r"flession\w*|estension\w*|rotazion\w*|"
    r"abduzion\w*|adduzion\w*|mobilit[aà]|"
    r"deficit\s+(?:di\s+)?(?:forza|rom|mobilit)|"
    r"impediment\w*\s+funzional"
    r")\b"
)


def voce_e_ambito_p3(item: Any, soap: Any = None) -> bool:
    """True se la voce appartiene allo strato P3 / valutazione O."""
    if not isinstance(item, dict):
        return False
    amb_ui = _norm(item.get("ambito_ui"))
    if amb_ui in ("p3_valutazione_o", "valutazione_o") or amb_ui.startswith("p3"):
        return True
    soap_d = soap if isinstance(soap, dict) else {}
    return _classifica_sync_ambito(item, soap_d) == "o"


def _campo_o_destinazione_da_testo(testo: str) -> str:
    """Sceglie limitazioni vs note d'esame in base al testo attestato (no inventione)."""
    if _RX_LIMITAZIONE_FUNZIONALE_O.search(str(testo or "")):
        return "limitazioni_funzionali"
    return "osservazioni_esame"


def riga_evidenza_p3_per_o(item: dict) -> str:
    """Riga clinica da P3 → O: solo motivazione/descrizione/condizione attestate.

    Preferisce motivazione operatore (prosa clinica). Nessun fatto inventato.
    """
    if not isinstance(item, dict):
        return ""
    mot = _pulisci_testo_evidenza_clinica(str(item.get("motivazione") or ""))
    if mot:
        return f"- {mot}"
    desc = _pulisci_testo_evidenza_clinica(
        str(
            item.get("descrizione_codice")
            or item.get("descrizione")
            or item.get("citazione_colloquio")
            or ""
        )
    )
    if desc:
        return f"- {desc}"
    # Fallback tracciabile (come append manuale WHO): etichetta + codice
    return riga_evidenza_manuale_per_o(item)


def _campo_o_come_testo(val: Any) -> str:
    if isinstance(val, list):
        return "\n".join(str(x).strip() for x in val if str(x).strip())
    return str(val or "").rstrip()


def append_evidenza_p3_a_objective(soap: Any, item: dict) -> Tuple[dict, bool]:
    """
    Se la voce P3 ha testo attestato assente da O, appende in note d'esame o
    limitazioni. Non tocca ``disfunzioni_somatiche`` / struttura DS TART.
    Non riscrive campi già presenti: solo append idempotente.
    """
    out = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    if not isinstance(item, dict):
        return out, False
    if not voce_e_ambito_p3(item, out):
        return out, False
    label, code = _riga_evidenza_manuale_base(item)
    mot = _pulisci_testo_evidenza_clinica(str(item.get("motivazione") or ""))
    if not mot and not label and not code:
        # Niente testo attestato → non inventare clinica
        return out, False
    line = riga_evidenza_p3_per_o(item)
    if not str(line or "").strip():
        return out, False
    if _evidenza_in_objective(item, testo_sezione_o(out)):
        return out, False

    obj = out.get("objective")
    if not isinstance(obj, dict):
        obj = {}
        out["objective"] = obj

    # Snapshot DS: mai mutare struttura TART / nodi
    ds_locked = copy.deepcopy(obj.get("disfunzioni_somatiche"))

    campo = _campo_o_destinazione_da_testo(line)
    updated, appended = _append_riga_testo_campo(
        _campo_o_come_testo(obj.get(campo)),
        line,
    )
    if not appended:
        return out, False
    obj[campo] = updated
    if ds_locked is not None:
        obj["disfunzioni_somatiche"] = ds_locked
    elif "disfunzioni_somatiche" in obj and ds_locked is None:
        # Non introdurre DS vuote; lascia com'era se assenti
        pass
    return out, True


def sync_evidenza_p3_verso_objective(
    soap: Any,
    codici: Any,
) -> Tuple[dict, Dict[str, Any]]:
    """
    Sync **P3 → O**: per ogni voce P3 con motivazione/descrizione attestata,
    appende evidenza minima in O se ancora assente.

    Returns
    -------
    (soap_out, info) con ``n_appese``, ``labels``.
    """
    out = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    labels: List[str] = []
    n = 0
    if not isinstance(codici, list):
        return out, {"n_appese": 0, "labels": labels}
    for item in codici:
        if not isinstance(item, dict):
            continue
        if not voce_e_ambito_p3(item, out):
            continue
        out, appended = append_evidenza_p3_a_objective(out, item)
        if appended:
            n += 1
            lab = str(
                item.get("condizione")
                or item.get("codice_icd11")
                or item.get("codice")
                or "voce P3"
            ).strip()
            labels.append(lab)
    return out, {"n_appese": int(n), "labels": labels}


def sync_codici_abilitato() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "CODICI_SYNC_SOAP_SO_ENABLED", True))
    except Exception:
        return True
