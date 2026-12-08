from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

import httpx
from pydantic import BaseModel, Field, ValidationError

from backend.errors import Problem
from backend.openrouter import ROOT, Post, RateLimited, retry_delay

URL = f"{ROOT}/alpha/decisions"
PROVIDER = "typesafe"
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


@dataclass(frozen=True)
class JudgeModel:
    slug: str
    input_price: Decimal


def resolve_judge_model(model: str, key: str) -> JudgeModel:
    response = httpx.get(
        f"{ROOT}/v1/models",
        params={"output_modalities": "decisions"},
        headers={"Authorization": f"Bearer {key}"},
        timeout=15,
    )
    response.raise_for_status()
    for row in response.json()["data"]:
        slug = row.get("canonical_slug")
        if not slug or model not in (row["id"], slug):
            continue
        price = Decimal(row["pricing"]["prompt"])
        if price.is_finite() and price > 0 and Decimal(row["pricing"]["completion"]) == 0:
            return JudgeModel(slug, price)
    raise Problem(409, "Could not verify the configured Jev model and price.")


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
            "provider": {"only": [PROVIDER], "allow_fallbacks": False},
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
    if result.model != model or (result.provider or "").casefold() != PROVIDER:
        raise Problem(409, "OpenRouter returned a different Jev model or provider.")
    return result
