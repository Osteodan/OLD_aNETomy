# -*- coding: utf-8 -*-
"""
Modello **S = report del percorso clinico** (racconto del paziente nel tempo).

Non ogni seduta è un follow-up sullo stesso motivo di consulto. La sezione
``subjective.descrizione_sintomi`` deve leggersi come capitolo del percorso,
con struttura dipendente dal **tipo di seduta**.

Tipi di seduta (``TipoSedutaPercorso``):

  **inquadramento** — prima seduta / nuovo filo principale: cartella completa
  del motivo e dei sintomi riferiti oggi.

  **follow_up_stesso_motivo** — prosecuzione dello stesso motivo di consulto:
  racconto integrato (stato attuale + cosa è cambiato), senza template
  amministrativi né re-inventario della prima visita.

  **manutenzione_preventiva** — controllo periodico / mantenimento: solo ciò
  che il paziente riferisce in questa seduta; **non** obbligo di ripetere
  l'intero catalogo della prima visita.

  **riattivazione_da_manutenzione** — da manutenzione si riapre un ciclo di cura
  (nuovo piano): tecnicamente simile a una «nuova prima visita», ma **non** lo è:
  porta in memoria baseline anamnestica + sintesi del percorso già svolto in studio.

  **nuova_valutazione** — nuovo motivo / rientro dopo assenza (anche anni),
  **senza** essere in manutenzione: stesso contratto di memoria (baseline +
  percorso), non cartella da zero.

Regole generali (S-PERCORSO):

  S-PERCORSO-01  S = **voce paziente**, prosa scorrevole, non elenco amministrativo.
  S-PERCORSO-02  L'**evoluzione** in voce paziente può entrare nel racconto S
                 (``descrizione_sintomi``); il **delta strutturato** di follow-up
                 (migliorati/peggiorati/trend) → **Assessment**, non in ``storia_clinica``.
  S-PERCORSO-03  Il tipo seduta guida **cosa** includere in S (vedi tabella sotto).
  S-PERCORSO-04  Continuità strutturale (filoni, codici, stato) → **Assessment**;
                 S resta il racconto, A la mappa evolutiva.
  S-PERCORSO-05  **Manutenzione**: in S solo ciò che emerge oggi; baseline e motivazioni
                 precedenti sempre in ``storia_clinica`` (Motivazioni percorso).
  S-PERCORSO-06  **Nuova valutazione / riattivazione**: il motivo di **questa** seduta
                 apre la S; **non** cornice da primo accesso; filoni storici e sintesi
                 di percorso in ``storia_clinica`` (baseline + percorso in studio).
  S-PERCORSO-07  Ogni seduta evolutiva deve **emergere** se è prosecuzione trattamento
                 del quadro noto, nuovo sintomo, o entrambi (mista).
  S-PERCORSO-08  ``storia_clinica``: baseline clinica strutturata (malattie, interventi,
                 comorbidità, esami) sempre presente; archivio «Motivazioni di consulto
                 nel percorso» **in coda** con i motivi delle sedute precedenti.
                 **Vietato** mettere delta di seduta in storia (S-SEP-01).
  S-PERCORSO-09  Filone baseline **non citato** oggi dal paziente → **assente da S**
                 (non si assume persistenza); compare in S solo se esplicito in att/evo/storia.
  S-PERCORSO-10  Paziente **già noto** (anche rientro dopo anni, fuori manutenzione):
                 memoria obbligatoria di baseline + percorso; solo ``inquadramento``
                 è vero primo accesso senza storia in studio.
"""
from __future__ import annotations

import re
from datetime import date
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

STORIA_SECTION_MOTIVAZIONI = "Motivazioni di consulto nel percorso"

# Fasce temporali tra sedute (data_colloquio, non data_analisi).
INTERVALLO_FOLLOW_UP_GIORNI = 28  # ≤ 4 settimane → follow-up
INTERVALLO_MANUTENZIONE_GIORNI = 90  # ~3 mesi; oltre → manutenzione / nuova problematica
SOGLIA_FOLLOW_UP_MESE_GIORNI = 60  # nella fascia 1–3 mesi, sotto ~2 mesi → follow-up
INTERVALLO_RIENTRO_LUNGO_GIORNI = 180  # ~6 mesi: rientro con storia / possibile riattivazione

_RX_DISTRETTO_FILO = re.compile(
    r"(?i)\b("
    r"lomb\w*|cervic\w*|ginocch\w*|spalla\w*|anca\w*|"
    r"cefale\w*|mandibol\w*|mascell\w*|brux\w*|dorsal\w*|"
    r"testa\b|collo\b|schiena\b|petto\b|atm\b"
    r")\b"
)

