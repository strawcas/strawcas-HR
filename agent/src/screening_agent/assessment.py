from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Cited(StrictModel):
    evidence_ids: list[str]


class Finding(Cited):
    evidence_ids: list[str] = Field(min_length=1)


class RequirementFinding(Cited):
    requirement_id: str
    outcome: Literal["supported", "documented_gap", "insufficient_evidence"]


class Question(Cited):
    text: str
    requirement_id: str


class Assessment(StrictModel):
    summary: list[Finding]
    experience: list[Finding]
    skills: list[Finding]
    education_and_certifications: list[Finding]
    requirements: list[RequirementFinding]
    missing_information: list[Question]
    interview_questions: list[Question]
