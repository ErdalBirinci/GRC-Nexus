"""CSV import and XLSX template/export API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.imports import service
from app.modules.imports.dependencies import get_imports_tenant_context
from app.modules.imports.schemas import ImportRequest, ImportResult

router = APIRouter(prefix="/imports", tags=["imports"])


def _xlsx_response(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type=service.XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/controls", response_model=ImportResult)
async def import_controls(
    payload: ImportRequest,
    context: Annotated[TenantContext, Depends(get_imports_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ImportResult:
    return await service.import_controls(
        session, context, payload.csv_text, dry_run=payload.dry_run
    )


@router.post("/risks", response_model=ImportResult)
async def import_risks(
    payload: ImportRequest,
    context: Annotated[TenantContext, Depends(get_imports_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ImportResult:
    return await service.import_risks(session, context, payload.csv_text, dry_run=payload.dry_run)


@router.get("/controls/template.xlsx")
async def controls_template(
    context: Annotated[TenantContext, Depends(get_imports_tenant_context)],
) -> Response:
    return _xlsx_response(service.controls_template(context), "controls-template.xlsx")


@router.get("/risks/template.xlsx")
async def risks_template(
    context: Annotated[TenantContext, Depends(get_imports_tenant_context)],
) -> Response:
    return _xlsx_response(service.risks_template(context), "risks-template.xlsx")


@router.get("/controls/export.xlsx")
async def export_controls(
    context: Annotated[TenantContext, Depends(get_imports_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    content = await service.export_controls_xlsx(session, context)
    return _xlsx_response(content, "controls.xlsx")


@router.get("/risks/export.xlsx")
async def export_risks(
    context: Annotated[TenantContext, Depends(get_imports_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    content = await service.export_risks_xlsx(session, context)
    return _xlsx_response(content, "risks.xlsx")