_RX_GIA_AGGANCIO_S = re.compile(
    r"(?i)\b("
    r"seduta di prosecuzione|"
    r"prosecuzione del trattamento|prosecuzione del percorso|"
    r"compare oggi un nuov|manifesta un nuov|comparsa di un nuov|"
    r"nel percorso di controllo|"
    r"rispetto alla seduta precedente|"
    r"dall['\u2019]?ultima seduta|dall['\u2019]?ultimo incontro|"
    r"continuit[aà] del trattamento|prosegue il percorso"
    r")\b"
)
# Follow-up clinico sullo stesso filo (valutare PRIMA della manutenzione generica).
_RX_FOLLOW_UP_ESPLICITO = re.compile(
    r"(?i)\b("
    r"follow[\s-]?up|"
    r"seduta\s+(?:successiva|precedente|scorsa)|"
    r"seduta\s+di\s+controllo\s+sul\s+(?:quadro|problema|disturbo)|"
    r"controllo\s+(?:clinico\s+)?sul\s+(?:quadro|problema|filone)|"
    r"prossima\s+seduta|"
    r"rispetto\s+(?:all['\u2019]?(?:ultima|scorsa)\s+(?:visita|seduta|volta)|"
    r"alla\s+(?:seduta|visita)\s+precedente|"
    r"quando\s+ci\s+siamo\s+vit[io])|"
    r"dall['\u2019]?(?:ultima\s+seduta|ultimo\s+incontro|ultima\s+visita|volta\s+scorsa)|"
    r"alla\s+seduta\s+precedente|"
    r"ultima\s+volta\s+che\s+(?:ci\s+siamo\s+vit[io]|l['\u2019]?ho\s+vist[oa])|"
    r"meglio\s+(?:di|dell['\u2019]?|rispetto\s+(?:all['\u2019]?)?(?:ultima|prima|scorsa))|"
    r"peggiorat\w+\s+rispetto|migliorat\w+\s+rispetto|"
    r"(?:stabil[ei]|invariato|persiste|persistono|ancora\s+presente)\s+rispetto|"
    r"evoluzione\s+rispetto|andamento\s+rispetto|"
    r"beneficio\s+(?:riferito|dal\s+trattamento)|effetto\s+del\s+trattamento|"
    r"dopo\s+(?:la\s+)?(?:seduta|visita)\s+precedente|"
    r"stesso\s+(?:motivo|problema|disturbo|filone)|"
    r"prosecuzione\s+del\s+(?:trattamento|percorso|quadro)|"
    r"continua\s+(?:il\s+)?(?:trattamento|percorso)|"
    r"tornat[oa]\s+per\s+(?:il\s+)?(?:controllo|follow|stesso)|"
    r"rientr[oa]\s+per\s+(?:il\s+)?(?:controllo|follow|stesso)"
    r")\b"
)
_RX_MANUTENZIONE = re.compile(
    r"(?i)\b("
    r"manutenzione|mantenimento(?:\s+dei\s+risultati|\s+del\s+beneficio)?|"
    r"controllo\s+periodic\w*|controllo\s+programmat\w*|controllo\s+di\s+routine|"
    r"seduta\s+di\s+(?:mantenimento|verifica|controllo\s+periodic\w*)|"
    r"visita\s+di\s+controllo(?:\s+programmat\w*)?|"
    r"appuntamento\s+di\s+controllo|"
    r"preventiv\w*|prevenire\s+(?:recidiv\w*|il\s+peggioramento)|"
    r"check[\s-]?up|"
    r"come\s+(?:sta|stai|va)\s+(?:in\s+generale|con\s+il\s+trattamento|dopo\s+il\s+percorso)|"
    r"verifica\s+periodic\w*|"
    r"richiamo\s+(?:programmato|periodico)|"
    r"seduta\s+programmata(?:\s+di\s+controllo)?|"
    r"mantenere\s+(?:i\s+)?(?:risultati|benefici)|"
    r"tutto\s+(?:ok|bene)\s*(?:\?|\.|,|$)|"
    r"revisione\s+periodic\w*"
    r")\b"
)
_RX_NUOVA_RICHIESTA = re.compile(
    r"(?i)\b("
    r"nuov[oa]\s+(?:dolore|fastidio|disturbo|motivo|sintom\w*|problema|comparsa|episodio|"
    r"richiesta|valutazione|consultazione|localizzazione|zona|area)|"
    r"nuov[oi]\s+(?:sintom\w*|disturb\w*|fastid\w*)|"
    r"viene\s+(?:per|oggi\s+per|in\s+consultazione\s+per)|"
    r"si\s+presenta\s+per|"
    r"prima\s+volta\s+che\s+(?:nota|riferisce|sent[eo]|accusa|ha)|"
    r"non\s+(?:c['\u2019]?era|l['\u2019]?avevo|l['\u2019]?ho\s+mai)|"
    r"mai\s+(?:sentito|avuto|riferito)\s+(?:prima|in\s+precedenza)|"
    r"nuova\s+(?:richiesta|valutazione|consultazione|sintomatologia)|"
    r"inoltre\s+(?:oggi|ora|adesso)\s+(?:riferisce|presenta|segnala|accusa)|"
    r"(?:oggi|ora|adesso)\s+(?:riferisce\s+anche|compare\s+anche|emerge\s+anche)|"
    r"accusa\s+(?:da\s+poc[oi]|recentemente|da\s+(?:circa\s+)?(?:qualche\s+)?(?:giorn|settiman)\w*)|"
    r"insort[oa]\s+di\s+recente|insorgenza\s+recente|comparsa\s+recente|"
    r"compars[oa]\s+(?:di\s+recente|da\s+poc[oi])|"
    r"emers[oa]\s+(?:di\s+recente|oggi|un\s+nuov)|"
    r"si\s+[eè]\s+aggiunt[oa]|compare\s+un\s+nuov|manifesta\s+un\s+nuov|"
    r"disturb[oi]\s+distint[oi]|sintom[oi]\s+distint[oi]|"
    r"divers[oa]\s+(?:da\s+quell[oa]|rispetto\s+(?:al|alla)\s+(?:problema|disturbo|dolore)\s+(?:di\s+)?prima)|"
    r"alt(?:ra|ro)\s+(?:zona|distretto|area|localizzazione|disturbo|sintomo)|"
    r"second[oa]\s+disturb[oi]|altro\s+disturb[oi]|"
    r"nuova\s+area|nuova\s+zona|nuovo\s+distretto|"
    r"parestes\w*\s+(?:nuov\w*|compars\w*|emers\w*)|"
    r"formicol\w*\s+(?:nuov\w*|compars\w*)|"
    r"brucior\w*\s+(?:nuov\w*|compars\w*|emers\w*)"
    r")\b"
)


class TipoSedutaPercorso(str, Enum):
    INQUADRAMENTO = "inquadramento"
    FOLLOW_UP_STESSO_MOTIVO = "follow_up_stesso_motivo"
    MANUTENZIONE_PREVENTIVA = "manutenzione_preventiva"
    RIATTIVAZIONE_DA_MANUTENZIONE = "riattivazione_da_manutenzione"
    NUOVA_VALUTAZIONE = "nuova_valutazione"


class NaturaPresentazioneSeduta(str, Enum):
    """Natura clinica della seduta corrente rispetto al percorso."""

    CONTINUITA_TRATTAMENTO = "continuita_trattamento"
    NUOVO_SINTOMO = "nuovo_sintomo"
    MISTA = "mista"


def tipi_riapertura_piano() -> frozenset:
    """Nuovo piano terapeutico su paziente già noto (con memoria di percorso)."""
    return frozenset(
        {
            TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE,
            TipoSedutaPercorso.NUOVA_VALUTAZIONE,
        }
    )


