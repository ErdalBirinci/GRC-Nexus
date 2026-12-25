"""Authenticated bounce webhook for invitation emails."""

import hashlib
import hmac
import time
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_session
from app.core.errors import AppError, request_id_from
from app.modules.identity.email_bounces import record_email_bounce
from app.modules.identity.schemas import EmailBounceCreate, FailedEmailAddressRead

router = APIRouter(prefix="/email/bounces", tags=["identity"])


async def require_bounce_secret(request: Request) -> None:
    settings = cast(Settings, request.app.state.settings)
    legacy_secret = settings.bounce_webhook_secret
    signing_secret = settings.bounce_webhook_signing_secret
    if legacy_secret is None and signing_secret is None:
        raise AppError(404, "not_found", "The requested resource was not found.")

    provided = request.headers.get("X-Bounce-Secret", "")
    if legacy_secret is not None:
        expected = legacy_secret.get_secret_value()
        if hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
            return

    if signing_secret is not None:
        timestamp_header = request.headers.get("X-Bounce-Timestamp", "")
        signature_header = request.headers.get("X-Bounce-Signature", "")
        try:
            timestamp = int(timestamp_header)
        except ValueError:
            timestamp = -1
        now = int(time.time())
        if (
            timestamp >= 0
            and abs(now - timestamp) <= settings.bounce_webhook_timestamp_tolerance_seconds
            and signature_header.startswith("sha256=")
        ):
            body = await request.body()
            signed = f"{timestamp}.".encode() + body
            expected_signature = (
                "sha256="
                + hmac.new(
                    signing_secret.get_secret_value().encode("utf-8"),
                    signed,
                    hashlib.sha256,
                ).hexdigest()
            )
            if hmac.compare_digest(
                signature_header.encode("utf-8"), expected_signature.encode("utf-8")
            ):
                return

    raise AppError(401, "authentication_failed", "Bounce webhook authentication failed.")


@router.post(
    "",
    response_model=FailedEmailAddressRead,
    dependencies=[Depends(require_bounce_secret)],
)
async def create_email_bounce(
    payload: EmailBounceCreate,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> FailedEmailAddressRead:
    return await record_email_bounce(session, payload, request_id=request_id_from(request))
