# -*- coding: utf-8 -*-
"""Gap grezzo / Step1 visibili in UI (Smart, Clinica, API) — non solo log."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Tuple

# Soglia audit corpus (~500 char): sotto questa il grezzo non è utilizzabile.
GREZZO_MIN_USABILE_CHARS = 500


def _avviso(
    *,
    codice: str,
    livello: str,
    titolo: str,
    messaggio: str,
    azione: str = "",
    blocca_analisi: bool = False,
) -> Dict[str, Any]:
    return {
        "codice": codice,
        "livello": livello,
        "titolo": titolo,
        "messaggio": messaggio,
        "azione": azione,
        "blocca_analisi": bool(blocca_analisi),
    }


def _hash_grezzo_proxy(testo: str) -> str:
    norm = (testo or "").strip().replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def diagnostica_step1_colloquio(
    colloquio: Optional[Dict[str, Any]],
    *,
    grezzo_len: int = 0,
    grezzo_ok: bool = False,
) -> Dict[str, Any]:
    """Valuta Step1 persistito / bozza organizzata rispetto al grezzo."""
    empty = {
        "stato": "mancante",
        "ha_step1": False,
        "ha_estratto": False,
        "ha_pulito": False,
        "stale": False,
        # Nessun banner UI: Step1-before-SOAP off sul path browser.
        "titolo": "",
        "messaggio": "",
        "azione": "",
        "blocca_analisi": False,
    }
    if not colloquio or not isinstance(colloquio, dict):
        return dict(empty)

    from core.colloquio_canonical_repository import (
        carica_step1_clinical_extract_da_colloquio,
        ha_pulito_canonico,
        step1_estratto_riusabile,
    )
    from core.colloquio_archivio_testi import (
        ha_trascrizione_organizzata,
        testo_organizzato_bozza,
    )

    step1 = carica_step1_clinical_extract_da_colloquio(colloquio)
    pulito = (testo_organizzato_bozza(colloquio) or "").strip()
    ha_pul = bool(pulito and ha_trascrizione_organizzata(colloquio))
    ha_estratto = step1_estratto_riusabile(step1)
    ha_step1 = bool(ha_estratto or ha_pul or ha_pulito_canonico(colloquio))

    stale = False
    if ha_step1 and grezzo_ok and grezzo_len >= GREZZO_MIN_USABILE_CHARS:
        stored_hash = str(colloquio.get("step1_clinical_extract_hash") or "").strip()
        if stored_hash:
            try:
                from core.colloquio_canonical_repository import hash_step1_input

                # Proxy: hash canonico Step1 sul grezzo grezzo (cheap; può divergere da anon).
                if stored_hash != hash_step1_input(
                    str(colloquio.get("testo_colloquio_grezzo") or colloquio.get("testo_colloquio") or "")
                ):
                    stale = True
            except Exception:
                pass
        if not stale and isinstance(step1, dict):
            stored_g = str(step1.get("_testo_colloquio_grezzo") or "").strip()
            if stored_g and grezzo_len and abs(len(stored_g) - grezzo_len) > max(
                200, int(grezzo_len * 0.15)
            ):
                stale = True

    if not ha_step1:
        if not grezzo_ok:
            return {
                **empty,
                "messaggio": (
                    "Step 1 assente e manca anche un grezzo utilizzabile: "
                    "correggere la trascrizione prima dell'analisi."
                ),
            }
        return dict(empty)

    if stale:
        return {
            "stato": "stale",
            "ha_step1": True,
            "ha_estratto": ha_estratto,
            "ha_pulito": ha_pul,
            "stale": True,
            "titolo": "Step 1 potenzialmente non aggiornato",
            "messaggio": (
                "Il grezzo della seduta sembra cambiato rispetto all'ultimo Step 1 salvato. "
                "La SOAP potrebbe usare un inventario obsoleto se non rigeneri Step 1."
            ),
            "azione": "Elimina l'analisi precedente o svuota la bozza Step 1, poi rianalizza.",
            "blocca_analisi": False,
        }

    return {
        "stato": "ok",
        "ha_step1": True,
        "ha_estratto": ha_estratto,
        "ha_pulito": ha_pul,
        "stale": False,
        "titolo": "",
        "messaggio": "",
        "azione": "",
        "blocca_analisi": False,
    }


def diagnostica_readiness_colloquio(
    colloquio: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Stato unificato grezzo + Step1 per banner Smart/Clinica/API.

    Hard gate UI: solo grezzo assente/scaffolding/sotto soglia (~500 char).
    Step1 mancante/stale non è più avviso UI: sul path browser Step1-before-SOAP
    è off di policy; la diagnostica resta in ``step1`` per API/debug.
    """
    from core.colloquio_grezzo_diagnostica import diagnostica_grezzo_colloquio

    grezzo = diagnostica_grezzo_colloquio(colloquio)
    glen = int(grezzo.get("lunghezza_grezzo") or 0)
    grezzo_ok = bool(grezzo.get("ha_grezzo_asr")) and grezzo.get("stato") not in (
        "mancante",
        "solo_scaffolding",
    )

    # Rafforza soglia audit ~500 char (hard gate).
    if grezzo_ok and glen < GREZZO_MIN_USABILE_CHARS:
        grezzo = {
            **grezzo,
            "stato": "sotto_soglia",
            "blocca_analisi": True,
            "titolo": "Trascrizione grezza troppo breve",
            "messaggio": (
                f"Il testo grezzo ha solo {glen} caratteri (soglia minima "
                f"{GREZZO_MIN_USABILE_CHARS}): non è utilizzabile per l'analisi."
            ),
            "azione": (
                "Carica o incolla la trascrizione ASR completa della seduta, poi rianalizza."
            ),
        }
        grezzo_ok = False

    step1 = diagnostica_step1_colloquio(
        colloquio, grezzo_len=glen, grezzo_ok=grezzo_ok
    )

    avvisi: List[Dict[str, Any]] = []
    if grezzo.get("blocca_analisi"):
        avvisi.append(
            _avviso(
                codice=f"grezzo_{grezzo.get('stato') or 'mancante'}",
                livello="err",
                titolo=str(grezzo.get("titolo") or "Trascrizione non utilizzabile"),
                messaggio=str(grezzo.get("messaggio") or ""),
                azione=str(grezzo.get("azione") or ""),
                blocca_analisi=True,
            )
        )
    # Soft «Trascrizione breve» / grezzo corto: solo log/meta (stato corto su
    # grezzo_diag), non banner UI — preferenza Smart/Clinica.

    blocca = bool(grezzo.get("blocca_analisi"))
    livello = "err" if blocca else ("warn" if avvisi else "ok")

    return {
        "grezzo": grezzo,
        "step1": step1,
        "avvisi": avvisi,
        "blocca_analisi": blocca,
        "livello": livello,
    }