def richiede_memoria_percorso(tipo: TipoSedutaPercorso) -> bool:
    """
    Baseline anamnestica + sintesi del percorso in studio obbligatorie.

    Solo l'inquadramento di vero primo accesso può partire senza storia in studio.
    """
    return tipo != TipoSedutaPercorso.INQUADRAMENTO


def e_primo_accesso_senza_storia(tipo: TipoSedutaPercorso) -> bool:
    return tipo == TipoSedutaPercorso.INQUADRAMENTO


def tipo_seduta_precedente_da_step1(
    step1_parsed: Optional[Dict[str, Any]],
) -> Optional[TipoSedutaPercorso]:
    if not isinstance(step1_parsed, dict):
        return None
    for key in (
        "_tipo_seduta_precedente",
        "_profilo_tipo_precedente",
        "_tipo_seduta_percorso_precedente",
    ):
        raw = step1_parsed.get(key)
        if raw in {e.value for e in TipoSedutaPercorso}:
            return TipoSedutaPercorso(str(raw))
    if step1_parsed.get("_era_in_manutenzione") in (True, 1, "1", "true", "True"):
        return TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA
    return None


def _scegli_riapertura_piano(
    *,
    step1_parsed: Optional[Dict[str, Any]],
    tipo_precedente: Optional[TipoSedutaPercorso] = None,
) -> TipoSedutaPercorso:
    """Manutenzione → riattivazione; altrimenti nuovo motivo con storia (anche dopo anni)."""
    prev = tipo_precedente or tipo_seduta_precedente_da_step1(step1_parsed)
    if prev == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA:
        return TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE
    return TipoSedutaPercorso.NUOVA_VALUTAZIONE


