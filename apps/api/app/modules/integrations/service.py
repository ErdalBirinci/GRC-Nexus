"""Integration Hub queries and mutations."""

import hmac
import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import secret_box
from app.core.audit import AuditAction, record_audit_event
from app.core.config import Settings
from app.core.errors import AppError
from app.core.metrics import increment_metrics
from app.core.permissions import PermissionCode
from app.core.tenant_context import (
    CurrentUser,
    TenantContext,
    load_role_grant_context,
    restore_tenant_context,
    set_current_tenant_setting,
    set_current_user_setting,
)
from app.modules.identity.models import OrganizationMembership, User
from app.modules.identity.oidc import generate_opaque_token, generate_pkce_pair
from app.modules.identity.session import hash_token
from app.modules.integrations import connectors
from app.modules.integrations.catalog import (
    CONNECTORS,
    OAUTH_EXPIRES_AT_KEY,
    OAUTH_REFRESH_TOKEN_KEY,
    OAUTH_TOKEN_CREDENTIAL_KEYS,
    ConnectorCategory,
    ConnectorConfigError,
    ConnectorDefinition,
    ConnectorImplementation,
    get_connector,
    validate_config,
    validate_credentials,
)
from app.modules.integrations.connectors import (
    ConnectorBlockedError,
    ConnectorRequestError,
    ConnectorSyncOutcome,
    ConnectorTestOutcome,
)
from app.modules.integrations.models import (
    Integration,
    IntegrationOAuthState,
    IntegrationSyncRun,
)
from app.modules.integrations.schemas import (
    ConnectorFieldRead,
    ConnectorListResponse,
    ConnectorRead,
    IntegrationCreate,
    IntegrationListResponse,
    IntegrationRead,
    IntegrationStatus,
    IntegrationSyncListResponse,
    IntegrationSyncRead,
    IntegrationSyncStatus,
    IntegrationTestRead,
    IntegrationTestStatus,
    IntegrationUpdate,
    MembershipRef,
)
from app.modules.organizations.models import Organization

logger = logging.getLogger(__name__)

OAUTH_TRANSACTION_COOKIE = "grc_integration_oauth_tx"
_OAUTH_REQUIRED_CREDENTIALS = (
    "oauth_client_id",
    "oauth_client_secret",
    "oauth_token_url",
    "oauth_authorization_url",
)


class IntegrationAuditAction(StrEnum):
    """Audit action names for Integration Hub events."""

    INTEGRATION_CREATED = "integration.created"
    INTEGRATION_UPDATED = "integration.updated"
    INTEGRATION_TESTED = "integration.tested"
    INTEGRATION_SYNC_COMPLETED = "integration.sync_completed"
    INTEGRATION_SYNC_FAILED = "integration.sync_failed"
    INTEGRATION_OAUTH_STARTED = "integration.oauth_started"
    INTEGRATION_OAUTH_AUTHORIZED = "integration.oauth_authorized"
    INTEGRATION_OAUTH_FAILED = "integration.oauth_failed"


@dataclass(frozen=True)
class OAuthAuthorizationStart:
    authorization_url: str
    expires_at: datetime
    state_token: str
    cookie_path: str
    max_age_seconds: int


@dataclass(frozen=True)
class OAuthCallbackResult:
    success: bool
    reason: str | None = None
    integration_id: uuid.UUID | None = None


def oauth_cookie_path(settings: Settings) -> str:
    path = urlsplit(settings.integration_oauth_callback_url).path
    base = path.rsplit("/", 1)[0]
    return base or "/"


def _connector_read(connector: ConnectorDefinition) -> ConnectorRead:
    return ConnectorRead(
        key=connector.key,
        name=connector.name,
        category=connector.category,
        description=connector.description,
        auth_type=connector.auth_type,
        scopes=list(connector.scopes),
        capabilities=list(connector.capabilities),
        implementation=connector.implementation.value,
        simulated=connector.simulated,
        docs_url=connector.docs_url,
        config_fields=[
            ConnectorFieldRead(
                key=field.key,
                label=field.label,
                required=field.required,
                secret=field.secret,
                placeholder=field.placeholder,
            )
            for field in connector.config_fields
        ],
        credential_fields=[
            ConnectorFieldRead(
                key=field.key,
                label=field.label,
                required=field.required,
                secret=field.secret,
                placeholder=field.placeholder,
            )
            for field in connector.credential_fields
        ],
        simulated_entity=connector.simulated_entity,
        simulated_record_count=connector.simulated_record_count,
    )


