import json
import re
from decimal import Decimal

from screening_agent.assessment import Assessment
from screening_agent.tools import Sources

from backend.application_models import Application
from backend.extraction import Qualifications, digits
from backend.job_models import Job
from backend.resume_text import minimized_text

PROHIBITED = re.compile(
    r"\b(?:reject|hire|disqualify|shortlist)\s+(?:the\s+)?(?:applicant|candidate|them|him|her)\b"
    r"|\b(?:religion|ethnicity|race|gender|marital status|disability|sexual orientation|"
    r"national origin|skin colou?r|pregnan(?:t|cy)|date of birth|birth (?:date|year))\b"
    r"|\b(?:how old (?:are|were) you|when were you born|are you (?:married|single)|"
    r"do you have (?:any )?children)\b",
    re.IGNORECASE,
)
NO_EVIDENCE = re.compile(r"\b(?:no|never|lacks?|without|not yet)\b", re.IGNORECASE)
YEARS = re.compile(
    r"\b(?:(?:(?P<lower>at least|no less than|minimum(?: of)?)|(?P<strict_lower>more than|over)|"
    r"(?P<upper>at most|no more than|up to|maximum(?: of)?)|(?P<strict_upper>less than|fewer than|under))\s+)?"
    r"(?:(?P<range_start>\d+(?:\.\d+)?)\s*(?:[-–—]|to)\s*)?"
    r"(?P<value>\d+(?:\.\d+)?)(?P<plus>\+?)\s+years?\b",
    re.IGNORECASE,
)


def redact(applicant: Application, value: str) -> str:
    safe = minimized_text(value, contact=False)
    phone = digits(applicant.phone)
    if len(phone) >= 3:
        contact = r"[ .()-]*".join(phone)
        safe = re.sub(rf"(?<!\d){contact}(?!\d)", "[phone]", safe)
    return re.sub(re.escape(applicant.name), "[applicant]", safe, flags=re.IGNORECASE)


def terms(value: str) -> set[str]:
    subject = YEARS.sub("", value.lower())
    return set(re.findall(r"\.?[a-z][a-z0-9]*(?:[#+]{1,2})?", subject)) - {
        "a",
        "an",
        "the",
        "and",
        "for",
        "in",
        "of",
        "with",
        "years",
        "year",
        "experience",
        "required",
    }


def proves_duration(cited: re.Match[str], required: re.Match[str], *, gap: bool = False) -> bool:
    cited_lower = Decimal(cited["range_start"] or cited["value"])
    cited_upper = Decimal(cited["value"])
    if required["range_start"] or cited_lower > cited_upper:
        return False
    required_upper = bool(required["upper"] or required["strict_upper"])
    required_strict = bool(required["strict_lower"] or required["strict_upper"])
    # A documented gap proves the complementary bound of the requirement.
    if required_upper != gap:
        if cited["lower"] or cited["strict_lower"] or cited["plus"]:
            return False
        comparison = Decimal(required["value"]) - cited_upper
        strict = cited["strict_upper"]
    else:
        if cited["upper"] or cited["strict_upper"]:
            return False
        comparison = cited_lower - Decimal(required["value"])
        strict = cited["strict_lower"]
    return comparison > 0 or (comparison == 0 and (required_strict == gap or bool(strict)))


