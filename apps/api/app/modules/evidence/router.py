"""Phase 4 evidence API routes."""

import uuid
from typing import Annotated, cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_session
from app.core.malware import MalwareScanner
from app.core.storage import EvidenceStorage
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.evidence import service
from app.modules.evidence.schemas import (
    EvidenceCreate,
    EvidenceLinkCreate,
    EvidenceLinkListResponse,
    EvidenceLinkRead,
    EvidenceListResponse,
    EvidenceRead,
    EvidenceReviewCreate,
    EvidenceVersionCreate,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["evidence"])


@router.get("/evidence", response_model=EvidenceListResponse)
async def list_evidence(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvidenceListResponse:
    return EvidenceListResponse(items=await service.list_evidence(session, context))


@router.post("/evidence", response_model=EvidenceRead, status_code=201)
async def create_evidence(
    payload: EvidenceCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvidenceRead:
    return await service.create_evidence(session, context, payload)


@router.get("/evidence/{evidence_id}", response_model=EvidenceRead)
async def get_evidence(
    evidence_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvidenceRead:
    return await service.get_evidence(session, context, evidence_id)


@router.get("/evidence/{evidence_id}/links", response_model=EvidenceLinkListResponse)
async def list_evidence_links(
    evidence_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvidenceLinkListResponse:
    return await service.list_evidence_links(session, context, evidence_id)


@router.post("/evidence/{evidence_id}/links", response_model=EvidenceLinkRead, status_code=201)
async def add_evidence_link(
    evidence_id: uuid.UUID,
    payload: EvidenceLinkCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvidenceLinkRead:
    return await service.add_evidence_link(session, context, evidence_id, payload)


@router.delete("/evidence/{evidence_id}/links/{link_id}", status_code=204)
async def remove_evidence_link(
    evidence_id: uuid.UUID,
    link_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    await service.remove_evidence_link(session, context, evidence_id, link_id)


@router.post("/evidence/{evidence_id}/versions", response_model=EvidenceRead, status_code=201)
async def upload_evidence_version(
    evidence_id: uuid.UUID,
    payload: EvidenceVersionCreate,
    request: Request,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvidenceRead:
    settings = cast(Settings, request.app.state.settings)
    storage = cast(EvidenceStorage, request.app.state.evidence_storage)
    malware_scanner = cast(MalwareScanner, request.app.state.malware_scanner)
    return await service.add_evidence_version(
        session,
        context,
        evidence_id,
        payload,
        storage=storage,
        max_upload_bytes=settings.evidence_max_upload_bytes,
        malware_scanner=malware_scanner,
    )


@router.get("/evidence/{evidence_id}/versions/{version_id}/download")
async def download_evidence_version(
    evidence_id: uuid.UUID,
    version_id: uuid.UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    storage = cast(EvidenceStorage, request.app.state.evidence_storage)
    filename, content_type, data = await service.download_evidence_version(
        session, context, evidence_id, version_id, storage=storage
    )
    fallback = "".join(
        character if 32 <= ord(character) < 127 and character not in {'"', "\\", ";"} else "_"
        for character in filename
    )
    if not fallback:
        fallback = "evidence"
    disposition = (
        f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"
    )
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Content-Disposition": disposition,
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/evidence/{evidence_id}/review", response_model=EvidenceRead)
async def review_evidence(
    evidence_id: uuid.UUID,
    payload: EvidenceReviewCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvidenceRead:
    return await service.review_evidence(session, context, evidence_id, payload)