async def list_catalog(context: TenantContext) -> ConnectorListResponse:
    context.require(PermissionCode.INTEGRATION_READ)
    ordered = sorted(CONNECTORS, key=lambda item: (item.category.value, item.name))
    categories = sorted({connector.category.value for connector in CONNECTORS})
    return ConnectorListResponse(
        items=[_connector_read(connector) for connector in ordered],
        categories=[ConnectorCategory(value) for value in categories],
    )


async def _membership_refs(
    session: AsyncSession, membership_ids: set[uuid.UUID]
) -> dict[uuid.UUID, MembershipRef]:
    if not membership_ids:
        return {}
    rows = (
        await session.execute(
            select(OrganizationMembership.id, User.display_name, User.email)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(OrganizationMembership.id.in_(membership_ids))
        )
    ).all()
    return {row[0]: MembershipRef(id=row[0], display_name=row[1], email=row[2]) for row in rows}


async def _get_integration(
    session: AsyncSession, context: TenantContext, integration_id: uuid.UUID
) -> Integration:
    integration = await session.scalar(
        select(Integration).where(
            Integration.id == integration_id,
            Integration.tenant_id == context.organization_id,
        )
    )
    if integration is None:
        raise AppError(404, "not_found", "The requested integration was not found.")
    return integration


def _resolve_connector(connector_key: str) -> ConnectorDefinition:
    try:
        return get_connector(connector_key)
    except ConnectorConfigError:
        raise AppError(
            422, "unknown_connector", "The selected connector is not in the catalog."
        ) from None


def _validate_config_or_error(
    connector: ConnectorDefinition, config: dict[str, str]
) -> dict[str, str]:
    try:
        return validate_config(connector, config)
    except ConnectorConfigError as exc:
        raise AppError(422, "validation_error", str(exc)) from None


def _validate_credentials_or_error(
    connector: ConnectorDefinition, credentials: dict[str, str]
) -> dict[str, str]:
    try:
        return validate_credentials(connector, credentials)
    except ConnectorConfigError as exc:
        raise AppError(422, "validation_error", str(exc)) from None


def _keyring(settings: Settings) -> tuple[dict[str, str], str]:
    try:
        return secret_box.load_keyring(
            settings.integration_encryption_keys,
            settings.integration_encryption_key,
            settings.integration_active_key_id,
        )
    except secret_box.SecretBoxError:
        raise AppError(
            503,
            "integration_encryption_unconfigured",
            "Credential storage is not configured. Set INTEGRATION_ENCRYPTION_KEY "
            "or INTEGRATION_ENCRYPTION_KEYS first.",
        ) from None


def _encrypt_non_empty(
    credentials: dict[str, str],
    tenant_id: uuid.UUID,
    settings: Settings,
    *,
    fields: list[str] | None = None,
) -> tuple[bytes, bytes, str, list[str]]:
    keys, active_key_id = _keyring(settings)
    key = keys[active_key_id]
    plaintext = json.dumps(credentials, sort_keys=True, separators=(",", ":"))
    encrypted = secret_box.encrypt_secret(plaintext, key, aad=secret_box.tenant_aad(tenant_id))
    configured_fields = (
        list(fields)
        if fields is not None
        else sorted(key for key in credentials if key not in OAUTH_TOKEN_CREDENTIAL_KEYS)
    )
    return encrypted.ciphertext, encrypted.nonce, active_key_id, configured_fields


def _decrypt_credentials(integration: Integration, settings: Settings) -> dict[str, str]:
    if integration.credentials_ciphertext is None or integration.credentials_nonce is None:
        return {}
    keys, _active_key_id = _keyring(settings)
    key_id = integration.credentials_key_id or "v1"
    key = keys.get(key_id)
    if key is None:
        raise AppError(
            503,
            "integration_encryption_key_missing",
            "The stored credential key is not configured in INTEGRATION_ENCRYPTION_KEYS.",
        )
    try:
        plaintext = secret_box.decrypt_secret(
            secret_box.EncryptedSecret(
                nonce=integration.credentials_nonce,
                ciphertext=integration.credentials_ciphertext,
            ),
            key,
            aad=secret_box.tenant_aad(integration.tenant_id),
        )
        parsed = json.loads(plaintext)
    except (secret_box.SecretBoxError, ValueError):
        raise AppError(
            500,
            "integration_credentials_unreadable",
            "Stored integration credentials could not be read.",
        ) from None
    if not isinstance(parsed, dict):
        raise AppError(
            500,
            "integration_credentials_unreadable",
            "Stored integration credentials could not be read.",
        )
    return {str(key_name): str(value) for key_name, value in parsed.items()}


