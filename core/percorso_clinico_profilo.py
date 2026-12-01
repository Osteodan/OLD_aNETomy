# -*- coding: utf-8 -*-
"""
Profilo di percorso clinico + ruolo delle voci (S/A/Codici).

Il sistema **propone** profilo e natura seduta (da Step 1); l'operatore può
**confermare o correggere**. Quello salvato guida UI, S e regole Codici/WHO.

Profili (``TipoSedutaPercorso``):
  inquadramento | follow_up_stesso_motivo | manutenzione_preventiva |
  riattivazione_da_manutenzione | nuova_valutazione

Natura seduta (``NaturaPresentazioneSeduta``):
  continuita_trattamento | nuovo_sintomo | mista | episodio_isolato (UI)
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.seduta_percorso_clinico import (
    NaturaPresentazioneSeduta,
    TipoSedutaPercorso,
    classifica_natura_presentazione,
    classifica_tipo_seduta_percorso,
    natura_presentazione_da_step1,
    richiede_memoria_percorso,
    tipi_riapertura_piano,
    tipo_seduta_da_step1,
)

# --- Ruolo della singola voce nel percorso ---------------------------------

RUOLO_MOTIVO_CENTRALE = "motivo_centrale"
RUOLO_NOVITA_IN_TRATTAMENTO = "novita_in_trattamento"
RUOLO_EPISODIO_ISOLATO = "episodio_isolato"
RUOLO_BASELINE = "baseline"
RUOLO_EX_MOTIVO = "ex_motivo_archivio"
RUOLO_SINTOMO_RISOLTO = "sintomo_risolto"

_RUOLI_VALIDI = frozenset(
    {
        RUOLO_MOTIVO_CENTRALE,
        RUOLO_NOVITA_IN_TRATTAMENTO,
        RUOLO_EPISODIO_ISOLATO,
        RUOLO_BASELINE,
        RUOLO_EX_MOTIVO,
        RUOLO_SINTOMO_RISOLTO,
    }
)

_ETICHETTE_PROFILO: Dict[str, str] = {
    TipoSedutaPercorso.INQUADRAMENTO.value: "🆕 Inquadramento (prima / nuovo filo)",
    TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO.value: "🔄 In trattamento (stesso motivo)",
    TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value: "🛡️ Manutenzione preventiva",
    TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE.value: (
        "♻️ Riattivazione da manutenzione"
    ),
    TipoSedutaPercorso.NUOVA_VALUTAZIONE.value: (
        "✳️ Nuovo motivo con storia (rientro)"
    ),
}

_ETICHETTE_NATURA: Dict[str, str] = {
    NaturaPresentazioneSeduta.CONTINUITA_TRATTAMENTO.value: "Continuità sul quadro noto",
    NaturaPresentazioneSeduta.NUOVO_SINTOMO.value: "Nuovo sintomo / nuovo motivo",
    NaturaPresentazioneSeduta.MISTA.value: "Mista (filone + novità)",
    "episodio_isolato": "Episodio isolato in manutenzione",
}

_ETICHETTE_RUOLO: Dict[str, str] = {
    RUOLO_MOTIVO_CENTRALE: "🎯 Motivo centrale",
    RUOLO_NOVITA_IN_TRATTAMENTO: "🆕 Novità in trattamento",
    RUOLO_EPISODIO_ISOLATO: "⚡ Episodio isolato",
    RUOLO_BASELINE: "📌 Baseline / anamnesi",
    RUOLO_EX_MOTIVO: "📦 Ex-motivo (archivio)",
    RUOLO_SINTOMO_RISOLTO: "✅ Sintomo risolto",
}

_HELP_PROFILO: Dict[str, str] = {
    TipoSedutaPercorso.INQUADRAMENTO.value: (
        "Prima seduta o nuovo filo principale: il motivo di oggi apre S. "
        "Solo se non c'è ancora storia in studio."
    ),
    TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO.value: (
        "Percorso attivo: lo stesso disturbo evolve e resta centrale; solo VAS sui codici già noti."
    ),
    TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value: (
        "Dopo il ciclo resta in cura periodica; eventuali problemi di oggi sono episodi "
        "isolati finché non li promuovi a nuovo piano (riattivazione)."
    ),
    TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE.value: (
        "Da manutenzione si riapre un ciclo di cura: nuovo motivo centrale, ma con "
        "baseline anamnestica + sintesi del percorso già svolto in studio (non prima visita)."
    ),
    TipoSedutaPercorso.NUOVA_VALUTAZIONE.value: (
        "Nuovo motivo o rientro dopo assenza (anche anni), anche fuori manutenzione: "
        "stesso contratto di memoria (baseline + percorso). Non cartella da zero."
    ),
}


def etichetta_profilo(tipo: Any) -> str:
    key = tipo.value if isinstance(tipo, TipoSedutaPercorso) else str(tipo or "")
    return _ETICHETTE_PROFILO.get(key, key or "—")


def etichetta_natura(natura: Any) -> str:
    key = natura.value if isinstance(natura, NaturaPresentazioneSeduta) else str(natura or "")
    return _ETICHETTE_NATURA.get(key, key or "—")


def etichetta_ruolo_percorso(ruolo: Any) -> str:
    key = str(ruolo or "").strip()
    return _ETICHETTE_RUOLO.get(key, key or "—")


def ruoli_percorso_opzioni_ui() -> List[Tuple[str, str]]:
    """``(chiave, etichetta)`` per select Intervento riga / Nuovo codice."""
    return [(k, _ETICHETTE_RUOLO[k]) for k in (
        RUOLO_MOTIVO_CENTRALE,
        RUOLO_NOVITA_IN_TRATTAMENTO,
        RUOLO_EPISODIO_ISOLATO,
        RUOLO_BASELINE,
        RUOLO_EX_MOTIVO,
        RUOLO_SINTOMO_RISOLTO,
    )]


def applica_ruolo_percorso_operatore(
    codice: Dict[str, Any],
    ruolo: Any,
) -> Dict[str, Any]:
    """Imposta ``ruolo_percorso`` operatore e allinea ``stato_clinico_voce``.

    «Sintomo risolto» vive nel **percorso** (ruolo) e sincronizza lo stato legacy
    usato da VAS/timeline (``stato_clinico_voce=risolto``), così la riga resta
    in griglia come storia senza sparire dal report dinamico.
    """
    out = dict(codice) if isinstance(codice, dict) else {}
    key = str(ruolo or "").strip()
    if key not in _RUOLI_VALIDI:
        return out
    old = str(out.get("ruolo_percorso") or "").strip()
    out["ruolo_percorso"] = key
    out["ruolo_percorso_operatore"] = True
    if key == RUOLO_SINTOMO_RISOLTO:
        out["stato_clinico_voce"] = "risolto"
    elif old == RUOLO_SINTOMO_RISOLTO or (
        str(out.get("stato_clinico_voce") or "").strip().lower() == "risolto"
        and key != RUOLO_EX_MOTIVO
    ):
        # Uscita da risolto → riattiva (salvo ex-motivo archivio).
        if key != RUOLO_EX_MOTIVO:
            out["stato_clinico_voce"] = None
    if key == RUOLO_MOTIVO_CENTRALE and old in (
        RUOLO_EPISODIO_ISOLATO,
        RUOLO_NOVITA_IN_TRATTAMENTO,
    ):
        out["promosso_a_percorso"] = True
    return out


def allinea_ruolo_da_stato_clinico(codice: Dict[str, Any]) -> Dict[str, Any]:
    """Se lo stato legacy è «risolto», imposta ruolo percorso coerente."""
    out = dict(codice) if isinstance(codice, dict) else {}
    if str(out.get("stato_clinico_voce") or "").strip().lower() != "risolto":
        return out
    cur = str(out.get("ruolo_percorso") or "").strip()
    if cur == RUOLO_SINTOMO_RISOLTO:
        return out
    if out.get("ruolo_percorso_operatore") and cur in _RUOLI_VALIDI and cur != RUOLO_SINTOMO_RISOLTO:
        # Operatore ha un ruolo esplicito non-risolto ma stato=risolto: privilegia stato.
        pass
    out["ruolo_percorso"] = RUOLO_SINTOMO_RISOLTO
    out["ruolo_percorso_operatore"] = True
    return out


def help_profilo(tipo: Any) -> str:
    key = tipo.value if isinstance(tipo, TipoSedutaPercorso) else str(tipo or "")
    return _HELP_PROFILO.get(key, "")


def _parse_soap(blob: Any) -> Dict[str, Any]:
    if isinstance(blob, dict):
        return blob
    if isinstance(blob, str) and blob.strip():
        try:
            import json

            o = json.loads(blob)
            return o if isinstance(o, dict) else {}
        except Exception:
            return {}
    return {}


def risolvi_profilo_e_natura(
    step1_parsed: Optional[Dict[str, Any]] = None,
    soap: Any = None,
    *,
    testo_colloquio: str = "",
    ha_sedute_precedenti: Optional[bool] = None,
) -> Tuple[TipoSedutaPercorso, NaturaPresentazioneSeduta, str]:
    """
    Ritorna ``(tipo, natura, fonte)`` con fonte in
    ``operatore`` | ``step1`` | ``calcolato``.
    """
    soap_d = _parse_soap(soap)
    step1 = step1_parsed if isinstance(step1_parsed, dict) else {}

    # 1) Override operatore (su SOAP o Step 1)
    for src in (soap_d, step1):
        if not isinstance(src, dict):
            continue
        raw_t = src.get("_profilo_percorso_operatore") or src.get(
            "_tipo_seduta_percorso_operatore"
        )
        if raw_t in {e.value for e in TipoSedutaPercorso}:
            tipo = TipoSedutaPercorso(str(raw_t))
            raw_n = src.get("_natura_seduta_operatore") or src.get(
                "_natura_presentazione_seduta_operatore"
            )
            if raw_n == "episodio_isolato":
                natura = NaturaPresentazioneSeduta.NUOVO_SINTOMO
            elif raw_n in {e.value for e in NaturaPresentazioneSeduta}:
                natura = NaturaPresentazioneSeduta(str(raw_n))
            else:
                natura = (
                    natura_presentazione_da_step1(step1)
                    or classifica_natura_presentazione(
                        testo_colloquio,
                        tipo=tipo,
                        step1_parsed=step1,
                        motivo_baseline=step1.get("_motivo_baseline_percorso"),
                    )
                )
            return tipo, natura, "operatore"

    # 2) Step 1 già annotato
    tipo = tipo_seduta_da_step1(step1)
    natura = natura_presentazione_da_step1(step1)
    if tipo is not None and natura is not None:
        return tipo, natura, "step1"

    # 3) Calcolo
    if ha_sedute_precedenti is None:
        ha_sedute_precedenti = bool(
            step1.get("_step1_baseline_present")
            or step1.get("_step1_modalita") == "evolutiva"
        )
    tipo = classifica_tipo_seduta_percorso(
        testo_colloquio,
        step1_parsed=step1 or None,
        ha_sedute_precedenti=bool(ha_sedute_precedenti),
        motivo_baseline=step1.get("_motivo_baseline_percorso")
        if isinstance(step1, dict)
        else None,
        giorni_da_seduta_precedente=step1.get("_giorni_da_seduta_precedente")
        if isinstance(step1, dict)
        else None,
    )
    natura = classifica_natura_presentazione(
        testo_colloquio,
        tipo=tipo,
        step1_parsed=step1 or None,
        motivo_baseline=step1.get("_motivo_baseline_percorso")
        if isinstance(step1, dict)
        else None,
    )
    return tipo, natura, "calcolato"


def natura_ui_key(
    tipo: TipoSedutaPercorso,
    natura: NaturaPresentazioneSeduta,
    *,
    soap: Any = None,
    step1: Optional[Dict[str, Any]] = None,
) -> str:
    """Chiave etichetta natura per UI (include episodio_isolato in manutenzione)."""
    for src in (_parse_soap(soap), step1 or {}):
        if isinstance(src, dict) and src.get("_natura_ui") == "episodio_isolato":
            return "episodio_isolato"
    if tipo == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA and natura in (
        NaturaPresentazioneSeduta.NUOVO_SINTOMO,
        NaturaPresentazioneSeduta.MISTA,
    ):
        return "episodio_isolato"
    return natura.value


def set_profilo_operatore(
    soap: Dict[str, Any],
    *,
    tipo: TipoSedutaPercorso,
    natura: Optional[NaturaPresentazioneSeduta] = None,
    natura_ui: Optional[str] = None,
    solo_valutazione: Optional[bool] = None,
) -> Dict[str, Any]:
    """Salva override operatore sul SOAP (persistito con l'analisi)."""
    if not isinstance(soap, dict):
        soap = {}
    soap["_profilo_percorso_operatore"] = tipo.value
    soap["_profilo_percorso_fonte"] = "operatore"
    if natura is not None:
        soap["_natura_seduta_operatore"] = natura.value
    if natura_ui:
        soap["_natura_ui"] = natura_ui
    elif tipo == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA and natura in (
        NaturaPresentazioneSeduta.NUOVO_SINTOMO,
        NaturaPresentazioneSeduta.MISTA,
    ):
        soap["_natura_ui"] = "episodio_isolato"
    if solo_valutazione is not None:
        try:
            from core.solo_valutazione import set_flag_solo_valutazione

            soap = set_flag_solo_valutazione(soap, bool(solo_valutazione))
        except Exception:
            if solo_valutazione:
                soap["_flag_solo_valutazione"] = True
            else:
                soap.pop("_flag_solo_valutazione", None)
    return soap


def inferisci_ruolo_percorso(
    codice: Dict[str, Any],
    *,
    tipo: TipoSedutaPercorso,
    natura: NaturaPresentazioneSeduta,
) -> str:
    """Ruolo proposto per una voce codice (salvo override operatore)."""
    if not isinstance(codice, dict):
        return RUOLO_MOTIVO_CENTRALE
    if codice.get("ruolo_percorso_operatore") and str(codice.get("ruolo_percorso") or "") in _RUOLI_VALIDI:
        return str(codice.get("ruolo_percorso"))
    if str(codice.get("stato_clinico_voce") or "").strip().lower() == "risolto":
        return RUOLO_SINTOMO_RISOLTO
    if str(codice.get("ruolo_percorso") or "").strip() == RUOLO_SINTOMO_RISOLTO:
        return RUOLO_SINTOMO_RISOLTO
    if codice.get("promosso_a_percorso"):
        return RUOLO_MOTIVO_CENTRALE

    tipo_c = str(codice.get("tipo") or "").strip().lower()
    st = str(codice.get("stato_temporale") or "").strip().lower()
    try:
        from core.codici_anchor_evolutivi import voce_da_seduta_precedente, voce_nuova_in_seduta

        da_prec = voce_da_seduta_precedente(codice)
        nuova = voce_nuova_in_seduta(codice)
    except Exception:
        da_prec = st in ("gia_presente", "cronico_baseline")
        nuova = not da_prec

    if (
        tipo_c == "pregresso"
        or st == "cronico_baseline"
        or codice.get("riporto_baseline_storico")
    ):
        return RUOLO_BASELINE

    if tipo == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA:
        if nuova:
            return RUOLO_EPISODIO_ISOLATO
        return RUOLO_MOTIVO_CENTRALE

    if tipo == TipoSedutaPercorso.INQUADRAMENTO:
        return RUOLO_MOTIVO_CENTRALE

    if tipo in tipi_riapertura_piano():
        if da_prec and not nuova:
            return RUOLO_EX_MOTIVO
        return RUOLO_MOTIVO_CENTRALE

    # Follow-up stesso motivo
    if nuova or natura in (
        NaturaPresentazioneSeduta.NUOVO_SINTOMO,
        NaturaPresentazioneSeduta.MISTA,
    ):
        if nuova:
            return RUOLO_NOVITA_IN_TRATTAMENTO
    return RUOLO_MOTIVO_CENTRALE


def applica_ruoli_percorso_a_codici(
    codici: List[Any],
    *,
    tipo: TipoSedutaPercorso,
    natura: NaturaPresentazioneSeduta,
    forza: bool = False,
) -> List[Any]:
    """Annota ``ruolo_percorso`` sulle voci (non sovrascrive override operatore)."""
    out: List[Any] = []
    for c in codici or []:
        if not isinstance(c, dict):
            out.append(c)
            continue
        cc = dict(c)
        if (
            not forza
            and cc.get("ruolo_percorso_operatore")
            and str(cc.get("ruolo_percorso") or "") in _RUOLI_VALIDI
        ):
            out.append(cc)
            continue
        cc["ruolo_percorso"] = inferisci_ruolo_percorso(cc, tipo=tipo, natura=natura)
        out.append(cc)
    return out


def promuovi_a_motivo_centrale(codice: Dict[str, Any]) -> Dict[str, Any]:
    """Episodio isolato / novità → motivo centrale di un nuovo piano."""
    if not isinstance(codice, dict):
        return {}
    cc = dict(codice)
    cc["ruolo_percorso"] = RUOLO_MOTIVO_CENTRALE
    cc["ruolo_percorso_operatore"] = True
    cc["promosso_a_percorso"] = True
    cc["origine_continuita"] = "nuovo_seduta"
    cc.pop("ripreso_da_seduta_precedente", None)
    nota = (cc.get("pipeline_nota") or "").strip()
    tag = "[Percorso: promosso a motivo centrale / nuovo piano]"
    if tag not in nota:
        cc["pipeline_nota"] = f"{nota} {tag}".strip()
    return cc


def etichetta_profilo_corta(tipo: Any) -> str:
    """Etichetta compatta per liste (storico colloqui)."""
    key = tipo.value if isinstance(tipo, TipoSedutaPercorso) else str(tipo or "")
    corte = {
        TipoSedutaPercorso.INQUADRAMENTO.value: "🆕 Inquadramento",
        TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO.value: "🔄 In trattamento",
        TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value: "🛡️ Manutenzione",
        TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE.value: "🔁 Riattivazione",
        TipoSedutaPercorso.NUOVA_VALUTAZIONE.value: "✳️ Nuovo motivo",
    }
    return corte.get(key, key or "—")


def serializza_profilo_colloquio(
    tipo: TipoSedutaPercorso,
    natura: Optional[NaturaPresentazioneSeduta] = None,
    *,
    natura_ui: Optional[str] = None,
    solo_valutazione: bool = False,
    sorgente_input: Optional[str] = None,
    profilo_resoconto: Optional[str] = None,
) -> str:
    """JSON da salvare su ``colloqui.profilo_percorso_json`` (per seduta)."""
    import json

    payload: Dict[str, Any] = {
        "tipo": tipo.value,
        "fonte": "operatore",
    }
    if natura is not None:
        payload["natura"] = natura.value
    if natura_ui:
        payload["natura_ui"] = natura_ui
    if solo_valutazione:
        payload["solo_valutazione"] = True
    try:
        from core.resoconto_clinico import (
            PROFILO_RESOCONTO_AUTO,
            SORGENTE_AUTO,
            parse_resoconto_override_da_profilo,
        )

        s = str(sorgente_input or SORGENTE_AUTO).strip().lower()
        p = str(profilo_resoconto or PROFILO_RESOCONTO_AUTO).strip().lower()
        # Valida via parser
        s, p = parse_resoconto_override_da_profilo(
            {"sorgente_input": s, "profilo_resoconto": p}
        )
        if s != SORGENTE_AUTO:
            payload["sorgente_input"] = s
        if p != PROFILO_RESOCONTO_AUTO:
            payload["profilo_resoconto"] = p
    except Exception:
        pass
    return json.dumps(payload, ensure_ascii=False)


def deserializza_profilo_colloquio(raw: Any) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            import json

            o = json.loads(raw)
            return o if isinstance(o, dict) else None
        except Exception:
            return None
    return None


def snapshot_da_payload_colloquio(payload: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Snapshot UI da JSON colloquio (solo se tipo valido)."""
    if not isinstance(payload, dict):
        return None
    raw_t = payload.get("tipo") or payload.get("_profilo_percorso_operatore")
    if raw_t not in {e.value for e in TipoSedutaPercorso}:
        return None
    tipo = TipoSedutaPercorso(str(raw_t))
    raw_n = payload.get("natura") or payload.get("natura_ui")
    natura = NaturaPresentazioneSeduta.CONTINUITA_TRATTAMENTO
    n_ui = None
    if raw_n == "episodio_isolato":
        natura = NaturaPresentazioneSeduta.NUOVO_SINTOMO
        n_ui = "episodio_isolato"
    elif raw_n in {e.value for e in NaturaPresentazioneSeduta}:
        natura = NaturaPresentazioneSeduta(str(raw_n))
    n_ui = n_ui or natura_ui_key(tipo, natura)
    try:
        from core.solo_valutazione import is_solo_valutazione
        _sv = is_solo_valutazione(payload)
    except Exception:
        _sv = bool(payload.get("solo_valutazione"))
    try:
        from core.resoconto_clinico import parse_resoconto_override_da_profilo

        _sorg, _prof_rc = parse_resoconto_override_da_profilo(payload)
    except Exception:
        _sorg, _prof_rc = "auto", "auto"
    return {
        "tipo": tipo.value,
        "natura": natura.value,
        "natura_ui": n_ui,
        "fonte": str(payload.get("fonte") or "operatore"),
        "etichetta_profilo": etichetta_profilo(tipo),
        "etichetta_corta": etichetta_profilo_corta(tipo),
        "etichetta_natura": etichetta_natura(n_ui if n_ui == "episodio_isolato" else natura),
        "help": help_profilo(tipo),
        "solo_valutazione": _sv,
        "sorgente_input": _sorg,
        "profilo_resoconto": _prof_rc,
    }


def snapshot_profilo_per_ui(
    step1_parsed: Optional[Dict[str, Any]] = None,
    soap: Any = None,
    *,
    profilo_colloquio_json: Any = None,
) -> Dict[str, Any]:
    """Dizionario pronto per badge UI.

    Priorità: override su SOAP → JSON colloquio (operatore) → Step 1 → calcolo.
    """
    # Preferisci JSON seduta se SOAP non ha ancora override operatore
    soap_d = _parse_soap(soap)
    has_soap_op = bool(
        isinstance(soap_d, dict)
        and (
            soap_d.get("_profilo_percorso_operatore")
            or soap_d.get("_tipo_seduta_percorso_operatore")
        )
    )
    if not has_soap_op and profilo_colloquio_json:
        snap_c = snapshot_da_payload_colloquio(
            deserializza_profilo_colloquio(profilo_colloquio_json)
        )
        if snap_c:
            return snap_c

    tipo, natura, fonte = risolvi_profilo_e_natura(step1_parsed, soap)
    n_ui = natura_ui_key(tipo, natura, soap=soap, step1=step1_parsed)
    try:
        from core.solo_valutazione import is_solo_valutazione

        _sv = is_solo_valutazione(soap_d, profilo_colloquio_json)
    except Exception:
        _sv = False
    return {
        "tipo": tipo.value,
        "natura": natura.value,
        "natura_ui": n_ui,
        "fonte": fonte,
        "etichetta_profilo": etichetta_profilo(tipo),
        "etichetta_corta": etichetta_profilo_corta(tipo),
        "etichetta_natura": etichetta_natura(n_ui if n_ui == "episodio_isolato" else natura),
        "help": help_profilo(tipo),
        "solo_valutazione": _sv,
    }


def snapshot_profilo_da_analisi_row(
    analisi: Optional[Dict[str, Any]],
    *,
    profilo_colloquio_json: Any = None,
) -> Optional[Dict[str, Any]]:
    """Estrae snapshot profilo da riga analisi (+ eventuale JSON colloquio)."""
    if not isinstance(analisi, dict) and not profilo_colloquio_json:
        return None
    soap = (analisi or {}).get("analisi_soap") if isinstance(analisi, dict) else None
    step1 = None
    if isinstance(analisi, dict):
        try:
            from core.cmr_supervisione import carica_step1_parsed_unificato

            step1 = carica_step1_parsed_unificato(
                clinical_source_json=analisi.get("clinical_source_json"),
            )
        except Exception:
            step1 = None
    return snapshot_profilo_per_ui(
        step1, soap, profilo_colloquio_json=profilo_colloquio_json
    )