def ec_step1_parsed_for_archive(
    normalized: Dict[str, Any],
    *,
    base: Optional[Dict[str, Any]] = None,
    grezzo: str = "",
) -> Dict[str, Any]:
    """Adatta ``_step1_normalized`` (EC) al formato archivio Step1 / readiness."""
    out: Dict[str, Any] = dict(base) if isinstance(base, dict) else {}
    out.update(normalized)
    out["_step1_pipeline"] = "ec_extract"
    g = (grezzo or out.get("_testo_colloquio_grezzo") or "").strip()
    if g:
        out["_testo_colloquio_grezzo"] = g[:200000]
    if not isinstance(out.get("estratto_strutturato"), dict):
        sintomi: List[str] = []
        for s in out.get("sintomi_attuali") or []:
            if isinstance(s, dict):
                t = (
                    s.get("voce_paziente")
                    or s.get("terminologia_clinica")
                    or s.get("dominio")
                    or ""
                )
                if str(t).strip():
                    sintomi.append(str(t).strip())
        apr: List[str] = []
        for ev in out.get("timeline_anamnesi") or []:
            if isinstance(ev, dict) and str(ev.get("evento") or "").strip():
                apr.append(str(ev.get("evento")).strip())
        out["estratto_strutturato"] = {
            "sintomi_attuali": sintomi,
            "anamnesi_patologica_remota": apr,
        }
    return out


def _ec_pipeline_step1_ok(soap: Dict[str, Any]) -> bool:
    rep = soap.get("_soap_pipeline_ec_report") or {}
    if rep.get("ok"):
        return True
    n = soap.get("_step1_normalized")
    return bool(
        (soap.get("_soap_pipeline_ec") or soap.get("_soap_lock_ec"))
        and isinstance(n, dict)
        and n
    )