async def _integration_reads(
    session: AsyncSession, integrations: list[Integration]
) -> list[IntegrationRead]:
    creator_refs = await _membership_refs(
        session, {item.created_by_membership_id for item in integrations}
    )
    integration_ids = [item.id for item in integrations]
    sync_counts: dict[uuid.UUID, int] = {}
    if integration_ids:
        sync_counts = {
            row[0]: int(row[1])
            for row in (
                await session.execute(
                    select(IntegrationSyncRun.integration_id, func.count())
                    .where(IntegrationSyncRun.integration_id.in_(integration_ids))
                    .group_by(IntegrationSyncRun.integration_id)
                )
            ).all()
        }
    reads: list[IntegrationRead] = []
    for item in integrations:
        connector = _resolve_connector(item.connector_key)
        reads.append(
            IntegrationRead(
                id=item.id,
                connector_key=item.connector_key,
                connector_name=connector.name,
                category=connector.category,
                implementation=connector.implementation.value,
                simulated=connector.simulated,
                name=item.name,
                description=item.description,
                status=IntegrationStatus(item.status),
                config={str(key): str(value) for key, value in item.config.items()},
                has_credentials=item.credentials_ciphertext is not None,
                configured_credential_fields=[str(field) for field in item.credentials_fields],
                last_test_status=IntegrationTestStatus(item.last_test_status),
                last_test_at=item.last_test_at,
                last_test_message=item.last_test_message,
                last_sync_status=IntegrationSyncStatus(item.last_sync_status),
                last_sync_at=item.last_sync_at,
                sync_interval_minutes=item.sync_interval_minutes,
                next_sync_at=item.next_sync_at,
                oauth_authorized=item.oauth_authorized_at is not None,
                oauth_authorized_at=item.oauth_authorized_at,
                sync_count=sync_counts.get(item.id, 0),
                created_by=creator_refs[item.created_by_membership_id],
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )
    return reads


async def _sync_reads(
    session: AsyncSession, runs: list[IntegrationSyncRun]
) -> list[IntegrationSyncRead]:
    triggerer_refs = await _membership_refs(
        session, {run.triggered_by_membership_id for run in runs}
    )
    return [
        IntegrationSyncRead(
            id=run.id,
            integration_id=run.integration_id,
            trigger=run.trigger,
            mode=run.mode,
            status=run.status,
            records_fetched=run.records_fetched,
            duration_ms=run.duration_ms,
            error_message=run.error_message,
            summary={str(key): value for key, value in run.summary.items()},
            started_at=run.started_at,
            finished_at=run.finished_at,
            triggered_by=triggerer_refs[run.triggered_by_membership_id],
        )
        for run in runs
    ]


async def list_integrations(
    session: AsyncSession,
    context: TenantContext,
    *,
    search: str | None = None,
    status: IntegrationStatus | None = None,
    category: ConnectorCategory | None = None,
    limit: int = 50,
    offset: int = 0,
) -> IntegrationListResponse:
    context.require(PermissionCode.INTEGRATION_READ)
    conditions = [Integration.tenant_id == context.organization_id]
    if search is not None and search.strip():
        escaped = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                Integration.name.ilike(pattern, escape="\\"),
                Integration.connector_key.ilike(pattern, escape="\\"),
                Integration.description.ilike(pattern, escape="\\"),
            )
        )
    if status is not None:
        conditions.append(Integration.status == status.value)
    if category is not None:
        keys = [connector.key for connector in CONNECTORS if connector.category is category]
        if not keys:
            return IntegrationListResponse(items=[], total=0, limit=limit, offset=offset)
        conditions.append(Integration.connector_key.in_(keys))
    total = (
        await session.scalar(select(func.count()).select_from(Integration).where(*conditions)) or 0
    )
    integrations = list(
        await session.scalars(
            select(Integration)
            .where(*conditions)
            .order_by(Integration.name, Integration.id)
            .limit(limit)
            .offset(offset)
        )
    )
    return IntegrationListResponse(
        items=await _integration_reads(session, integrations),
        total=total,
        limit=limit,
        offset=offset,
    )


async def get_integration(
    session: AsyncSession, context: TenantContext, integration_id: uuid.UUID
) -> IntegrationRead:
    context.require(PermissionCode.INTEGRATION_READ)
    integration = await _get_integration(session, context, integration_id)
    return (await _integration_reads(session, [integration]))[0]


