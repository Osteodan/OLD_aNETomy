# -*- coding: utf-8 -*-
"""
Sincronizzazione deterministica Step 1 → SOAP (STEP1-SYNC).

Punto unico: dopo estrazione Step 1, ogni sezione SOAP deve riflettere
``estratto_strutturato`` e CMR secondo il flusso previsto, salvo edit
esplicito dell'operatore.

Regole generali (valgono per **ogni** colloquio):

  STEP1-SYNC-01  **S — Sintomi riferiti** ← ``compila_descrizione_sintomi_da_step1``
                 (prima visita) o narrativa evolutiva coerente (follow-up reale).
  STEP1-SYNC-02  **S — Storia clinica** ← ``compila_soap_da_narrativa_step1`` (blocchi
                 anamnesi / iter / comorbidità / esami da ``estratto_strutturato``).
  STEP1-SYNC-03  **S — Medicazioni** ← ``farmaci_comorbidita_fattori_rischio`` se assenti.
  STEP1-SYNC-04  **P — Piano** ← ``piano_esplicito`` Step 1 (merge non distruttivo).
  STEP1-SYNC-05  **A — Lateralità / CMR** ← patch post-codici (mappa confermata + VI).
  STEP1-SYNC-09  **Codici** ← depura lateralità inferita + patch lateralità confermata
                 (``apply_assessment_da_codici``); A ricostruito da codici allineati.
  STEP1-SYNC-06  **Modalità**: prima visita vs evolutiva da Step 1/flag SOAP, **non**
                 da ``trend_evolutivo`` generico («Prima visita — …»).
  STEP1-SYNC-07  **Lock operatore**: ``sintomi_riferiti_operatore`` blocca riscrittura di
                 ``descrizione_sintomi``, ``storia_clinica`` e ``medicazioni_attuali``.
  STEP1-SYNC-08  **Ordine pipeline**: ricostruzione A da codici → compose referto →
                 ``sync_soap_da_step1`` (in ``apply_compiled_soap_invariants``).
  STEP1-SYNC-10  **Pulito di sessione**: dopo build/post-process, i box SOAP S/O
                 riprendono la prosa già ripulita di ``testo_colloquio_pulito``
                 (evita grezzo/compose che lasciano S confusa rispetto allo Step 1).
"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Dict, List, Optional, Set, Tuple

_RX_SINTOMI_RIFERITI_BLOCCO = re.compile(
    r"(?is)sintomi\s+riferiti\s*:\s*(.*)$"
)
# Match anche a metà riga (pulito Gemini spesso attacca «…Persistente. OBIETTIVO:…»).
_RX_LEAK_SEZIONI_ALIENE = re.compile(
    r"(?i)\b(?:"
    r"OBIETTIVO(?:\s*\([^)]*\))?"
    r"|VALUTAZIONE\s+EVOLUTIVA(?:\s+DELLO\s+STATO\s+CLINICO)?"
    r"|VALUTAZIONE\s+PALPATORIA"
    r"|VALUTAZIONE\s+OBIETTIVA"
    r"|(?<![A-Za-z])ASSESSMENT(?![A-Za-z])"
    r"|PLAN\s*:"
    r")\b"
)

from core.step1_soap_project import (
    descrizione_sintomi_proiezione_deterministica,
    soap_deterministic_projection_enabled,
)

def _sintomi_blocco_valido(testo: str) -> bool:
    s = str(testo or "").strip()
    if len(s) < 24:
        return False
    try:
        from core.step1_soggettivo_split import is_step1_section_placeholder

        if is_step1_section_placeholder(s):
            return False
    except Exception:
        if "nessun dato clinico esplicito" in s.lower():
            return False
    return True


def _sintomi_blocco_solo_s(testo: str) -> bool:
    """True se il testo è solo sintomi riferiti (no leak O/A/P)."""
    s = str(testo or "").strip()
    if not _sintomi_blocco_valido(s):
        return False
    return not _RX_LEAK_SEZIONI_ALIENE.search(s)


def estrai_blocco_sintomi_riferiti_step1(step1_parsed: Any) -> str:
    """
    Testo «Sintomi riferiti» come in Step 1 / trascrizione organizzata
    (Anamnesi: … / Sintomi riferiti: …).
    """
    if not isinstance(step1_parsed, dict):
        return ""
    try:
        from core.colloquio_trascrizione_clinica import (
            estrai_sintomi_riferiti_da_trascrizione_organizzata,
        )
    except Exception:
        estrai_sintomi_riferiti_da_trascrizione_organizzata = None  # type: ignore

    blob = str(step1_parsed.get("sintomi_riferiti_blocco") or "").strip()
    if _sintomi_blocco_solo_s(blob):
        return blob
    for key in ("_soap_sintomi_riferiti",):
        blob = str(step1_parsed.get(key) or "").strip()
        if _sintomi_blocco_solo_s(blob):
            return blob
    for src in (
        step1_parsed.get("narrativa_clinica_estratta"),
        step1_parsed.get("narrativa_organizzata"),
        step1_parsed.get("_trascrizione_organizzata"),
    ):
        narr = str(src or "").strip()
        if not narr:
            continue
        if estrai_sintomi_riferiti_da_trascrizione_organizzata:
            sint = estrai_sintomi_riferiti_da_trascrizione_organizzata(narr)
            if _sintomi_blocco_valido(sint):
                return sint
        m = _RX_SINTOMI_RIFERITI_BLOCCO.search(narr)
        if m and _sintomi_blocco_solo_s(m.group(1)):
            return m.group(1).strip()
    return ""


def _step1_ha_contenuto_per_sync(step1_parsed: Dict[str, Any]) -> bool:
    if _estratto_ha_contenuto(step1_parsed):
        return True
    return bool(estrai_blocco_sintomi_riferiti_step1(step1_parsed))


def _arricchisci_step1_per_sync(
    step1_parsed: Dict[str, Any],
    *,
    db: Any = None,
    colloquio_id: Any = None,
) -> Dict[str, Any]:
    """Integra Step 1 dal colloquio (estratto JSON o bozza organizzata) se manca il blocco S."""
    out = deepcopy(step1_parsed)
    if estrai_blocco_sintomi_riferiti_step1(out):
        return out
    if not db or not colloquio_id:
        return out
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract, step1_clinical_extract_json, "
                "testo_colloquio_pulito FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
        if not row:
            return out
        ext_txt, ext_json, pulito = row[0], row[1], row[2]
        if ext_json and not out.get("estratto_strutturato"):
            import json

            parsed = (
                ext_json
                if isinstance(ext_json, dict)
                else json.loads(ext_json) if str(ext_json).strip() else None
            )
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if v is not None and not out.get(k):
                        out[k] = v
        if estrai_blocco_sintomi_riferiti_step1(out):
            return out
        try:
            from core.colloquio_trascrizione_clinica import (
                estrai_sintomi_riferiti_da_trascrizione_organizzata,
            )
        except Exception:
            estrai_sintomi_riferiti_da_trascrizione_organizzata = None  # type: ignore
        # Priorità: bozza organizzata verificata dal terapista (testo_colloquio_pulito).
        for src in (pulito, ext_txt):
            text = str(src or "").strip()
            if not text:
                continue
            sint = (
                estrai_sintomi_riferiti_da_trascrizione_organizzata(text)
                if estrai_sintomi_riferiti_da_trascrizione_organizzata
                else ""
            )
            if _sintomi_blocco_valido(sint):
                out["sintomi_riferiti_blocco"] = sint
                break
    except Exception:
        pass
    return out


def risolvi_step1_per_sync_soap(
    *,
    step1_parsed: Any = None,
    db: Any = None,
    colloquio_id: Any = None,
) -> Optional[Dict[str, Any]]:
    """Step 1 unificato per allineare SOAP S (anche dopo analisi legacy)."""
    base: Dict[str, Any] = {}
    if isinstance(step1_parsed, dict):
        base = deepcopy(step1_parsed)
    elif step1_parsed is not None:
        return None
    if db and colloquio_id and not _step1_ha_contenuto_per_sync(base):
        try:
            from core.lateralita_chiarimenti_anamnesi import arricchisci_step1_da_colloquio_db

            base = arricchisci_step1_da_colloquio_db(base or None, db, colloquio_id) or base
        except Exception:
            pass
    if db and colloquio_id:
        base = _arricchisci_step1_per_sync(
            base if isinstance(base, dict) else {},
            db=db,
            colloquio_id=colloquio_id,
        )
    if isinstance(base, dict) and _step1_ha_contenuto_per_sync(base):
        return base
    return None


def applica_sync_soap_se_step1_disponibile(
    soap: Dict[str, Any],
    *,
    step1_parsed: Any = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
) -> Dict[str, Any]:
    """Allinea SOAP S (e resto S/P) a Step 1 se disponibile sul colloquio."""
    try:
        from core.soap_pipeline_ec.guards import soap_has_ec_or_b_lock
        from core.s_prosa_lock import soap_v1_locked

        # Approccio A / EC/B: S owned → solo rete O+P dal grezzo, no sync S da Step1
        _v1_or_ec = bool(soap_has_ec_or_b_lock(soap) or soap_v1_locked(soap))
        if _v1_or_ec:
            s1 = risolvi_step1_per_sync_soap(
                step1_parsed=step1_parsed, db=db, colloquio_id=colloquio_id
            )
            grezzo = ""
            if isinstance(s1, dict):
                grezzo = str(
                    s1.get("_testo_colloquio_grezzo")
                    or s1.get("testo_colloquio_grezzo")
                    or ""
                ).strip()
            if not grezzo and db and colloquio_id:
                try:
                    from core.anamnesi_remota_estrazione import carica_transcript_grezzo_da_db

                    grezzo = str(carica_transcript_grezzo_da_db(db, colloquio_id) or "").strip()
                except Exception:
                    pass
            try:
                # V1 browser: non passare da finalizza_s_ec_safe (può toccare S/storia)
                if soap_v1_locked(soap):
                    out = soap or {}
                else:
                    from core.soap_s_compose import finalizza_s_ec_safe

                    out = finalizza_s_ec_safe(
                        soap or {},
                        grezzo=grezzo,
                        step1_parsed=s1 if isinstance(s1, dict) else step1_parsed,
                    )
                # B/EC/V1 own S: comunque rete di sicurezza O+P dal grezzo
                try:
                    from core.o_p_da_grezzo import arricchisci_o_p_da_grezzo

                    out = arricchisci_o_p_da_grezzo(
                        out,
                        grezzo=grezzo,
                        step1_parsed=s1 if isinstance(s1, dict) else step1_parsed,
                    )
                except Exception:
                    pass
                # Motori corpus: S finalize lock-aware + consolidate O (stesso export/rianalisi)
                try:
                    from core.soap_corpus_gate import applica_motori_soap_corpus

                    return applica_motori_soap_corpus(
                        out,
                        grezzo=grezzo,
                        step1_parsed=s1 if isinstance(s1, dict) else step1_parsed,
                        o_mode="consolidate",
                    )
                except Exception:
                    return out
            except Exception:
                return soap or {}
    except Exception:
        pass
    try:
        from core.soap_post_gemini_light import soap_post_gemini_light_enabled

        if soap_post_gemini_light_enabled():
            return soap or {}
    except Exception:
        pass
    try:
        from core.step1_runtime_policy import legacy_direct_runtime_enabled

        legacy = legacy_direct_runtime_enabled()
    except Exception:
        legacy = False
    s1 = risolvi_step1_per_sync_soap(
        step1_parsed=step1_parsed, db=db, colloquio_id=colloquio_id
    )
    if not s1:
        # Anche senza Step1: Contesto A può avere il motivo primario da portare in S
        return _allinea_s_post_sync(soap or {})
    if legacy and not (
        s1.get("_legacy_synthetic_step1")
        or s1.get("_legacy_storia_baseline_integrata")
        or soap.get("_legacy_storia_baseline_integrata")
    ):
        return _allinea_s_post_sync(soap or {})
    out = sync_soap_da_step1(
        soap or {},
        s1,
        db=db,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    )
    return _allinea_s_post_sync(out, step1_parsed=s1)


def _pulito_placeholder(testo: str) -> bool:
    s = str(testo or "").strip().lower()
    if not s:
        return True
    try:
        from core.step1_soggettivo_split import is_step1_section_placeholder

        if is_step1_section_placeholder(s):
            return True
    except Exception:
        pass
    return "nessun dato clinico esplicito" in s


def _estrai_o_da_pulito(pulito: str) -> Tuple[str, str]:
    """Palpazione TART / Valutazione funzionale dal testo organizzato."""
    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione
    except Exception:
        return "", ""
    sec = split_sezioni_trascrizione(pulito)
    body = str(sec.get("OBIETTIVO") or "").strip()
    if not body:
        return "", ""
    palp_m = re.search(
        r"(?is)palpazione\s+tart\s*:\s*(.*?)(?=^\s*valutazione\s+funzionale\s*:|\Z)",
        body,
        re.M,
    )
    func_m = re.search(r"(?is)valutazione\s+funzionale\s*:\s*(.*)$", body)
    palp = (palp_m.group(1).strip() if palp_m else "").strip()
    func = (func_m.group(1).strip() if func_m else "").strip()
    if _pulito_placeholder(palp):
        palp = ""
    if _pulito_placeholder(func):
        func = ""
    return palp, func


def allinea_soap_da_pulito_organizzato(
    soap: Dict[str, Any],
    pulito: str,
    *,
    sync_o: bool = True,
) -> Dict[str, Any]:
    """
    STEP1-SYNC-10: SOAP ← prosa dello Step 1 / ``testo_colloquio_pulito`` di sessione.

    Da chiamare in coda alla pipeline (dopo build_v2 / sync / grezzo), così i box
    S (e O) restano allineati al testo organizzato che l'operatore legge.

    Con prosa S locked (compose): non tocca ``descrizione_sintomi``; può solo
    riempire O vuoto da pulito.
    """
    if not isinstance(soap, dict):
        return soap or {}
    try:
        from core.s_prosa_lock import s_prosa_locked

        locked = s_prosa_locked(soap)
    except Exception:
        locked = bool(soap.get("_s_compose_hash") or soap.get("_s_prose_locked"))
    if locked:
        text = str(pulito or "").strip()
        if sync_o and text:
            palp, func = _estrai_o_da_pulito(text)
            if palp or func:
                obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
                obj = dict(obj) if isinstance(obj, dict) else {}
                if palp and not str(obj.get("osservazioni_esame") or "").strip():
                    obj["osservazioni_esame"] = palp
                if func and not str(obj.get("limitazioni_funzionali") or "").strip():
                    obj["limitazioni_funzionali"] = func
                soap["objective"] = obj
        return soap
    text = str(pulito or "").strip()
    if len(text) < 40:
        return soap

    out = soap
    sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
    sub = dict(sub) if isinstance(sub, dict) else {}

    operator_lock = False
    try:
        from core.soap_step1_invariants import subjective_sintomi_editato_operatore

        operator_lock = subjective_sintomi_editato_operatore(sub)
    except Exception:
        pass
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters(soap):
            operator_lock = True
    except Exception:
        pass

    if not operator_lock:
        try:
            from core.colloquio_trascrizione_clinica import (
                estrai_sintomi_riferiti_da_trascrizione_organizzata,
            )

            sint = estrai_sintomi_riferiti_da_trascrizione_organizzata(text)
        except Exception:
            sint = ""
        try:
            from core.colloquio_trascrizione_clinica import taglia_leak_oap_da_prosa_s

            sint = taglia_leak_oap_da_prosa_s(sint)
        except Exception:
            pass
        if _sintomi_blocco_valido(sint) and _sintomi_blocco_solo_s(sint):
            lev = _leviga_sintomi_da_blocco_step1(
                sint,
                step1_parsed={"narrativa_clinica_estratta": text},
            )
            try:
                from core.colloquio_trascrizione_clinica import taglia_leak_oap_da_prosa_s

                lev = taglia_leak_oap_da_prosa_s(lev)
            except Exception:
                pass
            try:
                from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

                lev = ripara_sintassi_prosa_clinica(lev) or lev
            except Exception:
                pass
            try:
                from core.sintomi_ordine_grezzo import dedupe_frasi_prosa

                lev = dedupe_frasi_prosa(lev) or lev
            except Exception:
                pass
            try:
                from core.colloquio_trascrizione_clinica import taglia_leak_oap_da_prosa_s

                lev = taglia_leak_oap_da_prosa_s(lev)
            except Exception:
                pass
            if lev.strip() and _sintomi_blocco_solo_s(lev):
                sub["descrizione_sintomi"] = lev.strip()
                # Motivo primario = apertura Step 1 (non un sintomo secondario tipo coccige)
                try:
                    from core.assessment_motivo_seduta import motivo_primario_da_prosa_s

                    mp = motivo_primario_da_prosa_s(lev)
                    if mp:
                        sub["motivo_consulto"] = mp
                except Exception:
                    pass
                out["_s_da_pulito_organizzato"] = True
                out["_step1_sync_pulito_applied"] = True

    out["subjective"] = sub

    if sync_o:
        palp, func = _estrai_o_da_pulito(text)
        if palp or func:
            obj = out.get("objective") if isinstance(out.get("objective"), dict) else {}
            obj = dict(obj) if isinstance(obj, dict) else {}
            try:
                from core.soap_prosa_referto import pulisci_prosa_referto
            except Exception:
                pulisci_prosa_referto = None  # type: ignore

            def _clean_o(s: str) -> str:
                t = str(s or "").strip()
                if not t:
                    return ""
                if pulisci_prosa_referto:
                    try:
                        t = pulisci_prosa_referto(t) or t
                    except Exception:
                        pass
                return t.strip()

            if palp:
                cleaned = _clean_o(palp)
                if cleaned:
                    # Preferisci osservazioni_esame se già usata come contenitore TART
                    if str(obj.get("osservazioni_esame") or "").strip():
                        obj["osservazioni_esame"] = cleaned
                    else:
                        obj["segni_clinici"] = cleaned
            if func:
                cleaned_f = _clean_o(func)
                if cleaned_f:
                    try:
                        from core.soap_output_polish import (
                            compatta_limitazioni_funzionali,
                        )

                        cleaned_f = (
                            compatta_limitazioni_funzionali(cleaned_f) or cleaned_f
                        )
                    except Exception:
                        pass
                    obj["limitazioni_funzionali"] = cleaned_f
            out["objective"] = obj
            out["_o_da_pulito_organizzato"] = True

    return out


def _allinea_s_post_sync(
    soap: Dict[str, Any],
    step1_parsed: Any = None,
) -> Dict[str, Any]:
    """Contesto→S (SoT sintomatologia), scrub storia; grezzo solo se S non da Contesto."""
    out = soap if isinstance(soap, dict) else {}
    evolutiva = False
    if isinstance(step1_parsed, dict):
        try:
            evolutiva = resolve_compose_mode(out, step1_parsed) == "evolutiva"
        except Exception:
            evolutiva = bool(out.get("analisi_evolutiva"))

    # S composta stabilmente (EC/prima visita): no Contesto→S né riordino grezzo distruttivo
    if out.get("_s_compose_hash") and not evolutiva:
        try:
            from core.sintomi_ordine_grezzo import (
                applica_scrub_storia_su_soap,
                dedupe_frasi_prosa,
            )

            sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else None
            if isinstance(sub, dict) and sub.get("descrizione_sintomi"):
                sub["descrizione_sintomi"] = dedupe_frasi_prosa(
                    str(sub.get("descrizione_sintomi") or "")
                )
            out = applica_scrub_storia_su_soap(out)
        except Exception:
            pass
        return out

    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters(out):
            try:
                from core.sintomi_ordine_grezzo import applica_scrub_storia_su_soap

                out = applica_scrub_storia_su_soap(out)
            except Exception:
                pass
            return out
    except Exception:
        pass
    try:
        from core.sintomi_da_contesto import (
            allinea_descrizione_sintomi_da_contesto,
            contesto_e_garbled_per_s,
            leggi_testo_contesto_clinico,
            parte_paziente_da_contesto,
        )

        # Se Contesto ha narrativa paziente sostanziale → SoT per S (force).
        # Non sovrascrivere S già allineata al pulito di sessione né in evolutiva
        # quando S è già compilata dal quadro evolutivo / analisi_evolutiva.
        if not out.get("_s_da_pulito_organizzato"):
            parte = parte_paziente_da_contesto(leggi_testo_contesto_clinico(out))
            force_ctx = len(parte.strip()) >= 80 and not contesto_e_garbled_per_s(parte)
            evolutiva = False
            if isinstance(step1_parsed, dict):
                try:
                    evolutiva = resolve_compose_mode(out, step1_parsed) == "evolutiva"
                except Exception:
                    evolutiva = bool(out.get("analisi_evolutiva"))
            if out.get("_step1_sync_applied") and evolutiva:
                force_ctx = False
            elif evolutiva:
                sub_ctx = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
                ds_esistente = str((sub_ctx or {}).get("descrizione_sintomi") or "").strip()
                if (
                    ds_esistente
                    and len(ds_esistente) >= 60
                    and not contesto_e_garbled_per_s(ds_esistente)
                    and (out.get("_step1_sync_applied") or out.get("analisi_evolutiva"))
                ):
                    force_ctx = False
                elif contesto_e_garbled_per_s(parte):
                    force_ctx = False
            out = allinea_descrizione_sintomi_da_contesto(out, force=force_ctx)
    except Exception:
        try:
            if not (isinstance(out, dict) and out.get("_s_da_pulito_organizzato")):
                from core.sintomi_da_contesto import allinea_descrizione_sintomi_da_contesto

                out = allinea_descrizione_sintomi_da_contesto(out)
        except Exception:
            pass

    grezzo = ""
    if isinstance(step1_parsed, dict):
        grezzo = str(
            step1_parsed.get("_testo_colloquio_grezzo")
            or step1_parsed.get("testo_colloquio_grezzo")
            or step1_parsed.get("_testo_colloquio_per_tipo")
            or step1_parsed.get("testo_sorgente")
            or ""
        ).strip()
    if not grezzo and isinstance(out, dict):
        grezzo = str(
            out.get("_testo_colloquio_grezzo") or out.get("testo_colloquio_grezzo") or ""
        ).strip()

    try:
        from core.sintomi_ordine_grezzo import (
            applica_ordine_s_da_grezzo_su_soap,
            applica_scrub_storia_su_soap,
            dedupe_frasi_prosa,
        )

        evolutiva_sync = bool(
            out.get("_step1_sync_applied")
            and out.get("_step1_sync_mode") == "evolutiva"
        )
        # Contesto clinico / pulito organizzato / evolutiva già compilata: non riordinare da grezzo.
        if (
            out.get("_s_da_contesto_clinico")
            or out.get("_s_da_pulito_organizzato")
            or evolutiva_sync
        ):
            sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else None
            if isinstance(sub, dict) and sub.get("descrizione_sintomi"):
                sub["descrizione_sintomi"] = dedupe_frasi_prosa(
                    str(sub.get("descrizione_sintomi") or "")
                )
        else:
            out = applica_ordine_s_da_grezzo_su_soap(out, grezzo)
        out = applica_scrub_storia_su_soap(out)
    except Exception:
        pass
    if grezzo and isinstance(out, dict) and not (
        out.get("_step1_sync_applied") and out.get("_step1_sync_mode") == "evolutiva"
    ):
        sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else None
        if isinstance(sub, dict) and sub.get("descrizione_sintomi"):
            try:
                from core.motivo_consulto_estrazione import scrub_descrizione_sintomi_da_grezzo

                scrubbed = scrub_descrizione_sintomi_da_grezzo(
                    str(sub.get("descrizione_sintomi") or ""), grezzo
                )
                if scrubbed.strip():
                    sub["descrizione_sintomi"] = scrubbed
            except Exception:
                pass
    return out


STEP1_SOAP_SYNC_RULES: Dict[str, str] = {
    "STEP1-SYNC-01": "Sintomi riferiti = blocco Step 1 o proiezione da estratto strutturato.",
    "STEP1-SYNC-02": "Storia clinica = copia strutturata Step 1 (anamnesi, iter, comorbidità, esami).",
    "STEP1-SYNC-03": "Medicazioni da farmaci/comorbidità Step 1 se mancanti in SOAP.",
    "STEP1-SYNC-04": "Piano da piano_esplicito Step 1 (merge con indicazioni già presenti).",
    "STEP1-SYNC-05": "Assessment: lateralità confermata + coerenza CMR dopo codici.",
    "STEP1-SYNC-09": "Codici: depura lateralità inferita + patch lateralità confermata pre-A.",
    "STEP1-SYNC-06": "Prima visita ≠ seduta evolutiva (classificazione esplicita).",
    "STEP1-SYNC-07": "Edit operatore su sintomi: no sovrascrittura descrizione_sintomi.",
    "STEP1-SYNC-08": "Sync eseguita a fine pipeline, dopo apply_assessment_da_codici.",
    "STEP1-SYNC-10": "Dopo build/post-process: SOAP S/O ← prosa pulito organizzato di sessione.",
}


def resolve_compose_mode(
    soap: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
) -> str:
    """``prima_visita`` | ``evolutiva``."""
    try:
        from core.soap_subjective_evolutiva import is_seduta_evolutiva_soap

        if is_seduta_evolutiva_soap(soap, step1_parsed):
            return "evolutiva"
    except Exception:
        pass
    try:
        from core.step1_longitudinale import is_seduta_evolutiva

        if is_seduta_evolutiva(step1_parsed):
            return "evolutiva"
    except Exception:
        pass
    return "prima_visita"


def _estratto_ha_contenuto(step1_parsed: Dict[str, Any]) -> bool:
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return False
    for key in (
        "sintomi_attuali",
        "anamnesi_patologica_remota",
        "storia_recente_problema_attuale",
        "farmaci_comorbidita_fattori_rischio",
        "piano_esplicito",
    ):
        raw = estr.get(key)
        if isinstance(raw, list) and any(str(x).strip() for x in raw):
            return True
    return bool(str(step1_parsed.get("narrativa_clinica_estratta") or "").strip())


def _step1_ha_sintomi_per_sync(step1_parsed: Dict[str, Any]) -> bool:
    """True se Step 1 contiene materiale per «Sintomi riferiti» (non solo anamnesi)."""
    if estrai_blocco_sintomi_riferiti_step1(step1_parsed):
        return True
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return False
    for key in ("sintomi_attuali", "storia_recente_problema_attuale"):
        raw = estr.get(key)
        if isinstance(raw, list) and any(str(x).strip() for x in raw):
            return True
    return False


def _storia_clinica_da_estratto(
    step1_parsed: Dict[str, Any],
    *,
    compose_mode: str,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
) -> str:
    """Storia clinica canonica dagli array Step 1 (STEP1-SYNC-02), non dalla narrativa parziale."""
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return ""
    try:
        from core.step1_estratto_reorganize import apply_farmaci_comorbidita_hygiene_inplace
        from core.step1_longitudinale import is_seduta_evolutiva

        apply_farmaci_comorbidita_hygiene_inplace(
            estr,
            evolutiva=(compose_mode == "evolutiva") or is_seduta_evolutiva(step1_parsed),
        )
    except Exception:
        pass
    try:
        from core.soap_compila_da_step1 import (
            _bullet_list_to_text,
            _join_blocks,
            _section_block,
            _titolo_sezione_iter_storia,
        )
        from core.storia_clinica_format import _lines_from_anamnesi_blob, format_esami_bullets
    except Exception:
        return ""

    try:
        from core.subjective_esami_gate import hygiene_esami_estratto_inplace

        hygiene_esami_estratto_inplace(estr)
    except Exception:
        pass

    try:
        from core.storia_clinica_format import (
            compila_testo_anamnesi_baseline,
            format_comorbidita_bullets,
        )

        anam = compila_testo_anamnesi_baseline(
            estr.get("anamnesi_patologica_remota") or []
        )
        try:
            from core.anamnesi_step1_align import integra_anamnesi_patologica_da_step1

            anam = integra_anamnesi_patologica_da_step1(anam, step1_parsed)
        except Exception:
            pass
        comorb_lines = format_comorbidita_bullets(
            estr.get("farmaci_comorbidita_fattori_rischio") or []
        )
        comorb = "\n".join(f"- {x}" for x in comorb_lines) if comorb_lines else ""
    except Exception:
        anam = _bullet_list_to_text(estr.get("anamnesi_patologica_remota") or [])
        comorb = _bullet_list_to_text(estr.get("farmaci_comorbidita_fattori_rischio") or [])
    esami_raw = _bullet_list_to_text(estr.get("esami_referti_citati") or [])
    # Solo associati+iter (altri_sintomi_da_estratto): NON dumpare tutta
    # storia_recente (spesso contiene il motivo grezzo → duplicato di Sintomi riferiti).
    iter_lines: list = []
    try:
        from core.step1_longitudinale import (
            altri_sintomi_da_estratto,
            motivo_sintomi_da_estratto,
        )

        motivo_lines = motivo_sintomi_da_estratto(
            estr, evolutiva=(compose_mode == "evolutiva")
        )
        if not motivo_lines:
            soap_ds = estrai_blocco_sintomi_riferiti_step1(step1_parsed)
            if soap_ds:
                motivo_lines = [soap_ds]
        iter_lines = list(
            altri_sintomi_da_estratto(
                estr,
                evolutiva=(compose_mode == "evolutiva"),
                linee_motivo=motivo_lines,
            )
        )
    except Exception:
        iter_lines = []
    iter_raw = _bullet_list_to_text(iter_lines)

    evoluzione_block = ""
    if compose_mode == "evolutiva":
        evo_txt = _bullet_list_to_text(
            estr.get("evoluzione_rispetto_seduta_precedente") or []
        )
        if evo_txt.strip():
            evoluzione_block = _section_block(
                "Evoluzione rispetto alla seduta precedente",
                evo_txt,
                copia_style=True,
            )

    iter_body = iter_raw
    # Altri Sintomi = elenco bullet (associati + iter), non prosa unica confusa.
    # compose_iter_prose resta solo per legacy di sole visite se una riga.

    esami_citati = esami_raw
    if esami_citati.strip():
        try:
            ex_lines = format_esami_bullets(_lines_from_anamnesi_blob(esami_citati))
            esami_citati = "\n".join(f"- {x}" for x in ex_lines) if ex_lines else esami_citati
        except Exception:
            pass

    compila_mode = "evolutiva" if compose_mode == "evolutiva" else "default"
    iter_title = _titolo_sezione_iter_storia(step1_parsed, compila_mode=compila_mode)
    storia = _join_blocks(
        _section_block("Anamnesi patologica e comorbidità", anam, copia_style=True),
        evoluzione_block,
        _section_block(iter_title, iter_body, copia_style=True)
        if iter_body.strip()
        else "",
        _section_block("Comorbidità e terapia cronica", comorb, copia_style=True),
        _section_block("Esami/referti in anamnesi", esami_citati, copia_style=True),
    ).strip()
    # Se comorbidità è già nel box unificato, evita doppio header: ricompone
    try:
        from core.copia_anamnesi_normalize import normalize_storia_clinica_soap

        storia = normalize_storia_clinica_soap(storia) or storia
    except Exception:
        pass

    if compose_mode == "evolutiva":
        try:
            from core.storia_clinica_baseline import arricchisci_storia_baseline_longitudinale

            prev_sc = ""
            if db is not None and paziente_id:
                from core.storia_clinica_baseline import load_previous_soap_context

                prev_sc = str(
                    load_previous_soap_context(
                        db, str(paziente_id), colloquio_id_escluso=colloquio_id
                    ).get("storia")
                    or ""
                ).strip()
            storia = arricchisci_storia_baseline_longitudinale(
                storia,
                prev_storia=prev_sc,
                step1_parsed=step1_parsed,
                db=db,
                paziente_id=paziente_id,
            )
        except Exception:
            pass
    return storia.strip()


def _subjective_canonico_da_step1(
    step1_parsed: Dict[str, Any],
    *,
    compose_mode: str,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
) -> Dict[str, Any]:
    """S leggero da estratto (no ``compila_soap_da_narrativa_step1`` — evita loop/costo)."""
    if not _estratto_ha_contenuto(step1_parsed):
        return {}
    storia = _storia_clinica_da_estratto(
        step1_parsed,
        compose_mode=compose_mode,
        db=db,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    )
    sub: Dict[str, Any] = {}
    if storia:
        sub["storia_clinica"] = storia
    estr = step1_parsed.get("estratto_strutturato")
    if isinstance(estr, dict):
        farm = [
            str(x).strip()
            for x in (estr.get("farmaci_comorbidita_fattori_rischio") or [])
            if str(x).strip()
        ]
        if farm:
            try:
                from core.soap_step1_invariants import scrub_medicazioni_field

                sub["medicazioni_attuali"] = scrub_medicazioni_field("; ".join(farm[:8]))
            except Exception:
                sub["medicazioni_attuali"] = "; ".join(farm[:8])
    return sub


def _filoni_count_s(text: str) -> int:
    s = str(text or "")
    n = 0
    for rx in (
        re.compile(r"(?i)\blomb"),
        re.compile(r"(?i)\bginocch"),
        re.compile(r"(?i)\bcervical|\bcollo\b"),
        re.compile(r"(?i)\b(?:mandibol|atm|digrign|bruxism|grignament|serrament)"),
        re.compile(r"(?i)\bspall"),
        re.compile(r"(?i)\b(?:piede|piedi|alluce)\b"),
    ):
        if rx.search(s):
            n += 1
    return n


def _scegli_descrizione_sintomi_non_shrink(existing: str, candidate: str) -> str:
    """
    Non restringere S: se il candidato ha meno filoni o è uno stub «Novità…»
    rispetto a una prosa già più completa, conserva l'esistente.
    """
    ex = str(existing or "").strip()
    ca = str(candidate or "").strip()
    if not ca:
        return ex
    if not ex:
        return ca
    try:
        from core.sintomi_da_contesto import contesto_e_garbled_per_s

        if contesto_e_garbled_per_s(ex) and not contesto_e_garbled_per_s(ca):
            return ca
    except Exception:
        pass
    ex_nov = bool(re.match(r"(?i)^\s*novit[aà]\s+di\s+questa\s+seduta\s*:", ex))
    ca_nov = bool(re.match(r"(?i)^\s*novit[aà]\s+di\s+questa\s+seduta\s*:", ca))
    ex_n = _filoni_count_s(ex)
    ca_n = _filoni_count_s(ca)
    # Candidato novità-stub più stretto → tieni esistente
    if ca_nov and not ex_nov and (ca_n < ex_n or len(ca) < len(ex) * 0.85):
        return ex
    # Esistente novità-stub e candidato più ricco → prendi candidato
    if ex_nov and (ca_n > ex_n or (not ca_nov and len(ca) > len(ex) * 1.05)):
        return ca
    # Non stringere: meno filoni e testo più corto
    if ca_n < ex_n and len(ca) < len(ex) * 0.9:
        return ex
    if ca_n > ex_n:
        return ca
    if len(ca) >= len(ex) * 0.9:
        return ca
    return ex


def _sync_descrizione_sintomi(
    sub: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    soap: Dict[str, Any],
    *,
    compose_mode: str,
    operator_lock: bool,
) -> None:
    if operator_lock:
        return
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters(soap):
            return
    except Exception:
        pass
    # Pass-2 Motivo polish lock: persist must not rebuild Motivo from Step1.
    if isinstance(soap, dict) and soap.get("_soap_section_polish_motivo_locked"):
        return
    if not _step1_ha_sintomi_per_sync(step1_parsed):
        return
    spill: List[str] = []
    existing_ds = str(sub.get("descrizione_sintomi") or "").strip()

    def _apply_final_s(text: str) -> str:
        t = str(text or "").strip()
        if not t:
            return ""
        try:
            from core.clinical_narrative_flow import finalizza_prosa_descrizione_sintomi

            return finalizza_prosa_descrizione_sintomi(
                t,
                step1_parsed=step1_parsed,
                allow_ricompila_da_step1=False,
            )
        except Exception:
            return t

    def _strip_motivo_frame_followup(text: str) -> str:
        t = str(text or "").strip()
        if not t:
            return ""
        try:
            from core.assessment_motivo_seduta import ripulisci_abuso_motivo_consulto

            cleaned = ripulisci_abuso_motivo_consulto(t)
            if cleaned:
                t = cleaned
        except Exception:
            pass
        # Fallback: togli solo l'incipit cornice senza distruggere il corpo
        t = re.sub(
            r"(?i)^(?:come\s+motivo\s+di\s+consulto\s+)?riferisce\s+",
            "Riferisce ",
            t,
            count=1,
        )
        t = re.sub(
            r"(?i)^come\s+motivo\s+di\s+consulto\s+riferisce\s+",
            "Riferisce ",
            t,
            count=1,
        )
        return t.strip()

    def _commit_s(text: str, *, strip_followup: bool = False) -> None:
        t = _apply_final_s(text) if text else ""
        if strip_followup and t:
            t = _strip_motivo_frame_followup(t)
        chosen = _scegli_descrizione_sintomi_non_shrink(existing_ds, t)
        if chosen:
            sub["descrizione_sintomi"] = chosen

    # Follow-up: priorità alla narrazione evolutiva (non al blocco «motivo di consulto»)
    if compose_mode == "evolutiva":
        try:
            from core.narrazione_evolutiva_seduta import compila_descrizione_sintomi_coerente
            from core.step1_evolutivo import (
                arricchisci_analisi_evolutiva_thin,
                build_analisi_evolutiva_from_step1,
            )

            evo = soap.get("analisi_evolutiva")
            if not isinstance(evo, dict):
                evo = build_analisi_evolutiva_from_step1(step1_parsed)
            else:
                evo = arricchisci_analisi_evolutiva_thin(evo)
                soap["analisi_evolutiva"] = evo
            fed = compila_descrizione_sintomi_coerente(
                step1_parsed,
                evo,
                previous_soap=soap if isinstance(soap, dict) else None,
                assessment=(soap.get("assessment") if isinstance(soap, dict) else None),
            )
            if fed.strip():
                sub["descrizione_sintomi"] = fed.strip()
                return
        except Exception:
            pass
        if soap_deterministic_projection_enabled():
            fed = descrizione_sintomi_proiezione_deterministica(
                step1_parsed, compose_mode=compose_mode
            )
            if fed.strip():
                _commit_s(fed, strip_followup=True)
                return

    blocco_step1 = estrai_blocco_sintomi_riferiti_step1(step1_parsed)
    if blocco_step1:
        lev = _leviga_sintomi_da_blocco_step1(blocco_step1, step1_parsed=step1_parsed)
        if compose_mode == "evolutiva":
            lev = _strip_motivo_frame_followup(lev)
        _commit_s(lev)
        return

    if soap_deterministic_projection_enabled():
        fed = descrizione_sintomi_proiezione_deterministica(
            step1_parsed, compose_mode=compose_mode
        )
        if fed.strip():
            _commit_s(fed)
            return
    if compose_mode == "evolutiva":
        try:
            from core.narrazione_evolutiva_seduta import compila_descrizione_sintomi_coerente
            from core.step1_evolutivo import build_analisi_evolutiva_from_step1

            evo = soap.get("analisi_evolutiva")
            if not isinstance(evo, dict):
                evo = build_analisi_evolutiva_from_step1(step1_parsed)
            fed = compila_descrizione_sintomi_coerente(
                step1_parsed,
                evo,
                previous_soap=soap if isinstance(soap, dict) else None,
                assessment=(soap.get("assessment") if isinstance(soap, dict) else None),
            )
            if fed.strip():
                sub["descrizione_sintomi"] = fed.strip()
                return
        except Exception:
            pass
    try:
        from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

        fed = compila_descrizione_sintomi_da_step1(step1_parsed, spill_out=spill)
        if fed.strip():
            _commit_s(fed, strip_followup=(compose_mode == "evolutiva"))
    except Exception:
        pass
    if spill:
        try:
            from core.subjective_s_gate import spill_anamnesi_in_storia

            sub["storia_clinica"] = spill_anamnesi_in_storia(
                str(sub.get("storia_clinica") or ""), spill
            )
        except Exception:
            pass


def _leviga_sintomi_da_blocco_step1(
    testo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Levigatura leggera: il contenuto resta quello Step 1 (no ricompilazione da array)."""
    s = str(testo or "").strip()
    if not s:
        return ""
    try:
        from core.clinical_narrative_flow import (
            _finalizza_elenco_puntato_sintomi,
            _is_elenco_puntato_sintomi,
        )

        if _is_elenco_puntato_sintomi(s):
            return _finalizza_elenco_puntato_sintomi(s, step1_parsed=step1_parsed)
    except Exception:
        pass
    try:
        from core.sintomi_riferiti_narrativa import (
            depura_artefatti_privacy_altro_centro,
            depura_meta_incipit_sintomi,
        )

        s = depura_artefatti_privacy_altro_centro(s)
        s = depura_meta_incipit_sintomi(s) or s
    except Exception:
        pass
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        s = normalize_clinical_italian_orthography(s)
    except Exception:
        pass
    try:
        from core.clinical_narrative_flow import apri_prosa_voce_paziente

        s = apri_prosa_voce_paziente(s)
    except Exception:
        if s and not s.lower().startswith(("riferisce", "rispetto")):
            if s[0].islower():
                s = f"Riferisce {s[0].lower()}{s[1:]}" if len(s) > 1 else f"Riferisce {s}"
    if isinstance(step1_parsed, dict):
        grezzo = str(
            step1_parsed.get("_testo_colloquio_grezzo")
            or step1_parsed.get("testo_colloquio_grezzo")
            or step1_parsed.get("_testo_colloquio_per_tipo")
            or step1_parsed.get("testo_sorgente")
            or ""
        ).strip()
        if grezzo:
            try:
                from core.motivo_consulto_estrazione import scrub_descrizione_sintomi_da_grezzo

                s = scrub_descrizione_sintomi_da_grezzo(s, grezzo) or s
            except Exception:
                pass
    return s.strip()


