# -*- coding: utf-8 -*-
"""
Catalogo regole di conformità SOAP (motore di controllo).

Ogni regola ha:
  - ``code`` stabile (stesso del gate / apprendimento);
  - ``vietato``: cosa non si può scrivere;
  - ``azione``: cosa fare invece;
  - ``severita`` di default;
  - ``builtin``: nota al motore anche senza hit di apprendimento.

I rimedi applicano queste regole; il gate le riconosce *prima* della pulizia
così l'apprendimento vede la violazione, non solo il testo già sanificato.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

# --- Codici (allineati a soap_conformita_gate) ---
ANAM_FRAMMENTO = "ANAM_FRAMMENTO"
ANAM_LATO_PLACEHOLDER = "ANAM_LATO_PLACEHOLDER"
ANAM_TRAUMA_DUPLICATO = "ANAM_TRAUMA_DUPLICATO"
ANAM_MASHUP_FISIO_IMAGING = "ANAM_MASHUP_FISIO_IMAGING"
ANAM_DIAGNOSI_IMAGING_MASH = "ANAM_DIAGNOSI_IMAGING_MASH"
ANAM_IMAGING_DUPLICATO = "ANAM_IMAGING_DUPLICATO"

REGOLE_ANAMNESI: Tuple[Dict[str, Any], ...] = (
    {
        "code": ANAM_FRAMMENTO,
        "ambito": "storia_clinica",
        "severita": "hard",
        "builtin": True,
        "titolo": "Bullet APR deve essere un atomo clinico autonomo",
        "vietato": (
            "Frammenti, relative orfane, coda di mashup: «Prima dell'incidente», "
            "«Il quale ha diagnosticato…», «Dopo l'incidente», «per cui», timing nudo."
        ),
        "azione": "Non scrivere la riga. Unire al fatto precedente o omettere.",
        "esempi_vietati": (
            "Prima dell'incidente",
            "Il quale ha diagnosticato capsulite del primo dito del piede",
        ),
    },
    {
        "code": ANAM_LATO_PLACEHOLDER,
        "ambito": "storia_clinica",
        "severita": "hard",
        "builtin": True,
        "titolo": "Mai (lato?) se il lato è già nel bullet o è assente dal grezzo",
        "vietato": (
            "Accodare «(lato?)» a un atomo che ha già destro/sinistra/dx/sx, "
            "o inventare il placeholder su sede senza lateralità attestata."
        ),
        "azione": (
            "In APR non usare mai «(lato?)»: se il lato è nel testo tienilo; "
            "se il grezzo non lo attesta ometti il lato (il terapista chiarisce in UI)."
        ),
        "esempi_vietati": (
            "Da bambino si è rotto il braccio destro (lato?) (radio-ulna)",
            "Distorsione di caviglia sinistra (lato?)",
        ),
    },
    {
        "code": ANAM_TRAUMA_DUPLICATO,
        "ambito": "storia_clinica",
        "severita": "hard",
        "builtin": True,
        "titolo": "Un evento traumatico = un bullet",
        "vietato": (
            "Due righe per lo stesso trauma/arto (es. frattura radio-ulna da bambino "
            "e «frattura scomposta… braccio destro storto»)."
        ),
        "azione": "Tenere l'atomo più completo; non sdoppiare esiti dello stesso evento.",
        "esempi_vietati": (
            "rotto il braccio destro (radio-ulna) + Frattura scomposta… braccio destro",
        ),
    },
    {
        "code": ANAM_MASHUP_FISIO_IMAGING,
        "ambito": "storia_clinica",
        "severita": "hard",
        "builtin": True,
        "titolo": "Percorso di cure ≠ imaging nello stesso bullet",
        "vietato": "Fisioterapia/riabilitazione e RM/RX/eco fusi in una riga.",
        "azione": "Due atomi: percorso di cure | esame.",
        "esempi_vietati": (),
    },
    {
        "code": ANAM_DIAGNOSI_IMAGING_MASH,
        "ambito": "storia_clinica",
        "severita": "hard",
        "builtin": True,
        "titolo": "Diagnosi e referto imaging spezzati",
        "vietato": "«diagnosticata come X, e una risonanza ha evidenziato Y» in un solo bullet.",
        "azione": "Atomo diagnosi | atomo RM/RX.",
        "esempi_vietati": (),
    },
    {
        "code": ANAM_IMAGING_DUPLICATO,
        "ambito": "storia_clinica",
        "severita": "hard",
        "builtin": True,
        "titolo": "Niente esame imaging duplicato",
        "vietato": "Stesso RM/RX/eco (distretto/livello) ripetuto.",
        "azione": "Una riga, la più informativa.",
        "esempi_vietati": (),
    },
)


def regola_per_code(code: str) -> Optional[Dict[str, Any]]:
    c = (code or "").strip()
    for r in REGOLE_ANAMNESI:
        if r["code"] == c:
            return dict(r)
    return None


def codici_regole_builtin() -> List[str]:
    return [str(r["code"]) for r in REGOLE_ANAMNESI if r.get("builtin")]


def severita_builtin() -> Dict[str, str]:
    return {
        str(r["code"]): str(r.get("severita") or "hard")
        for r in REGOLE_ANAMNESI
        if r.get("builtin")
    }


def blocco_prompt_regole_anamnesi() -> str:
    """Testo da iniettare nei prompt LLM: vieta le scritture che il gate punisce."""
    lines = [
        "**Regole APR / `storia_clinica` (motore di conformità — non violare):**",
    ]
    for r in REGOLE_ANAMNESI:
        if r.get("ambito") != "storia_clinica":
            continue
        lines.append(
            f"- `{r['code']}` {r['titolo']}. **Vietato:** {r['vietato']} "
            f"**Invece:** {r['azione']}"
        )
    return "\n".join(lines)


def assicura_regole_builtin_apprendimento() -> int:
    """
    Semina i pattern builtin come Approved (il motore «conosce» le regole
    anche al primo colloquio, senza attendere 3 hit).
    """
    try:
        from core.soap_conformita_apprendimento import assicura_pattern_builtin
    except Exception:
        return 0
    seeded = 0
    for r in REGOLE_ANAMNESI:
        if not r.get("builtin"):
            continue
        if assicura_pattern_builtin(
            str(r["code"]),
            messaggio=f"{r['titolo']}. Vietato: {r['vietato']}",
            severita=str(r.get("severita") or "hard"),
        ):
            seeded += 1
    return seeded