def evidence(applicant: Application, job: Job, text: str, qualifications: Qualifications):
    resume = {
        f"r{i}": line.strip()[:600]
        for i, line in enumerate(redact(applicant, text).splitlines(), 1)
        if line.strip()
    }
    intake = redact(applicant, applicant.additional_info).strip()[:4000]
    applicant_evidence = {"a1": intake} if intake else {}
    safe_qualifications = {
        category: [
            {
                "value": redact(applicant, fact["value"]),
                "evidence": redact(applicant, fact["evidence"]),
            }
            for fact in facts
        ]
        for category, facts in qualifications.model_dump().items()
    }
    requirements = {
        f"j{i}": line.strip().lstrip("-• ")[:600]
        for i, line in enumerate(job.qualifications.splitlines(), 1)
        if line.strip()
    }
    if not requirements:
        requirements = {"j1": job.description[:600]}
    sources = Sources(
        applicant=json.dumps(applicant_evidence, ensure_ascii=False),
        resume=json.dumps(
            {"evidence": resume, "qualifications": safe_qualifications}, ensure_ascii=False
        ),
        job=json.dumps(
            {
                "title": job.title,
                "description": job.description[:2000],
                "responsibilities": job.responsibilities[:2000],
                "requirements": requirements,
            },
            ensure_ascii=False,
        ),
        history=json.dumps(
            {"intake_source": applicant.source, "résumé": "current submitted document"},
            ensure_ascii=False,
        ),
    )
    return sources, {**resume, **applicant_evidence}, requirements


def validate_assessment(
    assessment: Assessment, sources: dict[str, str], requirements: dict[str, str]
) -> dict[str, object]:
    assessment = assessment.model_copy(deep=True)
    prose = [
        *assessment.summary,
        *assessment.experience,
        *assessment.skills,
        *assessment.education_and_certifications,
    ]
    if {
        finding.requirement_id for finding in assessment.requirements
    } != requirements.keys() or len(assessment.requirements) != len(requirements):
        raise ValueError("Assessment must address every requirement once.")
    findings = [
        *prose,
        *assessment.requirements,
        *assessment.missing_information,
        *assessment.interview_questions,
    ]
    for finding in findings:
        if not set(finding.evidence_ids) <= sources.keys() or any(
            PROHIBITED.search(sources[key]) for key in finding.evidence_ids
        ):
            raise ValueError("Assessment includes invalid evidence.")
    for finding in assessment.requirements:
        requirement = requirements[finding.requirement_id]
        required_terms = terms(requirement)
        required_years = YEARS.search(requirement)
        finding.evidence_ids = [
            key for key in finding.evidence_ids if required_terms & terms(sources[key])
        ]
        citations = [sources[key] for key in finding.evidence_ids]
        if finding.outcome != "insufficient_evidence" and not finding.evidence_ids:
            raise ValueError("A documented requirement outcome needs relevant evidence.")
        if finding.outcome == "supported":
            relevant = [
                quote for quote in citations if not NO_EVIDENCE.search(YEARS.sub("", quote))
            ]
            if (
                not required_terms
                or not required_terms <= terms(" ".join(relevant))
                or (
                    required_years is not None
                    and not any(
                        required_terms <= terms(quote)
                        and len(years := list(YEARS.finditer(quote))) == 1
                        and proves_duration(years[0], required_years)
                        for quote in relevant
                    )
                )
            ):
                raise ValueError("The cited evidence does not support the requirement.")
        if finding.outcome == "documented_gap":
            for quote in citations:
                if not required_terms <= terms(quote):
                    continue
                years = list(YEARS.finditer(quote))
                if required_years is not None and years:
                    if len(years) == 1 and proves_duration(years[0], required_years, gap=True):
                        break
                elif NO_EVIDENCE.search(quote) and not (
                    required_years and (required_years["upper"] or required_years["strict_upper"])
                ):
                    break
            else:
                raise ValueError("The cited evidence does not document the qualification gap.")
    for question in (*assessment.missing_information, *assessment.interview_questions):
        if (
            question.requirement_id not in requirements
            or not question.text.strip()
            or PROHIBITED.search(question.text)
        ):
            raise ValueError("Interview question does not reference a requirement.")
        subject = terms(requirements[question.requirement_id]) | terms(question.text)
        question.evidence_ids = [
            key for key in question.evidence_ids if subject & terms(sources[key])
        ]
    used = {key for finding in findings for key in finding.evidence_ids}
    return {
        "findings": assessment.model_dump(),
        "evidence": {key: sources[key] for key in sorted(used)},
        "requirements": requirements,
    }
