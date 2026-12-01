from __future__ import annotations

from fastapi import APIRouter

from api.v1 import clinical_documents, entitlements, smart

api_v1_router = APIRouter(prefix="/api/v1")

api_v1_router.include_router(
    clinical_documents.router,
    prefix="/clinical",
    tags=["clinical-documents"],
)
api_v1_router.include_router(
    entitlements.router,
    tags=["entitlements"],
)
api_v1_router.include_router(
    smart.router,
    prefix="/smart",
    tags=["smart"],
)
