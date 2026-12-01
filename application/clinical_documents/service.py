"""
Persistenza sicura di documenti clinici pre-redatti (nessun nome file originale in chiaro nel path).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from application.clinical_documents.policy import extension_for_mime, validate_clinical_upload

logger = logging.getLogger(__name__)


def _inbox_root() -> Path:
    root = os.getenv("CLINICAL_UPLOAD_ROOT", "data/clinical_api_inbox").strip()
    return Path(root)


@dataclass
class IngestResult:
    document_id: str
    relative_path: str
    content_sha256: str
    size_bytes: int
    mime: str
    received_at: str

    def as_public_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        return d


class ClinicalDocumentIngestionService:
    def __init__(self, *, user_id: int) -> None:
        self.user_id = user_id

    def ingest(
        self,
        raw: bytes,
        *,
        declared_content_type: Optional[str],
        document_category: str,
        client_redaction_attested: bool,
        redaction_notes: Optional[str],
        original_filename_hint: Optional[str],
    ) -> IngestResult:
        ok, mime, err = validate_clinical_upload(raw, declared_content_type=declared_content_type)
        if not ok:
            raise ValueError(err)

        if not client_redaction_attested:
            raise ValueError(
                "È obbligatorio attestare che nome, cognome e data di nascita siano stati "
                "rimossi o oscurati sul client prima dell'upload (solo dati clinici)."
            )

        cat = (document_category or "").strip().lower()
        if cat not in ("ematochimico", "radiologico", "altro"):
            raise ValueError("document_category deve essere ematochimico, radiologico o altro")

        ext = extension_for_mime(mime)
        if not ext:
            raise ValueError("Estensione non deducibile dal MIME")

        doc_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        day = now.strftime("%Y-%m")
        rel_dir = Path(day) / str(self.user_id)
        base = _inbox_root() / rel_dir
        base.mkdir(parents=True, exist_ok=True)

        safe_name = f"{doc_id}{ext}"
        full_path = base / safe_name
        full_path.write_bytes(raw)

        h = hashlib.sha256(raw).hexdigest()

        meta: Dict[str, Any] = {
            "document_id": doc_id,
            "user_id": self.user_id,
            "category": cat,
            "mime": mime,
            "size_bytes": len(raw),
            "sha256": h,
            "received_at": now.isoformat(),
            "client_redaction_attested": bool(client_redaction_attested),
            "redaction_notes": (redaction_notes or "")[:2000],
        }
        if original_filename_hint:
            # Mai loggare o memorizzare il nome originale in chiaro in log strutturati
            meta["original_filename_sha256"] = hashlib.sha256(
                original_filename_hint.encode("utf-8", errors="replace")
            ).hexdigest()

        meta_path = full_path.with_suffix(full_path.suffix + ".meta.json")
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        rel = str(rel_dir / safe_name).replace("\\", "/")
        logger.info(
            "clinical_document_ingested",
            extra={
                "document_id": doc_id,
                "user_id": self.user_id,
                "category": cat,
                "size": len(raw),
                "mime": mime,
            },
        )

        return IngestResult(
            document_id=doc_id,
            relative_path=rel,
            content_sha256=h,
            size_bytes=len(raw),
            mime=mime,
            received_at=now.isoformat(),
        )
