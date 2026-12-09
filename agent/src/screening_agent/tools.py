import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass

from langchain_core.tools import StructuredTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from screening_agent.assessment import Assessment


@dataclass(frozen=True)
class Sources:
    applicant: str
    resume: str
    job: str
    history: str


def read_tools(sources: Sources) -> dict[str, StructuredTool]:
    def read_screening_evidence() -> str:
        """Read the assigned applicant, résumé, job requirements, and relevant history together."""
        return json.dumps(
            {key: json.loads(value) for key, value in asdict(sources).items()}, ensure_ascii=False
        )

    def applicant_information() -> str:
        """Read the job-related information supplied for this application."""
        return sources.applicant

    def resume_evidence() -> str:
        """Read this application's résumé evidence and structured qualifications."""
        return sources.resume

    def get_job_requirements() -> str:
        """Read the job description and its requirement IDs."""
        return sources.job

    def application_history() -> str:
        """Read relevant provenance and history for this application only."""
        return sources.history

    tools = [
        StructuredTool.from_function(function)
        for function in (
            read_screening_evidence,
            applicant_information,
            resume_evidence,
            get_job_requirements,
            application_history,
        )
    ]
    return {tool.name: tool for tool in tools}


def schemas(tools: dict[str, StructuredTool]) -> list[dict[str, object]]:
    return [dict(convert_to_openai_tool(tool, strict=True)) for tool in tools.values()] + [
        {
            "type": "function",
            "function": {
                "name": "submit_assessment",
                "description": "Submit the evidence-based assessment.",
                "strict": True,
                "parameters": Assessment.model_json_schema(),
            },
        },
    ]


CheckTool = Callable[[str], AbstractContextManager[None]]
