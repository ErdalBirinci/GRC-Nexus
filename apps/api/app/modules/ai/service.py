"""AI draft service: permission-aware retrieval, citations and draft-only output."""

import uuid
from collections.abc import Sequence
from enum import StrEnum
from typing import cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext, restore_tenant_context
from app.modules.ai.models import AIDraft
from app.modules.ai.providers import (
    AIProvider,
    AIProviderDisabledError,
    AIProviderError,
    AIResult,
    AISource,
    build_provider_input,
)
from app.modules.ai.retrieval import collect_sources
from app.modules.ai.schemas import AICitationRead, AIDraftCreate, AIDraftRead
from app.modules.ai.settings import AISettings


class AIAuditAction(StrEnum):
    """Audit action names for AI drafts (local until core enum is extended)."""

    DRAFT_CREATED = "ai.draft_created"


def _build_citations(result: AIResult, sources: Sequence[AISource]) -> list[dict[str, str]]:
    by_citation_id = {source.citation_id: source for source in sources}
    citations: list[dict[str, str]] = []
    seen: set[str] = set()
    for citation_id in result.cited_source_ids:
        if citation_id in seen:
            continue
        source = by_citation_id.get(citation_id)
        if source is None:
            raise AppError(
                502,
                "ai_invalid_citations",
                "The AI provider cited a source that was not provided.",
            )
        seen.add(citation_id)
        citations.append(
            {
                "source_type": source.source_type,
                "source_id": str(source.source_id),
                "title": source.title,
            }
        )
    if not citations:
        raise AppError(
            502,
            "ai_invalid_citations",
            "The AI provider did not cite any available source record.",
        )
    return citations


def _draft_read(draft: AIDraft) -> AIDraftRead:
    citations = [
        AICitationRead(
            source_type=str(item["source_type"]),
            source_id=uuid.UUID(str(item["source_id"])),
            title=str(item["title"]),
        )
        for item in draft.citations
    ]
    return AIDraftRead(
        id=draft.id,
        prompt=draft.prompt,
        draft_text=draft.draft_text,
        citations=citations,
        provider=draft.provider,
        model=draft.model,
        created_at=draft.created_at,
    )


async def create_draft(
    session: AsyncSession,
    context: TenantContext,
    payload: AIDraftCreate,
    *,
    settings: AISettings,
    provider: AIProvider,
) -> AIDraftRead:
    context.require(PermissionCode.AI_USE)
    if not settings.enabled:
        raise AppError(503, "ai_disabled", "AI assistance is disabled.")
    if len(payload.prompt) > settings.max_prompt_chars:
        raise AppError(
            422,
            "validation_error",
            f"Prompt must be at most {settings.max_prompt_chars} characters.",
        )

    sources = await collect_sources(session, context, max_snippets=settings.max_snippets)
    if not sources:
        raise AppError(
            422,
            "no_accessible_sources",
            "No accessible source records are available to draft from.",
        )

    provider_input = build_provider_input(payload.prompt, sources)
    try:
        result = await provider.generate(prompt=provider_input, sources=sources)
    except AIProviderDisabledError:
        raise AppError(503, "ai_disabled", "AI assistance is disabled.") from None
    except AIProviderError:
        raise AppError(503, "ai_unavailable", "The AI provider is unavailable.") from None

    draft_text = result.draft_text.strip()
    if not draft_text:
        raise AppError(502, "ai_invalid_output", "The AI provider returned an empty draft.")
    if len(draft_text) > settings.max_draft_chars:
        raise AppError(
            502,
            "ai_invalid_output",
            "The AI provider returned a draft that is too long.",
        )
    citations = _build_citations(result, sources)

    provider_name = (provider.name or "unknown").strip()[:64] or "unknown"
    model = (provider.model.strip()[:120] if provider.model else None) or None
    draft = AIDraft(
        tenant_id=context.organization_id,
        user_membership_id=context.membership_id,
        prompt=payload.prompt,
        draft_text=draft_text,
        citations=citations,
        provider=provider_name,
        model=model,
    )
    session.add(draft)
    await session.flush()
    await session.refresh(draft)
    source_types = sorted({str(item["source_type"]) for item in citations})
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, AIAuditAction.DRAFT_CREATED),
        entity_type="ai_draft",
        entity_id=draft.id,
        metadata={
            "provider": provider_name,
            "model": model,
            "citation_count": len(citations),
            "source_types": source_types,
            "prompt_chars": len(payload.prompt),
        },
    )
    response = _draft_read(draft)
    await session.commit()
    await restore_tenant_context(session, context)
    return response
