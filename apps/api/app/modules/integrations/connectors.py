"""Execution runtimes for Integration Hub connectors.

The generic REST connector performs live read-only GET requests only to allowlisted https
hosts whose DNS answers are public addresses. Simulated connectors perform no network calls.
"""

import asyncio
import base64
import ipaddress
import json
import re
import socket
from dataclasses import dataclass

import httpx

from app.core.config import Settings
from app.modules.integrations.catalog import ConnectorDefinition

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


async def ensure_allowed_rest_target(config: dict[str, str], settings: Settings) -> RestTarget:
    base_url = config.get("base_url", "").rstrip("/")
    path = config.get("path", "")
    if path and (not _SAFE_PATH_PATTERN.fullmatch(path) or ".." in path.split("/")):
        raise ConnectorBlockedError("REST connector target path is not valid.")
    url = f"{base_url}{path}"
    if any(ord(character) < 33 for character in url):
        raise ConnectorBlockedError("REST connector target is not a valid URL.")
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, ValueError):
        raise ConnectorBlockedError("REST connector target is not a valid URL.") from None
    host = (parsed.host or "").lower().rstrip(".")
    if (
        parsed.scheme != "https"
        or not host
        or parsed.userinfo
        or parsed.query
        or parsed.fragment
        or ".." in parsed.path.split("/")
    ):
        raise ConnectorBlockedError(
            "REST connector targets must be https URLs without credentials, query or fragments."
        )
    if host not in settings.integration_allowed_host_set:
        raise ConnectorBlockedError(
            "The integration host is not listed in INTEGRATION_ALLOWED_HOSTS."
        )
    port = parsed.port if parsed.port is not None else 443
    if not 1 <= port <= 65535:
        raise ConnectorBlockedError("REST connector targets must use a valid https port.")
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
    return RestTarget(
        url=url,
        connect_url=f"https://{host_literal}:{port}{parsed.raw_path.decode('ascii')}",
        host=host,
        host_header=host if port == 443 else f"{host}:{port}",
        address=address,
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


async def perform_rest_request(
    target: RestTarget,
    credentials: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RestResponse:
    timeout = httpx.Timeout(settings.integration_http_timeout_seconds)
    headers = _auth_headers(credentials)
    headers["Host"] = target.host_header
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
                "GET",
                target.connect_url,
                headers=headers,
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
            )
    except httpx.TimeoutException:
        raise ConnectorRequestError("Connection failed: the request timed out.") from None
    except httpx.HTTPError:
        raise ConnectorRequestError("Connection failed: the host could not be reached.") from None


async def run_rest_test(
    target: RestTarget,
    credentials: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ConnectorTestOutcome:
    try:
        response = await perform_rest_request(target, credentials, settings, transport=transport)
    except ConnectorRequestError as exc:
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


async def run_rest_sync(
    target: RestTarget,
    credentials: dict[str, str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ConnectorSyncOutcome:
    try:
        response = await perform_rest_request(target, credentials, settings, transport=transport)
    except ConnectorRequestError as exc:
        return ConnectorSyncOutcome(
            mode="live",
            status="failed",
            records_fetched=0,
            error_message=str(exc),
            summary={},
        )
    if not 200 <= response.status_code < 300:
        return ConnectorSyncOutcome(
            mode="live",
            status="failed",
            records_fetched=0,
            error_message=f"The integration returned HTTP {response.status_code}.",
            summary={},
        )
    body = response.json_body
    if isinstance(body, list):
        count = len(body)
        list_key: str | None = None
        top_level_keys: list[str] = []
    elif isinstance(body, dict):
        body_dict: dict[str, object] = {str(key): value for key, value in body.items()}
        list_key = next(
            (
                key
                for key in ("value", "items", "data", "results")
                if isinstance(body_dict.get(key), list)
            ),
            None,
        )
        records = body_dict.get(list_key) if list_key is not None else None
        count = len(records) if isinstance(records, list) else 1
        top_level_keys = sorted(body_dict)[:20]
    else:
        return ConnectorSyncOutcome(
            mode="live",
            status="failed",
            records_fetched=0,
            error_message="The integration response was not valid JSON.",
            summary={},
        )
    summary: dict[str, object] = {
        "record_count": count,
        "top_level_keys": top_level_keys,
        "response_bytes": response.byte_count,
    }
    if list_key is not None:
        summary["list_key"] = list_key
    return ConnectorSyncOutcome(
        mode="live",
        status="completed",
        records_fetched=count,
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