async def create_integration(
    session: AsyncSession,
    context: TenantContext,
    payload: IntegrationCreate,
    *,
    settings: Settings,
) -> IntegrationRead:
    context.require(PermissionCode.INTEGRATION_MANAGE)
    connector = _resolve_connector(payload.connector_key)
    config = _validate_config_or_error(connector, payload.config)
    credentials = _validate_credentials_or_error(connector, payload.credentials)
    ciphertext = nonce = key_id = None
    fields: list[str] = []
    if credentials:
        ciphertext, nonce, key_id, fields = _encrypt_non_empty(
            credentials, context.organization_id, settings
        )
    now = datetime.now(UTC)
    next_sync_at = (
        now + timedelta(minutes=payload.sync_interval_minutes)
        if payload.sync_interval_minutes is not None
        else None
    )
    integration = Integration(
        tenant_id=context.organization_id,
        connector_key=connector.key,
        name=payload.name,
        description=payload.description,
        status="active",
        config=config,
        credentials_ciphertext=ciphertext,
        credentials_nonce=nonce,
        credentials_key_id=key_id,
        credentials_fields=fields,
        sync_interval_minutes=payload.sync_interval_minutes,
        next_sync_at=next_sync_at,
        created_by_membership_id=context.membership_id,
    )
    session.add(integration)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An integration with this name already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, IntegrationAuditAction.INTEGRATION_CREATED),
        entity_type="integration",
        entity_id=integration.id,
        metadata={
            "connector_key": connector.key,
            "simulated": connector.simulated,
            "status": integration.status,
            "credential_field_names": fields,
            "sync_interval_minutes": integration.sync_interval_minutes,
        },
    )
    result = (await _integration_reads(session, [integration]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An integration with this name already exists.") from None
    await restore_tenant_context(session, context)
    return result


async def update_integration(
    session: AsyncSession,
    context: TenantContext,
    integration_id: uuid.UUID,
    payload: IntegrationUpdate,
    *,
    settings: Settings,
) -> IntegrationRead:
    context.require(PermissionCode.INTEGRATION_MANAGE)
    integration = await _get_integration(session, context, integration_id)
    connector = _resolve_connector(integration.connector_key)
    fields = payload.model_fields_set
    changed: list[str] = []
    credentials_rotated = False
    host_changed = False
    schedule_changed = False
    now = datetime.now(UTC)

    if "name" in fields and payload.name is not None and payload.name != integration.name:
        integration.name = payload.name
        changed.append("name")
    if "description" in fields and payload.description != integration.description:
        integration.description = payload.description
        changed.append("description")
    if (
        "status" in fields
        and payload.status is not None
        and payload.status.value != integration.status
    ):
        integration.status = payload.status.value
        changed.append("status")
    if "config" in fields and payload.config is not None:
        config = _validate_config_or_error(connector, payload.config)
        if config != integration.config:
            if integration.config.get("base_url") != config.get("base_url"):
                host_changed = True
                integration.credentials_ciphertext = None
                integration.credentials_nonce = None
                integration.credentials_key_id = None
                integration.credentials_fields = []
                integration.oauth_authorized_at = None
            integration.config = config
            changed.append("config")
    if "credentials" in fields and payload.credentials is not None:
        credentials = _validate_credentials_or_error(connector, payload.credentials)
        if credentials:
            ciphertext, nonce, key_id, configured_fields = _encrypt_non_empty(
                credentials, context.organization_id, settings
            )
            integration.credentials_ciphertext = ciphertext
            integration.credentials_nonce = nonce
            integration.credentials_key_id = key_id
            integration.credentials_fields = configured_fields
        else:
            integration.credentials_ciphertext = None
            integration.credentials_nonce = None
            integration.credentials_key_id = None
            integration.credentials_fields = []
        integration.oauth_authorized_at = None
        credentials_rotated = True
        changed.append("credentials")
    if host_changed or credentials_rotated:
        await session.execute(
            delete(IntegrationOAuthState).where(
                IntegrationOAuthState.tenant_id == context.organization_id,
                IntegrationOAuthState.integration_id == integration.id,
                IntegrationOAuthState.consumed_at.is_(None),
            )
        )
    if host_changed and not credentials_rotated:
        changed.append("credentials_cleared")
    if (
        "sync_interval_minutes" in fields
        and payload.sync_interval_minutes != integration.sync_interval_minutes
    ):
        integration.sync_interval_minutes = payload.sync_interval_minutes
        schedule_changed = True
        changed.append("sync_interval_minutes")
    if "status" in changed:
        schedule_changed = True
    if integration.status != "active" or integration.sync_interval_minutes is None:
        if integration.next_sync_at is not None:
            integration.next_sync_at = None
    elif schedule_changed or integration.next_sync_at is None:
        integration.next_sync_at = now + timedelta(minutes=integration.sync_interval_minutes)

    if not changed:
        return (await _integration_reads(session, [integration]))[0]

    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An integration with this name already exists.") from None
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, IntegrationAuditAction.INTEGRATION_UPDATED),
        entity_type="integration",
        entity_id=integration.id,
        metadata={
            "connector_key": connector.key,
            "changed_fields": changed,
            "credentials_rotated": credentials_rotated,
            "host_changed": host_changed,
            "sync_interval_minutes": integration.sync_interval_minutes,
        },
    )
    await session.refresh(integration)
    result = (await _integration_reads(session, [integration]))[0]
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "An integration with this name already exists.") from None
    await restore_tenant_context(session, context)
    return result