def reconcile_step1_applied_from_soap(
    *,
    step1_applied: bool,
    step1_parsed: Optional[Dict[str, Any]],
    skip_step1: bool,
    step1_source: str,
    soap: Optional[Dict[str, Any]],
    grezzo: str = "",
) -> Tuple[bool, Optional[Dict[str, Any]], bool, str]:
    """
    Allinea ``step1_applied`` dopo pipeline inline (EC Extract→Compile).

    All'inizio analisi, prima visita con EC attivo restituisce ``step1_applied=False``
    e ``skip_step1=True`` (monolith Step1 saltato). Se EC ha prodotto inventario
    clinico in ``_step1_normalized``, lo considera Step1 applicato inline.
    """
    src = (step1_source or "").strip() or "grezzo"
    if step1_applied:
        return True, step1_parsed, skip_step1, src
    if not isinstance(soap, dict):
        return False, step1_parsed, skip_step1, src
    if _ec_pipeline_step1_ok(soap):
        n = soap.get("_step1_normalized")
        if isinstance(n, dict) and n:
            parsed = ec_step1_parsed_for_archive(
                n,
                base=step1_parsed if isinstance(step1_parsed, dict) else None,
                grezzo=grezzo,
            )
            return True, parsed, True, "ec_extract"
    if isinstance(step1_parsed, dict):
        try:
            from core.colloquio_canonical_repository import step1_estratto_riusabile

            if step1_estratto_riusabile(step1_parsed):
                return True, step1_parsed, skip_step1, src or "grezzo_step1"
        except Exception:
            pass
    return False, step1_parsed, skip_step1, src


def _step1_fail_looks_truncated(
    *,
    truncated: bool = False,
    step1_fail_reason: str = "",
) -> bool:
    if truncated:
        return True
    r = (step1_fail_reason or "").strip().lower()
    if not r:
        return False
    return any(
        m in r
        for m in (
            "max_tokens",
            "troncat",
            "truncated",
            "finish_reason=max_tokens",
        )
    )


