"""
API Smart — loop clinico essenziale (paziente → colloquio → analisi → seduta).

Auth: stesso token di sessione del gate (`X-Anetomy-Session-Token` / Bearer).
Accesso: solo app Clinica + entitlement piano Base+.
"""
from __future__ import annotations

from typing import Annotated, Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.deps import get_current_user
from application.entitlements import EntitlementsService
from application.smart import SmartClinicService, SmartError

router = APIRouter()

_ENT_CORE = "app.clinica.dashboard.core"
_ENT_CREATE = "app.clinica.pazienti.create"
_ENT_COLLOQUIO = "app.clinica.colloquio.unified"
_ENT_SOAP = "app.clinica.dashboard.soap"


def _svc() -> SmartClinicService:
    return SmartClinicService()


def _http(err: SmartError) -> HTTPException:
    return HTTPException(status_code=err.status_code, detail=err.message)


def _require(user: Dict[str, Any], entitlement_key: str) -> None:
    if not EntitlementsService().can(
        entitlement_key,
        user_id=user.get("user_id"),
        user_dict=user,
    ):
        raise HTTPException(
            status_code=403,
            detail=f"Funzione non inclusa nel piano corrente ({entitlement_key}).",
        )


# --- request bodies ---------------------------------------------------------


class CreatePazienteBody(BaseModel):
    data_visita: Optional[str] = Field(
        None, description="YYYY-MM-DD (default: oggi)."
    )
    eta: Optional[int] = None
    sesso: Optional[str] = None
    peso: Optional[float] = None
    altezza: Optional[float] = None
    note: Optional[str] = None
    anonimo: bool = Field(
        False, description="Se true crea solo codice P-XXXXXX senza data visita."
    )


class CreateColloquioBody(BaseModel):
    paziente_id: str
    testo_colloquio: str = Field(..., min_length=10)
    note_operatore: Optional[str] = None
    data_colloquio: Optional[str] = None


class AnalizzaBody(BaseModel):
    force: bool = Field(
        False,
        description="Se true riesegue l'analisi anche se già presente (attenzione costi AI).",
    )


class PatchSoapBody(BaseModel):
    analisi_soap: Optional[Dict[str, Any]] = None
    codici_icd: Optional[List[Any]] = None


# --- routes -----------------------------------------------------------------


@router.get("/me", summary="Profilo minimo Smart")
async def smart_me(
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
) -> Dict[str, Any]:
    _require(current_user, _ENT_CORE)
    return {
        "user_id": current_user.get("user_id"),
        "username": current_user.get("username"),
        "ruolo": current_user.get("ruolo"),
        "product_tier": current_user.get("product_tier"),
        "surface": "smart",
    }


@router.get("/pazienti", summary="Elenco / cerca pazienti accessibili")
async def list_pazienti(
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
    limit: int = Query(50, ge=1, le=200),
    q: Optional[str] = Query(None, description="Cerca per codice (opzionale)"),
) -> Dict[str, Any]:
    _require(current_user, _ENT_CORE)
    svc = _svc()
    try:
        if q and q.strip():
            items = svc.search_pazienti(
                current_user, q=q.strip(), criterio="codice", limit=limit
            )
        else:
            items = svc.list_pazienti(current_user, limit=limit)
    except SmartError as e:
        raise _http(e) from e
    return {"items": items, "count": len(items)}


@router.post("/pazienti", summary="Crea paziente clinico minimo", status_code=201)
async def create_paziente(
    body: CreatePazienteBody,
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
) -> Dict[str, Any]:
    _require(current_user, _ENT_CREATE)
    svc = _svc()
    try:
        item = svc.create_paziente(
            current_user,
            data_visita=body.data_visita,
            eta=body.eta,
            sesso=body.sesso,
            peso=body.peso,
            altezza=body.altezza,
            note=body.note,
            anonimo=body.anonimo,
        )
    except SmartError as e:
        raise _http(e) from e
    return {"paziente": item}


@router.get("/pazienti/{paziente_id}", summary="Dettaglio paziente Smart")
async def get_paziente(
    paziente_id: str,
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
) -> Dict[str, Any]:
    _require(current_user, _ENT_CORE)
    svc = _svc()
    try:
        item = svc.get_paziente(current_user, paziente_id)
    except SmartError as e:
        raise _http(e) from e
    return {"paziente": item}


@router.post("/colloqui", summary="Salva colloquio", status_code=201)
async def create_colloquio(
    body: CreateColloquioBody,
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
) -> Dict[str, Any]:
    _require(current_user, _ENT_COLLOQUIO)
    svc = _svc()
    try:
        item = svc.create_colloquio(
            current_user,
            paziente_id=body.paziente_id,
            testo_colloquio=body.testo_colloquio,
            note_operatore=body.note_operatore,
            data_colloquio=body.data_colloquio,
        )
    except SmartError as e:
        raise _http(e) from e
    return item


@router.post(
    "/colloqui/{colloquio_id}/analizza",
    summary="Esegue analisi AI e restituisce la Seduta (SOAP)",
)
async def analizza_colloquio(
    colloquio_id: int,
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
    body: AnalizzaBody = AnalizzaBody(),
) -> Dict[str, Any]:
    _require(current_user, _ENT_SOAP)
    svc = _svc()
    try:
        return svc.analizza_colloquio(current_user, colloquio_id, force=body.force)
    except SmartError as e:
        raise _http(e) from e


@router.get(
    "/sedute/{colloquio_id}",
    summary="Seduta corrente (colloquio + SOAP se presente)",
)
async def get_seduta(
    colloquio_id: int,
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
) -> Dict[str, Any]:
    _require(current_user, _ENT_SOAP)
    svc = _svc()
    try:
        return {"seduta": svc.get_seduta(current_user, colloquio_id)}
    except SmartError as e:
        raise _http(e) from e


@router.patch(
    "/sedute/{colloquio_id}",
    summary="Aggiorna SOAP / codici della seduta",
)
async def patch_seduta(
    colloquio_id: int,
    body: PatchSoapBody,
    current_user: Annotated[Dict[str, Any], Depends(get_current_user)],
) -> Dict[str, Any]:
    _require(current_user, _ENT_SOAP)
    svc = _svc()
    try:
        seduta = svc.patch_soap(
            current_user,
            colloquio_id,
            analisi_soap=body.analisi_soap,
            codici_icd=body.codici_icd,
        )
    except SmartError as e:
        raise _http(e) from e
    return {"seduta": seduta}
