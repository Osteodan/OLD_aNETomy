from __future__ import annotations

import logging
from datetime import datetime
from typing import Any


class ColloquioAnalysisServiceV2:
    """
    Servizio applicativo V2 per operazioni colloquio/analisi.

    Nota: questo modulo e framework-agnostic (non usa Streamlit) e puo essere
    richiamato dalla UI senza cambiare la logica di business.
    """

    def __init__(self, *, colloquio_model, analisi_model):
        self.colloquio_model = colloquio_model
        self.analisi_model = analisi_model
        self._logger = logging.getLogger(__name__)

    def salva_analisi_colloquio(self, *, colloquio_id: int, paziente_id: str, risultati: dict[str, Any]) -> None:
        """Persistenza analisi SOAP/codici con fallback sicuro se analisi_model mancante."""
        if not self.analisi_model:
            return
        self.analisi_model.salva_analisi_colloquio(
            colloquio_id=colloquio_id,
            paziente_id=paziente_id,
            soap_analysis=risultati.get("analisi_soap"),
            codici_icd=risultati.get("codici_icd", []),
            tempo_analisi=risultati.get("tempo_impiegato", 0),
            score_complessita=risultati.get("score_complessita"),
            clinical_source_json=risultati.get("clinical_source_json"),
        )

    def marca_data_analisi_colloquio(self, colloquio_id: int) -> None:
        """Aggiorna timestamp data_analisi sulla tabella colloqui."""
        with self.colloquio_model.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE colloqui
                SET data_analisi = ?
                WHERE id = ?
                """,
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), colloquio_id),
            )
            conn.commit()

    def aggiorna_note_operatore(
        self,
        *,
        colloquio_id: int,
        note_aggiuntive: str | None,
        allow_empty: bool = False,
    ) -> None:
        """Aggiorna note operatore.

        Di default salva solo se valorizzate (non sovrascrive con vuoto).
        Con ``allow_empty=True`` persiste anche stringa vuota (es. form profilo pre-analisi).
        """
        if not note_aggiuntive and not allow_empty:
            return
        value = (str(note_aggiuntive).strip() if note_aggiuntive else "") or None
        with self.colloquio_model.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE colloqui SET note_operatore = ? WHERE id = ?
                """,
                (value, colloquio_id),
            )
            conn.commit()

    def anonimizza_testo_colloquio(
        self,
        *,
        testo: str,
        paziente_id: str | None,
        data_riferimento: datetime,
        log_context: str = "salvataggio",
    ) -> tuple[str, int]:
        """Anonimizza testo con fallback al testo originale in caso di errore. Ritorna (testo, n. sostituzioni)."""
        testo = self.strip_compose_analisi_footer(testo or "")
        try:
            from core.colloquio_grezzo_repair import repair_grezzo_anonymization_artifacts

            testo, _ = repair_grezzo_anonymization_artifacts(testo)
        except Exception:
            pass
        try:
            from core.privacy_anonymizer import PrivacyAnonymizer

            anonymizer = PrivacyAnonymizer()
            testo_anonimizzato, substitutions = anonymizer.anonymize_text(
                testo,
                paziente_id,
                data_riferimento=data_riferimento,
            )
            n = len(substitutions) if substitutions else 0
            return testo_anonimizzato.strip(), n
        except Exception as exc:
            self._logger.error("Errore anonimizzazione durante %s: %s", log_context, exc)
            return (testo or "").strip(), 0

    @staticmethod
    def compose_testo_per_analisi(testo_colloquio: str, note_aggiuntive: str | None) -> str:
        """Compone il payload testuale per analisi, includendo eventuali note operatore.

        Blocco etichettato CLINICO (alias NOTE AGGIUNTIVE) per Gemini + post-process
        facts (split → ``note_cliniche`` → O/A/P). Il dialogo sopra resta voce paziente.
        """
        if not note_aggiuntive or not note_aggiuntive.strip():
            return testo_colloquio
        return f"""{testo_colloquio}

═══════════════════════════════════════════════════════════════════════════════════
NOTE AGGIUNTIVE DELL'OPERATORE:
CLINICO (reinterpretazione terapista — osservazioni O, ipotesi A, piano P; non inventare):
═══════════════════════════════════════════════════════════════════════════════════
{note_aggiuntive.strip()}
═══════════════════════════════════════════════════════════════════════════════════
"""

    @staticmethod
    def strip_compose_analisi_footer(testo: str) -> str:
        """Rimuove il blocco note composto per Gemini se finito per errore nel grezzo."""
        t = (testo or "").strip()
        marker = "NOTE AGGIUNTIVE DELL'OPERATORE:"
        sep = "═══════════════════════════════════════════════════════════════════════════════════"
        if marker not in t and sep not in t:
            return t
        idx = t.find(sep)
        if idx > 0:
            return t[:idx].rstrip()
        idx = t.find(marker)
        if idx > 0:
            return t[:idx].rstrip()
        return t

    def get_paziente_id_da_colloquio(self, colloquio_id: int) -> str | None:
        """Recupera paziente_id associato al colloquio."""
        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
        if not colloquio:
            return None
        return colloquio.get("paziente_id")
