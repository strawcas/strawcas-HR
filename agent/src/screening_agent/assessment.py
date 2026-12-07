from typing import Literal

from pydantic import BaseModel, ConfigDict


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Finding(StrictModel):
    text: str
    evidence_ids: list[str]


class RequirementFinding(Finding):
    requirement_id: str
    outcome: Literal["supported", "documented_gap", "insufficient_evidence"]


class Question(Finding):
    requirement_id: str


class Assessment(StrictModel):
    summary: list[Finding]
    experience: list[Finding]
    skills: list[Finding]
    education_and_certifications: list[Finding]
    requirements: list[RequirementFinding]
    missing_information: list[Question]
    interview_questions: list[Question]