def _sync_plan_da_step1(plan: Dict[str, Any], step1_parsed: Dict[str, Any]) -> None:
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return
    righe = [
        str(x).strip()
        for x in (estr.get("piano_esplicito") or [])
        if str(x).strip()
    ]
    if not righe:
        try:
            from core.prima_visita_pipeline import build_plan_prima_visita

            pv = build_plan_prima_visita(step1_parsed)
            if isinstance(pv, dict):
                for k, v in pv.items():
                    if v not in (None, "", []):
                        plan[k] = v
            return
        except Exception:
            return
    existing = plan.get("raccomandazioni_immediate")
    if not isinstance(existing, list):
        existing = [existing] if isinstance(existing, str) and existing.strip() else []
    seen = {str(x).strip().lower()[:120] for x in existing if str(x).strip()}
    merged = list(existing)
    for r in righe:
        k = r.lower()[:120]
        if k not in seen:
            seen.add(k)
            merged.append(r)
    if merged:
        plan["raccomandazioni_immediate"] = merged[:12]


def _objective_clinicamente_vuoto(obj: Any) -> bool:
    """True se O non ha reperti documentati (placeholder / narrativa S non contano)."""
    if not isinstance(obj, dict):
        return True
    try:
        from core.objective_da_grezzo import _objective_clinicamente_vuoto as _o_vuoto

        return _o_vuoto(obj)
    except Exception:
        pass
    for key in ("osservazioni_esame", "segni_clinici", "limitazioni_funzionali"):
        val = obj.get(key)
        if isinstance(val, list) and any(str(x).strip() for x in val):
            return False
        if isinstance(val, str) and val.strip():
            return False
    return True


