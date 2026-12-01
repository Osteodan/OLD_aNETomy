from __future__ import annotations

from reingegnerizzazione_v2.application.colloquio_analysis_service import (
    ColloquioAnalysisServiceV2,
)


def build_colloquio_analysis_service(*, colloquio_model, analisi_model):
    """
    Factory UI -> Application per mantenere l'aggancio esplicito.
    Permette migrazione progressiva senza cambiare comportamento.
    """
    return ColloquioAnalysisServiceV2(
        colloquio_model=colloquio_model,
        analisi_model=analisi_model,
    )
