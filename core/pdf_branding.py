"""
Branding PDF: footer/header canvas in base al ruolo.
- Admin: piè di pagina con dati APS (The Anatomical Network), senza logo studio personale.
- Altri ruoli: dati del professionista (footer_report, nome, struttura, logo).
"""
from __future__ import annotations

import os
from typing import Any, Dict, Optional

from core.config import Config

# Allineato a core.pdf_standard_canvas.ANETOMY_LOGO_PATHS
_ANETOMY_HEADER_LOGO_CANDIDATES = (
    "logo_anetomy_W.png",
    "ui/logo_anetomy_W.png",
)


def is_admin_role(ruolo: Optional[str]) -> bool:
    return (ruolo or "").strip().lower() == "admin"


def aps_branding_dict() -> Dict[str, Any]:
    """Dizionario compatibile con pdf_standard_canvas (footer_report multilinea, niente logo utente)."""
    t = Config.TITOLARE_TRATTAMENTO
    lines = [
        t.get("nome_completo") or "The Anatomical Network APS",
        (t.get("indirizzo") or "").strip(),
    ]
    if t.get("partita_iva"):
        lines.append(f"P.IVA: {t['partita_iva']}")
    if t.get("codice_fiscale"):
        lines.append(f"C.F.: {t['codice_fiscale']}")
    if t.get("telefono"):
        lines.append(f"Tel.: {t['telefono']}")
    if t.get("pec"):
        lines.append(f"PEC: {t['pec']}")
    if t.get("email"):
        lines.append(f"Email: {t['email']}")
    lines = [x for x in lines if x]
    return {
        "footer_report": "\n".join(lines),
        "logo_personalizzato": None,
        "nome": "",
        "cognome": "",
        "struttura": "",
        "username": "",
    }


def aps_contratto_nda_canvas_branding() -> Dict[str, Any]:
    """
    Testata + piè per Contratto co-sviluppo e NDA: APS come promotore della ricerca,
    con logo istituzionale aNETomy centrato in testata (come intestazione APS).
    """
    b = dict(aps_branding_dict())
    for path in _ANETOMY_HEADER_LOGO_CANDIDATES:
        if path and os.path.exists(path):
            b["logo_personalizzato"] = path
            break
    return b


def resolve_branding_for_canvas(
    branding: Optional[Dict[str, Any]],
    ruolo_generatore: Optional[str],
) -> Optional[Dict[str, Any]]:
    """
    Se ruolo admin → sempre dati APS in piè (e nessun logo professionista nel callback).
    Altrimenti → branding passato (referente / utente corrente).
    """
    if is_admin_role(ruolo_generatore):
        return aps_branding_dict()
    return branding
