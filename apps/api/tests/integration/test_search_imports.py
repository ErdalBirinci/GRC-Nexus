"""PostgreSQL integration tests for global search and CSV/XLSX import-export."""

import io
import uuid
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.main import create_app

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def search_imports_context(
    database_url: str,
    app_database_url: str,
    phase1_data: dict[str, object],
    tmp_path: Path,
) -> AsyncIterator[dict[str, object]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        evidence_storage_path=str(tmp_path / "evidence"),
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    owner_engine = create_engine(
        Settings(
            _env_file=None,
            app_env=AppEnvironment.TEST,
            auth_mode=AuthMode.DISABLED,
            database_url=database_url,
            log_level="WARNING",
        )
    )
    owner_sessions = create_session_factory(owner_engine)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "client": client,
            "phase1": phase1_data,
            "owner_sessions": owner_sessions,
        }
    await owner_engine.dispose()
    await application.state.engine.dispose()


async def test_search_is_permission_scoped_and_escapes_wildcards(
    search_imports_context: dict[str, object],
) -> None:
    client = search_imports_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = search_imports_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")

    missing_org = await client.get("/api/v1/search", headers=admin, params={"q": "synthetic"})
    assert missing_org.status_code == 422
    short = await client.get("/api/v1/search", headers=admin, params={**acme_params, "q": "a"})
    assert short.status_code == 422
    forbidden = await client.get(
        "/api/v1/search", headers=admin, params={**globex_params, "q": "synthetic"}
    )
    assert forbidden.status_code == 403

    admin_response = await client.get(
        "/api/v1/search", headers=admin, params={**acme_params, "q": "synthetic"}
    )
    assert admin_response.status_code == 200, admin_response.text
    admin_body = admin_response.json()
    assert admin_body["query"] == "synthetic"
    admin_groups = {group["kind"]: group for group in admin_body["groups"]}
    assert {"controls", "risks", "evidence", "documents", "audits", "privacy"} <= set(admin_groups)
    assert admin_groups["controls"]["items"]
    assert all(
        set(item) == {"id", "title", "subtitle", "href"}
        for group in admin_groups.values()
        for item in group["items"]
    )
    assert all(len(group["items"]) <= 5 for group in admin_groups.values())

    member_response = await client.get(
        "/api/v1/search", headers=member, params={**acme_params, "q": "synthetic"}
    )
    assert member_response.status_code == 200, member_response.text
    member_kinds = {group["kind"] for group in member_response.json()["groups"]}
    assert "controls" in member_kinds
    assert "evidence" not in member_kinds
    assert "audits" not in member_kinds

    wildcard = await client.get("/api/v1/search", headers=admin, params={**acme_params, "q": "%%"})
    assert wildcard.status_code == 200, wildcard.text
    assert all(group["items"] == [] for group in wildcard.json()["groups"])


async def test_control_csv_dry_run_import_duplicate_and_xlsx(
    search_imports_context: dict[str, object],
) -> None:
    client = search_imports_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = search_imports_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    code = f"IMP-CTL-{uuid.uuid4().hex[:8].upper()}"
    csv_text = (
        "control_code,title,description,control_domain,control_type,"
        "owner_membership_email,implementation_status,review_date\n"
        f"{code},Synthetic imported control,Synthetic description,Operations,"
        "Detective,,planned,2027-06-30\n"
    )

    dry_run = await client.post(
        "/api/v1/imports/controls",
        headers=admin,
        params=params,
        json={"csv_text": csv_text, "dry_run": True},
    )
    assert dry_run.status_code == 200, dry_run.text
    assert dry_run.json() == {
        "total_rows": 1,
        "created": 0,
        "dry_run": True,
        "errors": [],
    }

    invalid = await client.post(
        "/api/v1/imports/controls",
        headers=admin,
        params=params,
        json={
            "csv_text": "control_code,title,implementation_status\nBAD-1, ,nonsense\n",
            "dry_run": False,
        },
    )
    assert invalid.status_code == 200, invalid.text
    invalid_body = invalid.json()
    assert invalid_body["created"] == 0
    assert invalid_body["errors"] and invalid_body["errors"][0]["row"] == 2

    forbidden = await client.post(
        "/api/v1/imports/controls",
        headers=member,
        params=params,
        json={"csv_text": csv_text, "dry_run": True},
    )
    assert forbidden.status_code == 403

    imported = await client.post(
        "/api/v1/imports/controls",
        headers=admin,
        params=params,
        json={"csv_text": csv_text, "dry_run": False},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["created"] == 1
    assert imported.json()["errors"] == []

    duplicate = await client.post(
        "/api/v1/imports/controls",
        headers=admin,
        params=params,
        json={"csv_text": csv_text, "dry_run": True},
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["created"] == 0
    assert duplicate.json()["errors"][0]["row"] == 2
    assert "already exists" in duplicate.json()["errors"][0]["message"]

    template = await client.get(
        "/api/v1/imports/controls/template.xlsx", headers=admin, params=params
    )
    assert template.status_code == 200
    assert template.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in template.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(template.content)) as archive:
        assert "xl/workbook.xml" in archive.namelist()
        assert "control_code" in archive.read("xl/worksheets/sheet1.xml").decode("utf-8")

    exported = await client.get(
        "/api/v1/imports/controls/export.xlsx", headers=admin, params=params
    )
    assert exported.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert '<t xml:space="preserve">control_code</t>' in sheet
        assert '<t xml:space="preserve">Synthetic imported control</t>' in sheet


async def test_risk_csv_import_export_and_validation(
    search_imports_context: dict[str, object],
) -> None:
    client = search_imports_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = search_imports_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")
    code = f"IMP-RSK-{uuid.uuid4().hex[:8].upper()}"
    csv_text = (
        "risk_code,title,risk_statement,cause,event,consequence,category,"
        "owner_membership_email,treatment_option,status,inherent_likelihood,"
        "inherent_impact,review_date\n"
        f"{code},Synthetic imported risk,Synthetic risk statement,Cause,Event,"
        "Consequence,Access and identity,,mitigate,identified,3,4,2027-05-01\n"
    )

    bad_category = await client.post(
        "/api/v1/imports/risks",
        headers=admin,
        params=params,
        json={
            "csv_text": (
                "risk_code,title,risk_statement,category,inherent_likelihood,"
                "inherent_impact\nX-1,Synthetic,Synthetic statement,Missing category,3,4\n"
            ),
            "dry_run": False,
        },
    )
    assert bad_category.status_code == 200
    assert bad_category.json()["created"] == 0
    assert "not found" in bad_category.json()["errors"][0]["message"]

    dry_run = await client.post(
        "/api/v1/imports/risks",
        headers=admin,
        params=params,
        json={"csv_text": csv_text, "dry_run": True},
    )
    assert dry_run.status_code == 200, dry_run.text
    assert dry_run.json()["errors"] == []
    assert dry_run.json()["created"] == 0

    imported = await client.post(
        "/api/v1/imports/risks",
        headers=admin,
        params=params,
        json={"csv_text": csv_text, "dry_run": False},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["created"] == 1

    exported = await client.get("/api/v1/imports/risks/export.xlsx", headers=admin, params=params)
    assert exported.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "Synthetic imported risk" in sheet

    template = await client.get("/api/v1/imports/risks/template.xlsx", headers=admin, params=params)
    assert template.status_code == 200
    assert template.content.startswith(b"PK")
