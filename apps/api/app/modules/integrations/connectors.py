"""Execution runtimes for Integration Hub connectors.

The generic REST connector performs live read-only GET requests only to allowlisted https
hosts whose DNS answers are public addresses. It supports OAuth2 client-credentials and
authorization-code tokens, bounded pagination, request rate limiting/429 retry and shared record
normalization.
Simulated connectors perform no network calls.
"""

import asyncio
import base64
import ipaddress
import json
import math
import re
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

import httpx

from app.core.config import Settings
from app.modules.integrations.catalog import (
    OAUTH_ACCESS_TOKEN_KEY,
    OAUTH_EXPIRES_AT_KEY,
    OAUTH_REFRESH_TOKEN_KEY,
    ConnectorDefinition,
)

NORMALIZATION_VERSION = "1"
NEXT_PAGE_KEYS = ("@odata.nextLink", "nextLink", "next", "next_page_url")
LIST_KEYS = ("value", "items", "data", "results", "records")
_EXTERNAL_ID_KEYS = ("id", "_id", "uuid", "key", "external_id", "name")
_TITLE_KEYS = ("title", "name", "subject", "displayName", "summary", "description")
_STATUS_KEYS = ("status", "state", "severity", "priority")
_OWNER_KEYS = ("owner", "assignee", "assigned_to", "owner_email")
_UPDATED_AT_KEYS = ("updated_at", "updatedAt", "modified", "modifiedAt", "lastModifiedDateTime")
_CANONICAL_KEYS = frozenset(
    _EXTERNAL_ID_KEYS + _TITLE_KEYS + _STATUS_KEYS + _OWNER_KEYS + _UPDATED_AT_KEYS
)

# IPv6 prefixes that can translate to IPv4 addresses (for example NAT64).
# ``is_global`` reports some of these as public, so block them explicitly.
_BLOCKED_IPV6_NETWORKS = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
)


class ConnectorBlockedError(RuntimeError):
    """Raised when an outbound target violates the allowlist or SSRF policy."""


class ConnectorRequestError(RuntimeError):
    """Raised with a safe, client-readable message when an outbound request fails."""


@dataclass(frozen=True)
class RestTarget:
    """A validated REST target with a pinned public address for the connection."""

    url: str
    connect_url: str
    host: str
    host_header: str
    address: str


@dataclass(frozen=True)
class RestResponse:
    status_code: int
    json_body: object | None
    byte_count: int
    content_type: str
    link_header: str | None = None
    retry_after: str | None = None


@dataclass(frozen=True)
class ConnectorTestOutcome:
    mode: str
    outcome: str
    verified: bool
    http_status: int | None
    message: str


@dataclass(frozen=True)
class ConnectorSyncOutcome:
    mode: str
    status: str
    records_fetched: int
    error_message: str | None
    summary: dict[str, object]


@dataclass(frozen=True)
class NormalizedRecord:
    """Canonical record shape shared by live connectors for later evidence mapping."""

    entity_type: str
    external_id: str | None = None
    title: str | None = None
    status: str | None = None
    owner: str | None = None
    updated_at: str | None = None
    attributes: dict[str, str | int | float | bool] = field(default_factory=dict)