def _authorization_redirect_url(base_url: str, params: dict[str, str]) -> str:
    parts = urlsplit(base_url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    query.extend(params.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(query), ""))


async def _prepare_rest_credentials(
    session: AsyncSession,
    context: TenantContext,
    integration: Integration,
    settings: Settings,
) -> dict[str, str]:
    """Lock the integration and refresh an expiring authorization-code token.

    The refreshed token is committed before the outbound request so a provider that rotates
    refresh tokens does not lose the new token when the later request fails.
    """

    locked = await session.scalar(
        select(Integration)
        .where(
            Integration.id == integration.id,
            Integration.tenant_id == context.organization_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    current = locked or integration
    credentials = _decrypt_credentials(current, settings)
    if "oauth_client_id" not in credentials or "oauth_authorization_url" not in credentials:
        return credentials
    if connectors.oauth_access_token_valid(credentials):
        return credentials
    if not credentials.get(OAUTH_REFRESH_TOKEN_KEY):
        raise AppError(
            409,
            "integration_oauth_required",
            "Authorize this integration with OAuth before testing or syncing.",
        )
    try:
        refreshed = await connectors.refresh_oauth_token(credentials, settings)
    except (ConnectorBlockedError, ConnectorRequestError) as exc:
        logger.warning(
            "OAuth token refresh failed for integration %s: %s",
            integration.id,
            type(exc).__name__,
        )
        raise AppError(
            502,
            "integration_oauth_refresh_failed",
            "OAuth token refresh failed. Try again or reconnect the integration.",
        ) from None
    updated = connectors.apply_oauth_token_result(
        credentials, refreshed, replace_refresh_token=False
    )
    ciphertext, nonce, key_id, fields = _encrypt_non_empty(
        updated,
        current.tenant_id,
        settings,
        fields=[str(field) for field in current.credentials_fields],
    )
    current.credentials_ciphertext = ciphertext
    current.credentials_nonce = nonce
    current.credentials_key_id = key_id
    current.credentials_fields = fields
    await session.commit()
    await restore_tenant_context(session, context)
    await session.refresh(current)
    return updated


async def _oauth_callback_context(
    session: AsyncSession,
    state_row: IntegrationOAuthState,
    request_id: str,
) -> TenantContext:
    user = await session.get(User, state_row.user_id)
    membership = await session.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.id == state_row.created_by_membership_id,
            OrganizationMembership.tenant_id == state_row.tenant_id,
            OrganizationMembership.user_id == state_row.user_id,
        )
    )
    if (
        user is None
        or user.status != "active"
        or membership is None
        or membership.status != "active"
    ):
        raise AppError(403, "permission_denied", "The OAuth authorization cannot be completed.")
    organization = await session.get(Organization, state_row.tenant_id)
    if organization is None or organization.status != "active":
        raise AppError(403, "permission_denied", "The OAuth authorization cannot be completed.")
    context = await load_role_grant_context(
        session,
        organization=organization,
        user=CurrentUser(
            id=user.id,
            subject=user.identity_provider_subject,
            email=user.email,
            display_name=user.display_name,
        ),
        membership_id=membership.id,
        request_id=request_id,
    )
    context.require(PermissionCode.INTEGRATION_MANAGE)
    return context


def _decrypt_code_verifier(state_row: IntegrationOAuthState, settings: Settings) -> str:
    keys, _active_key_id = _keyring(settings)
    key = keys.get(state_row.code_verifier_key_id)
    if key is None:
        raise AppError(
            503,
            "integration_encryption_key_missing",
            "The stored OAuth transaction key is not configured.",
        )
    try:
        return secret_box.decrypt_secret(
            secret_box.EncryptedSecret(
                nonce=state_row.code_verifier_nonce,
                ciphertext=state_row.code_verifier_ciphertext,
            ),
            key,
            aad=secret_box.tenant_aad(state_row.tenant_id),
        )
    except secret_box.SecretBoxError:
        raise AppError(
            500, "integration_credentials_unreadable", "OAuth state is unreadable."
        ) from None


