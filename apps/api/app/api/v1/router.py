"""Version 1 API router."""

from fastapi import APIRouter

from app.api.v1 import health
from app.modules.ai import router as ai_router
from app.modules.assets import router as assets_router
from app.modules.audit import router as audit_router
from app.modules.audits import router as audits_router
from app.modules.automations import router as automations_router
from app.modules.compliance import router as compliance_router
from app.modules.documents import router as documents_router
from app.modules.evidence import router as evidence_router
from app.modules.governance import router as governance_router
from app.modules.identity import auth_router, bounce_router
from app.modules.identity import router as identity_router
from app.modules.imports import router as imports_router
from app.modules.integrations import router as integrations_router
from app.modules.isms import router as isms_router
from app.modules.jobs import router as jobs_router
from app.modules.notifications import router as notifications_router
from app.modules.organizations import router as organizations_router
from app.modules.privacy import router as privacy_router
from app.modules.quarantine import router as quarantine_router
from app.modules.remediation import router as remediation_router
from app.modules.reporting import router as reporting_router
from app.modules.risks import router as risks_router
from app.modules.search import router as search_router
from app.modules.vendors import router as vendors_router

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(auth_router.router)
api_router.include_router(bounce_router.router)
api_router.include_router(organizations_router.router)
api_router.include_router(identity_router.router)
api_router.include_router(isms_router.router)
api_router.include_router(compliance_router.router)
api_router.include_router(assets_router.router)
api_router.include_router(risks_router.router)
api_router.include_router(vendors_router.router)
api_router.include_router(integrations_router.router)
api_router.include_router(privacy_router.router)
api_router.include_router(automations_router.router)
api_router.include_router(jobs_router.router)
api_router.include_router(remediation_router.router)
api_router.include_router(governance_router.router)
api_router.include_router(search_router.router)
api_router.include_router(imports_router.router)
api_router.include_router(notifications_router.router)
api_router.include_router(ai_router.router)
api_router.include_router(evidence_router.router)
api_router.include_router(documents_router.router)
api_router.include_router(quarantine_router.router)
api_router.include_router(audits_router.router)
api_router.include_router(reporting_router.router)
api_router.include_router(audit_router.router)
