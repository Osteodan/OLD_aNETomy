# -*- coding: utf-8 -*-
"""Tipi condivisi SOAP-BUILD v2."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.soap_build.contract import SoapBuildReport


@dataclass
class SoapBuildContext:
    """Contesto costruzione SOAP."""

    colloquio_id: Any = None
    paziente_id: Optional[str] = None
    transcript: str = ""
    step1_parsed: Optional[Dict[str, Any]] = None
    has_previous_analisi: bool = False
    is_primo_colloquio: bool = False
    integra_codici_mancanti: bool = True
    # Persist griglia/Elimina riga: non stem-merge né drop silenziosi sulla lista operatore.
    preserva_lista_operatore: bool = False
    # Data seduta (per ancorare «N giorni fa» → mese/anno della fonte).
    data_colloquio: Any = None


@dataclass
class SoapBuildResult:
    soap: Dict[str, Any]
    codici_icd: List[Dict[str, Any]]
    report: SoapBuildReport = field(default_factory=SoapBuildReport)