async def start_oauth_authorization(
    session: AsyncSession,
    context: TenantContext,
    integration_id: uuid.UUID,
    *,
    settings: Settings,
) -> OAuthAuthorizationStart:
    context.require(PermissionCode.INTEGRATION_MANAGE)
    integration = await _get_integration(session, context, integration_id)
    connector = _resolve_connector(integration.connector_key)
    if (
        connector.implementation is not ConnectorImplementation.REST
        or connector.key != "generic-rest"
    ):
        raise AppError(
            409,
            "integration_oauth_not_supported",
            "OAuth authorization is available only for the live Generic REST connector.",
        )
    credentials = _decrypt_credentials(integration, settings)
    if not all(key in credentials for key in _OAUTH_REQUIRED_CREDENTIALS):
        raise AppError(
            409,
            "integration_oauth_not_configured",
            "Configure OAuth client credentials and the authorization URL before connecting.",
        )
    try:
        await connectors.ensure_allowed_oauth_authorization_target(
            credentials["oauth_authorization_url"], settings
        )
    except ConnectorBlockedError as exc:
        raise AppError(422, "integration_blocked", str(exc)) from None
    except ConnectorRequestError as exc:
        raise AppError(503, "integration_unavailable", str(exc)) from None

    state_token = generate_opaque_token()
    code_verifier, code_challenge = generate_pkce_pair()
    redirect_uri = settings.integration_oauth_callback_url
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=settings.integration_oauth_state_ttl_seconds)
    keys, active_key_id = _keyring(settings)
    encrypted_verifier = secret_box.encrypt_secret(
        code_verifier, keys[active_key_id], aad=secret_box.tenant_aad(context.organization_id)
    )
    await session.execute(
        delete(IntegrationOAuthState).where(IntegrationOAuthState.expires_at <= now)
    )
    params = {
        "response_type": "code",
        "client_id": credentials["oauth_client_id"],
        "redirect_uri": redirect_uri,
        "state": state_token,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    scope = credentials.get("oauth_scope")
    if scope:
        params["scope"] = scope
    authorization_url = _authorization_redirect_url(credentials["oauth_authorization_url"], params)
    session.add(
        IntegrationOAuthState(
            tenant_id=context.organization_id,
            integration_id=integration.id,
            user_id=context.user.id,
            created_by_membership_id=context.membership_id,
            state_hash=hash_token(state_token),
            code_verifier_ciphertext=encrypted_verifier.ciphertext,
            code_verifier_nonce=encrypted_verifier.nonce,
            code_verifier_key_id=active_key_id,
            redirect_uri=redirect_uri,
            created_at=now,
            expires_at=expires_at,
        )
    )
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, IntegrationAuditAction.INTEGRATION_OAUTH_STARTED),
        entity_type="integration",
        entity_id=integration.id,
        metadata={
            "connector_key": connector.key,
            "authorization_host": urlsplit(authorization_url).hostname or "",
            "expires_at": expires_at.isoformat(),
        },
    )
    await session.commit()
    await restore_tenant_context(session, context)
    return OAuthAuthorizationStart(
        authorization_url=authorization_url,
        expires_at=expires_at,
        state_token=state_token,
        cookie_path=oauth_cookie_path(settings),
        max_age_seconds=settings.integration_oauth_state_ttl_seconds,
    )


