"""Connector catalog for the Integration Hub.

Only ``generic-rest`` performs live outbound requests in this build. Every other catalog entry
is a configuration shell in simulation mode: it validates settings, stores credentials
encrypted and produces clearly labeled synthetic results. It never claims a real connection.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit


class ConnectorCategory(StrEnum):
    IDENTITY = "identity"
    MICROSOFT = "microsoft"
    CLOUD = "cloud"
    ITSM = "itsm"
    SECURITY = "security"
    BUSINESS = "business"
    CUSTOM = "custom"
    THREAT_INTEL = "threat_intel"


class ConnectorAuthType(StrEnum):
    OAUTH2 = "oauth2"
    API_KEY = "api_key"
    BEARER = "bearer_token"
    BASIC = "basic"
    HMAC = "hmac"
    NONE = "none"


class ConnectorImplementation(StrEnum):
    REST = "rest"
    SIMULATED = "simulated"


@dataclass(frozen=True)
class ConnectorField:
    key: str
    label: str
    required: bool = False
    secret: bool = False
    placeholder: str | None = None


@dataclass(frozen=True)
class ConnectorDefinition:
    key: str
    name: str
    category: ConnectorCategory
    description: str
    auth_type: ConnectorAuthType
    scopes: tuple[str, ...]
    capabilities: tuple[str, ...]
    implementation: ConnectorImplementation
    docs_url: str | None
    config_fields: tuple[ConnectorField, ...]
    credential_fields: tuple[ConnectorField, ...]
    simulated_entity: str | None = None
    simulated_record_count: int = 0

    @property
    def simulated(self) -> bool:
        return self.implementation is ConnectorImplementation.SIMULATED


class ConnectorConfigError(ValueError):
    """Raised when connector configuration or credentials are invalid."""


INSTANCE_URL_FIELD = ConnectorField(
    "instance_url",
    "Service URL",
    placeholder="https://service.example.test",
)
REST_CONFIG_FIELDS = (
    ConnectorField(
        "base_url",
        "Base URL",
        required=True,
        placeholder="https://api.example.test",
    ),
    ConnectorField(
        "path",
        "Resource path",
        placeholder="/v1/records",
    ),
)


def _credentials(kind: ConnectorAuthType) -> tuple[ConnectorField, ...]:
    if kind is ConnectorAuthType.OAUTH2:
        return (
            ConnectorField("client_id", "Client ID", required=True),
            ConnectorField("client_secret", "Client secret", required=True, secret=True),
            ConnectorField("tenant_id", "Tenant or directory ID"),
        )
    if kind is ConnectorAuthType.API_KEY:
        return (ConnectorField("api_key", "API key", required=True, secret=True),)
    if kind is ConnectorAuthType.BEARER:
        return (ConnectorField("token", "Access token", required=True, secret=True),)
    if kind is ConnectorAuthType.BASIC:
        return (
            ConnectorField("username", "Username", required=True),
            ConnectorField("password", "Password", required=True, secret=True),
        )
    if kind is ConnectorAuthType.HMAC:
        return (ConnectorField("signing_secret", "Signing secret", secret=True),)
    return ()


def _rest_credentials() -> tuple[ConnectorField, ...]:
    return (
        ConnectorField("bearer_token", "Bearer token", secret=True),
        ConnectorField("api_key", "API key sent as X-API-Key", secret=True),
        ConnectorField("basic_username", "Basic auth username"),
        ConnectorField("basic_password", "Basic auth password", secret=True),
        ConnectorField("oauth_client_id", "OAuth client ID"),
        ConnectorField("oauth_client_secret", "OAuth client secret", secret=True),
        ConnectorField(
            "oauth_authorization_url",
            "OAuth authorization URL",
            placeholder="https://auth.example.test/oauth2/authorize",
        ),
        ConnectorField(
            "oauth_token_url",
            "OAuth token URL",
            placeholder="https://auth.example.test/oauth2/token",
        ),
        ConnectorField("oauth_scope", "OAuth scope"),
    )


# Internal credential keys written only by the OAuth authorization-code flow.
OAUTH_ACCESS_TOKEN_KEY = "oauth_access_token"  # noqa: S105 - credential field name, not a secret
OAUTH_REFRESH_TOKEN_KEY = "oauth_refresh_token"  # noqa: S105 - credential field name
OAUTH_EXPIRES_AT_KEY = "oauth_expires_at"
OAUTH_TOKEN_CREDENTIAL_KEYS = frozenset(
    {OAUTH_ACCESS_TOKEN_KEY, OAUTH_REFRESH_TOKEN_KEY, OAUTH_EXPIRES_AT_KEY}
)


def _simulated(
    key: str,
    name: str,
    category: ConnectorCategory,
    description: str,
    auth_type: ConnectorAuthType,
    *,
    scopes: tuple[str, ...] = (),
    capabilities: tuple[str, ...],
    docs_url: str | None,
    simulated_entity: str,
    simulated_record_count: int,
) -> ConnectorDefinition:
    return ConnectorDefinition(
        key=key,
        name=name,
        category=category,
        description=description,
        auth_type=auth_type,
        scopes=scopes,
        capabilities=capabilities,
        implementation=ConnectorImplementation.SIMULATED,
        docs_url=docs_url,
        config_fields=(INSTANCE_URL_FIELD,),
        credential_fields=_credentials(auth_type),
        simulated_entity=simulated_entity,
        simulated_record_count=simulated_record_count,
    )


CONNECTORS: tuple[ConnectorDefinition, ...] = (
    ConnectorDefinition(
        key="generic-rest",
        name="Generic REST API",
        category=ConnectorCategory.CUSTOM,
        description=(
            "Live read-only JSON GET connector with optional OAuth2 client-credentials auth, "
            "bounded link/body pagination and rate limiting. Requests go only to hosts listed "
            "in INTEGRATION_ALLOWED_HOSTS over https. Responses are normalized and summarized, "
            "not stored."
        ),
        auth_type=ConnectorAuthType.NONE,
        scopes=(),
        capabilities=("read_records",),
        implementation=ConnectorImplementation.REST,
        docs_url=None,
        config_fields=REST_CONFIG_FIELDS,
        credential_fields=_rest_credentials(),
    ),
    _simulated(
        "webhook",
        "Generic webhook",
        ConnectorCategory.CUSTOM,
        "Inbound webhook shell for future event ingestion. Simulation only in this build.",
        ConnectorAuthType.HMAC,
        capabilities=("receive_events",),
        docs_url=None,
        simulated_entity="webhook_events",
        simulated_record_count=3,
    ),
    _simulated(
        "entra-id",
        "Microsoft Entra ID",
        ConnectorCategory.IDENTITY,
        "Directory users, groups, roles and sign-in logs. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("User.Read.All", "Group.Read.All", "Directory.Read.All", "AuditLog.Read.All"),
        capabilities=("identities", "groups", "privileged_roles", "sign_in_logs"),
        docs_url="https://learn.microsoft.com/graph/",
        simulated_entity="identities",
        simulated_record_count=24,
    ),
    _simulated(
        "active-directory",
        "Active Directory",
        ConnectorCategory.IDENTITY,
        "On-premises directory accounts and groups. Simulation only in this build.",
        ConnectorAuthType.BASIC,
        capabilities=("identities", "groups"),
        docs_url="https://learn.microsoft.com/windows-server/identity/",
        simulated_entity="identities",
        simulated_record_count=18,
    ),
    _simulated(
        "okta",
        "Okta",
        ConnectorCategory.IDENTITY,
        "Users, groups and applications. Simulation only in this build.",
        ConnectorAuthType.API_KEY,
        capabilities=("identities", "groups", "applications"),
        docs_url="https://developer.okta.com/docs/",
        simulated_entity="identities",
        simulated_record_count=21,
    ),
    _simulated(
        "google-workspace",
        "Google Workspace",
        ConnectorCategory.IDENTITY,
        "Directory users and groups. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=(
            "https://www.googleapis.com/auth/admin.directory.user.readonly",
            "https://www.googleapis.com/auth/admin.directory.group.readonly",
        ),
        capabilities=("identities", "groups"),
        docs_url="https://developers.google.com/workspace/admin/directory",
        simulated_entity="identities",
        simulated_record_count=19,
    ),
    _simulated(
        "microsoft-graph",
        "Microsoft Graph API",
        ConnectorCategory.MICROSOFT,
        "Directory and security data through Microsoft Graph. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("User.Read.All", "Group.Read.All", "Device.Read.All"),
        capabilities=("identities", "devices", "directory_objects"),
        docs_url="https://learn.microsoft.com/graph/overview",
        simulated_entity="directory_objects",
        simulated_record_count=20,
    ),
    _simulated(
        "intune",
        "Microsoft Intune",
        ConnectorCategory.MICROSOFT,
        "Managed devices and compliance configuration. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=(
            "DeviceManagementManagedDevices.Read.All",
            "DeviceManagementConfiguration.Read.All",
        ),
        capabilities=("devices", "device_compliance", "endpoint_encryption"),
        docs_url="https://learn.microsoft.com/mem/intune/",
        simulated_entity="devices",
        simulated_record_count=32,
    ),
    _simulated(
        "defender",
        "Microsoft Defender",
        ConnectorCategory.MICROSOFT,
        "Security alerts and incidents. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("SecurityEvents.Read.All", "SecurityAlert.Read.All"),
        capabilities=("security_alerts", "incidents"),
        docs_url="https://learn.microsoft.com/defender-xdr/",
        simulated_entity="security_alerts",
        simulated_record_count=14,
    ),
    _simulated(
        "sentinel",
        "Microsoft Sentinel",
        ConnectorCategory.MICROSOFT,
        "SIEM incidents and hunting results. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("LogAnalytics.Read.All",),
        capabilities=("incidents", "logging_status"),
        docs_url="https://learn.microsoft.com/azure/sentinel/",
        simulated_entity="incidents",
        simulated_record_count=9,
    ),
    _simulated(
        "purview",
        "Microsoft Purview",
        ConnectorCategory.MICROSOFT,
        "Data classification and retention records. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("InformationProtectionPolicy.Read.All",),
        capabilities=("data_classification", "retention"),
        docs_url="https://learn.microsoft.com/purview/",
        simulated_entity="compliance_records",
        simulated_record_count=11,
    ),
    _simulated(
        "microsoft-365",
        "Microsoft 365",
        ConnectorCategory.MICROSOFT,
        "Usage and service health reports. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("Reports.Read.All",),
        capabilities=("usage_reports", "service_health"),
        docs_url="https://learn.microsoft.com/microsoft-365/",
        simulated_entity="usage_records",
        simulated_record_count=16,
    ),
    _simulated(
        "azure-arm",
        "Azure Resource Manager",
        ConnectorCategory.MICROSOFT,
        "Azure subscriptions and resource inventory. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("https://management.azure.com/.default",),
        capabilities=("cloud_resources", "configuration"),
        docs_url="https://learn.microsoft.com/azure/azure-resource-manager/",
        simulated_entity="azure_resources",
        simulated_record_count=27,
    ),
    _simulated(
        "aws-security-hub",
        "AWS Security Hub",
        ConnectorCategory.CLOUD,
        "Cloud security findings. Simulation only in this build.",
        ConnectorAuthType.BASIC,
        capabilities=("cloud_findings", "vulnerabilities"),
        docs_url="https://docs.aws.amazon.com/securityhub/",
        simulated_entity="findings",
        simulated_record_count=23,
    ),
    _simulated(
        "aws-iam",
        "AWS IAM",
        ConnectorCategory.CLOUD,
        "IAM users, roles and policies. Simulation only in this build.",
        ConnectorAuthType.BASIC,
        capabilities=("privileged_accounts", "access_policies"),
        docs_url="https://docs.aws.amazon.com/iam/",
        simulated_entity="iam_findings",
        simulated_record_count=13,
    ),
    _simulated(
        "aws-cloudtrail",
        "AWS CloudTrail",
        ConnectorCategory.CLOUD,
        "Audit trail events. Simulation only in this build.",
        ConnectorAuthType.BASIC,
        capabilities=("logging_status", "audit_events"),
        docs_url="https://docs.aws.amazon.com/cloudtrail/",
        simulated_entity="trail_events",
        simulated_record_count=29,
    ),
    _simulated(
        "azure",
        "Microsoft Azure",
        ConnectorCategory.CLOUD,
        "Azure security posture and resources. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("https://management.azure.com/.default",),
        capabilities=("cloud_resources", "configuration"),
        docs_url="https://learn.microsoft.com/azure/",
        simulated_entity="cloud_resources",
        simulated_record_count=23,
    ),
    _simulated(
        "gcp",
        "Google Cloud",
        ConnectorCategory.CLOUD,
        "Google Cloud resources and logging configuration. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("https://www.googleapis.com/auth/cloud-platform.read-only",),
        capabilities=("cloud_resources", "logging_status"),
        docs_url="https://cloud.google.com/docs",
        simulated_entity="cloud_resources",
        simulated_record_count=17,
    ),
    _simulated(
        "jira",
        "Jira",
        ConnectorCategory.ITSM,
        "Issues used for remediation tracking. Simulation only in this build.",
        ConnectorAuthType.API_KEY,
        capabilities=("tickets", "projects"),
        docs_url="https://developer.atlassian.com/cloud/jira/platform/",
        simulated_entity="tickets",
        simulated_record_count=12,
    ),
    _simulated(
        "servicenow",
        "ServiceNow",
        ConnectorCategory.ITSM,
        "ITSM tasks and change records. Simulation only in this build.",
        ConnectorAuthType.BASIC,
        capabilities=("tickets", "tasks"),
        docs_url="https://developer.servicenow.com/",
        simulated_entity="tasks",
        simulated_record_count=10,
    ),
    _simulated(
        "azure-devops",
        "Azure DevOps",
        ConnectorCategory.ITSM,
        "Work items and repositories. Simulation only in this build.",
        ConnectorAuthType.BEARER,
        capabilities=("tickets", "work_items", "repositories"),
        docs_url="https://learn.microsoft.com/azure/devops/",
        simulated_entity="work_items",
        simulated_record_count=15,
    ),
    _simulated(
        "github",
        "GitHub",
        ConnectorCategory.ITSM,
        "Organization repositories, members and audit events. Simulation only in this build.",
        ConnectorAuthType.BEARER,
        scopes=("repo", "read:org", "read:audit_log"),
        capabilities=("repositories", "members", "branch_protection"),
        docs_url="https://docs.github.com/rest",
        simulated_entity="repositories",
        simulated_record_count=26,
    ),
    _simulated(
        "gitlab",
        "GitLab",
        ConnectorCategory.ITSM,
        "Projects, members and compliance controls. Simulation only in this build.",
        ConnectorAuthType.BEARER,
        capabilities=("projects", "members"),
        docs_url="https://docs.gitlab.com/ee/api/",
        simulated_entity="projects",
        simulated_record_count=22,
    ),
    _simulated(
        "tenable",
        "Tenable",
        ConnectorCategory.SECURITY,
        "Vulnerability findings and asset exposure. Simulation only in this build.",
        ConnectorAuthType.BASIC,
        capabilities=("vulnerabilities", "assets"),
        docs_url="https://developer.tenable.com/",
        simulated_entity="vulnerabilities",
        simulated_record_count=41,
    ),
    _simulated(
        "qualys",
        "Qualys",
        ConnectorCategory.SECURITY,
        "Vulnerability management data. Simulation only in this build.",
        ConnectorAuthType.BASIC,
        capabilities=("vulnerabilities", "assets"),
        docs_url="https://qualys.github.io/",
        simulated_entity="vulnerabilities",
        simulated_record_count=37,
    ),
    _simulated(
        "rapid7",
        "Rapid7",
        ConnectorCategory.SECURITY,
        "Vulnerability and exposure findings. Simulation only in this build.",
        ConnectorAuthType.API_KEY,
        capabilities=("vulnerabilities", "assets"),
        docs_url="https://docs.rapid7.com/",
        simulated_entity="vulnerabilities",
        simulated_record_count=28,
    ),
    _simulated(
        "crowdstrike",
        "CrowdStrike",
        ConnectorCategory.SECURITY,
        "Endpoint detection and prevention findings. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("detections:read", "hosts:read"),
        capabilities=("endpoint_protection", "detections"),
        docs_url="https://falcon.crowdstrike.com/documentation/",
        simulated_entity="detections",
        simulated_record_count=19,
    ),
    _simulated(
        "sophos",
        "Sophos",
        ConnectorCategory.SECURITY,
        "Endpoint protection status. Simulation only in this build.",
        ConnectorAuthType.API_KEY,
        capabilities=("endpoint_protection", "endpoints"),
        docs_url="https://developer.sophos.com/",
        simulated_entity="endpoints",
        simulated_record_count=33,
    ),
    _simulated(
        "virustotal",
        "VirusTotal",
        ConnectorCategory.SECURITY,
        "File and domain threat reports. Simulation only in this build.",
        ConnectorAuthType.API_KEY,
        capabilities=("threat_reports",),
        docs_url="https://docs.virustotal.com/reference/",
        simulated_entity="threat_reports",
        simulated_record_count=7,
    ),
    _simulated(
        "hris-generic",
        "HRIS (configurable)",
        ConnectorCategory.BUSINESS,
        "Employee joiner, mover and leaver data. Simulation only in this build.",
        ConnectorAuthType.API_KEY,
        capabilities=("employees", "joiner_mover_leaver"),
        docs_url=None,
        simulated_entity="employees",
        simulated_record_count=45,
    ),
    _simulated(
        "slack",
        "Slack",
        ConnectorCategory.BUSINESS,
        "Workspace users for notification and access context. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("users:read", "users:read.email", "team:read"),
        capabilities=("users",),
        docs_url="https://api.slack.com/docs",
        simulated_entity="users",
        simulated_record_count=38,
    ),
    _simulated(
        "microsoft-teams",
        "Microsoft Teams",
        ConnectorCategory.BUSINESS,
        "Teams and channels for notification routing. Simulation only in this build.",
        ConnectorAuthType.OAUTH2,
        scopes=("Team.ReadBasic.All", "Channel.ReadBasic.All"),
        capabilities=("teams", "channels"),
        docs_url="https://learn.microsoft.com/graph/api/resources/teams-api-overview",
        simulated_entity="teams",
        simulated_record_count=8,
    ),
    _simulated(
        "have-i-been-pwned",
        "Have I Been Pwned",
        ConnectorCategory.THREAT_INTEL,
        "Breached account notifications for approved domains. Simulation only in this build.",
        ConnectorAuthType.API_KEY,
        capabilities=("breach_exposures",),
        docs_url="https://haveibeenpwned.com/API/v3",
        simulated_entity="breach_exposures",
        simulated_record_count=6,
    ),
    _simulated(
        "enisa-resources",
        "ENISA public resources",
        ConnectorCategory.THREAT_INTEL,
        "Public EU cybersecurity publications and guidance. Simulation only in this build.",
        ConnectorAuthType.NONE,
        capabilities=("publications",),
        docs_url="https://www.enisa.europa.eu/",
        simulated_entity="publications",
        simulated_record_count=5,
    ),
    _simulated(
        "security-advisories",
        "Public security advisories",
        ConnectorCategory.THREAT_INTEL,
        "Public vulnerability advisories. Simulation only in this build.",
        ConnectorAuthType.NONE,
        capabilities=("advisories",),
        docs_url="https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
        simulated_entity="advisories",
        simulated_record_count=18,
    ),
)

# Derived from the connector tuple so callers and documentation checks never hardcode a count.
CONNECTOR_COUNT: int = len(CONNECTORS)

_BY_KEY: dict[str, ConnectorDefinition] = {connector.key: connector for connector in CONNECTORS}
_MAX_FIELD_LENGTH = 2000
_BASE_URL_PATTERN = re.compile(r"^https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?$")
_PATH_PATTERN = re.compile(r"^/[A-Za-z0-9._~/-]*$")
_HOST_LABEL_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _valid_hostname(host: str) -> bool:
    normalized = host.rstrip(".")
    if not normalized or len(normalized) > 253:
        return False
    return all(_HOST_LABEL_PATTERN.fullmatch(label) for label in normalized.split("."))


def get_connector(connector_key: str) -> ConnectorDefinition:
    connector = _BY_KEY.get(connector_key)
    if connector is None:
        raise ConnectorConfigError("Unknown connector key.")
    return connector


def _clean_fields(
    fields: dict[str, str],
    allowed: tuple[ConnectorField, ...],
    *,
    label: str,
) -> dict[str, str]:
    allowed_keys = {field.key for field in allowed}
    unknown = sorted(set(fields) - allowed_keys)
    if unknown:
        raise ConnectorConfigError(f"Unknown {label} field: {unknown[0]}.")
    cleaned: dict[str, str] = {}
    for key, value in fields.items():
        if not isinstance(value, str):
            raise ConnectorConfigError(f"{label.capitalize()} values must be strings.")
        normalized = value.strip()
        if len(normalized) > _MAX_FIELD_LENGTH:
            raise ConnectorConfigError(f"{label.capitalize()} field is too long.")
        if normalized:
            cleaned[key] = normalized
    return cleaned


def validate_config(connector: ConnectorDefinition, config: dict[str, str]) -> dict[str, str]:
    cleaned = _clean_fields(config, connector.config_fields, label="config")
    for field in connector.config_fields:
        if field.required and field.key not in cleaned:
            raise ConnectorConfigError(f"{field.label} is required for {connector.name}.")
    if connector.key == "generic-rest":
        base_url = cleaned["base_url"].rstrip("/")
        parsed = urlsplit(base_url)
        try:
            port = parsed.port
        except ValueError:
            port = -1
        if (
            not _BASE_URL_PATTERN.fullmatch(base_url)
            or parsed.scheme != "https"
            or parsed.hostname is None
            or not _valid_hostname(parsed.hostname.lower())
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or ".." in parsed.path.split("/")
            or (port is not None and not 1 <= port <= 65535)
        ):
            raise ConnectorConfigError(
                "Base URL must be an https URL without credentials, query or fragment."
            )
        cleaned["base_url"] = base_url
        path = cleaned.get("path", "")
        if path and (not _PATH_PATTERN.fullmatch(path) or ".." in path.split("/")):
            raise ConnectorConfigError(
                "Resource path must start with / and contain only URL-safe characters."
            )
    instance_url = cleaned.get("instance_url")
    if instance_url is not None:
        parsed = urlsplit(instance_url)
        try:
            port = parsed.port
        except ValueError:
            port = -1
        if (
            any(ord(character) < 33 for character in instance_url)
            or parsed.scheme not in {"https"}
            or parsed.hostname is None
            or not _valid_hostname(parsed.hostname.lower())
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or (port is not None and not 1 <= port <= 65535)
            or ".." in parsed.path.split("/")
        ):
            raise ConnectorConfigError(
                "Service URL must be an https URL without query or fragment."
            )
    return cleaned


def validate_credentials(
    connector: ConnectorDefinition, credentials: dict[str, str]
) -> dict[str, str]:
    cleaned = _clean_fields(credentials, connector.credential_fields, label="credential")
    if not cleaned:
        return {}
    for field in connector.credential_fields:
        if field.required and field.key not in cleaned:
            raise ConnectorConfigError(f"{field.label} is required when credentials are provided.")
    if connector.key == "generic-rest":
        oauth_keys = {"oauth_client_id", "oauth_client_secret", "oauth_token_url"}
        supplied_keys = oauth_keys.intersection(cleaned)
        supplied_oauth = bool(supplied_keys) or "oauth_authorization_url" in cleaned
        if supplied_oauth and supplied_keys != oauth_keys:
            raise ConnectorConfigError(
                "OAuth client credentials require oauth_client_id, oauth_client_secret and "
                "oauth_token_url."
            )
        if supplied_oauth and "oauth_scope" in cleaned and not cleaned["oauth_scope"]:
            raise ConnectorConfigError("OAuth scope must not be blank when provided.")
        methods = [
            "bearer_token" in cleaned,
            "api_key" in cleaned,
            "basic_username" in cleaned or "basic_password" in cleaned,
            bool(supplied_oauth),
        ]
        if sum(methods) > 1:
            raise ConnectorConfigError("Use only one REST authentication method per integration.")
        if ("basic_username" in cleaned) != ("basic_password" in cleaned):
            raise ConnectorConfigError(
                "Basic authentication requires both basic_username and basic_password."
            )
        if "oauth_scope" in cleaned and not supplied_oauth:
            raise ConnectorConfigError("OAuth scope requires OAuth client credentials.")
        if supplied_oauth:
            for key, label in (
                ("oauth_token_url", "OAuth token URL"),
                ("oauth_authorization_url", "OAuth authorization URL"),
            ):
                if key not in cleaned:
                    continue
                parsed = urlsplit(cleaned[key])
                try:
                    port = parsed.port
                except ValueError:
                    port = -1
                if (
                    any(ord(character) < 33 for character in cleaned[key])
                    or parsed.scheme != "https"
                    or parsed.hostname is None
                    or not _valid_hostname(parsed.hostname.lower())
                    or parsed.username is not None
                    or parsed.password is not None
                    or parsed.query
                    or parsed.fragment
                    or ".." in parsed.path.split("/")
                    or (port is not None and not 1 <= port <= 65535)
                ):
                    raise ConnectorConfigError(
                        f"{label} must be an https URL without credentials, query or fragment."
                    )
    return cleaned
