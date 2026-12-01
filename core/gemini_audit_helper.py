"""
Registrazione unificata in audit_log_api di tutte le chiamate Gemini (consumo chiave API).
"""
from __future__ import annotations

import logging
from typing import Any, List, Optional

logger = logging.getLogger(__name__)

# ID paziente fittizio per FK quando la chiamata non è legata a una scheda clinica
PAZIENTE_ID_AUDIT_SISTEMA = "__SYSTEM_AUDIT__"


def ensure_system_audit_patient(db_manager) -> None:
    """Garantisce un record in `pazienti` per soddisfare la FK di audit_log_api."""
    if not db_manager:
        return
    try:
        with db_manager.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT OR IGNORE INTO pazienti (id, note, dati_sintetici) VALUES (?, ?, 1)",
                (
                    PAZIENTE_ID_AUDIT_SISTEMA,
                    "Record interno: audit API senza paziente collegato",
                ),
            )
            conn.commit()
    except Exception as e:
        logger.debug("ensure_system_audit_patient: %s", e)


def log_gemini_generate_content_audit(
    db_manager,
    response: Any,
    model_name: str,
    contesto: str,
    *,
    paziente_id: Optional[str] = None,
    user_id: Optional[int] = None,
    successo: bool = True,
    tempo_ms: int = 0,
    errori: Optional[List[str]] = None,
) -> None:
    """
    Registra token/costi da una risposta `generate_content` Gemini.

    `contesto` è un suffisso descrittivo (es. who_translate, vision_ematochimici);
    viene salvato in versione_api come ``{modello}::{contesto}``.
    """
    if not db_manager:
        return
    ensure_system_audit_patient(db_manager)
    from core.token_cost_tracker import TokenCostTracker
    from core.privacy_anonymizer import AuditLogger

    pid = paziente_id if paziente_id else PAZIENTE_ID_AUDIT_SISTEMA
    raw = (model_name or "gemini-2.5-flash").strip()
    base_model = raw.replace("models/", "").strip() or "gemini-2.5-flash"
    versione = f"{base_model}::{contesto}"

    td = TokenCostTracker.extract_usage_metadata(response)
    if td is None:
        td = {}

    cost_data = TokenCostTracker.calculate_cost(
        base_model,
        int(td.get("prompt_token_count") or 0),
        int(td.get("candidates_token_count") or 0),
        int(td.get("thoughts_token_count") or 0),
        int(td.get("cached_content_token_count") or 0),
    )

    audit = AuditLogger(db_manager)
    audit.log_api_call(
        pid,
        "gemini",
        versione,
        successo,
        tempo_ms,
        errori=errori,
        token_data=td if td else None,
        cost_data=cost_data,
        user_id=user_id,
    )
