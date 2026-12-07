import json
import re

from screening_agent.assessment import Assessment
from screening_agent.tools import Sources

from backend.application_models import Application
from backend.extraction import Qualifications
from backend.job_models import Job
from backend.resume_text import minimized_text

PROHIBITED = re.compile(
    r"\b(?:reject|hire|disqualify|shortlist)\s+(?:the\s+)?(?:applicant|candidate|them|him|her)\b|\b(?:religion|ethnicity|race|gender|marital status|disability|sexual orientation)\b",
    re.IGNORECASE,
)
GAP = re.compile(r"\b(?:no|never|lacks?|without|only|less than|not yet)\b", re.IGNORECASE)
NO_EVIDENCE = re.compile(r"\b(?:no|never|lacks?|without|not yet)\b", re.IGNORECASE)
YEARS = re.compile(r"\b(\d+)\+?\s+years?\b", re.IGNORECASE)


def redact(applicant: Application, value: str) -> str:
    safe = minimized_text(value, contact=False)
    return re.sub(re.escape(applicant.name), "[applicant]", safe, flags=re.IGNORECASE)


def terms(value: str) -> set[str]:
    return set(re.findall(r"\.?[a-z][a-z0-9]*(?:[#+]{1,2})?", value.lower())) - {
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
        required_years = YEARS.search(requirement)
        citations = [sources[key] for key in finding.evidence_ids]
        if finding.outcome != "insufficient_evidence" and not finding.evidence_ids:
            raise ValueError("A documented requirement outcome needs evidence.")
        if finding.outcome == "supported":
            relevant = [quote for quote in citations if not NO_EVIDENCE.search(quote)]
            required_terms = terms(requirement)
            years = [
                int(match[1])
                for quote in relevant
                if required_terms <= terms(quote) and (match := YEARS.search(quote))
            ]
            if (
                not required_terms
                or not required_terms <= terms(" ".join(relevant))
                or (
                    required_years is not None
                    and not any(year >= int(required_years[1]) for year in years)
                )
            ):
                raise ValueError("The cited evidence does not support the requirement.")
        if finding.outcome == "documented_gap":
            for quote in citations:
                cited_years = YEARS.search(quote)
                if terms(requirement) & terms(quote) and (
                    GAP.search(quote)
                    or (
                        required_years
                        and cited_years
                        and int(cited_years[1]) < int(required_years[1])
                    )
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
    used = {key for finding in findings for key in finding.evidence_ids}
    return {
        "findings": assessment.model_dump(),
        "evidence": {key: sources[key] for key in sorted(used)},
        "requirements": requirements,
    }