def avviso_step1_post_analisi(
    *,
    step1_applied: bool,
    skip_step1: bool = False,
    step1_source: str = "",
    truncated: bool = False,
    step1_fail_reason: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Avviso persistito sulla SOAP quando Step1 non è applicato o è incompleto."""
    if step1_applied:
        if isinstance(step1_parsed, dict) and step1_parsed.get(
            "_step1_incomplete_for_soap"
        ):
            miss = []
            sc = step1_parsed.get("_step1_slot_completeness") or {}
            if isinstance(sc, dict):
                miss = [
                    str(m.get("slot") or "")
                    for m in (sc.get("critical_missing") or [])
                    if isinstance(m, dict)
                ]
            miss_txt = ", ".join(x for x in miss if x) or "sintomi/APR/O"
            return {
                "codice": "step1_incompleto_slot_critici",
                "titolo": "Step 1 incompleto (slot critici)",
                "messaggio": (
                    f"Step 1 eseguito ma restano vuoti slot critici ({miss_txt}) "
                    "nonostante segnali nel grezzo. Enrich deterministico non ha chiuso il gap: "
                    "controlla APR/O/S prima di accettare la SOAP."
                ),
                "step1_applied": True,
                "step1_source": (step1_source or "").strip() or "sconosciuta",
                "step1_attempted": True,
                "critical_missing": miss,
            }
        return None
    src = (step1_source or "").strip() or "sconosciuta"
    step1_attempted = not skip_step1 and not step1_applied
    # Path browser_grezzo: Step1-before-SOAP è policy permanente — niente nota UI.
    if skip_step1 and src in (
        "browser_defer_step1",
        "browser_grezzo",
        "soap_browser",
    ):
        return None
    if skip_step1 and src == "legacy_direct":
        titolo = "Step 1 saltato (modalità veloce)"
        messaggio = (
            "Pipeline grezzo→SOAP diretta attiva (ANETOMY_LEGACY_DIRECT_SOAP=1). "
            "Step 1 non è stato eseguito: la Subjective dipende solo dal modello generico. "
            "Per inventario S completo: imposta ANETOMY_LEGACY_DIRECT_SOAP=0 "
            "(o rimuovi ANETOMY_LEGACY_DIRECT_FORCE=1) e rianalizza la seduta."
        )
        codice = "step1_saltato_legacy_direct"
    elif skip_step1 and src == "ec_grezzo":
        titolo = "Step 1 saltato (pipeline EC)"
        messaggio = (
            "Prima visita con pipeline EC: il grezzo è passato direttamente all'estrazione SOAP "
            "senza Step 1 monolith. Verifica la completezza della Subjective rispetto al colloquio."
        )
        codice = "step1_saltato_ec_grezzo"
    elif step1_attempted and _step1_fail_looks_truncated(
        truncated=truncated, step1_fail_reason=step1_fail_reason
    ):
        titolo = "Step 1 fallito per troncamento (non connessione)"
        messaggio = (
            "Gemini ha troncato Step 1 inventario (MAX_TOKENS) sul colloquio lungo. "
            "Non è un problema di rete: fail-fast senza ritentare il monolith. "
            "Si passa a EC/SOAP sul grezzo; Pipeline B scrive comunque la Subjective "
            "ricca (motivo/onset/concomitanti/path) — lean inventario ≠ S scheletrica. "
            "Controlla la completezza S; se incompleta, rianalizza."
        )
        codice = "step1_fallito_max_tokens"
    elif step1_attempted:
        titolo = "Step 1 non riuscito"
        messaggio = (
            "L'estrazione Step 1 è stata tentata ma non ha prodotto un estratto utilizzabile. "
            "La SOAP è stata generata sul grezzo. Controlla descrizione_sintomi e storia_clinica; "
            "se il grezzo è completo, elimina l'analisi e rianalizza."
        )
        codice = "step1_fallito"
    else:
        titolo = "Step 1 non eseguito"
        messaggio = (
            "Step 1 non è stato eseguito in questa analisi. "
            "La SOAP è stata generata dal modello generico sul grezzo. "
            "Controlla descrizione_sintomi e storia_clinica prima di chiudere la seduta."
        )
        codice = "step1_non_applicato"
    out: Dict[str, Any] = {
        "codice": codice,
        "titolo": titolo,
        "messaggio": messaggio,
        "step1_applied": False,
        "step1_source": src,
        "step1_attempted": step1_attempted,
    }
    if truncated or step1_fail_reason:
        out["truncated"] = bool(truncated) or _step1_fail_looks_truncated(
            truncated=truncated, step1_fail_reason=step1_fail_reason
        )
    if step1_fail_reason:
        out["step1_fail_reason"] = str(step1_fail_reason)[:400]
    return out


def applica_avvisi_readiness_su_soap(
    soap: Optional[Dict[str, Any]],
    *,
    step1_applied: bool,
    skip_step1: bool = False,
    step1_source: str = "",
    truncated: bool = False,
    step1_fail_reason: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Attacca ``_step1_avviso`` sulla SOAP (analogo a ``_grezzo_avviso``)."""
    if not isinstance(soap, dict):
        return soap
    # Meta fallimento già sulla SOAP (es. da prepara Step1) ha priorità.
    meta = soap.get("_step1_fail_meta") if isinstance(soap.get("_step1_fail_meta"), dict) else {}
    trunc = bool(truncated or meta.get("truncated"))
    reason = (
        step1_fail_reason
        or str(meta.get("reason") or meta.get("step1_fail_reason") or "")
    ).strip()
    avviso = avviso_step1_post_analisi(
        step1_applied=step1_applied,
        skip_step1=skip_step1,
        step1_source=step1_source,
        truncated=trunc,
        step1_fail_reason=reason,
        step1_parsed=step1_parsed,
    )
    if avviso:
        soap["_step1_avviso"] = avviso
    else:
        soap.pop("_step1_avviso", None)
    return soap


def messaggio_ok_analisi_con_avvisi(
    seduta: Optional[Dict[str, Any]],
    *,
    base: Optional[str] = None,
) -> str:
    """Banner successo breve: niente stack seed/jargon pipeline sul verde."""
    default = base or "Analisi completata. Quadro clinico e azioni sotto."
    if not isinstance(seduta, dict):
        return default
    # Gli avvisi clinici restano come banner gialli sulla seduta; il verde ok
    # non deve ripetere seed/metriche/procedura («Attenzione: …»).
    return default