def _sync_objective_da_step1(obj: Dict[str, Any], step1_parsed: Dict[str, Any]) -> None:
    """Se O è vuota/thin, proietta reperti Step1 + grezzo senza inventare."""
    try:
        from core.assessment_da_codici import scrub_objective_placeholders

        scrubbed = scrub_objective_placeholders({"objective": obj})
        cleaned = scrubbed.get("objective") if isinstance(scrubbed, dict) else None
        if isinstance(cleaned, dict):
            obj.clear()
            obj.update(cleaned)
    except Exception:
        pass
    grezzo = ""
    if isinstance(step1_parsed, dict):
        grezzo = str(
            step1_parsed.get("_testo_colloquio_grezzo")
            or step1_parsed.get("testo_colloquio_grezzo")
            or ""
        ).strip()
    try:
        from core.objective_da_grezzo import (
            arricchisci_objective_da_grezzo,
            estrai_reperti_da_grezzo,
            objective_thin_vs_grezzo,
        )
    except Exception:
        if not _objective_clinicamente_vuoto(obj):
            return
        arricchisci_objective_da_grezzo = None  # type: ignore
        estrai_reperti_da_grezzo = None  # type: ignore
        objective_thin_vs_grezzo = None  # type: ignore

    thin = True
    if objective_thin_vs_grezzo is not None:
        thin = objective_thin_vs_grezzo(obj, grezzo)
    else:
        thin = _objective_clinicamente_vuoto(obj)
    if not thin:
        return

    estr = step1_parsed.get("estratto_strutturato") if isinstance(step1_parsed, dict) else {}
    reperti: List[str] = []
    if isinstance(estr, dict):
        reperti = [
            str(x).strip()
            for x in (estr.get("reperti_obiettivi_terapista") or [])
            if str(x).strip()
        ]
    if grezzo and estrai_reperti_da_grezzo is not None:
        try:
            for r in estrai_reperti_da_grezzo(grezzo):
                if r not in reperti:
                    reperti.append(r)
        except Exception:
            pass
    if not reperti:
        return

    if grezzo and arricchisci_objective_da_grezzo is not None:
        try:
            arricchisci_objective_da_grezzo(
                obj, grezzo=grezzo, merge=True, solo_se_vuoto=True
            )
        except Exception:
            pass

    still_thin = _objective_clinicamente_vuoto(obj)
    if not still_thin and objective_thin_vs_grezzo is not None and grezzo:
        try:
            still_thin = objective_thin_vs_grezzo(obj, grezzo)
        except Exception:
            still_thin = False
    if not still_thin:
        return
    try:
        from core.prima_visita_pipeline import apply_objective_prima_visita

        apply_objective_prima_visita(obj, step1_parsed)
        if _objective_clinicamente_vuoto(obj):
            obj["osservazioni_esame"] = reperti[:16]
    except Exception:
        obj["osservazioni_esame"] = reperti[:16]


