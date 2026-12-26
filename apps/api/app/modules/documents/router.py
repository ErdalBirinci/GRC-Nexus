"""Phase 4 controlled document register API routes."""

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
from app.modules.documents import service
from app.modules.documents.schemas import (
    DocumentCreate,
    DocumentDecisionCreate,
    DocumentListResponse,
    DocumentRead,
    DocumentVersionCreate,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["documents"])


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DocumentListResponse:
    return DocumentListResponse(items=await service.list_documents(session, context))


@router.post("/documents", response_model=DocumentRead, status_code=201)
async def create_document(
    payload: DocumentCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DocumentRead:
    return await service.create_document(session, context, payload)


@router.get("/documents/{document_id}", response_model=DocumentRead)
async def get_document(
    document_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DocumentRead:
    return await service.get_document(session, context, document_id)


@router.post("/documents/{document_id}/versions", response_model=DocumentRead, status_code=201)
async def upload_document_version(
    document_id: uuid.UUID,
    payload: DocumentVersionCreate,
    request: Request,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DocumentRead:
    settings = cast(Settings, request.app.state.settings)
    storage = cast(EvidenceStorage, request.app.state.evidence_storage)
    malware_scanner = cast(MalwareScanner, request.app.state.malware_scanner)
    return await service.add_document_version(
        session,
        context,
        document_id,
        payload,
        storage=storage,
        max_upload_bytes=settings.evidence_max_upload_bytes,
        malware_scanner=malware_scanner,
    )


@router.post(
    "/documents/{document_id}/versions/{version_id}/decision",
    response_model=DocumentRead,
)
async def decide_document_version(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: DocumentDecisionCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DocumentRead:
    return await service.decide_document_version(session, context, document_id, version_id, payload)


@router.get("/documents/{document_id}/versions/{version_id}/download")
async def download_document_version(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    storage = cast(EvidenceStorage, request.app.state.evidence_storage)
    filename, content_type, data = await service.download_document_version(
        session, context, document_id, version_id, storage=storage
    )
    fallback = "".join(
        character if 32 <= ord(character) < 127 and character not in {'"', "\\", ";"} else "_"
        for character in filename
    )
    if not fallback:
        fallback = "document"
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