def _blob_motivo_baseline(
    motivo_baseline: Optional[List[str]],
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    parts: List[str] = []
    for raw in motivo_baseline or []:
        s = str(raw or "").strip()
        if s:
            parts.append(s)
    if not parts and isinstance(step1_parsed, dict):
        for raw in step1_parsed.get("_motivo_baseline_percorso") or []:
            s = str(raw or "").strip()
            if s:
                parts.append(s)
    return " ".join(parts).lower()


def _pool_citazioni_paziente_oggi(estr: Optional[Dict[str, Any]]) -> str:
    """Voce paziente odierna (att/evo/storia), esclusi invariati inferiti dal modello."""
    if not isinstance(estr, dict):
        return ""
    chunks: List[str] = []
    for key in (
        "evoluzione_rispetto_seduta_precedente",
        "sintomi_attuali",
        "storia_recente_problema_attuale",
    ):
        for raw in estr.get(key) or []:
            s = str(raw or "").strip()
            if s:
                chunks.append(s)
    return " ".join(chunks).lower()


def baseline_quadro_citato_oggi(
    estr: Optional[Dict[str, Any]],
    *,
    motivo_baseline: Optional[List[str]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    S-EVOL-06 / S-PERCORSO-09: filone baseline citato esplicitamente nel colloquio odierno.

    ``sintomi_invariati_rispetto_baseline`` da solo non basta: può essere compilato
    senza che il paziente abbia ripetuto il filone (→ non va in S).
    """
    if not isinstance(estr, dict):
        return False
    evo = [
        str(x).strip()
        for x in (estr.get("evoluzione_rispetto_seduta_precedente") or [])
        if str(x).strip()
    ]
    if evo:
        return True
    base_blob = _blob_motivo_baseline(motivo_baseline, step1_parsed)
    if not base_blob.strip():
        return False
    pool = _pool_citazioni_paziente_oggi(estr)
    if not pool.strip():
        return False
    dist_base = {m.group().lower() for m in _RX_DISTRETTO_FILO.finditer(base_blob)}
    dist_oggi = {m.group().lower() for m in _RX_DISTRETTO_FILO.finditer(pool)}
    return bool(dist_base & dist_oggi)


def invariati_esplicitamente_citati_oggi(
    inv: List[str],
    estr: Optional[Dict[str, Any]],
    *,
    motivo_baseline: Optional[List[str]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Sottoinsieme di invariati il cui distretto compare nel racconto odierno."""
    if not inv or not isinstance(estr, dict):
        return []
    pool = _pool_citazioni_paziente_oggi(estr)
    if not pool.strip():
        return []
    base_blob = _blob_motivo_baseline(motivo_baseline, step1_parsed)
    dist_pool = {m.group().lower() for m in _RX_DISTRETTO_FILO.finditer(pool)}
    out: List[str] = []
    seen: set[str] = set()
    for raw in inv:
        line = str(raw or "").strip()
        if not line:
            continue
        dist_line = {m.group().lower() for m in _RX_DISTRETTO_FILO.finditer(line)}
        if not dist_line or not (dist_line & dist_pool):
            continue
        if base_blob and not (
            dist_line & {m.group().lower() for m in _RX_DISTRETTO_FILO.finditer(base_blob)}
        ):
            continue
        k = line.lower()[:120]
        if k in seen:
            continue
        seen.add(k)
        out.append(line)
    return out


def natura_presentazione_effettiva(
    *,
    natura: NaturaPresentazioneSeduta,
    tipo: TipoSedutaPercorso,
    estr: Optional[Dict[str, Any]],
    motivo_baseline: Optional[List[str]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> NaturaPresentazioneSeduta:
    """Quadro noto non citato oggi → trattare come solo novità riferite."""
    if tipo == TipoSedutaPercorso.INQUADRAMENTO:
        return NaturaPresentazioneSeduta.NUOVO_SINTOMO
    att = [
        str(x).strip()
        for x in ((estr or {}).get("sintomi_attuali") or [])
        if str(x).strip()
    ]
    if not baseline_quadro_citato_oggi(
        estr, motivo_baseline=motivo_baseline, step1_parsed=step1_parsed
    ):
        return NaturaPresentazioneSeduta.NUOVO_SINTOMO if att else natura
    base_blob = _blob_motivo_baseline(motivo_baseline, step1_parsed)
    pool = _pool_citazioni_paziente_oggi(estr)
    dist_base = {m.group().lower() for m in _RX_DISTRETTO_FILO.finditer(base_blob)}
    dist_oggi = {m.group().lower() for m in _RX_DISTRETTO_FILO.finditer(pool)}
    if att and dist_oggi - dist_base:
        return NaturaPresentazioneSeduta.MISTA
    return natura


def parse_data_colloquio_date(raw: Any) -> Optional[date]:
    """Normalizza ``data_colloquio`` (ISO, datetime DB, DD/MM/YYYY display)."""
    if raw is None or raw == "":
        return None
    try:
        from core.clinical_analysis_pipeline.session import parse_data_colloquio

        dt = parse_data_colloquio(raw)
        if dt is not None:
            return dt.date()
    except Exception:
        pass
    s = str(raw).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            from datetime import datetime

            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def calcola_giorni_tra_date(data_corrente: Any, data_precedente: Any) -> Optional[int]:
    d1 = parse_data_colloquio_date(data_corrente)
    d0 = parse_data_colloquio_date(data_precedente)
    if d1 is None or d0 is None:
        return None
    giorni = (d1 - d0).days
    return giorni if giorni >= 0 else None


def calcola_giorni_da_seduta_precedente(
    *,
    data_corrente: Any = None,
    data_precedente: Any = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    baseline_step1: Optional[Dict[str, Any]] = None,
) -> Optional[int]:
    """
    Giorni tra colloquio corrente e seduta precedente (``data_colloquio``).
    Usa ISO in baseline (``_data_colloquio_precedente_iso``) se disponibile.
    """
    if data_precedente is None and isinstance(baseline_step1, dict):
        data_precedente = (
            baseline_step1.get("_data_colloquio_precedente_iso")
            or baseline_step1.get("_data_colloquio_precedente")
        )
    if data_corrente is None and db is not None and colloquio_id is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT data_colloquio FROM colloqui WHERE id = ? LIMIT 1",
                    (colloquio_id,),
                )
                row = cur.fetchone()
            if row and row[0] is not None:
                data_corrente = row[0]
        except Exception:
            pass
    if data_precedente is None and db is not None and paziente_id and colloquio_id is not None:
        try:
            from core.step1_evolutivo import load_previous_colloquio_ref

            _, _, iso_prev = load_previous_colloquio_ref(db, str(paziente_id), colloquio_id)
            if iso_prev:
                data_precedente = iso_prev
        except Exception:
            pass
    return calcola_giorni_tra_date(data_corrente, data_precedente)


def _distretti_clinici_in_blob(blob: str) -> set[str]:
    return {m.group().lower() for m in _RX_DISTRETTO_FILO.finditer(blob or "")}


def ha_nuovo_distretto_rispetto_baseline(
    testo_colloquio: str = "",
    *,
    motivo_baseline: Optional[List[str]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> bool:
    """Distretto citato oggi non presente nel motivo baseline → nuova problematica plausibile."""
    base_blob = _blob_motivo_baseline(motivo_baseline, None)
    base_dist = _distretti_clinici_in_blob(base_blob)
    if not base_dist:
        return False
    pool = str(testo_colloquio or "")
    if isinstance(step1_parsed, dict):
        estr = step1_parsed.get("estratto_strutturato")
        if isinstance(estr, dict):
            for x in estr.get("sintomi_attuali") or []:
                pool += " " + str(x)
    oggi_dist = _distretti_clinici_in_blob(pool)
    return bool(oggi_dist - base_dist)


def classifica_tipo_da_intervallo_temporale(
    giorni: int,
    *,
    testo_colloquio: str = "",
    motivo_baseline: Optional[List[str]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> TipoSedutaPercorso:
    """
    Euristica temporale quando il testo non ha segnali espliciti.

    ≤ 4 settimane → follow-up; 1–3 mesi → follow-up o manutenzione;
    oltre 3 mesi → manutenzione o riapertura piano se distretto nuovo;
    oltre ~6 mesi con nuovo distretto → rientro/riattivazione con memoria.
    """
    nuovo_dist = ha_nuovo_distretto_rispetto_baseline(
        testo_colloquio,
        motivo_baseline=motivo_baseline,
        step1_parsed=step1_parsed,
    )
    if giorni <= INTERVALLO_FOLLOW_UP_GIORNI:
        return TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO
    if giorni <= INTERVALLO_MANUTENZIONE_GIORNI:
        if nuovo_dist:
            return _scegli_riapertura_piano(step1_parsed=step1_parsed)
        if giorni <= SOGLIA_FOLLOW_UP_MESE_GIORNI:
            return TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO
        return TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA
    if nuovo_dist:
        return _scegli_riapertura_piano(step1_parsed=step1_parsed)
    # Gap lungo senza nuovo distretto: se proveniva da manutenzione resta manutenzione;
    # altrimenti rientro soft → manutenzione di controllo (non inquadramento).
    prev = tipo_seduta_precedente_da_step1(step1_parsed)
    if prev == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA:
        return TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA
    if giorni >= INTERVALLO_RIENTRO_LUNGO_GIORNI:
        # Rientro dopo lunga assenza sullo stesso filo: riparte piano con memoria
        return TipoSedutaPercorso.NUOVA_VALUTAZIONE
    return TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA


def annota_intervallo_seduta_su_step1(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    baseline_step1: Optional[Dict[str, Any]] = None,
) -> Optional[int]:
    """Calcola e annota giorni/data colloquio corrente su Step1 (LTR / tipo seduta)."""
    if not isinstance(step1_parsed, dict):
        return None
    giorni = calcola_giorni_da_seduta_precedente(
        data_corrente=step1_parsed.get("_data_colloquio_corrente"),
        baseline_step1=baseline_step1,
        db=db,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    )
    if giorni is not None:
        step1_parsed["_giorni_da_seduta_precedente"] = int(giorni)
    if db is not None and colloquio_id is not None and not step1_parsed.get("_data_colloquio_corrente"):
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT data_colloquio FROM colloqui WHERE id = ? LIMIT 1",
                    (colloquio_id,),
                )
                row = cur.fetchone()
            if row and row[0] is not None:
                parsed_d = parse_data_colloquio_date(row[0])
                if parsed_d is not None:
                    step1_parsed["_data_colloquio_corrente"] = parsed_d.isoformat()
        except Exception:
            pass
    return giorni


_DESCRIZIONE_S_PER_TIPO: Dict[TipoSedutaPercorso, str] = {
    TipoSedutaPercorso.INQUADRAMENTO: (
        "Motivo di consulto e sintomi attuali completi (cartella iniziale del percorso)."
    ),
    TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO: (
        "Racconto integrato sullo stesso filo: stato attuale del motivo noto + "
        "novità/cambiamenti riferiti oggi (es. «persiste…», «riferisce peggioramento…»). "
        "Una frase di aggancio al filo è ammessa in voce clinica, non template «iter di indagine»."
    ),
    TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA: (
        "Controllo/manutenzione: ciò che emerge oggi in S; baseline e motivazioni "
        "precedenti restano in storia_clinica (sezione Motivazioni percorso)."
    ),
    TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE: (
        "Riattivazione da manutenzione: aprire con il nuovo motivo di consultazione di oggi "
        "(non cornice da prima visita). Baseline anamnestica + sintesi del percorso già "
        "svolto in studio restano obbligatorie in storia_clinica."
    ),
    TipoSedutaPercorso.NUOVA_VALUTAZIONE: (
        "Nuovo motivo / rientro con storia (anche dopo anni, fuori manutenzione): "
        "il motivo di oggi apre S; memoria obbligatoria di baseline + percorso in studio "
        "in storia_clinica — non cartella da zero."
    ),
}


def classifica_tipo_seduta_percorso(
    testo_colloquio: str = "",
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    ha_sedute_precedenti: bool = False,
    motivo_baseline: Optional[List[str]] = None,
    giorni_da_seduta_precedente: Optional[int] = None,
) -> TipoSedutaPercorso:
    """
    Classifica il tipo di seduta per comporre S coerente col percorso clinico.

    Priorità: override esplicito → segnali testuali → intervallo temporale tra sedute
    (≤4 sett. follow-up; 1–3 mesi follow-up/manutenzione; >3 mesi manutenzione/nuova
    problematica) → default follow-up se esiste storia precedente.
    """
    def _annota(tipo: TipoSedutaPercorso, fonte: str, giorni: Optional[int] = None) -> TipoSedutaPercorso:
        if isinstance(step1_parsed, dict):
            step1_parsed["_tipo_seduta_fonte"] = fonte
            g = giorni if giorni is not None else giorni_da_seduta_precedente
            if g is not None:
                step1_parsed["_giorni_da_seduta_precedente"] = int(g)
        return tipo

    if isinstance(step1_parsed, dict):
        explicit = step1_parsed.get("_tipo_seduta_percorso")
        if explicit in {e.value for e in TipoSedutaPercorso}:
            return _annota(TipoSedutaPercorso(str(explicit)), "esplicito")
        if step1_parsed.get("_step1_modalita") != "evolutiva" and not ha_sedute_precedenti:
            return _annota(TipoSedutaPercorso.INQUADRAMENTO, "inquadramento")
        if giorni_da_seduta_precedente is None:
            raw_g = step1_parsed.get("_giorni_da_seduta_precedente")
            if raw_g is not None:
                try:
                    giorni_da_seduta_precedente = int(raw_g)
                except (TypeError, ValueError):
                    pass

    blob = str(testo_colloquio or "").strip()
    if not ha_sedute_precedenti and not blob:
        return _annota(TipoSedutaPercorso.INQUADRAMENTO, "inquadramento")
    if not ha_sedute_precedenti:
        return _annota(TipoSedutaPercorso.INQUADRAMENTO, "inquadramento")

    # Follow-up clinico prima della manutenzione generica (evita falsi positivi su «controllo»).
    if _RX_FOLLOW_UP_ESPLICITO.search(blob):
        return _annota(TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO, "testo")

    if _RX_MANUTENZIONE.search(blob):
        return _annota(TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA, "testo")

    if _RX_NUOVA_RICHIESTA.search(blob):
        # Conferma: distretto nuovo non in baseline (se disponibile)
        if motivo_baseline:
            base_blob = " ".join(motivo_baseline).lower()
            nuovi_dist = re.findall(
                r"(?i)\b(lomb\w*|cervic\w*|ginocch\w*|spalla\w*|anca\w*|cosci\w*|piede\w*|"
                r"cefale\w*|mandibol\w*|meralgia\w*|polpacc\w*|tallone\w*|schiena\w*)\w*",
                blob,
            )
            if any(d.lower() not in base_blob for d in nuovi_dist):
                return _annota(
                    _scegli_riapertura_piano(step1_parsed=step1_parsed),
                    "testo",
                )
        return _annota(
            _scegli_riapertura_piano(step1_parsed=step1_parsed),
            "testo",
        )

    if giorni_da_seduta_precedente is not None:
        tipo_tempo = classifica_tipo_da_intervallo_temporale(
            int(giorni_da_seduta_precedente),
            testo_colloquio=blob,
            motivo_baseline=motivo_baseline,
            step1_parsed=step1_parsed,
        )
        return _annota(tipo_tempo, "tempo", int(giorni_da_seduta_precedente))

    # Seduta successiva senza segnali forti → follow-up stesso percorso (default clinico)
    return _annota(TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO, "default")


def classifica_natura_presentazione(
    testo_colloquio: str = "",
    *,
    tipo: TipoSedutaPercorso,
    step1_parsed: Optional[Dict[str, Any]] = None,
    motivo_baseline: Optional[List[str]] = None,
) -> NaturaPresentazioneSeduta:
    """
    Distingue se la seduta è trattamento/controllo del quadro noto, nuovo sintomo, o entrambi.
    """
    if tipo == TipoSedutaPercorso.INQUADRAMENTO:
        return NaturaPresentazioneSeduta.NUOVO_SINTOMO
    if tipo in tipi_riapertura_piano():
        # Riapertura piano = nuovo motivo di consultazione (con memoria)
        return NaturaPresentazioneSeduta.NUOVO_SINTOMO

    att: List[str] = []
    inv: List[str] = []
    if isinstance(step1_parsed, dict):
        estr = step1_parsed.get("estratto_strutturato")
        if isinstance(estr, dict):
            att = [str(x).strip() for x in (estr.get("sintomi_attuali") or []) if str(x).strip()]
            inv = [
                str(x).strip()
                for x in (estr.get("sintomi_invariati_rispetto_baseline") or [])
                if str(x).strip()
            ]

    blob = str(testo_colloquio or "").strip()
    estr = None
    if isinstance(step1_parsed, dict):
        estr = step1_parsed.get("estratto_strutturato")
    segnale_nuovo = bool(_RX_NUOVA_RICHIESTA.search(blob)) or bool(att)
    segnale_continuita = baseline_quadro_citato_oggi(
        estr if isinstance(estr, dict) else None,
        motivo_baseline=motivo_baseline,
        step1_parsed=step1_parsed,
    )

    if tipo == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA:
        # Problemi di oggi in manutenzione = episodi (UI: episodio_isolato), non nuovo piano
        # automatico. Se coesistono filone noto + novità → mista.
        if segnale_nuovo and segnale_continuita:
            return NaturaPresentazioneSeduta.MISTA
        if segnale_nuovo:
            return NaturaPresentazioneSeduta.NUOVO_SINTOMO
        return NaturaPresentazioneSeduta.CONTINUITA_TRATTAMENTO

    if segnale_nuovo and segnale_continuita:
        if motivo_baseline and att:
            base_blob = " ".join(motivo_baseline).lower()
            for line in att:
                dist = re.findall(
                    r"(?i)\b(lombare|cervical|ginocch|spalla|anca|cosci|piede|cefalea|mandibol)\w*",
                    line,
                )
                if any(d.lower() not in base_blob for d in dist):
                    return NaturaPresentazioneSeduta.MISTA
        if _RX_NUOVA_RICHIESTA.search(blob):
            return NaturaPresentazioneSeduta.MISTA
        return NaturaPresentazioneSeduta.CONTINUITA_TRATTAMENTO

    if segnale_nuovo:
        return NaturaPresentazioneSeduta.NUOVO_SINTOMO
    return NaturaPresentazioneSeduta.CONTINUITA_TRATTAMENTO


def _sintetizza_prima_riga(lines: List[str], *, max_len: int = 120) -> str:
    for raw in lines or []:
        s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" ,;.")
        if len(s) >= 8:
            return s[:max_len] + ("…" if len(s) > max_len else "")
    return ""


def _nota_seduta_corrente(
    natura: NaturaPresentazioneSeduta,
    tipo: TipoSedutaPercorso,
) -> str:
    if tipo == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA:
        return "Seduta corrente: controllo/manutenzione preventiva nel percorso."
    if tipo == TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE:
        return (
            "Seduta corrente: riattivazione del piano terapeutico da manutenzione "
            "(nuovo motivo di consultazione su paziente già in percorso)."
        )
    if tipo == TipoSedutaPercorso.NUOVA_VALUTAZIONE:
        return (
            "Seduta corrente: nuovo motivo di consultazione / rientro con storia "
            "(baseline e percorso precedente in memoria)."
        )
    if natura == NaturaPresentazioneSeduta.NUOVO_SINTOMO:
        return "Seduta corrente: manifestazione di un nuovo disturbo/sintomo."
    if natura == NaturaPresentazioneSeduta.MISTA:
        return (
            "Seduta corrente: prosecuzione del trattamento del quadro noto "
            "e comparsa di un nuovo disturbo."
        )
    return "Seduta corrente: prosecuzione del trattamento/controllo del quadro noto."


def frame_natura_seduta_in_s(
    *,
    natura: NaturaPresentazioneSeduta,
    tipo: TipoSedutaPercorso,
    motivo_baseline: Optional[List[str]] = None,
    sintomi_attuali: Optional[List[str]] = None,
) -> str:
    """Frase iniziale in S che esplicita trattamento vs nuovo sintomo (voce clinica)."""
    filo = _sintetizza_prima_riga(motivo_baseline or [])
    nuovo = _sintetizza_prima_riga(sintomi_attuali or [])

    if tipo == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA:
        if filo:
            return f"Nel percorso di controllo periodico sul filo {filo},"
        return "In seduta di controllo/manutenzione,"

    if tipo == TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE:
        if nuovo:
            return (
                f"Riattivazione del percorso da manutenzione per un nuovo motivo di "
                f"consultazione: {nuovo.rstrip('.')}."
            )
        return (
            "Riattivazione del percorso da manutenzione per un nuovo motivo di consultazione."
        )

    if tipo == TipoSedutaPercorso.NUOVA_VALUTAZIONE:
        if nuovo:
            return (
                f"Tornato in valutazione con un nuovo motivo di consultazione "
                f"(storia clinica già nota): {nuovo.rstrip('.')}."
            )
        return (
            "Tornato in valutazione con un nuovo motivo di consultazione; "
            "la storia clinica precedente resta in memoria."
        )

    if natura == NaturaPresentazioneSeduta.NUOVO_SINTOMO:
        if nuovo:
            return f"Compare oggi un nuovo disturbo: {nuovo.rstrip('.')}."
        return "Compare oggi un nuovo disturbo riferito dal paziente."

    if natura == NaturaPresentazioneSeduta.MISTA:
        return "Seduta con prosecuzione del quadro noto e comparsa di un nuovo disturbo."

    if filo:
        return "Seduta di prosecuzione del trattamento del quadro noto."
    return ""


def aggancio_natura_seduta_in_s(
    descrizione_sintomi: str,
    step1_parsed: Optional[Dict[str, Any]],
    *,
    motivo_baseline: Optional[List[str]] = None,
) -> str:
    """
    S-EVOL-08: in seduta evolutiva S contiene solo il motivo odierno; niente aggancio al passato.
    """
    return str(descrizione_sintomi or "").strip()


def _lines_from_section_body(body: str) -> List[str]:
    out: List[str] = []
    for ln in str(body or "").replace("\r\n", "\n").split("\n"):
        s = ln.strip().lstrip("-•* ").strip()
        if not s or s.lower().startswith("seduta corrente:"):
            continue
        out.append(s)
    return out


def estrai_motivazioni_da_storia(storia: str) -> List[str]:
    try:
        from core.soap_output_polish import split_markdown_h3_sections

        for title, body in split_markdown_h3_sections(storia or ""):
            tl = title.lower()
            if "motivazioni" in tl and "percorso" in tl:
                return _lines_from_section_body(body)
    except Exception:
        pass
    return []


def rimuovi_sezione_motivazioni(storia: str) -> str:
    raw = (storia or "").strip()
    if not raw:
        # Evita stub «###» da split_markdown_h3_sections("") → [("", "")].
        return ""
    try:
        from core.soap_output_polish import split_markdown_h3_sections

        parts: List[str] = []
        for title, body in split_markdown_h3_sections(raw):
            tl = (title or "").lower()
            if "motivazioni" in tl and "percorso" in tl:
                continue
            title_s = (title or "").strip()
            body_s = (body or "").strip()
            if not title_s and not body_s:
                continue
            if not title_s:
                parts.append(body_s)
                continue
            block = (
                f"### {title_s}\n{body_s}".strip() if body_s else f"### {title_s}"
            )
            parts.append(block)
        return "\n\n".join(p for p in parts if p.strip())
    except Exception:
        return re.sub(
            rf"(?is)###\s+{re.escape(STORIA_SECTION_MOTIVAZIONI)}.*?(?=###|\Z)",
            "",
            storia or "",
        ).strip()


def compone_archivio_motivi_seduta(
    prev_bullets: List[str],
    *,
    motivo_seduta_precedente: str = "",
    periodo_seduta_precedente: str = "",
) -> List[str]:
    """
    Archivio anamnesi storica: un motivo per seduta con periodo, senza re-inventario baseline.
    """
    seen: set[str] = set()
    out: List[str] = []

    def add(line: str) -> None:
        s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" ,;.")
        if len(s) < 12:
            return
        k = s.lower()[:120]
        if k in seen:
            return
        if s.lower().startswith("seduta corrente:"):
            return
        seen.add(k)
        out.append(s)

    for m in prev_bullets or []:
        add(m)

    motivo = re.sub(r"\s+", " ", str(motivo_seduta_precedente or "").strip())
    if motivo:
        try:
            from core.soap_subjective_evolutiva import pulisci_sintomi_senza_aggancio

            motivo = pulisci_sintomi_senza_aggancio(motivo)
        except Exception:
            pass
    if motivo:
        periodo = str(periodo_seduta_precedente or "").strip() or "precedente"
        add(f"Seduta {periodo}: {motivo}")
    return out[:16]


def compone_bullet_motivazioni_percorso(
    prev_motivazioni: List[str],
    baseline_motivi: List[str],
    nuovi_da_estratto: List[str],
    *,
    natura: NaturaPresentazioneSeduta,
    tipo: TipoSedutaPercorso,
) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []

    def add(line: str) -> None:
        s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" ,;.")
        if len(s) < 6:
            return
        k = s.lower()[:100]
        if k in seen:
            return
        seen.add(k)
        out.append(s)

    add(_nota_seduta_corrente(natura, tipo))
    for m in prev_motivazioni:
        if not m.lower().startswith("seduta corrente"):
            add(m)
    for m in baseline_motivi:
        add(m)
    if natura in (NaturaPresentazioneSeduta.NUOVO_SINTOMO, NaturaPresentazioneSeduta.MISTA):
        for m in nuovi_da_estratto:
            label = m if re.search(r"(?i)\bnuov", m) else f"Nuova motivazione: {m}"
            add(label)
    return out[:14]


def sezione_storia_motivazioni_percorso(bullets: List[str]) -> str:
    if not bullets:
        return ""
    body = "\n".join(f"- {b}" for b in bullets)
    return f"### {STORIA_SECTION_MOTIVAZIONI}\n{body}"


def inserisci_sezione_motivazioni(storia: str, section: str) -> str:
    """Archivio motivi sedute precedenti — sempre in coda (S-STORIA-01)."""
    s = rimuovi_sezione_motivazioni(storia or "").strip()
    sec = (section or "").strip()
    if not sec:
        return s
    return f"{s}\n\n{sec}".strip() if s else sec


def archivio_motivo_da_soap_precedente(previous_soap: Optional[Dict[str, Any]]) -> str:
    """Motivo di consulto della seduta precedente (descrizione_sintomi SOAP N-1)."""
    if not isinstance(previous_soap, dict):
        return ""
    sub = previous_soap.get("subjective") or {}
    if isinstance(sub, dict):
        return str(sub.get("descrizione_sintomi") or "").strip()
    return ""


def integra_motivazioni_percorso_in_storia(
    storia: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    prev_storia: Optional[str] = None,
    motivo_baseline: Optional[List[str]] = None,
    motivo_seduta_precedente: str = "",
    periodo_seduta_precedente: str = "",
) -> str:
    """Archivia motivi di consulto per seduta in coda alla storia (S-EVOL-08 / S-PERCORSO-08)."""
    if not isinstance(step1_parsed, dict):
        return storia or ""
    try:
        from core.step1_longitudinale import is_seduta_evolutiva

        if not is_seduta_evolutiva(step1_parsed):
            return storia or ""
    except Exception:
        return storia or ""

    if not motivo_seduta_precedente:
        motivo_seduta_precedente = str(
            step1_parsed.get("_motivo_seduta_precedente_archivio") or ""
        ).strip()
    if not periodo_seduta_precedente:
        periodo_seduta_precedente = str(
            step1_parsed.get("_periodo_seduta_precedente") or ""
        ).strip()

    try:
        from core.storia_clinica_baseline import (
            _dedupe_lines,
            _linea_e_archivio_motivo,
            _parse_sezioni_storia,
            compone_storia_clinica_structured,
        )

        parsed = _parse_sezioni_storia(storia or "")
        prev_m = estrai_motivazioni_da_storia(prev_storia or storia or "")
        bullets = compone_archivio_motivi_seduta(
            prev_m,
            motivo_seduta_precedente=motivo_seduta_precedente,
            periodo_seduta_precedente=periodo_seduta_precedente,
        )
        motivazioni = _dedupe_lines(list(parsed.get("motivazioni") or []) + bullets, max_items=16)
        if not motivazioni and not parsed.get("anamnesi_remota"):
            return storia or ""
        return compone_storia_clinica_structured(
            anamnesi_remota=parsed.get("anamnesi_remota") or [],
            comorbidita=parsed.get("comorbidita") or [],
            esami=[x for x in (parsed.get("esami") or []) if not _linea_e_archivio_motivo(x)],
            motivazioni=motivazioni,
        )
    except Exception:
        prev_m = estrai_motivazioni_da_storia(prev_storia or storia or "")
        bullets = compone_archivio_motivi_seduta(
            prev_m,
            motivo_seduta_precedente=motivo_seduta_precedente,
            periodo_seduta_precedente=periodo_seduta_precedente,
        )
        section = sezione_storia_motivazioni_percorso(bullets)
        if not section.strip():
            return storia or ""
        return inserisci_sezione_motivazioni(storia or "", section)


def regole_s_per_tipo(tipo: TipoSedutaPercorso) -> str:
    return _DESCRIZIONE_S_PER_TIPO.get(tipo, _DESCRIZIONE_S_PER_TIPO[TipoSedutaPercorso.INQUADRAMENTO])


def prompt_blocco_percorso_clinico_s(
    tipo: TipoSedutaPercorso,
    *,
    motivo_baseline: Optional[List[str]] = None,
) -> str:
    """Blocco prompt Step 1 / Step 2 per ``descrizione_sintomi`` come report di percorso."""
    base = regole_s_per_tipo(tipo)
    lines = [
        f"TIPO SEDUTA (percorso clinico): **{tipo.value}**",
        f"Sezione S — Sintomi riferiti: {base}",
        "",
        "Regole S-PERCORSO (sempre):",
        "- Prosa in voce paziente; vietati template «Riguardo alle condizioni… iter di indagine».",
        "- **Baseline e motivazioni precedenti** → sempre in storia_clinica "
        f"(«{STORIA_SECTION_MOTIVAZIONI}»), aggiornate a ogni seduta.",
        "- **Natura seduta** (trattamento quadro noto vs nuovo sintomo vs mista) → "
        "in nota «Seduta corrente» nella sezione Motivazioni (non in S).",
        "- **Storia vs andamento (S-SEP-01):** ``storia_clinica`` = solo fatti storici/remoti, "
        "comorbidità, esami, archivio motivi per seduta; **vietato** delta/andamento "
        "(persistenza post-trattamento, miglioramento/peggioramento vs seduta precedente) → Assessment.",
        "- Evoluzione (delta seduta) → Assessment (trend_evolutivo, problemi_clinici), "
        "non in storia_clinica.",
        "- Filoni e continuità strutturata → Assessment (problemi_clinici, stato_evolutivo).",
    ]
    natura_hint = ""
    if tipo != TipoSedutaPercorso.INQUADRAMENTO:
        natura_hint = (
            "Classifica anche la natura: continuita_trattamento | nuovo_sintomo | mista "
            "(campo `_natura_presentazione_seduta` nel JSON Step 1)."
        )
        lines.append(f"- {natura_hint}")
    if tipo == TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO and motivo_baseline:
        ref = "; ".join(motivo_baseline[:3])
        lines.append(
            f"- Filo in corso (baseline): {ref}. "
            "In S: come lo descrive oggi + eventuali cambiamenti, non copia integrale della prima visita."
        )
    elif tipo == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA:
        lines.append(
            "- S: solo ciò che emerge oggi; baseline/motivazioni in storia_clinica (Motivazioni percorso)."
        )
    elif tipo in tipi_riapertura_piano():
        lines.append(
            "- NON è una prima visita: vietata la cornice da primo accesso. "
            "S apre col nuovo motivo di consultazione di oggi."
        )
        lines.append(
            "- Memoria obbligatoria in storia_clinica: (1) anamnesi baseline consolidata; "
            "(2) sintesi del percorso dallo inizio della presa in carico "
            f"(archivio «{STORIA_SECTION_MOTIVAZIONI}»)."
        )
        if tipo == TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE:
            lines.append(
                "- Contesto: provenienza da manutenzione → riapertura di un ciclo di cura."
            )
        else:
            lines.append(
                "- Contesto: nuovo motivo o rientro dopo assenza (anche anni), "
                "anche fuori manutenzione; la storia in studio resta."
            )
    return "\n".join(lines)


def annota_step1_natura_seduta(
    step1_parsed: Dict[str, Any],
    natura: NaturaPresentazioneSeduta,
) -> None:
    if isinstance(step1_parsed, dict):
        step1_parsed["_natura_presentazione_seduta"] = natura.value


def natura_presentazione_da_step1(
    step1_parsed: Optional[Dict[str, Any]],
) -> Optional[NaturaPresentazioneSeduta]:
    if not isinstance(step1_parsed, dict):
        return None
    raw = step1_parsed.get("_natura_presentazione_seduta")
    if raw in {e.value for e in NaturaPresentazioneSeduta}:
        return NaturaPresentazioneSeduta(str(raw))
    return None


def annota_step1_tipo_seduta(
    step1_parsed: Dict[str, Any],
    tipo: TipoSedutaPercorso,
) -> None:
    if isinstance(step1_parsed, dict):
        step1_parsed["_tipo_seduta_percorso"] = tipo.value
        if tipo != TipoSedutaPercorso.INQUADRAMENTO:
            step1_parsed.setdefault("_step1_modalita", "evolutiva")


def tipo_seduta_da_step1(
    step1_parsed: Optional[Dict[str, Any]],
) -> Optional[TipoSedutaPercorso]:
    if not isinstance(step1_parsed, dict):
        return None
    raw = step1_parsed.get("_tipo_seduta_percorso")
    if raw in {e.value for e in TipoSedutaPercorso}:
        return TipoSedutaPercorso(str(raw))
    return None


def estrai_motivo_baseline_da_step1(
    baseline_step1: Optional[Dict[str, Any]],
) -> List[str]:
    if not isinstance(baseline_step1, dict):
        return []
    out: List[str] = []
    estr = baseline_step1.get("estratto_strutturato")
    if isinstance(estr, dict):
        for key in ("sintomi_attuali", "sintomi_invariati_rispetto_baseline"):
            for x in estr.get(key) or []:
                s = str(x or "").strip()
                if s and s not in out:
                    out.append(s[:160])
    return out[:6]