async def complete_oauth_authorization(
    session: AsyncSession,
    *,
    settings: Settings,
    request_id: str,
    state: str,
    code: str,
    provider_error: str | None,
    transaction_state: str,
) -> OAuthCallbackResult:
    now = datetime.now(UTC)
    if (
        not state
        or len(state) > 512
        or not transaction_state
        or not hmac.compare_digest(state, transaction_state)
    ):
        return OAuthCallbackResult(success=False, reason="invalid_state")
    state_row = await session.scalar(
        select(IntegrationOAuthState)
        .where(IntegrationOAuthState.state_hash == hash_token(state))
        .with_for_update()
    )
    if state_row is None or state_row.consumed_at is not None:
        return OAuthCallbackResult(success=False, reason="invalid_state")
    state_row.consumed_at = now
    if state_row.expires_at <= now:
        await session.commit()
        return OAuthCallbackResult(success=False, reason="expired_state")
    await set_current_tenant_setting(session, state_row.tenant_id)
    await set_current_user_setting(session, state_row.user_id)
    try:
        context = await _oauth_callback_context(session, state_row, request_id)
    except AppError:
        await session.commit()
        return OAuthCallbackResult(success=False, reason="permission_denied")
    integration = await session.scalar(
        select(Integration)
        .where(
            Integration.id == state_row.integration_id,
            Integration.tenant_id == state_row.tenant_id,
        )
        .with_for_update()
    )
    if integration is None:
        await session.commit()
        return OAuthCallbackResult(success=False, reason="invalid_state")

    async def fail(reason: str) -> OAuthCallbackResult:
        await record_audit_event(
            session,
            context=context,
            action=cast(AuditAction, IntegrationAuditAction.INTEGRATION_OAUTH_FAILED),
            entity_type="integration",
            entity_id=integration.id,
            metadata={
                "connector_key": integration.connector_key,
                "reason": reason,
                "authorized": False,
            },
        )
        await session.commit()
        return OAuthCallbackResult(success=False, reason=reason, integration_id=integration.id)

    if provider_error:
        reason = "access_denied" if provider_error == "access_denied" else "provider_error"
        return await fail(reason)
    if not code:
        return await fail("invalid_state")
    if integration.connector_key != "generic-rest":
        return await fail("configuration_error")
    try:
        credentials = _decrypt_credentials(integration, settings)
        code_verifier = _decrypt_code_verifier(state_row, settings)
    except AppError:
        return await fail("configuration_error")
    if not all(key in credentials for key in _OAUTH_REQUIRED_CREDENTIALS):
        return await fail("configuration_error")
    try:
        tokens = await connectors.exchange_authorization_code(
            token_url=credentials["oauth_token_url"],
            client_id=credentials["oauth_client_id"],
            client_secret=credentials["oauth_client_secret"],
            code=code,
            redirect_uri=state_row.redirect_uri,
            code_verifier=code_verifier,
            settings=settings,
        )
    except (ConnectorBlockedError, ConnectorRequestError) as exc:
        logger.warning(
            "OAuth code exchange failed for integration %s: %s",
            integration.id,
            type(exc).__name__,
        )
        return await fail("exchange_failed")
    updated = connectors.apply_oauth_token_result(credentials, tokens, now=now)
    try:
        ciphertext, nonce, key_id, fields = _encrypt_non_empty(
            updated,
            context.organization_id,
            settings,
            fields=[str(field) for field in integration.credentials_fields],
        )
    except AppError:
        return await fail("configuration_error")
    integration.credentials_ciphertext = ciphertext
    integration.credentials_nonce = nonce
    integration.credentials_key_id = key_id
    integration.credentials_fields = fields
    integration.oauth_authorized_at = now
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, IntegrationAuditAction.INTEGRATION_OAUTH_AUTHORIZED),
        entity_type="integration",
        entity_id=integration.id,
        metadata={
            "connector_key": integration.connector_key,
            "has_refresh_token": bool(updated.get(OAUTH_REFRESH_TOKEN_KEY)),
            "expires_at": updated.get(OAUTH_EXPIRES_AT_KEY) or "",
        },
    )
    await session.commit()
    return OAuthCallbackResult(success=True, integration_id=integration.id)


async def test_integration(
    session: AsyncSession,
    context: TenantContext,
    integration_id: uuid.UUID,
    *,
    settings: Settings,
) -> IntegrationTestRead:
    context.require(PermissionCode.INTEGRATION_MANAGE)
    integration = await _get_integration(session, context, integration_id)
    connector = _resolve_connector(integration.connector_key)
    started = time.perf_counter()
    outcome: ConnectorTestOutcome
    if connector.implementation is ConnectorImplementation.REST:
        try:
            target = await connectors.ensure_allowed_rest_target(integration.config, settings)
        except ConnectorBlockedError as exc:
            raise AppError(422, "integration_blocked", str(exc)) from None
        except ConnectorRequestError as exc:
            outcome = ConnectorTestOutcome(
                mode="live", outcome="failed", verified=False, http_status=None, message=str(exc)
            )
        else:
            credentials = await _prepare_rest_credentials(session, context, integration, settings)
            outcome = await connectors.run_rest_test(target, credentials, settings)
    else:
        outcome = connectors.run_simulated_test(connector)
    duration_ms = int((time.perf_counter() - started) * 1000)
    tested_at = datetime.now(UTC)
    integration.last_test_status = outcome.outcome
    integration.last_test_at = tested_at
    integration.last_test_message = outcome.message[:300]
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, IntegrationAuditAction.INTEGRATION_TESTED),
        entity_type="integration",
        entity_id=integration.id,
        metadata={
            "connector_key": connector.key,
            "mode": outcome.mode,
            "outcome": outcome.outcome,
            "verified": outcome.verified,
            "http_status": outcome.http_status,
        },
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "The integration test result could not be saved.") from None
    await restore_tenant_context(session, context)
    return IntegrationTestRead(
        integration_id=integration.id,
        mode=outcome.mode,
        outcome=outcome.outcome,
        verified=outcome.verified,
        http_status=outcome.http_status,
        duration_ms=duration_ms,
        message=outcome.message,
        tested_at=tested_at,
    )


