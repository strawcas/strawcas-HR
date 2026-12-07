from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import time
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from backend.config import Settings
from backend.errors import Problem

ROOT = "https://openrouter.ai/api"
FREE_PER_MINUTE = 20


class RateLimited(Problem):
    def __init__(self, retry_after: int | None = None):
        super().__init__(429, "AI is busy. You can continue manually or try again later.")
        self.retry_after = retry_after


def retry_delay(headers: httpx.Headers, now: float | None = None) -> int | None:
    now = time() if now is None else now
    retry = headers.get("Retry-After", "")
    reset = headers.get("X-RateLimit-Reset", "")
    candidates: list[int] = []
    if retry.isdecimal():
        candidates.append(int(retry))
    elif retry:
        try:
            candidates.append(
                int(
                    (
                        parsedate_to_datetime(retry) - datetime.fromtimestamp(now, UTC)
                    ).total_seconds()
                )
            )
        except (TypeError, ValueError, OverflowError):
            pass
    if reset.isdecimal():
        candidates.append(int(int(reset) / 1000 - now))
    return max([1, *candidates]) if candidates else None


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float | None = None


class FunctionCall(BaseModel):
    name: str
    arguments: str


class ToolCall(BaseModel):
    id: str
    type: Literal["function"] = "function"
    function: FunctionCall


class Message(BaseModel):
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)


class Choice(BaseModel):
    message: Message


class Completion(BaseModel):
    model: str
    provider: str | None = None
    choices: Annotated[list[Choice], Field(min_length=1)]
    usage: Usage = Field(default_factory=Usage)


class FreeAllowance(BaseModel):
    limit: int


class KeyInfo(BaseModel):
    free_model_daily_requests: FreeAllowance | None = None


Post = Callable[..., httpx.Response]


class OpenRouter:
    def __init__(self, settings: Settings, post: Post = httpx.post):
        self.settings = settings
        self.post = post

    def headers(self) -> dict[str, str]:
        key = self.settings.openrouter_key.get_secret_value()
        if not key:
            raise Problem(503, "AI processing is unavailable. You can continue manually.")
        return {"Authorization": f"Bearer {key}"}

    def daily_limit(self) -> int:
        try:
            response = httpx.get(f"{ROOT}/v1/key", headers=self.headers(), timeout=10)
            response.raise_for_status()
            info = KeyInfo.model_validate(response.json()["data"])
            if info.free_model_daily_requests and info.free_model_daily_requests.limit > 0:
                return info.free_model_daily_requests.limit
        except (httpx.HTTPError, Problem, ValueError, KeyError, TypeError):
            pass
        return 50

    def complete(
        self,
        model: str,
        messages: list[dict[str, object]],
        *,
        synthetic: bool,
        timeout: float,
        max_tokens: int,
        schema: type[BaseModel] | None = None,
        tools: list[dict[str, object]] | None = None,
        tool_choice: dict[str, object] | str | None = None,
    ) -> Completion:
        provider = self.settings.openrouter_provider
        if not model.endswith(":free"):
            raise Problem(503, "The configured AI model must use a free route.")
        verified_model = (
            self.settings.openrouter_verified_extraction_model
            if schema
            else self.settings.openrouter_verified_screening_model
        )
        if not synthetic and (
            provider != self.settings.openrouter_verified_provider or model != verified_model
        ):
            raise Problem(503, "This AI route is unavailable for applicant data.")
        routing: dict[str, object] = {
            "only": [provider],
            "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": {"prompt": 0, "completion": 0, "request": 0},
        }
        if not synthetic:
            routing.update(data_collection="deny", zdr=True)
        body: dict[str, object] = {
            "model": model,
            "messages": messages,
            "provider": routing,
            "max_tokens": max_tokens,
            "temperature": 0,
            "reasoning": {"enabled": False},
        }
        if schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            }
        if tools:
            body["tools"] = tools
        if tool_choice:
            body["tool_choice"] = tool_choice
        try:
            response = self.post(
                f"{ROOT}/v1/chat/completions", json=body, headers=self.headers(), timeout=timeout
            )
            if response.status_code == 429:
                raise RateLimited(retry_delay(response.headers))
            response.raise_for_status()
            reply = Completion.model_validate(response.json())
        except (httpx.HTTPError, ValidationError, ValueError):
            raise Problem(503, "AI processing is unavailable. You can continue manually.") from None
        if reply.usage.cost:
            raise Problem(503, "The AI provider reported unexpected usage charges.")
        return reply
