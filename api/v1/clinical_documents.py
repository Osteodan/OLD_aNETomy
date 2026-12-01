"""
Upload documenti clinici (ematochimici / radiologici) con vincoli di sicurezza.

**Privacy:** il client deve rimuovere o oscurare identificativi diretti (nome, cognome,
data di nascita, codice fiscale visibile) *prima* dell'invio; il server richiede
``client_redaction_attested=true`` e valida tipo/dimensione/contenuto. Non sostituisce
la redazione lato app.
"""
from __future__ import annotations

from typing import Annotated, Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from api.deps import get_current_user
from application.clinical_documents.service import ClinicalDocumentIngestionService

router = APIRouter()


@router.post(
    "/documents",
    summary="Carica documento clinico pre-redatto",
    response_description="Metadati di accettazione (nessun contenuto file nella risposta)",
    status_code=status.HTTP_201_CREATED,
)
async def upload_clinical_document(
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
    file: UploadFile = File(..., description="PDF o immagine (PNG/JPEG/WebP), già depurata da identificativi lato client"),
    document_category: Literal["ematochimico", "radiologico", "altro"] = Form(
        ...,
        description="Tipo di referto per routing interno",
    ),
    client_redaction_attested: bool = Form(
        ...,
        description="True se l'operatore attesta aver rimosso/oscuro nome, cognome e data di nascita prima dell'upload",
    ),
    redaction_notes: Optional[str] = Form(
        None,
        description="Note interne opzionali (es. 'ritaglio manuale') — no dati identificativi",
    ),
):
    from application.entitlements import EntitlementsService

    _ent = (
        "app.clinica.dashboard.laboratorio"
        if document_category == "ematochimico"
        else "app.clinica.dashboard.referti_media"
    )
    if document_category == "altro":
        _ent = "app.clinica.dashboard.referti_media"
    ent_svc = EntitlementsService()
    if not ent_svc.can(_ent, user_id=current_user.get("user_id"), user_dict=current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Upload documenti clinici non incluso nel piano corrente (richiede Completa).",
        )
    raw = await file.read()
    try:
        svc = ClinicalDocumentIngestionService(user_id=int(current_user["user_id"]))
        result = svc.ingest(
            raw,
            declared_content_type=file.content_type,
            document_category=document_category,
            client_redaction_attested=client_redaction_attested,
            redaction_notes=redaction_notes,
            original_filename_hint=file.filename,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e

    return result.as_public_dict()
