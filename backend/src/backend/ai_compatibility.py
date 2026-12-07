from pydantic import ValidationError
from screening_agent.assessment import Assessment

from backend.ai_telemetry import Measurement
from backend.config import Settings
from backend.errors import Problem
from backend.extraction import Extraction, Qualifications, digits, extract
from backend.openrouter import OpenRouter

GET_JOB = {
    "type": "function",
    "function": {
        "name": "get_job_requirements",
        "description": "Read the synthetic job's requirements.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
}
SUBMIT = {
    "type": "function",
    "function": {
        "name": "submit_assessment",
        "description": "Submit a structured assessment with evidence and requirement IDs.",
        "parameters": Assessment.model_json_schema(),
    },
}
SAMPLE = (
    "Casey Example\ncasey@example.com\n+1 202 555 0147\n"
    "Data Analyst at Example Analytics\n"
    "Technical skills: SQL, Microsoft Excel, and data visualization\n"
    "Built SQL reports for monthly inventory forecasts.\n"
    "Bachelor of Science in Statistics, Example University\n"
)


def force(name: str) -> dict[str, object]:
    return {"type": "function", "function": {"name": name}}


def screening_round_trip(router: OpenRouter) -> str:
    settings = router.settings
    messages: list[dict[str, object]] = [
        {"role": "system", "content": "Assess the synthetic applicant's documented skills."},
        {
            "role": "user",
            "content": "Documented evidence e1: SQL. Retrieve the job and submit an assessment.",
        },
    ]
    first = router.complete(
        settings.openrouter_screening_model,
        messages,
        synthetic=True,
        timeout=settings.screening_model_timeout_seconds,
        max_tokens=settings.screening_max_output_tokens_per_call,
        tools=[GET_JOB, SUBMIT],
        tool_choice=force("get_job_requirements"),
    )
    message = first.choices[0].message
    if (
        len(message.tool_calls) != 1
        or message.tool_calls[0].function.name != "get_job_requirements"
    ):
        raise ValueError("Expected one job-requirements tool call.")
    call = message.tool_calls[0]
    messages.extend(
        [
            {"role": "assistant", "content": message.content, "tool_calls": [call.model_dump()]},
            {"role": "tool", "tool_call_id": call.id, "content": "r1: SQL experience"},
        ]
    )
    second = router.complete(
        settings.openrouter_screening_model,
        messages,
        synthetic=True,
        timeout=settings.screening_model_timeout_seconds,
        max_tokens=settings.screening_max_output_tokens_per_call,
        tools=[GET_JOB, SUBMIT],
        tool_choice=force("submit_assessment"),
    )
    calls = second.choices[0].message.tool_calls
    if len(calls) != 1 or calls[0].function.name != "submit_assessment":
        raise ValueError("Expected one assessment submission tool call.")
    Assessment.model_validate_json(calls[0].function.arguments)
    return f"{second.model} on {second.provider or 'unreported provider'}"


def main() -> None:
    router = OpenRouter(Settings())
    print(f"OpenRouter daily free allowance (or configured safety default): {router.daily_limit()}")
    failures = 0
    for schema in (Extraction, Qualifications):
        try:
            measurements: list[Measurement] = []
            result = extract(router, SAMPLE, schema, synthetic=True, record=measurements.append)
            if not any(fact.value.casefold() == "sql" for fact in result.skills):
                raise ValueError
            if isinstance(result, Extraction) and (
                result.name != "Casey Example"
                or result.email != "casey@example.com"
                or digits(result.phone or "") != "12025550147"
            ):
                raise ValueError
            model_call = measurements[-1]
            print(
                f"{schema.__name__}: valid structured response from {model_call.model} on {model_call.provider}"
            )
        except (ValueError, Problem) as error:
            status = f" HTTP {error.status}" if isinstance(error, Problem) else ""
            print(f"{schema.__name__}: verification failed{status}")
            failures += 1
    try:
        print(f"Screening tool round trip: {screening_round_trip(router)}")
    except (ValidationError, ValueError, Problem) as error:
        status = f" HTTP {error.status}" if isinstance(error, Problem) else ""
        print(f"Screening tool round trip: verification failed{status}")
        failures += 1
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
