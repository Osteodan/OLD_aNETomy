# -*- coding: utf-8 -*-
"""
Organizzazione clinica a strati (modello ospedaliero) per aNETomy.

Allinea acquisizione → SOAP → Codici:

  1. Motivo / HPI (SOCRATES)     → P1  attuale, voce paziente
  2. Anamnesi (remota/croniche) → P2  baseline / pregresso
  3. Esame obiettivo            → P3  ICF terapista / DS
  4. Codifica WHO               → risoluzione deterministica su P1–P3

SOCRATES governa solo lo strato 1 (precisione HPI), non P2 né P3.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

STRATO_HPI = "hpi_p1"
STRATO_ANAMNESI = "anamnesi_p2"
STRATO_ESAME = "esame_p3"
STRATO_CODIFICA = "codifica"

# Allineati a ``codici_ambito_clinico``.
AMBITO_P1 = "dinamici"
AMBITO_P2 = "costanti"
AMBITO_P3 = "valutazione_o"

STRATI_OSPEDALE: Tuple[Dict[str, str], ...] = (
    {
        "id": STRATO_HPI,
        "ordine": "1",
        "titolo_breve": "Motivo di oggi (HPI)",
        "titolo_ui": "P1 — Motivo e sintomi attuali (HPI / SOCRATES)",
        "caption": (
            "Ciò che il paziente riferisce oggi: sede + carattere clinico (minimo SOCRATES). "
            "Alimenta VAS/check-in e codici <code>sintomi_anamnesi</code> / <code>icf_paziente</code>."
        ),
        "fonte": "S · Sintomi riferiti",
        "blocco_codici": "P1",
        "scope_key": "motivo_seduta",
    },
    {
        "id": STRATO_ANAMNESI,
        "ordine": "2",
        "titolo_breve": "Anamnesi / baseline",
        "titolo_ui": "P2 — Anamnesi (traumi · chirurgia · croniche · farmaci)",
        "caption": (
            "Pregresso stabile da Storia clinica: non è il motivo VAS di oggi. "
            "Codici <code>baseline_master</code> / <code>prima_seduta_anamnesi</code>, tipo pregresso."
        ),
        "fonte": "S · Storia clinica",
        "blocco_codici": "P2",
        "scope_key": "baseline_cronica",
    },
    {
        "id": STRATO_ESAME,
        "ordine": "3",
        "titolo_breve": "Esame obiettivo",
        "titolo_ui": "P3 — Esame (reperti terapista)",
        "caption": (
            "ROM, rigidità rilevata, DS/TART: voce del terapista, non «riferisce il paziente». "
            "Solo ICF <code>icf_terapista</code> / funzionamento O."
        ),
        "fonte": "O · Esame / DS",
        "blocco_codici": "P3",
        "scope_key": "valutazione_o",
    },
    {
        "id": STRATO_CODIFICA,
        "ordine": "4",
        "titolo_breve": "Codifica",
        "titolo_ui": "Codici & VAS",
        "caption": (
            "Risoluzione deterministica ICD‑11 / ICF / OSICS dagli strati 1–3. "
            "Ricalcola da S dopo aver separato sintomi, anamnesi ed esame."
        ),
        "fonte": "Codici & VAS",
        "blocco_codici": "—",
        "scope_key": "all",
    },
)


def meta_strato(strato_id: str) -> Optional[Dict[str, str]]:
    for s in STRATI_OSPEDALE:
        if s["id"] == strato_id:
            return s
    return None


def meta_blocco_codici_ui() -> Tuple[Dict[str, str], ...]:
    """Metadati P1/P2/P3 per Codici & VAS (senza lo strato «codifica»)."""
    out: List[Dict[str, str]] = []
    for s in STRATI_OSPEDALE:
        if s["id"] == STRATO_CODIFICA:
            continue
        out.append(
            {
                "ambito": {
                    STRATO_HPI: AMBITO_P1,
                    STRATO_ANAMNESI: AMBITO_P2,
                    STRATO_ESAME: AMBITO_P3,
                }[s["id"]],
                "scope_key": s["scope_key"],
                "titolo": s["titolo_ui"],
                "caption": s["caption"].replace("<code>", "").replace("</code>", ""),
                "strato_id": s["id"],
            }
        )
    return tuple(out)


def guide_items_html() -> str:
    """Voci HTML per ``layout_kit.guide_banner``."""
    items = []
    for s in STRATI_OSPEDALE:
        items.append(
            f"<li><b>{s['ordine']}. {s['titolo_breve']}</b> "
            f"({s['fonte']}) → {s['blocco_codici']}</li>"
        )
    return "".join(items)


def guide_body_html() -> str:
    return (
        "Acquisizione a strati come in ambulatorio/ospedale: "
        "prima i sintomi di oggi (SOCRATES), poi l’anamnesi, poi l’esame, infine i codici. "
        "Non mischiare reperti O nei sintomi paziente, né baseline nel VAS."
    )


def stato_socrates_da_testo(testo: str) -> Dict[str, Any]:
    """
    Stato HPI/SOCRATES su un blob clinico (etichetta o condizione P1).

    Returns
    -------
    dict con chiavi: preciso, completezza (0–8), slots, etichetta
    """
    empty = {
        "preciso": False,
        "completezza": 0,
        "slots": {},
        "etichetta": "",
        "label_ui": "SOCRATES incompleto",
    }
    t = str(testo or "").strip()
    if not t:
        return empty
    try:
        from core.sintomo_principale import (
            completezza_socrates,
            e_sintomo_preciso_socrates,
            estrai_slot_socrates,
            etichetta_problema_corta,
        )

        slots = estrai_slot_socrates(t)
        n = completezza_socrates(slots)
        preciso = e_sintomo_preciso_socrates(t, slots)
        et = ""
        try:
            et = etichetta_problema_corta(t) or ""
        except Exception:
            et = ""
        if preciso:
            label = f"SOCRATES ok ({n}/8)"
        elif slots.get("site") or slots.get("character"):
            label = f"SOCRATES parziale ({n}/8)"
        else:
            label = "SOCRATES incompleto"
        return {
            "preciso": preciso,
            "completezza": n,
            "slots": slots,
            "etichetta": et,
            "label_ui": label,
        }
    except Exception:
        return empty


def annota_socrates_su_voce_p1(codice: Dict[str, Any]) -> Dict[str, Any]:
    """Aggiunge ``socrates_*`` su una voce P1 (non muta se non dict)."""
    if not isinstance(codice, dict):
        return codice
    blob = " ".join(
        str(codice.get(k) or "")
        for k in (
            "condizione",
            "descrizione_codice",
            "descrizione",
            "motivazione",
            "citazione_colloquio",
        )
    )
    st = stato_socrates_da_testo(blob)
    out = dict(codice)
    out["socrates_preciso"] = bool(st["preciso"])
    out["socrates_completezza"] = int(st["completezza"] or 0)
    out["socrates_label"] = st["label_ui"]
    if st.get("slots"):
        out["socrates_slots"] = st["slots"]
    return out


def voce_ammessa_in_checkin_vas(codice: Dict[str, Any]) -> bool:
    """True solo per voci P1 paziente (non baseline, non esame O, non hallux da reperto)."""
    if not isinstance(codice, dict):
        return False
    fc = str(codice.get("fonte_codifica") or "").strip().lower()
    if fc in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
        return False
    if fc in ("baseline_master", "prima_seduta_anamnesi") or fc.startswith("core_anamnesi"):
        return False
    if str(codice.get("tipo") or "").strip().lower() == "pregresso" and fc not in (
        "sintomi_anamnesi",
        "icf_paziente",
        "",
    ):
        return False
    try:
        from core.attribuzione_s_o_reperti import (
            condizione_e_hallux_rigidus_da_esame,
            e_reperto_alluce_rigido,
        )

        blob = " ".join(
            str(codice.get(k) or "")
            for k in ("condizione", "descrizione", "descrizione_codice", "motivazione")
        )
        if condizione_e_hallux_rigidus_da_esame(blob) or e_reperto_alluce_rigido(blob):
            return False
    except Exception:
        pass
    return True