class RequestRateLimiter:
    """Minimum-interval limiter with injectable clock/sleep for deterministic tests."""

    def __init__(
        self,
        requests_per_minute: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._interval = 60.0 / requests_per_minute if requests_per_minute > 0 else 0.0
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        if self._interval <= 0:
            return
        async with self._lock:
            now = self._clock()
            if self._last is not None:
                delay = self._last + self._interval - now
                if delay > 0:
                    await self._sleep(delay)
            self._last = self._clock()

    async def pause(self, seconds: float) -> None:
        if seconds > 0:
            await self._sleep(seconds)


async def _resolve_hosts(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def _is_public_address(raw_address: str) -> bool:
    try:
        address = ipaddress.ip_address(raw_address)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and any(
        address in network for network in _BLOCKED_IPV6_NETWORKS
    ):
        return False
    # ``is_global`` excludes private, loopback, link-local, multicast, reserved,
    # unspecified, IPv4-mapped, 6to4 and Teredo addresses.
    return address.is_global


_SAFE_PATH_PATTERN = re.compile(r"^/[A-Za-z0-9._~/-]*$")


async def _ensure_allowed_url(
    url: str,
    settings: Settings,
    *,
    allow_query: bool,
    label: str = "REST connector target",
) -> RestTarget:
    if any(ord(character) < 33 or ord(character) == 127 for character in url):
        raise ConnectorBlockedError(f"{label} is not a valid URL.")
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, ValueError):
        raise ConnectorBlockedError(f"{label} is not a valid URL.") from None
    host = (parsed.host or "").lower().rstrip(".")
    invalid_reason = (
        parsed.scheme != "https"
        or not host
        or parsed.userinfo
        or parsed.fragment
        or (".." in parsed.path.split("/"))
        or (bool(parsed.query) and not allow_query)
    )
    if invalid_reason:
        if allow_query:
            raise ConnectorBlockedError(
                f"{label} must be an https URL without credentials or fragments."
            )
        raise ConnectorBlockedError(
            f"{label} must be an https URL without credentials, query or fragments."
        )
    if host not in settings.integration_allowed_host_set:
        raise ConnectorBlockedError(
            "The integration host is not listed in INTEGRATION_ALLOWED_HOSTS."
        )
    port = parsed.port if parsed.port is not None else 443
    if not 1 <= port <= 65535:
        raise ConnectorBlockedError(f"{label} must use a valid https port.")
    try:
        addresses = await _resolve_hosts(host, port)
    except OSError:
        raise ConnectorRequestError("The integration host could not be resolved.") from None
    if not addresses:
        raise ConnectorRequestError("The integration host could not be resolved.")
    if not all(_is_public_address(address) for address in addresses):
        raise ConnectorBlockedError(
            "The integration host resolves to a non-public network address."
        )
    address = addresses[0]
    host_literal = f"[{address}]" if ":" in address else address
    raw_path = parsed.raw_path.decode("ascii")
    if parsed.query and "?" not in raw_path:
        raw_path = f"{raw_path}?{parsed.query.decode('ascii')}"
    return RestTarget(
        url=url,
        connect_url=f"https://{host_literal}:{port}{raw_path}",
        host=host,
        host_header=host if port == 443 else f"{host}:{port}",
        address=address,
    )


async def ensure_allowed_rest_target(config: dict[str, str], settings: Settings) -> RestTarget:
    base_url = config.get("base_url", "").rstrip("/")
    path = config.get("path", "")
    if path and (not _SAFE_PATH_PATTERN.fullmatch(path) or ".." in path.split("/")):
        raise ConnectorBlockedError("REST connector target path is not valid.")
    return await _ensure_allowed_url(f"{base_url}{path}", settings, allow_query=False)


async def ensure_allowed_rest_url(url: str, settings: Settings) -> RestTarget:
    """Validate a pagination or OAuth URL; query strings are allowed on allowlisted hosts."""

    return await _ensure_allowed_url(url, settings, allow_query=True, label="REST connector link")


async def ensure_allowed_oauth_token_target(token_url: str, settings: Settings) -> RestTarget:
    return await _ensure_allowed_url(
        token_url, settings, allow_query=False, label="OAuth token URL"
    )


async def ensure_allowed_oauth_authorization_target(
    authorization_url: str, settings: Settings
) -> RestTarget:
    return await _ensure_allowed_url(
        authorization_url, settings, allow_query=False, label="OAuth authorization URL"
    )


def _auth_headers(credentials: dict[str, str]) -> dict[str, str]:
    headers = {"Accept": "application/json", "User-Agent": "GRC-Nexus-Integration/1.0"}
    bearer = credentials.get("bearer_token")
    api_key = credentials.get("api_key")
    username = credentials.get("basic_username")
    password = credentials.get("basic_password")
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    elif api_key:
        headers["X-API-Key"] = api_key
    elif username and password:
        token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
        headers["Authorization"] = f"Basic {token}"
    return headers


async def _stream_request(
    target: RestTarget,
    method: str,
    headers: dict[str, str],
    content: bytes | None,
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RestResponse:
    timeout = httpx.Timeout(settings.integration_http_timeout_seconds)
    request_headers = {**headers, "Host": target.host_header}
    try:
        async with (
            httpx.AsyncClient(
                follow_redirects=False,
                trust_env=False,
                timeout=timeout,
                transport=transport,
            ) as client,
            # Connect to the already validated address so a second DNS lookup cannot
            # redirect the request to a private network. SNI keeps certificate checks
            # bound to the allowlisted hostname.
            client.stream(
                method,
                target.connect_url,
                headers=request_headers,
                content=content,
                extensions={"sni_hostname": target.host},
            ) as response,
        ):
            chunks = bytearray()
            async for chunk in response.aiter_bytes():
                chunks.extend(chunk)
                if len(chunks) > settings.integration_max_response_bytes:
                    raise ConnectorRequestError(
                        "The integration response exceeded the allowed size."
                    )
            body: object | None = None
            if chunks:
                try:
                    body = json.loads(chunks.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    body = None
            return RestResponse(
                status_code=response.status_code,
                json_body=body,
                byte_count=len(chunks),
                content_type=response.headers.get("content-type", ""),
                link_header=response.headers.get("link"),
                retry_after=response.headers.get("retry-after"),
            )
    except httpx.TimeoutException:
        raise ConnectorRequestError("Connection failed: the request timed out.") from None
    except httpx.HTTPError:
        raise ConnectorRequestError("Connection failed: the host could not be reached.") from None


async def perform_rest_request(
    target: RestTarget,
    credentials: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RestResponse:
    return await _stream_request(
        target,
        "GET",
        _auth_headers(credentials),
        None,
        settings,
        transport=transport,
    )


@dataclass(frozen=True)
class OAuthTokenResult:
    access_token: str
    refresh_token: str | None = None
    expires_in: int | None = None


_OAUTH_EXPIRY_SKEW = timedelta(seconds=60)
_MAX_TOKEN_LENGTH = 4096
_MAX_TOKEN_LIFETIME_SECONDS = 315_360_000


def _parse_oauth_expiry(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def oauth_access_token_valid(credentials: dict[str, str], *, now: datetime | None = None) -> bool:
    """Return True when a stored OAuth access token exists and is not near expiry."""

    if not credentials.get(OAUTH_ACCESS_TOKEN_KEY):
        return False
    expires_at = _parse_oauth_expiry(credentials.get(OAUTH_EXPIRES_AT_KEY))
    if expires_at is None:
        return True
    return expires_at > (now or datetime.now(UTC)) + _OAUTH_EXPIRY_SKEW


def apply_oauth_token_result(
    credentials: dict[str, str],
    result: OAuthTokenResult,
    *,
    now: datetime | None = None,
    replace_refresh_token: bool = True,
) -> dict[str, str]:
    """Return a copy of credentials with internal OAuth token fields updated."""

    updated = dict(credentials)
    updated[OAUTH_ACCESS_TOKEN_KEY] = result.access_token
    if result.refresh_token is not None:
        updated[OAUTH_REFRESH_TOKEN_KEY] = result.refresh_token
    elif replace_refresh_token:
        updated.pop(OAUTH_REFRESH_TOKEN_KEY, None)
    if result.expires_in is not None:
        expires_at = (now or datetime.now(UTC)) + timedelta(seconds=result.expires_in)
        updated[OAUTH_EXPIRES_AT_KEY] = expires_at.isoformat()
    else:
        updated.pop(OAUTH_EXPIRES_AT_KEY, None)
    return updated


def _parse_token_response(response: RestResponse) -> OAuthTokenResult:
    if not 200 <= response.status_code < 300:
        raise ConnectorRequestError(f"OAuth token request failed with HTTP {response.status_code}.")
    body = response.json_body
    if not isinstance(body, dict):
        raise ConnectorRequestError("OAuth token endpoint did not return a valid JSON object.")
    token = body.get("access_token")
    token_type = body.get("token_type", "Bearer")
    if (
        not isinstance(token, str)
        or not token.strip()
        or len(token) > _MAX_TOKEN_LENGTH
        or any(ord(character) < 33 or ord(character) == 127 for character in token)
    ):
        raise ConnectorRequestError("OAuth token endpoint did not return an access token.")
    if not isinstance(token_type, str) or token_type.lower() != "bearer":
        raise ConnectorRequestError("OAuth token endpoint returned an unsupported token type.")
    refresh_token: str | None = None
    raw_refresh = body.get("refresh_token")
    if raw_refresh is not None:
        if (
            not isinstance(raw_refresh, str)
            or not raw_refresh.strip()
            or len(raw_refresh) > _MAX_TOKEN_LENGTH
            or any(ord(character) < 33 or ord(character) == 127 for character in raw_refresh)
        ):
            raise ConnectorRequestError("OAuth token endpoint returned an invalid refresh token.")
        refresh_token = raw_refresh.strip()
    expires_in: int | None = None
    raw_expires_in = body.get("expires_in")
    if raw_expires_in is not None:
        if (
            isinstance(raw_expires_in, bool)
            or not isinstance(raw_expires_in, int)
            or not 1 <= raw_expires_in <= _MAX_TOKEN_LIFETIME_SECONDS
        ):
            raise ConnectorRequestError("OAuth token endpoint returned an invalid expires_in.")
        expires_in = raw_expires_in
    return OAuthTokenResult(
        access_token=token.strip(), refresh_token=refresh_token, expires_in=expires_in
    )


async def _token_request(
    token_url: str,
    form: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> OAuthTokenResult:
    target = await ensure_allowed_oauth_token_target(token_url, settings)
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "GRC-Nexus-Integration/1.0",
    }
    response = await _stream_request(
        target,
        "POST",
        headers,
        urlencode(form).encode("ascii"),
        settings,
        transport=transport,
    )
    return _parse_token_response(response)


async def exchange_authorization_code(
    *,
    token_url: str,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> OAuthTokenResult:
    """Exchange an authorization code using PKCE S256 at the allowlisted token URL."""

    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret,
        "code_verifier": code_verifier,
    }
    return await _token_request(token_url, form, settings, transport=transport)


async def refresh_oauth_token(
    credentials: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> OAuthTokenResult:
    refresh_token = credentials.get(OAUTH_REFRESH_TOKEN_KEY)
    if not refresh_token:
        raise ConnectorRequestError("OAuth refresh token is not stored.")
    form = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": credentials["oauth_client_id"],
        "client_secret": credentials["oauth_client_secret"],
    }
    scope = credentials.get("oauth_scope")
    if scope:
        form["scope"] = scope
    return await _token_request(credentials["oauth_token_url"], form, settings, transport=transport)


async def _authorized_credentials(
    credentials: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, str]:
    if "oauth_client_id" not in credentials:
        return credentials
    if oauth_access_token_valid(credentials):
        return {"bearer_token": credentials[OAUTH_ACCESS_TOKEN_KEY]}
    if "oauth_authorization_url" in credentials:
        if not credentials.get(OAUTH_REFRESH_TOKEN_KEY):
            raise ConnectorRequestError("OAuth authorization is required for this integration.")
        refreshed = await refresh_oauth_token(credentials, settings, transport=transport)
        return {"bearer_token": refreshed.access_token}
    form = {
        "grant_type": "client_credentials",
        "client_id": credentials["oauth_client_id"],
        "client_secret": credentials["oauth_client_secret"],
    }
    scope = credentials.get("oauth_scope")
    if scope:
        form["scope"] = scope
    result = await _token_request(
        credentials["oauth_token_url"], form, settings, transport=transport
    )
    return {"bearer_token": result.access_token}


async def run_rest_test(
    target: RestTarget,
    credentials: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ConnectorTestOutcome:
    try:
        authorized = await _authorized_credentials(credentials, settings, transport=transport)
        response = await perform_rest_request(target, authorized, settings, transport=transport)
    except (ConnectorBlockedError, ConnectorRequestError) as exc:
        return ConnectorTestOutcome(
            mode="live",
            outcome="failed",
            verified=False,
            http_status=None,
            message=str(exc),
        )
    if 200 <= response.status_code < 300:
        return ConnectorTestOutcome(
            mode="live",
            outcome="passed",
            verified=True,
            http_status=response.status_code,
            message=f"Connection succeeded with HTTP {response.status_code}.",
        )
    return ConnectorTestOutcome(
        mode="live",
        outcome="failed",
        verified=False,
        http_status=response.status_code,
        message=f"Connection failed with HTTP {response.status_code}.",
    )


def _retry_after_delay(header: str | None, settings: Settings) -> float:
    cap = settings.integration_max_retry_after_seconds
    if cap <= 0:
        return 0.0
    if header:
        value = header.strip()
        try:
            seconds = float(value)
        except ValueError:
            try:
                parsed_date = parsedate_to_datetime(value)
                if parsed_date.tzinfo is None:
                    parsed_date = parsed_date.replace(tzinfo=UTC)
                seconds = (parsed_date - datetime.now(UTC)).total_seconds()
            except (TypeError, ValueError, OverflowError):
                seconds = 1.0
        if math.isfinite(seconds):
            return min(max(seconds, 0.0), cap)
    return min(1.0, cap)


def _extract_next_link(body: object, link_header: str | None) -> str | None:
    if isinstance(body, dict):
        body_dict: dict[str, object] = {str(key): value for key, value in body.items()}
        for key in NEXT_PAGE_KEYS:
            value = body_dict.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        links = body_dict.get("links")
        if isinstance(links, dict):
            next_value = links.get("next")
            if isinstance(next_value, str) and next_value.strip():
                return next_value.strip()
    if link_header:
        for part in link_header.split(","):
            match = re.match(r"\s*<([^>]+)>\s*;(.*)$", part)
            if match and re.search(r'rel\s*=\s*"?next"?', match.group(2), re.IGNORECASE):
                return match.group(1).strip()
    return None


def _resolve_next_url(current_url: str, next_link: str) -> str:
    if any(ord(character) < 33 or ord(character) == 127 for character in next_link):
        raise ConnectorBlockedError("The integration returned an invalid pagination link.")
    try:
        return str(httpx.URL(current_url).join(next_link))
    except (httpx.InvalidURL, ValueError):
        raise ConnectorBlockedError(
            "The integration returned an invalid pagination link."
        ) from None


def _extract_page(
    body: object,
) -> tuple[list[object], str | None, list[str]] | None:
    if isinstance(body, list):
        return list(body), None, []
    if isinstance(body, dict):
        body_dict: dict[str, object] = {str(key): value for key, value in body.items()}
        list_key = next(
            (key for key in LIST_KEYS if isinstance(body_dict.get(key), list)),
            None,
        )
        if list_key is not None:
            records = body_dict.get(list_key)
            if isinstance(records, list):
                return list(records), list_key, sorted(body_dict)[:20]
        return [body_dict], None, sorted(body_dict)[:20]
    return None


def _clean_scalar(value: object, *, max_length: int = 300) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return str(value)[:max_length]
    if isinstance(value, str):
        text = value.strip()
        return text[:max_length] if text else None
    return None


def _first_value(
    data: dict[str, object], keys: tuple[str, ...], *, max_length: int = 300
) -> str | None:
    for key in keys:
        cleaned = _clean_scalar(data.get(key), max_length=max_length)
        if cleaned is not None:
            return cleaned
    return None


def normalize_record(record: object, *, entity_type: str = "records") -> NormalizedRecord:
    if not isinstance(record, dict):
        return NormalizedRecord(entity_type=entity_type)
    data: dict[str, object] = {str(key): value for key, value in record.items()}
    attributes: dict[str, str | int | float | bool] = {}
    for key, value in sorted(data.items()):
        if key in _CANONICAL_KEYS or len(attributes) >= 25:
            continue
        attribute_key = key[:64]
        if isinstance(value, bool):
            attributes[attribute_key] = value
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            if math.isfinite(float(value)):
                attributes[attribute_key] = value
        elif isinstance(value, str):
            cleaned = value.strip()
            if cleaned:
                attributes[attribute_key] = cleaned[:500]
    return NormalizedRecord(
        entity_type=entity_type,
        external_id=_first_value(data, _EXTERNAL_ID_KEYS, max_length=200),
        title=_first_value(data, _TITLE_KEYS, max_length=300),
        status=_first_value(data, _STATUS_KEYS, max_length=80),
        owner=_first_value(data, _OWNER_KEYS, max_length=200),
        updated_at=_first_value(data, _UPDATED_AT_KEYS, max_length=64),
        attributes=attributes,
    )


def normalize_records(
    records: list[object], *, entity_type: str = "records"
) -> list[NormalizedRecord]:
    return [normalize_record(record, entity_type=entity_type) for record in records]


def summarize_normalized_records(records: list[NormalizedRecord]) -> list[str]:
    present: set[str] = set()
    for record in records:
        if record.external_id is not None:
            present.add("external_id")
        if record.title is not None:
            present.add("title")
        if record.status is not None:
            present.add("status")
        if record.owner is not None:
            present.add("owner")
        if record.updated_at is not None:
            present.add("updated_at")
        if record.attributes:
            present.add("attributes")
    return sorted(present)


async def run_rest_sync(
    target: RestTarget,
    credentials: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    connector: ConnectorDefinition | None = None,
    limiter: RequestRateLimiter | None = None,
) -> ConnectorSyncOutcome:
    def failed(message: str) -> ConnectorSyncOutcome:
        return ConnectorSyncOutcome(
            mode="live",
            status="failed",
            records_fetched=0,
            error_message=message,
            summary={},
        )

    try:
        authorized = await _authorized_credentials(credentials, settings, transport=transport)
    except (ConnectorBlockedError, ConnectorRequestError) as exc:
        return failed(str(exc))
    entity_type = (
        connector.simulated_entity if connector and connector.simulated_entity else "records"
    )
    active_limiter = limiter or RequestRateLimiter(settings.integration_rate_limit_per_minute)
    fetched_records: list[object] = []
    normalized: list[NormalizedRecord] = []
    pages_fetched = 0
    total_bytes = 0
    list_key: str | None = None
    top_level_keys: list[str] = []
    truncated = False
    current_target = target
    while True:
        response: RestResponse | None = None
        for attempt in range(2):
            await active_limiter.wait()
            try:
                response = await perform_rest_request(
                    current_target, authorized, settings, transport=transport
                )
            except ConnectorRequestError as exc:
                return failed(str(exc))
            if response.status_code != 429 or attempt == 1:
                break
            await active_limiter.pause(_retry_after_delay(response.retry_after, settings))
        if response is None:
            return failed("The integration request could not be completed.")
        if not 200 <= response.status_code < 300:
            return failed(f"The integration returned HTTP {response.status_code}.")
        pages_fetched += 1
        total_bytes += response.byte_count
        page = _extract_page(response.json_body)
        if page is None:
            return failed("The integration response was not valid JSON.")
        page_records, page_list_key, page_top_keys = page
        if pages_fetched == 1:
            top_level_keys = page_top_keys
        if list_key is None:
            list_key = page_list_key
        remaining = settings.integration_max_records - len(fetched_records)
        if remaining <= 0:
            truncated = True
            break
        if len(page_records) > remaining:
            page_records = page_records[:remaining]
            truncated = True
        fetched_records.extend(page_records)
        normalized.extend(normalize_records(page_records, entity_type=entity_type))
        if truncated:
            break
        next_link = _extract_next_link(response.json_body, response.link_header)
        if not next_link:
            break
        if pages_fetched >= settings.integration_max_pages:
            truncated = True
            break
        try:
            next_url = _resolve_next_url(current_target.url, next_link)
            if next_url == current_target.url:
                raise ConnectorBlockedError("The pagination link repeated the current URL.")
            current_target = await ensure_allowed_rest_url(next_url, settings)
        except ConnectorBlockedError as exc:
            return failed(f"The pagination link was rejected: {exc}")
        except ConnectorRequestError as exc:
            return failed(f"Pagination failed: {exc}")
    summary: dict[str, object] = {
        "record_count": len(fetched_records),
        "pages_fetched": pages_fetched,
        "truncated": truncated,
        "normalization_version": NORMALIZATION_VERSION,
        "normalized_count": len(normalized),
        "normalized_fields": summarize_normalized_records(normalized),
        "entity_type": entity_type,
        "top_level_keys": top_level_keys,
        "response_bytes": total_bytes,
    }
    if list_key is not None:
        summary["list_key"] = list_key
    return ConnectorSyncOutcome(
        mode="live",
        status="completed",
        records_fetched=len(fetched_records),
        error_message=None,
        summary=summary,
    )


def run_simulated_test(connector: ConnectorDefinition) -> ConnectorTestOutcome:
    return ConnectorTestOutcome(
        mode="simulated",
        outcome="simulated",
        verified=False,
        http_status=None,
        message=(
            f"Simulation only: no request was sent to {connector.name}. "
            "This result does not verify real connectivity or permissions."
        ),
    )


def run_simulated_sync(connector: ConnectorDefinition) -> ConnectorSyncOutcome:
    return ConnectorSyncOutcome(
        mode="simulated",
        status="completed",
        records_fetched=connector.simulated_record_count,
        error_message=None,
        summary={
            "simulated": True,
            "record_count": connector.simulated_record_count,
            "entity": connector.simulated_entity or "records",
            "note": (
                "Synthetic demonstration sync. No external service was contacted and no "
                "production data was collected."
            ),
        },
    )
