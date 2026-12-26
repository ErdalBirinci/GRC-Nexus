import hashlib

import httpx
import pytest

from app.core.storage import LocalEvidenceStorage, S3EvidenceStorage, StorageError


def make_s3(handler: object) -> S3EvidenceStorage:
    assert callable(handler)
    return S3EvidenceStorage(
        endpoint_url="http://minio.test:9000",
        bucket="grc-nexus-evidence",
        access_key="synthetic-access-key",
        secret_key="synthetic-secret-key",
        region="us-east-1",
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_s3_storage_signs_requests_and_handles_missing_objects() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "PUT":
            return httpx.Response(200)
        if request.method == "GET":
            if request.url.path.endswith("/missing"):
                return httpx.Response(404, content=b"<Error/>")
            return httpx.Response(200, content=b"payload")
        if request.method == "DELETE":
            return httpx.Response(204)
        raise AssertionError(request.method)

    storage = make_s3(handler)
    try:
        await storage.put("acme/evidence-id/version-id", b"payload")
        assert await storage.get("acme/evidence-id/version-id") == b"payload"
        await storage.delete("acme/evidence-id/version-id")
        with pytest.raises(FileNotFoundError):
            await storage.get("acme/evidence-id/missing")
    finally:
        await storage.aclose()

    put_request, get_request, delete_request, missing_request = seen
    for request in seen:
        authorization = request.headers["authorization"]
        assert authorization.startswith("AWS4-HMAC-SHA256 Credential=synthetic-access-key/")
        assert "SignedHeaders=host;x-amz-content-sha256;x-amz-date" in authorization
        assert request.headers["host"] == "minio.test:9000"
        assert "x-amz-date" in request.headers
    assert put_request.url.path == "/grc-nexus-evidence/acme/evidence-id/version-id"
    assert put_request.headers["x-amz-content-sha256"] == hashlib.sha256(b"payload").hexdigest()
    assert get_request.method == "GET"
    assert delete_request.method == "DELETE"
    assert missing_request.method == "GET"


@pytest.mark.asyncio
async def test_s3_storage_raises_storage_error_for_server_failures() -> None:
    storage = make_s3(lambda request: httpx.Response(500))
    try:
        with pytest.raises(StorageError):
            await storage.put("acme/evidence-id/version-id", b"payload")
        with pytest.raises(StorageError):
            await storage.delete("acme/evidence-id/version-id")
    finally:
        await storage.aclose()


def test_s3_storage_rejects_invalid_endpoint() -> None:
    with pytest.raises(ValueError, match="endpoint"):
        S3EvidenceStorage(
            endpoint_url="http://minio.test:9000/prefix",
            bucket="grc-nexus-evidence",
            access_key="key",
            secret_key="secret",
        )


@pytest.mark.asyncio
async def test_local_storage_rejects_path_traversal(tmp_path: object) -> None:
    from pathlib import Path

    assert isinstance(tmp_path, Path)
    storage = LocalEvidenceStorage(tmp_path / "evidence")
    with pytest.raises(ValueError, match="not valid"):
        await storage.put("../escaped", b"data")
    with pytest.raises(ValueError, match="not valid"):
        await storage.get("../../escaped")
    await storage.aclose()


@pytest.mark.asyncio
async def test_s3_storage_rejects_invalid_keys() -> None:
    storage = make_s3(lambda request: httpx.Response(200))
    try:
        for key in ("", "/leading", "../escaped", "a//b", "a\\b"):
            with pytest.raises(ValueError, match="key"):
                await storage.get(key)
    finally:
        await storage.aclose()
