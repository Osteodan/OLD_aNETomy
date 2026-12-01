"""
Servizio applicativo per la 2ª passata Gemini: sintomi / codici lato S vs problemi clinici.

Incapsula `AnalysisService.verifica_sintomi_icd_seconda_passata` così che UI, test e script
riferiscano un punto d’ingresso esplicito, distinto dall’analisi colloquio completa.
"""
from __future__ import annotations

from typing import Any


class VerificaSintomiIcdSecondaPassataService:
    """Orchestrazione della sola verifica ICD–sintomi (seconda chiamata al modello)."""

    def __init__(self, analysis_service: Any):
        self._analysis = analysis_service

    def esegui(
        self,
        *,
        testo_per_analisi: str,
        paziente_id: str,
        api_key: str,
        colloquio_id: int | None = None,
        modalita_classificazione: str = "standard",
        tipo_rilevazione_anatomica: str = "PTF,Disfunzione_Somatica,Trigger_Point",
        modello_gemini=None,
        bozza_soap=None,
        bozza_codici=None,
        tart_model=None,
        focus_problema_n=None,
    ) -> dict:
        """Ritorna lo stesso dict di `analizza_colloquio_completo` (successo, soap, codici, errori, …)."""
        return self._analysis.verifica_sintomi_icd_seconda_passata(
            testo_per_analisi,
            paziente_id,
            api_key,
            colloquio_id=colloquio_id,
            modalita_classificazione=modalita_classificazione,
            tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
            modello_gemini=modello_gemini,
            bozza_soap=bozza_soap,
            bozza_codici=bozza_codici,
            tart_model=tart_model,
            focus_problema_n=focus_problema_n,
        )
