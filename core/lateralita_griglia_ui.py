# -*- coding: utf-8 -*-
"""Logica pura della griglia lateralità / anamnesi (senza Streamlit)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence


def normalizza_lato_griglia(raw: Any) -> str:
    """Normalizza etichette UI / select verso sinistra|destra|bilaterale."""
    s = str(raw or "").strip().lower()
    if s in ("—", "-", "nessuno", "n/a", "na", "", "scegli…", "scegli..."):
        return ""
    if s in ("sinistro/a", "sinistro", "sinistra", "sx", "sn", "↤ sinistro/a"):
        return "sinistra"
    if s in ("destro/a", "destro", "destra", "dx", "destro/a ↦"):
        return "destra"
    if s in ("bilaterale", "↔ bilaterale", "bilateralmente", "entrambi", "entrambe"):
        return "bilaterale"
    return ""


def etichetta_lato_griglia(lato: str) -> str:
    """Etichetta breve per colonne/pulsanti."""
    k = normalizza_lato_griglia(lato)
    return {
        "sinistra": "Sinistro/a",
        "destra": "Destro/a",
        "bilaterale": "Bilaterale",
    }.get(k, "")


OPZIONI_LATO_GRIGLIA = ("Sinistro/a", "Bilaterale", "Destro/a")


def chiave_cronologica_riga_griglia(testo: str) -> tuple:
    """Chiave di ordinamento: eventi più precoci prima (euristica IT)."""
    try:
        from core.anamnesi_master_core import _chiave_ordinamento_anamnesi_remota

        return _chiave_ordinamento_anamnesi_remota(str(testo or ""))
    except Exception:
        return (2, 50, str(testo or "").lower(), str(testo or ""))


def ordina_righe_griglia_cronologica(
    rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Ordina le righe della griglia in senso cronologico (infanzia → età → eventi).

    A parità di età: prima «da confermare», poi confermati, poi solo-anamnesi.
    """

    def _rank_stato(row: Dict[str, Any]) -> int:
        if not isinstance(row, dict):
            return 3
        if row.get("_pending"):
            return 0
        if row.get("_orig_lato"):
            return 1
        return 2

    return sorted(
        list(rows or []),
        key=lambda r: (
            chiave_cronologica_riga_griglia(str((r or {}).get("Frase") or "")),
            _rank_stato(r if isinstance(r, dict) else {}),
            str((r or {}).get("Distretto") or "").lower(),
        ),
    )


def pulisci_testo_evento_anamnesi(testo: str) -> str:
    """Normalizza testo inserito dall'operatore per anamnesi remota."""
    s = re.sub(r"\s+", " ", str(testo or "").strip())
    s = s.lstrip("-•* ").strip()
    if not s:
        return ""
    if s[0].islower():
        s = s[0].upper() + s[1:]
    return s[:220]


def diff_righe_griglia_lateralita(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Estrae solo le righe con modifica da applicare.

    Ogni item: ``{distretto, cid, ambito, frase, lato, azione}`` dove
    ``azione`` è ``"lato"`` o ``"testo"``.
    """
    out: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        dist = str(row.get("_distretto") or row.get("Distretto") or "").strip().lower()
        if not dist:
            continue
        cid = str(row.get("_cid") or dist)
        ambito = str(row.get("_ambito") or "")
        frase = str(row.get("Frase") or "").strip()
        orig_frase = str(row.get("_orig_frase") or "").strip()
        orig_lato = normalizza_lato_griglia(row.get("_orig_lato"))
        lato = normalizza_lato_griglia(row.get("Lato") or row.get("Lateralità"))

        if lato and lato != orig_lato:
            out.append(
                {
                    "distretto": dist,
                    "cid": cid,
                    "ambito": ambito,
                    "frase": frase or orig_frase,
                    "lato": lato,
                    "azione": "lato",
                }
            )
            continue
        if frase and frase != orig_frase:
            out.append(
                {
                    "distretto": dist,
                    "cid": cid,
                    "ambito": ambito,
                    "frase": frase,
                    "lato": "",
                    "azione": "testo",
                }
            )
    return out


def messaggio_esito_griglia_lateralita(
    n_lato: int,
    n_testo: int,
    *,
    errori: Optional[List[str]] = None,
    messaggio_singolo: str = "",
) -> Dict[str, Any]:
    """Messaggio aggregato post-salvataggio griglia."""
    errori = list(errori or [])
    if errori and not (n_lato or n_testo):
        return {"ok": False, "error": "; ".join(errori[:3])}
    if not (n_lato or n_testo):
        return {
            "ok": True,
            "message": "Nessuna modifica da applicare (seleziona un **Lato** o modifica la frase).",
            "flash_level": "info",
        }
    if messaggio_singolo and n_lato == 1 and n_testo == 0 and not errori:
        return {"ok": True, "message": messaggio_singolo, "flash_level": "success"}
    parti = []
    if n_lato:
        parti.append(f"{n_lato} lateralità confermata/e")
    if n_testo:
        parti.append(f"{n_testo} testo/i aggiornato/i")
    msg = "Griglia lateralità: " + ", ".join(parti) + "."
    if errori:
        msg += f" ({len(errori)} errore/i: {errori[0]})"
    return {
        "ok": True,
        "message": msg,
        "flash_level": "success" if not errori else "warning",
    }
