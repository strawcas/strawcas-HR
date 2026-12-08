from collections.abc import Callable

import httpx
from pydantic import BaseModel, Field, ValidationError

from backend.errors import Problem
from backend.openrouter import ROOT, Post, RateLimited, retry_delay

URL = f"{ROOT}/alpha/decisions"
RUBRIC = {
    "relevance": {
        "type": "score",
        "instructions": "Score how closely the interview questions relate to the supplied job requirements and evidence.",
        "criteria": [
            "Unrelated",
            "Mostly unrelated",
            "Partly relevant",
            "Relevant",
            "Precisely grounded",
        ],
    },
    "usefulness": {
        "type": "score",
        "instructions": "Score how useful the questions are for clarifying job-related qualifications.",
        "criteria": [
            "Unusable",
            "Vague or repetitive",
            "Some useful detail",
            "Practical",
            "Specific and actionable",
        ],
    },
}


class Score(BaseModel):
    type: str
    score: float = Field(strict=True, ge=0, le=4, allow_inf_nan=False)


class DecisionsUsage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class Decision(BaseModel):
    id: str | None = None
    model: str
    provider: str | None = None
    answers: dict[str, Score]
    usage: DecisionsUsage

    def scores(self) -> dict[str, float]:
        if self.answers.keys() != RUBRIC.keys() or any(
            answer.type != "score" for answer in self.answers.values()
        ):
            raise ValueError
        return {name: answer.score + 1 for name, answer in self.answers.items()}


def judge_request(
    *,
    model: str,
    key: str,
    state: dict[str, object],
    post: Post = httpx.post,
    on_usage: Callable[[DecisionsUsage], None] | None = None,
) -> Decision:
    response = post(
        URL,
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": model,
            "state": state,
            "questions": RUBRIC,
            "provider": {"only": ["typesafe"], "allow_fallbacks": False},
        },
        timeout=20,
    )
    if response.status_code == 429:
        raise RateLimited(retry_delay(response.headers))
    response.raise_for_status()
    try:
        body = response.json()
        usage = DecisionsUsage.model_validate(body.get("usage") if isinstance(body, dict) else None)
        if on_usage:
            on_usage(usage)
        result = Decision.model_validate(body)
        result.scores()
    except (ValidationError, ValueError):
        raise Problem(503, "OpenRouter returned invalid judge scores.") from None
    return result
