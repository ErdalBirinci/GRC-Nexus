"""Vendor risk questionnaire catalog, scoring and review-date helpers.

The catalog is synthetic demo content. Scores: ``yes`` = 2, ``partial`` = 1,
``no`` = 0 and ``not_applicable`` is excluded from the total. The percentage of
earned points maps to a vendor risk rating: high compliance means low risk.
"""

from dataclasses import dataclass
from datetime import date

from app.modules.vendors.schemas import QuestionnaireAnswerOption


@dataclass(frozen=True)
class QuestionnaireQuestion:
    code: str
    text: str


QUESTIONNAIRE_QUESTIONS: tuple[QuestionnaireQuestion, ...] = (
    QuestionnaireQuestion(
        "SECURITY_POLICY",
        "Does the vendor maintain a documented information security policy approved by management?",
    ),
    QuestionnaireQuestion(
        "ACCESS_CONTROL",
        "Does the vendor enforce role-based access control and least privilege for staff accounts?",
    ),
    QuestionnaireQuestion(
        "MFA",
        "Does the vendor require multi-factor authentication for administrative access?",
    ),
    QuestionnaireQuestion(
        "ENCRYPTION",
        "Does the vendor encrypt company data in transit and at rest?",
    ),
    QuestionnaireQuestion(
        "INCIDENT_RESPONSE",
        "Does the vendor have a tested incident response plan with breach notification duties?",
    ),
    QuestionnaireQuestion(
        "CONTINUITY",
        "Does the vendor maintain and test business continuity and disaster recovery plans?",
    ),
    QuestionnaireQuestion(
        "PRIVACY",
        "Does the vendor process personal data under a documented lawful basis, agreement and "
        "retention limit?",
    ),
    QuestionnaireQuestion(
        "SUBPROCESSORS",
        "Does the vendor list and assess subprocessors that handle company data?",
    ),
    QuestionnaireQuestion(
        "VULNERABILITY",
        "Does the vendor run regular vulnerability scans and independent penetration tests?",
    ),
    QuestionnaireQuestion(
        "OFFBOARDING",
        "Does the vendor return or delete company data within an agreed time on exit?",
    ),
)

QUESTIONS_BY_CODE = {question.code: question for question in QUESTIONNAIRE_QUESTIONS}

ANSWER_SCORES: dict[QuestionnaireAnswerOption, int | None] = {
    QuestionnaireAnswerOption.YES: 2,
    QuestionnaireAnswerOption.PARTIAL: 1,
    QuestionnaireAnswerOption.NO: 0,
    QuestionnaireAnswerOption.NOT_APPLICABLE: None,
}


def score_answers(
    answers: dict[str, QuestionnaireAnswerOption],
) -> tuple[int, str]:
    """Return ``(score_percent, risk_rating)`` for a complete answer set."""

    earned = 0
    applicable = 0
    for code in QUESTIONS_BY_CODE:
        option = answers[code]
        points = ANSWER_SCORES[option]
        if points is None:
            continue
        applicable += 1
        earned += points
    score = 100 if applicable == 0 else round((earned * 100) / (applicable * 2))
    return score, risk_rating_for_score(score)


def risk_rating_for_score(score: int) -> str:
    if score >= 85:
        return "low"
    if score >= 65:
        return "medium"
    if score >= 45:
        return "high"
    return "critical"


def add_one_year(value: date) -> date:
    try:
        return value.replace(year=value.year + 1)
    except ValueError:
        # 29 February becomes 28 February in the next year.
        return value.replace(year=value.year + 1, day=28)
