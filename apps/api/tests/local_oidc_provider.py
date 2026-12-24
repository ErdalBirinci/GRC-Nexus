"""Run the synthetic OIDC test provider as a local HTTP server for browser smoke tests."""

import os
from urllib.parse import urlencode

import httpx
import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from tests.oidc_fake import FakeOidcProvider

ISSUER = os.environ.get("OIDC_LOCAL_ISSUER", "http://127.0.0.1:9010")
CLIENT_ID = os.environ.get("OIDC_LOCAL_CLIENT_ID", "grc-nexus-local-smoke")
CLIENT_SECRET = os.environ.get("OIDC_LOCAL_CLIENT_SECRET", "local-synthetic-smoke-secret")
SUBJECT = os.environ.get("OIDC_LOCAL_SUBJECT", "local-smoke-invitee")
EMAIL = os.environ.get("OIDC_LOCAL_EMAIL", "smoke.invitee@example.test")
NAME = os.environ.get("OIDC_LOCAL_NAME", "Smoke Invitee")
PORT = int(os.environ.get("OIDC_LOCAL_PORT", "9010"))

provider = FakeOidcProvider(
    issuer=ISSUER,
    client_id=CLIENT_ID,
    client_secret=CLIENT_SECRET,
)
provider.identity_claims[SUBJECT] = {
    "email": EMAIL,
    "email_verified": True,
    "name": NAME,
}

app = FastAPI()


def _proxy(http_request: httpx.Request) -> Response:
    response = provider.handle(http_request)
    return JSONResponse(response.json(), status_code=response.status_code)


@app.get("/.well-known/openid-configuration")
async def discovery(request: Request) -> Response:
    return _proxy(httpx.Request("GET", str(request.url)))


@app.get("/jwks")
async def jwks(request: Request) -> Response:
    return _proxy(httpx.Request("GET", str(request.url)))


@app.get("/authorize")
async def authorize(request: Request) -> Response:
    query = request.query_params
    code, state = provider.authorize(str(request.url), subject=SUBJECT)
    redirect_uri = query["redirect_uri"]
    separator = "&" if "?" in redirect_uri else "?"
    location = f"{redirect_uri}{separator}{urlencode({'code': code, 'state': state})}"
    return RedirectResponse(location, status_code=302)


@app.post("/token")
async def token(request: Request) -> Response:
    http_request = httpx.Request(
        "POST",
        str(request.url),
        headers={"authorization": request.headers.get("authorization", "")},
        content=await request.body(),
    )
    return _proxy(http_request)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
