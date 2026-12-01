# -*- coding: utf-8 -*-
"""
SSOT / autorità delle fonti — Objective (O / DS-TART) e confine con P3.

## Modello di autorità

1. ``osservazioni_esame`` (note d'esame) = **SSOT** per reperti palpatori / TART.
2. Path obbligatorio TART: **note d'esame → elenco DS** (``disfunzioni_somatiche``),
   sync evidence-gated. I reperti TART **restano sempre** legati a questa acquisizione
   e al riporto in DS — **non** diventano codici P3.
3. **P3 (codici)** = solo disfunzioni di **attività** di vita (ADL / pratiche di
   movimento quotidiane e complesse), tipicamente da S o da limitazioni già in forma
   ADL — **non** derivazione da TART, test funzionali o ROM d'esame (vedi
   ``core.codici_p3_da_objective``).
4. ``segni_clinici`` / ``limitazioni_funzionali`` = viste derivate o campi non-palpatori.
   Non sono autorità per creare DS: eventuali fatti DS-determinanti devono prima
   confluire in ``osservazioni_esame`` (``confluisci_reperti_funzionali_in_note_esame``).
5. Motivazioni ICF residue su voci lock: stesso distretto di DS/note; mashup
   cross-distretto → atomizza o svuota (voci auto / non lock).

## Hook unico

``allinea_objective_ssot(soap)`` — chiamato da:

- ``consolidate_objective_sections`` — sync note→DS mid-path
- ``heal_objective_quality_inplace`` — canonizza **testo** O; **``sync_ds=False``**
  (freeze elenco DS/TART su «Pulisci testo O» — non crea/purge nodi).
  La copertura note→DS **non** è responsabilità di questo path.
- ``sanitize_soap_for_export`` / consolidate / sync O — canonizza O + **note→DS**
  (obbligatorio per ``O_NOTE_DS_GAP``: ogni reperto strutturale in note → ≥1 nodo DS)
- ``integra_codici_p3_da_objective`` — **prima** note→DS (preserve prosa; TART resta
  in DS), **poi** re-seed P3 solo da attività di vita (mai da DS/TART)

Con ``sync_ds=True`` il path passa da ``note_esame_ds_engine.allinea_ds_stabile``:
seed ``extract_exam`` + ``note_operatore`` → note canoniche → compile DS
(stabilità; vedi ``docs/NOTE_ESAME_DS_TART.md``). Con seed presente le chiavi
Gemini alias non sono autorità DS. Senza seed: harvest da tutte le chiavi O.

Testo O (segni/note/lim): **un solo** ``canonizza_objective_o`` (atomizza → classifica →
stem → laterality → render). Canonizza non tocca ``disfunzioni_somatiche``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

_FONTI_ICF_O = frozenset(
    {
        "icf_terapista",
        "funzionamento_o_a",
        "esame_obiettivo",
    }
)

_ORIGINI_P3_AUTO = frozenset(
    {
        "accorpato_nodo_regione",
        "disfunzione_somatica",
        "ds_strutturata",
        "componente_o",
        "esame_obiettivo_componente",
        "ai",
        "gemini",
        "",
    }
)

# Etichette ``region_labels_da_testo`` → chiave distretto O/ICF
_LAB_TO_DISTRETTO = {
    "collo": "cervicale",
    "dorso": "dorsale",
    "mano_polso": "polso",
    "atm_trigemino": "atm",
    "masticazione": "atm",
    "tallone": "piede",
    "gluteo": "bacino",
    "coscia": "anca",
    "sacro": "bacino",
}


def _norm(s: Any) -> str:
    return str(s or "").strip().lower()


def fingerprint_objective_ds(obj: Any) -> str:
    """Fingerprint stabile delle DS (per detect change heal/persist)."""
    if not isinstance(obj, dict):
        return ""
    ds = obj.get("disfunzioni_somatiche")
    if not isinstance(ds, list):
        return ""
    rows: List[str] = []
    for item in ds:
        if not isinstance(item, dict):
            rows.append(str(item))
            continue
        rows.append(
            "|".join(
                (
                    _norm(item.get("nodo_specifico") or item.get("nodo")),
                    _norm(item.get("origine")),
                    _norm(item.get("stato_rilevazione")),
                    _norm(item.get("note")),
                )
            )
        )
    return "\n".join(sorted(rows))


def _distretto_canonico(lab: str) -> str:
    s = _norm(lab)
    if not s:
        return ""
    return _LAB_TO_DISTRETTO.get(s, s)


def _distretti_da_testo(text: str) -> Set[str]:
    blob = str(text or "").strip()
    if not blob:
        return set()
    out: Set[str] = set()
    try:
        from core.codici_pdf_distretto import regione_anatomica_key

        k = regione_anatomica_key({"condizione": blob})
        if k:
            out.add(_distretto_canonico(k))
    except Exception:
        pass
    try:
        from core.codici_problema_n_geo import region_labels_da_testo

        for lab in region_labels_da_testo(blob):
            out.add(_distretto_canonico(lab))
    except Exception:
        pass
    return {x for x in out if x}


def _distretto_voce_icf(item: dict) -> str:
    if not isinstance(item, dict):
        return ""
    for fld in ("distretto_icf", "regione_anatomica", "localizzazione_distretto"):
        raw = _norm(item.get(fld))
        if raw:
            return _distretto_canonico(raw)
    try:
        from core.codici_pdf_distretto import regione_anatomica_key

        k = regione_anatomica_key(
            {
                "condizione": str(item.get("condizione") or ""),
                "distretto_icf": str(item.get("distretto_icf") or ""),
                "regione_anatomica": str(item.get("regione_anatomica") or ""),
            }
        )
        if k:
            return _distretto_canonico(k)
    except Exception:
        pass
    return ""


def _voce_icf_o_sanitizzabile(item: dict) -> bool:
    if not isinstance(item, dict):
        return False
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return False
    except Exception:
        pass
    if item.get("confermato_umano") or _norm(item.get("stato_pipeline")) == "confermato_umano":
        return False
    fonte = _norm(item.get("fonte_codifica"))
    if fonte and fonte not in _FONTI_ICF_O:
        return False
    orig = _norm(item.get("origine_codifica"))
    if orig and orig not in _ORIGINI_P3_AUTO and fonte not in _FONTI_ICF_O:
        return False
    # Manuale esplicito: non toccare
    stato = _norm(item.get("stato_rilevazione"))
    if "manuale" in stato and "automatica" not in stato:
        return False
    return True


def sanitizza_motivazioni_icf_o_cross_distretto(
    codici: Any,
    *,
    soap: Optional[Dict[str, Any]] = None,
) -> int:
    """
    Atomizza / svuota motivazioni ICF O con distretti alieni rispetto alla riga.

    Riusa lo splitter mashup di ``codici_coerenza_clinica`` quando possibile.
    Ritorna il numero di voci modificate.
    """
    _ = soap  # riservato: eventuale ancora a note/DS dello stesso distretto
    if not isinstance(codici, list):
        return 0
    changed = 0
    for item in codici:
        if not _voce_icf_o_sanitizzabile(item):
            continue
        dist = _distretto_voce_icf(item)
        mot = str(item.get("motivazione") or "").strip()
        if not dist or not mot:
            continue
        labs = _distretti_da_testo(mot)
        if not labs:
            continue
        # Solo distretto proprio → ok
        if labs == {dist} or (dist in labs and len(labs) == 1):
            continue
        # Mashup: tenta atomizzazione al distretto della riga
        atom = mot
        try:
            from core.codici_coerenza_clinica import _atomizza_frase_per_lab

            atom = _atomizza_frase_per_lab(mot, dist) or mot
        except Exception:
            atom = mot
        atom_labs = _distretti_da_testo(atom) if atom != mot else labs
        if atom != mot and dist in atom_labs and not (atom_labs - {dist}):
            item["motivazione"] = atom
            changed += 1
            continue
        # Motivazione ancora cross-distretto o senza ancora sul distretto riga → svuota
        if dist not in labs or (labs - {dist}):
            # Se il distretto proprio non compare affatto, o restano alieni: motivazione non affidabile
            if dist not in labs or (atom == mot and (labs - {dist})):
                item["motivazione"] = ""
                # citazione esame con stesso mashup: allinea
                cit = str(item.get("citazione_esame") or "").strip()
                if cit and (_distretti_da_testo(cit) - {dist}):
                    item["citazione_esame"] = None
                changed += 1
    return changed


def sanitizza_icf_o_in_soap(soap: Dict[str, Any]) -> int:
    """Sanitizza motivazioni ICF O su ``soap['codici_icd']`` / ``codici`` se presenti."""
    if not isinstance(soap, dict):
        return 0
    total = 0
    for key in ("codici_icd", "codici"):
        raw = soap.get(key)
        if isinstance(raw, list):
            total += sanitizza_motivazioni_icf_o_cross_distretto(raw, soap=soap)
    return total


def allinea_objective_ssot(
    soap: Dict[str, Any],
    *,
    master_df: Any = None,
    scrub: bool = True,
    sync_ds: bool = True,
    sanitize_icf: bool = True,
    preserve_prosa: bool = False,
    grezzo: str = "",
    note_operatore: str = "",
) -> Dict[str, Any]:
    """
    Allinea O al modello SSOT (in-place sul dict ``soap``).

    Ordine:
      1. ``canonizza_objective_o`` (opzionale; skip se ``preserve_prosa``) — una volta
      2. seed note da extract_exam + note_operatore (se presenti) + sync note→DS
      3. riallineamento ruoli leggero post-sync (no secondo formatta)
      4. sanitizza motivazioni ICF O cross-distretto (opzionale)

    ``grezzo`` / ``note_operatore``: fonti seed DS stabili (altrimenti da metadati soap).
    """
    if not isinstance(soap, dict):
        return soap
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return soap

    if scrub and not preserve_prosa:
        try:
            from core.soap_output_polish import canonizza_objective_o

            canonizza_objective_o(obj)
        except Exception:
            pass

    if sync_ds:
        try:
            from core.ds_da_note_esame import (
                applica_politica_ds_gemini_anamnesi_in_soap,
                load_master_df_default,
                sync_osservazioni_esame_a_disfunzioni_somatiche,
            )
            from core.note_esame_ds_engine import allinea_ds_stabile

            df = master_df if master_df is not None else load_master_df_default()
            # Motore dedicato: seed extract_exam+note → note canoniche → DS.
            # preserve_prosa: non materializzare/promuovere (freeze testo note).
            if preserve_prosa:
                synced = sync_osservazioni_esame_a_disfunzioni_somatiche(
                    soap,
                    master_df=df,
                    promuovi_in_note=False,
                )
            else:
                synced = allinea_ds_stabile(
                    soap,
                    master_df=df,
                    materialize=True,
                    grezzo=grezzo,
                    note_operatore=note_operatore,
                    seed=True,
                )
            if isinstance(synced, dict) and isinstance(synced.get("objective"), dict):
                new_obj = synced["objective"]
                # Sync deep-copia l'objective: aggiorna IN-PLACE il dict già
                # referenziato da UI/Salva (`nuovo_obj`), altrimenti il caller
                # persiste la lista DS pre-sync (es. manca Fascia cervicale).
                if isinstance(obj, dict) and obj is not new_obj:
                    obj.clear()
                    obj.update(new_obj)
                    soap["objective"] = obj
                    if "obiettivo" in soap:
                        soap["obiettivo"] = obj
                else:
                    soap["objective"] = new_obj
                    if "obiettivo" in soap:
                        soap["obiettivo"] = new_obj
                    obj = new_obj
            applica_politica_ds_gemini_anamnesi_in_soap(soap)
        except Exception:
            pass

    # Sync può alterare note/DS: una sola ri-canonizza (stesso entrypoint, no catena
    # riallinea+render separata).
    if sync_ds and scrub and not preserve_prosa:
        try:
            from core.soap_output_polish import canonizza_objective_o

            obj = soap.get("objective")
            if isinstance(obj, dict):
                canonizza_objective_o(obj)
        except Exception:
            pass

    if sanitize_icf:
        try:
            sanitizza_icf_o_in_soap(soap)
        except Exception:
            pass

    return soap


def descrizione_autorita_objective_it() -> str:
    """Testo breve IT per UI/help (modello autorità O / DS / P3)."""
    return (
        "Note d'esame = fonte unica per reperti palpatori e TART → elenco DS. "
        "Path TART: harvest finding → note canoniche → DS (stabile; non P3). "
        "Stesso grezzo+note operatore → stessa lista DS (bug se diverge). "
        "P3 = solo ADL, non test/TART. Chiavi Gemini alias non sono autorità. "
        "Testo O: solo canonizza_objective_o (heal/sync/export). "
        "Vedi docs/NOTE_ESAME_DS_TART.md. "
        "Regressione: pytest tests/test_soap_ssot_objective.py "
        "tests/test_note_esame_ds_engine.py."
    )