async def run_sync(
    session: AsyncSession,
    context: TenantContext,
    integration_id: uuid.UUID,
    *,
    settings: Settings,
    trigger: str = "manual",
) -> IntegrationSyncRead:
    context.require(PermissionCode.INTEGRATION_MANAGE)
    if trigger not in {"manual", "scheduled"}:
        raise AppError(422, "validation_error", "Unsupported sync trigger.")
    integration = await _get_integration(session, context, integration_id)
    if integration.status != "active":
        raise AppError(
            409,
            "integration_inactive",
            "Activate the integration before running a sync.",
        )
    connector = _resolve_connector(integration.connector_key)
    started_at = datetime.now(UTC)
    started = time.perf_counter()
    outcome: ConnectorSyncOutcome
    if connector.implementation is ConnectorImplementation.REST:
        try:
            target = await connectors.ensure_allowed_rest_target(integration.config, settings)
        except ConnectorBlockedError as exc:
            raise AppError(422, "integration_blocked", str(exc)) from None
        except ConnectorRequestError as exc:
            outcome = ConnectorSyncOutcome(
                mode="live",
                status="failed",
                records_fetched=0,
                error_message=str(exc),
                summary={},
            )
        else:
            credentials = await _prepare_rest_credentials(session, context, integration, settings)
            outcome = await connectors.run_rest_sync(
                target, credentials, settings, connector=connector
            )
    else:
        outcome = connectors.run_simulated_sync(connector)
    duration_ms = int((time.perf_counter() - started) * 1000)
    finished_at = max(datetime.now(UTC), started_at)
    run = IntegrationSyncRun(
        tenant_id=context.organization_id,
        integration_id=integration.id,
        trigger=trigger,
        mode=outcome.mode,
        status=outcome.status,
        records_fetched=outcome.records_fetched,
        duration_ms=duration_ms,
        error_message=outcome.error_message[:300] if outcome.error_message else None,
        summary=outcome.summary,
        started_at=started_at,
        finished_at=finished_at,
        triggered_by_membership_id=context.membership_id,
    )
    session.add(run)
    integration.last_sync_at = finished_at
    integration.last_sync_status = outcome.status
    if outcome.status == "failed":
        await increment_metrics(session, {"integration_sync_failures_total": 1})
    await session.flush()
    audit_action = (
        IntegrationAuditAction.INTEGRATION_SYNC_COMPLETED
        if outcome.status == "completed"
        else IntegrationAuditAction.INTEGRATION_SYNC_FAILED
    )
    await record_audit_event(
        session,
        context=context,
        action=cast(AuditAction, audit_action),
        entity_type="integration",
        entity_id=integration.id,
        metadata={
            "connector_key": connector.key,
            "mode": outcome.mode,
            "status": outcome.status,
            "records_fetched": outcome.records_fetched,
            "duration_ms": duration_ms,
            "sync_run_id": str(run.id),
        },
    )
    result = (await _sync_reads(session, [run]))[0]
    await session.commit()
    await restore_tenant_context(session, context)
    try:
        from app.modules.automations.service import trigger_sync_workflows

        await trigger_sync_workflows(session, context, sync_run=run)
    except Exception:  # noqa: BLE001 - workflow triggers must not fail a committed sync
        logger.exception("Automation workflow trigger failed for sync run %s", result.id)
        await session.rollback()
        await restore_tenant_context(session, context)
    return result


async def list_sync_runs(
    session: AsyncSession,
    context: TenantContext,
    integration_id: uuid.UUID,
    *,
    limit: int = 25,
    offset: int = 0,
) -> IntegrationSyncListResponse:
    context.require(PermissionCode.INTEGRATION_READ)
    integration = await _get_integration(session, context, integration_id)
    conditions = [
        IntegrationSyncRun.tenant_id == context.organization_id,
        IntegrationSyncRun.integration_id == integration.id,
    ]
    total = (
        await session.scalar(
            select(func.count()).select_from(IntegrationSyncRun).where(*conditions)
        )
        or 0
    )
    runs = list(
        await session.scalars(
            select(IntegrationSyncRun)
            .where(*conditions)
            .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return IntegrationSyncListResponse(
        items=await _sync_reads(session, runs),
        total=total,
        limit=limit,
        offset=offset,
    )
