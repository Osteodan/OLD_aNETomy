# -*- coding: utf-8 -*-
"""
Facade PDF prescrizione / cartella clinica.

Dispatch per template utente:
  - ``standard``     → Scheda di Prescrizione Fisioterapica (modello storico)
  - ``sporthealth``  → Cartella SHAPE (sintesi SportHealth × aNETomy × OFI)

API pubblica compatibile con i caller esistenti.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.cartella_prescrizione_templates import (
    DEFAULT_TEMPLATE,
    TEMPLATE_SPORTHEALTH,
    TEMPLATE_STANDARD,
    is_sporthealth_template,
    normalize_cartella_template,
    resolve_cartella_template,
    template_meta,
)
from core.pdf_prescrizione_sporthealth import (
    CARTELLA_ANETOMY_FILENAME_PREFIX,
    CARTELLA_ANETOMY_NOME,
    CARTELLA_ANETOMY_SOTTOTITOLO,
    CARTELLA_OFI_KEYS,
    cartella_ofi_from_plan,
)
from core.pdf_prescrizione_sporthealth import (
    genera_pdf_prescrizione as _genera_pdf_sporthealth,
)
from core.pdf_prescrizione_sporthealth import _sintesi_clinica_blocks  # noqa: F401 — test/public helper
from core.pdf_prescrizione_standard import (
    genera_pdf_prescrizione as _genera_pdf_standard,
)

__all__ = [
    "CARTELLA_ANETOMY_FILENAME_PREFIX",
    "CARTELLA_ANETOMY_NOME",
    "CARTELLA_ANETOMY_SOTTOTITOLO",
    "CARTELLA_OFI_KEYS",
    "DEFAULT_TEMPLATE",
    "TEMPLATE_SPORTHEALTH",
    "TEMPLATE_STANDARD",
    "cartella_ofi_from_plan",
    "genera_pdf_prescrizione",
    "is_sporthealth_template",
    "normalize_cartella_template",
    "resolve_cartella_template",
    "template_meta",
    "_sintesi_clinica_blocks",
]


def genera_pdf_prescrizione(
    *,
    soap_data: Dict[str, Any],
    paziente_id: str,
    analisi_id: Any = None,
    data_documento: Optional[str] = None,
    branding_user_data: Optional[Dict[str, Any]] = None,
    db_manager: Any = None,
    user_id: Any = None,
    codici_icd: Optional[List[Any]] = None,
    anagrafica_paziente: Optional[Dict[str, Any]] = None,
    template: Optional[str] = None,
    user_dict: Optional[Dict[str, Any]] = None,
    include_proposte_ai: bool = False,
) -> Optional[bytes]:
    """
    Genera PDF bytes della scheda/cartella secondo il template risolto.

    Se ``template`` è omesso, usa sessione utente / DB / default standard.
    Default ``include_proposte_ai=False`` (PDF collega senza proposte AI).
    """
    tid = normalize_cartella_template(template) if template else resolve_cartella_template(
        user_dict=user_dict,
        user_id=user_id,
        db_manager=db_manager,
    )
    if is_sporthealth_template(tid):
        return _genera_pdf_sporthealth(
            soap_data=soap_data,
            paziente_id=paziente_id,
            analisi_id=analisi_id,
            data_documento=data_documento,
            branding_user_data=branding_user_data,
            db_manager=db_manager,
            user_id=user_id,
            codici_icd=codici_icd,
            anagrafica_paziente=anagrafica_paziente,
            include_proposte_ai=bool(include_proposte_ai),
        )
    return _genera_pdf_standard(
        soap_data=soap_data,
        paziente_id=paziente_id,
        analisi_id=analisi_id,
        data_documento=data_documento,
        branding_user_data=branding_user_data,
        db_manager=db_manager,
        user_id=user_id,
        codici_icd=codici_icd,
        include_proposte_ai=bool(include_proposte_ai),
    )