def _seed_problemi_da_step1_se_vuoto(
    ass: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    *,
    soap: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Recovery A: se ``problemi_clinici`` è vuota ma S/Step1 hanno sintomi,
    crea filoni minimi da testo documentato (niente diagnosi inventate).
    """
    pc = ass.get("problemi_clinici")
    if isinstance(pc, list) and any(isinstance(x, dict) and str(x.get("descrizione") or "").strip() for x in pc):
        return

    lines: List[str] = []
    estr = step1_parsed.get("estratto_strutturato") if isinstance(step1_parsed, dict) else {}
    if isinstance(estr, dict):
        for x in estr.get("sintomi_attuali") or []:
            t = str(x).strip()
            if t and len(t) >= 12:
                lines.append(t)
    if not lines and isinstance(soap, dict):
        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        ds = str((sub or {}).get("descrizione_sintomi") or "").strip()
        if ds and len(ds) >= 40:
            try:
                from core.assessment_motivo_seduta import motivo_primario_da_prosa_s

                mp = motivo_primario_da_prosa_s(ds)
                if mp and len(mp.strip()) >= 12:
                    lines.append(mp.strip()[:320])
            except Exception:
                pass
            if not lines:
                # Prendi le prime frasi cliniche della prosa S
                chunks = re.split(r"(?<=[.!?])\s+|\n+", ds)
                for ch in chunks:
                    t = str(ch).strip(" -•*\t")
                    if len(t) >= 20:
                        lines.append(t[:320])
                    if len(lines) >= 4:
                        break

    # Dedup grezzo
    seen: Set[str] = set()
    uniq: List[str] = []
    for t in lines:
        k = re.sub(r"\s+", " ", t.lower())[:100]
        if k in seen:
            continue
        seen.add(k)
        uniq.append(t)
    if not uniq:
        return

    nuovi: List[Dict[str, Any]] = []
    for i, desc in enumerate(uniq[:6], 1):
        nuovi.append(
            {
                "problema_n": i,
                "descrizione": desc,
                "tipo": "attuale",
                "gravita": "da_valutare",
                "stato_evolutivo": "non_valutabile",
                "evoluzione_sintomi": True,
                "nota": "Ricostruito da sintomi documentati (lista problemi assente nel modello)",
            }
        )
    ass["problemi_clinici"] = nuovi
    ass["_problemi_seeded_from_s"] = True


def _sync_assessment_da_step1(
    ass: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    *,
    soap: Optional[Dict[str, Any]] = None,
) -> None:
    try:
        from core.lateralita_chiarimenti_anamnesi import patch_assessment_lateralita_confermata

        patched = patch_assessment_lateralita_confermata(ass, step1_parsed)
        if isinstance(patched, dict):
            for k, v in patched.items():
                ass[k] = v
    except Exception:
        pass
    try:
        from core.assessment_referto_compose import _arricchisci_da_cmr

        _arricchisci_da_cmr(ass, step1_parsed)
    except Exception:
        pass
    _seed_problemi_da_step1_se_vuoto(ass, step1_parsed, soap=soap)

def _ensure_storia_longitudinale_se_vuota(
    soap: Dict[str, Any],
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Seduta evolutiva: se ``storia_clinica`` è vuota o tronca, reintegra dalla precedente."""
    if not isinstance(soap, dict) or not db or not paziente_id:
        return soap or {}
    try:
        from core.legacy_storia_baseline import garantisce_storia_da_soap_precedente

        return garantisce_storia_da_soap_precedente(
            soap,
            db=db,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
        )
    except Exception:
        return soap


def sync_soap_da_step1(
    soap: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
) -> Dict[str, Any]:
    """
    Allinea S, P e metadati A a Step 1 (STEP1-SYNC).

    Idempotente: sicuro a ogni persist / post-process.
    """
    if not isinstance(soap, dict) or not isinstance(step1_parsed, dict):
        return soap or {}
    step1_work = _arricchisci_step1_per_sync(
        deepcopy(step1_parsed), db=db, colloquio_id=colloquio_id
    )
    if db and colloquio_id:
        try:
            from core.anamnesi_remota_estrazione import (
                allega_transcript_grezzo_step1_inplace,
                carica_transcript_grezzo_da_db,
            )

            grezzo = carica_transcript_grezzo_da_db(db, colloquio_id)
            if grezzo:
                allega_transcript_grezzo_step1_inplace(step1_work, grezzo)
        except Exception:
            pass
    if not _step1_ha_contenuto_per_sync(step1_work):
        out = _ensure_storia_longitudinale_se_vuota(
            soap or {},
            db=db,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            step1_parsed=step1_work,
        )
        return _allinea_s_post_sync(out, step1_parsed=step1_work)
    try:
        from core.motivo_consulto_estrazione import enrich_step1_da_grezzo_inplace

        enrich_step1_da_grezzo_inplace(step1_work)
    except Exception:
        pass
    try:
        from core.step1_slot_completeness import ensure_step1_slot_completeness_inplace

        ensure_step1_slot_completeness_inplace(step1_work)
    except Exception:
        pass

    out = dict(soap)
    compose_mode = resolve_compose_mode(out, step1_work)
    sub = dict(out.get("subjective") or {}) if isinstance(out.get("subjective"), dict) else {}
    operator_lock = False
    try:
        from core.soap_step1_invariants import subjective_sintomi_editato_operatore

        operator_lock = subjective_sintomi_editato_operatore(sub)
    except Exception:
        pass

    canon = _subjective_canonico_da_step1(
        step1_work,
        compose_mode=compose_mode,
        db=db,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    )

    _sync_descrizione_sintomi(
        sub, step1_work, out, compose_mode=compose_mode, operator_lock=operator_lock
    )

    if not operator_lock:
        for key in ("descrizione_sintomi",):
            val = sub.get(key)
            if isinstance(val, str) and val.strip():
                sub[key] = val

    if not operator_lock:
        storia_can = str(canon.get("storia_clinica") or "").strip()
        storia_lock = False
        try:
            from core.soap_step1_invariants import subjective_storia_editato_operatore

            storia_lock = subjective_storia_editato_operatore(sub)
        except Exception:
            pass
        if storia_can and not storia_lock:
            sub["storia_clinica"] = storia_can
        elif not storia_lock:
            storia_estr = _storia_clinica_da_estratto(
                step1_work,
                compose_mode=compose_mode,
                db=db,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id,
            )
            if storia_estr:
                sub["storia_clinica"] = storia_estr
            elif compose_mode == "evolutiva" and db and paziente_id:
                try:
                    from core.storia_clinica_baseline import (
                        arricchisci_storia_baseline_longitudinale,
                        load_previous_soap_context,
                    )

                    prev_sc = str(
                        load_previous_soap_context(
                            db, str(paziente_id), colloquio_id_escluso=colloquio_id
                        ).get("storia")
                        or ""
                    ).strip()
                    merged = arricchisci_storia_baseline_longitudinale(
                        "",
                        prev_storia=prev_sc,
                        step1_parsed=step1_work,
                        db=db,
                        paziente_id=paziente_id,
                    )
                    if merged.strip():
                        sub["storia_clinica"] = merged.strip()
                except Exception:
                    pass

    med_can = str(canon.get("medicazioni_attuali") or "").strip()
    if not operator_lock:
        if med_can:
            sub["medicazioni_attuali"] = med_can
        elif not str(sub.get("medicazioni_attuali") or "").strip():
            estr = step1_work.get("estratto_strutturato") or {}
            if isinstance(estr, dict):
                farm = [
                    str(x).strip()
                    for x in (estr.get("farmaci_comorbidita_fattori_rischio") or [])
                    if str(x).strip()
                ]
                if farm:
                    try:
                        from core.soap_step1_invariants import scrub_medicazioni_field

                        sub["medicazioni_attuali"] = scrub_medicazioni_field(
                            "; ".join(farm[:8])
                        )
                    except Exception:
                        pass

    out["subjective"] = sub

    obj = dict(out.get("objective") or {}) if isinstance(out.get("objective"), dict) else {}
    _sync_objective_da_step1(obj, step1_work)
    out["objective"] = obj

    plan = dict(out.get("plan") or {}) if isinstance(out.get("plan"), dict) else {}
    _sync_plan_da_step1(plan, step1_work)
    out["plan"] = plan

    ass = dict(out.get("assessment") or {}) if isinstance(out.get("assessment"), dict) else {}
    _sync_assessment_da_step1(ass, step1_work, soap=out)
    out["assessment"] = ass

    out["_step1_sync_applied"] = True
    out["_step1_sync_mode"] = compose_mode
    if soap_deterministic_projection_enabled():
        out["_step1_projection_deterministic"] = True
    out = _ensure_storia_longitudinale_se_vuota(
        out,
        db=db,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
        step1_parsed=step1_work,
    )
    out = _allinea_s_post_sync(out, step1_parsed=step1_work)
    # Motori corpus unici (S finalize + canonizza O) — no path parallelo legacy
    try:
        from core.soap_corpus_gate import applica_motori_soap_corpus

        grezzo_fin = ""
        if isinstance(step1_work, dict):
            grezzo_fin = str(
                step1_work.get("_testo_colloquio_grezzo")
                or step1_work.get("testo_colloquio_grezzo")
                or ""
            ).strip()
        if not grezzo_fin:
            grezzo_fin = str(out.get("_trascrizione_riferimento") or "").strip()
        out = applica_motori_soap_corpus(
            out,
            grezzo=grezzo_fin,
            step1_parsed=step1_work,
            o_mode="consolidate",
        )
    except Exception:
        pass
    return out
