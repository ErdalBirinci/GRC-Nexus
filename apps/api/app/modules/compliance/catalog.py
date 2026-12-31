"""Synthetic obligation catalog for GDPR, KVKK and NIS2 mapped to ISO/IEC 27001:2022.

Titles and summaries are short synthetic paraphrases of official topics. Only article
numbers are cited. No legal or standard text is reproduced and this is not legal advice.
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal

Relationship = Literal["equivalent", "partial", "related"]

SYNTHETIC_OBLIGATION_NOTES = (
    "Synthetic demo obligation. Paraphrased topic only; no official legal text is reproduced. "
    "Not legal advice. Verify against the official source before real use."
)


@dataclass(frozen=True)
class ObligationFrameworkSpec:
    code: str
    name: str
    publisher: str
    version: str
    jurisdiction: str
    source_url: str
    effective_from: date
    effective_to: date | None = None


@dataclass(frozen=True)
class IsoMappingSpec:
    requirement_code: str
    relationship: Relationship
    rationale: str


@dataclass(frozen=True)
class ObligationSpec:
    framework_code: str
    requirement_code: str
    title: str
    description: str
    source_reference: str
    mappings: tuple[IsoMappingSpec, ...]


COMPLIANCE_FRAMEWORK_SPECS: tuple[ObligationFrameworkSpec, ...] = (
    ObligationFrameworkSpec(
        code="gdpr-obligations",
        name="GDPR (Regulation (EU) 2016/679) Obligations",
        publisher="European Union",
        version="2016/679",
        jurisdiction="European Union",
        source_url="https://eur-lex.europa.eu/eli/reg/2016/679/oj",
        effective_from=date(2018, 5, 25),
    ),
    ObligationFrameworkSpec(
        code="kvkk-obligations",
        name="KVKK (Law No. 6698) Obligations",
        publisher="Republic of Türkiye",
        version="6698",
        jurisdiction="Türkiye",
        source_url="https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=6698&MevzuatTur=1&MevzuatTertip=5",
        effective_from=date(2016, 4, 7),
    ),
    ObligationFrameworkSpec(
        code="nis2-obligations",
        name="NIS2 Directive (EU) 2022/2555 Obligations",
        publisher="European Union",
        version="2022/2555",
        jurisdiction="European Union",
        source_url="https://eur-lex.europa.eu/eli/dir/2022/2555/oj",
        effective_from=date(2023, 1, 16),
    ),
)

OBLIGATION_FRAMEWORK_CODES: tuple[str, ...] = tuple(
    spec.code for spec in COMPLIANCE_FRAMEWORK_SPECS
)

_COMPLIANCE_EFFECTIVE_FROM = {spec.code: spec.effective_from for spec in COMPLIANCE_FRAMEWORK_SPECS}

COMPLIANCE_OBLIGATION_SPECS: tuple[ObligationSpec, ...] = (
    # GDPR
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART5",
        title="Principles for processing personal data",
        description=(
            "Synthetic summary: personal data must be processed lawfully, fairly and "
            "transparently, for limited purposes, with accurate and minimised records."
        ),
        source_reference="Regulation (EU) 2016/679, Article 5",
        mappings=(
            IsoMappingSpec(
                "A.5.34",
                "partial",
                "The ISO privacy control addresses protection of personal data principles.",
            ),
            IsoMappingSpec(
                "6.1",
                "related",
                "Risk assessment supports lawful and proportionate processing decisions.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART6",
        title="Lawful basis for processing",
        description=(
            "Synthetic summary: each processing activity needs a documented lawful basis "
            "such as consent, contract or legal obligation."
        ),
        source_reference="Regulation (EU) 2016/679, Article 6",
        mappings=(
            IsoMappingSpec(
                "A.5.34",
                "partial",
                "The ISO privacy control covers identifying and documenting processing needs.",
            ),
            IsoMappingSpec(
                "6.1",
                "related",
                "Risk planning records why processing is necessary and proportionate.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART25",
        title="Data protection by design and by default",
        description=(
            "Synthetic summary: build privacy controls into systems and keep data "
            "minimisation as the default setting."
        ),
        source_reference="Regulation (EU) 2016/679, Article 25",
        mappings=(
            IsoMappingSpec(
                "8.1",
                "partial",
                "Operational planning and control carries privacy requirements into operations.",
            ),
            IsoMappingSpec(
                "A.8.25",
                "partial",
                "Secure development lifecycle embeds privacy by design in changes.",
            ),
            IsoMappingSpec(
                "A.8.26",
                "related",
                "Application security requirements capture privacy needs for applications.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART28",
        title="Processor engagement and safeguards",
        description=(
            "Synthetic summary: use processors only under a written contract with "
            "security, confidentiality and assistance obligations."
        ),
        source_reference="Regulation (EU) 2016/679, Article 28",
        mappings=(
            IsoMappingSpec(
                "A.5.19",
                "partial",
                "Supplier relationship security covers processor due diligence.",
            ),
            IsoMappingSpec(
                "A.5.20",
                "related",
                "Supplier agreements record security and privacy commitments.",
            ),
            IsoMappingSpec(
                "A.5.23",
                "partial",
                "Cloud service security covers processors that host personal data.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART30",
        title="Records of processing activities",
        description=(
            "Synthetic summary: keep a record of processing purposes, data categories, "
            "recipients and retention periods."
        ),
        source_reference="Regulation (EU) 2016/679, Article 30",
        mappings=(
            IsoMappingSpec(
                "7.5",
                "partial",
                "Documented information controls keep processing records current.",
            ),
            IsoMappingSpec(
                "A.5.34",
                "partial",
                "The privacy control covers identifying and recording processing activities.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART32",
        title="Security of processing",
        description=(
            "Synthetic summary: apply technical and organizational measures such as "
            "access control, encryption, resilience and regular testing."
        ),
        source_reference="Regulation (EU) 2016/679, Article 32",
        mappings=(
            IsoMappingSpec(
                "A.5.1",
                "partial",
                "Information security policies set the baseline for processing security.",
            ),
            IsoMappingSpec(
                "A.8.2",
                "related",
                "Privileged access rights limit access to personal data systems.",
            ),
            IsoMappingSpec(
                "A.8.7",
                "related",
                "Malware protection supports integrity of processing systems.",
            ),
            IsoMappingSpec(
                "A.8.13",
                "related",
                "Backup controls support availability and resilience of personal data.",
            ),
            IsoMappingSpec(
                "A.8.16",
                "related",
                "Monitoring activities detect security events in processing systems.",
            ),
            IsoMappingSpec(
                "A.8.24",
                "related",
                "Cryptography controls protect personal data in transit and at rest.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART33",
        title="Breach notification and incident handling",
        description=(
            "Synthetic summary: detect personal data breaches, notify the supervisory "
            "authority when required and record the response."
        ),
        source_reference="Regulation (EU) 2016/679, Article 33",
        mappings=(
            IsoMappingSpec(
                "A.5.24",
                "related",
                "Incident management planning covers breach response.",
            ),
            IsoMappingSpec(
                "A.5.25",
                "related",
                "Event assessment decides whether a breach must be notified.",
            ),
            IsoMappingSpec(
                "A.5.26",
                "related",
                "Incident response covers containment and notification steps.",
            ),
            IsoMappingSpec(
                "A.6.8",
                "related",
                "Event reporting gives staff a channel to report suspected breaches.",
            ),
            IsoMappingSpec(
                "10.2",
                "related",
                "Corrective action addresses breach causes and lessons learned.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART35",
        title="Data protection impact assessment",
        description=(
            "Synthetic summary: assess high-risk processing before it starts and "
            "document mitigations and residual risk."
        ),
        source_reference="Regulation (EU) 2016/679, Article 35",
        mappings=(
            IsoMappingSpec(
                "6.1",
                "partial",
                "Risk assessment methodology supports privacy impact assessment.",
            ),
            IsoMappingSpec(
                "A.5.34",
                "related",
                "The privacy control covers assessing risks to personal data.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="gdpr-obligations",
        requirement_code="GDPR-ART37",
        title="Designation of a data protection officer",
        description=(
            "Synthetic summary: assign privacy responsibilities and independence where "
            "the regulation requires a data protection officer."
        ),
        source_reference="Regulation (EU) 2016/679, Article 37",
        mappings=(
            IsoMappingSpec(
                "5.3",
                "related",
                "Organizational roles define security and privacy responsibilities.",
            ),
            IsoMappingSpec(
                "A.5.2",
                "related",
                "Information security roles are assigned and communicated.",
            ),
        ),
    ),
    # KVKK
    ObligationSpec(
        framework_code="kvkk-obligations",
        requirement_code="KVKK-ART4",
        title="General principles for processing personal data",
        description=(
            "Synthetic summary: process personal data lawfully and in good faith, for "
            "specific purposes, and keep it accurate and limited."
        ),
        source_reference="Law No. 6698, Article 4",
        mappings=(
            IsoMappingSpec(
                "A.5.34",
                "partial",
                "The ISO privacy control covers protection of personal data.",
            ),
            IsoMappingSpec(
                "6.1",
                "related",
                "Risk planning supports proportionate processing decisions.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="kvkk-obligations",
        requirement_code="KVKK-ART5",
        title="Conditions for processing personal data",
        description=(
            "Synthetic summary: rely on explicit consent or another legal condition "
            "before processing personal data."
        ),
        source_reference="Law No. 6698, Article 5",
        mappings=(
            IsoMappingSpec(
                "A.5.34",
                "partial",
                "The privacy control covers identifying and documenting processing grounds.",
            ),
            IsoMappingSpec(
                "6.1",
                "related",
                "Risk assessment records why processing is necessary.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="kvkk-obligations",
        requirement_code="KVKK-ART6",
        title="Special category personal data safeguards",
        description=(
            "Synthetic summary: protect health, biometric, religious, racial and similar "
            "special category data with stricter technical and organizational measures."
        ),
        source_reference="Law No. 6698, Article 6",
        mappings=(
            IsoMappingSpec(
                "A.8.2",
                "related",
                "Privileged access rights restrict access to sensitive data.",
            ),
            IsoMappingSpec(
                "A.8.7",
                "related",
                "Malware protection supports integrity of sensitive data systems.",
            ),
            IsoMappingSpec(
                "A.8.24",
                "related",
                "Cryptography controls protect special category data.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="kvkk-obligations",
        requirement_code="KVKK-ART9",
        title="Cross-border transfer conditions",
        description=(
            "Synthetic summary: transfer personal data abroad only when an adequacy "
            "decision or an approved safeguard is in place."
        ),
        source_reference="Law No. 6698, Article 9",
        mappings=(
            IsoMappingSpec(
                "A.5.34",
                "partial",
                "The privacy control covers transfers and external recipients of personal data.",
            ),
            IsoMappingSpec(
                "A.5.23",
                "related",
                "Cloud service security covers hosted cross-border data flows.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="kvkk-obligations",
        requirement_code="KVKK-ART10",
        title="Informing data subjects",
        description=(
            "Synthetic summary: tell data subjects who processes their data, for what "
            "purpose, to whom it is transferred and for how long it is kept."
        ),
        source_reference="Law No. 6698, Article 10",
        mappings=(
            IsoMappingSpec(
                "7.4",
                "partial",
                "Communication controls cover privacy notices to data subjects.",
            ),
            IsoMappingSpec(
                "A.5.34",
                "related",
                "The privacy control covers transparency about processing.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="kvkk-obligations",
        requirement_code="KVKK-ART12",
        title="Data security obligations",
        description=(
            "Synthetic summary: take technical and organizational measures to prevent "
            "unlawful access and to detect and report security incidents."
        ),
        source_reference="Law No. 6698, Article 12",
        mappings=(
            IsoMappingSpec(
                "A.5.1",
                "partial",
                "Information security policies set the security baseline.",
            ),
            IsoMappingSpec(
                "A.8.2",
                "related",
                "Privileged access rights restrict access to personal data.",
            ),
            IsoMappingSpec(
                "A.8.13",
                "related",
                "Backup controls support availability of personal data.",
            ),
            IsoMappingSpec(
                "A.8.16",
                "related",
                "Monitoring activities detect unauthorised access.",
            ),
            IsoMappingSpec(
                "9.1",
                "related",
                "Monitoring and evaluation check the effectiveness of security measures.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="kvkk-obligations",
        requirement_code="KVKK-ART13",
        title="Data subject rights and response",
        description=(
            "Synthetic summary: handle requests from data subjects to learn, correct, "
            "erase or object to processing within the legal time limit."
        ),
        source_reference="Law No. 6698, Article 13",
        mappings=(
            IsoMappingSpec(
                "7.5",
                "related",
                "Documented information supports request handling and evidence of responses.",
            ),
            IsoMappingSpec(
                "9.1",
                "related",
                "Monitoring and evaluation cover request response performance.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="kvkk-obligations",
        requirement_code="KVKK-ART16",
        title="Data controller registry registration",
        description=(
            "Synthetic summary: register processing activities in the data controllers "
            "registry where the legal thresholds apply."
        ),
        source_reference="Law No. 6698, Article 16",
        mappings=(
            IsoMappingSpec(
                "7.5",
                "partial",
                "Documented information keeps registry records current.",
            ),
            IsoMappingSpec(
                "A.5.34",
                "partial",
                "The privacy control covers identifying processing activities.",
            ),
        ),
    ),
    # NIS2
    ObligationSpec(
        framework_code="nis2-obligations",
        requirement_code="NIS2-ART20",
        title="Management body accountability",
        description=(
            "Synthetic summary: management approves and oversees cybersecurity risk "
            "management measures and answers for their implementation."
        ),
        source_reference="Directive (EU) 2022/2555, Article 20",
        mappings=(
            IsoMappingSpec(
                "5.1",
                "partial",
                "Leadership and commitment cover management oversight of security.",
            ),
            IsoMappingSpec(
                "5.3",
                "partial",
                "Organizational roles assign security responsibilities and authorities.",
            ),
            IsoMappingSpec(
                "A.5.2",
                "related",
                "Information security roles are assigned and communicated.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="nis2-obligations",
        requirement_code="NIS2-ART20-TRAINING",
        title="Cybersecurity training for management and staff",
        description=(
            "Synthetic summary: management bodies and staff receive cybersecurity "
            "training and awareness activities."
        ),
        source_reference="Directive (EU) 2022/2555, Article 20(2)",
        mappings=(
            IsoMappingSpec(
                "7.2",
                "partial",
                "Competence controls cover security training needs.",
            ),
            IsoMappingSpec(
                "7.3",
                "partial",
                "Awareness controls cover security education for staff.",
            ),
            IsoMappingSpec(
                "A.6.3",
                "related",
                "The ISO awareness and training control implements the obligation.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="nis2-obligations",
        requirement_code="NIS2-ART21",
        title="Cybersecurity risk management measures",
        description=(
            "Synthetic summary: apply risk analysis, security policies, access "
            "restrictions, monitoring and effective incident handling."
        ),
        source_reference="Directive (EU) 2022/2555, Article 21",
        mappings=(
            IsoMappingSpec(
                "6.1",
                "partial",
                "Risk assessment and treatment drive the management measures.",
            ),
            IsoMappingSpec(
                "8.1",
                "partial",
                "Operational planning and control implement the security measures.",
            ),
            IsoMappingSpec(
                "A.5.1",
                "related",
                "Information security policies are a core risk management measure.",
            ),
            IsoMappingSpec(
                "A.8.2",
                "related",
                "Privileged access rights support access restriction measures.",
            ),
            IsoMappingSpec(
                "A.8.13",
                "related",
                "Backup controls support resilience measures.",
            ),
            IsoMappingSpec(
                "A.8.16",
                "related",
                "Monitoring activities support detection measures.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="nis2-obligations",
        requirement_code="NIS2-ART21-ACCESS",
        title="Access control and multi-factor authentication",
        description=(
            "Synthetic summary: use multi-factor authentication and identity management "
            "to limit access to critical systems."
        ),
        source_reference="Directive (EU) 2022/2555, Article 21(2)(j)",
        mappings=(
            IsoMappingSpec(
                "A.5.15",
                "partial",
                "Access control is the main ISO control for this obligation.",
            ),
            IsoMappingSpec(
                "A.5.16",
                "related",
                "Identity management supports controlled access.",
            ),
            IsoMappingSpec(
                "A.8.5",
                "partial",
                "Secure authentication supports multi-factor authentication.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="nis2-obligations",
        requirement_code="NIS2-ART21-BACKUP",
        title="Backup management and business continuity",
        description=(
            "Synthetic summary: keep backups, test restores and maintain business "
            "continuity and crisis plans."
        ),
        source_reference="Directive (EU) 2022/2555, Article 21(2)(c)",
        mappings=(
            IsoMappingSpec(
                "A.8.13",
                "partial",
                "Information backup directly implements the backup measure.",
            ),
            IsoMappingSpec(
                "A.5.29",
                "partial",
                "Information security during disruption supports continuity.",
            ),
            IsoMappingSpec(
                "A.5.30",
                "partial",
                "ICT readiness for business continuity covers continuity planning.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="nis2-obligations",
        requirement_code="NIS2-ART22",
        title="Supply chain security",
        description=(
            "Synthetic summary: assess and manage security risks from suppliers and "
            "service providers, including their access to systems."
        ),
        source_reference="Directive (EU) 2022/2555, Article 22",
        mappings=(
            IsoMappingSpec(
                "A.5.19",
                "partial",
                "Supplier relationship security is the main ISO control.",
            ),
            IsoMappingSpec(
                "A.5.20",
                "related",
                "Supplier agreements record security obligations.",
            ),
            IsoMappingSpec(
                "A.5.21",
                "related",
                "ICT supply chain security covers technology providers.",
            ),
            IsoMappingSpec(
                "A.5.23",
                "related",
                "Cloud service security covers hosted providers.",
            ),
        ),
    ),
    ObligationSpec(
        framework_code="nis2-obligations",
        requirement_code="NIS2-ART23",
        title="Incident notification and reporting",
        description=(
            "Synthetic summary: notify authorities of significant incidents early and "
            "send a final report with root cause and lessons learned."
        ),
        source_reference="Directive (EU) 2022/2555, Article 23",
        mappings=(
            IsoMappingSpec(
                "A.5.24",
                "related",
                "Incident management planning covers incident reporting.",
            ),
            IsoMappingSpec(
                "A.5.25",
                "related",
                "Event assessment decides whether an incident is significant.",
            ),
            IsoMappingSpec(
                "A.5.26",
                "related",
                "Incident response covers reporting and containment steps.",
            ),
            IsoMappingSpec(
                "A.6.8",
                "related",
                "Event reporting gives staff a channel to report incidents.",
            ),
            IsoMappingSpec(
                "10.2",
                "related",
                "Corrective action records root cause and lessons learned.",
            ),
        ),
    ),
)


def obligation_framework_effective_from(framework_code: str) -> date:
    return _COMPLIANCE_EFFECTIVE_FROM[framework_code]
