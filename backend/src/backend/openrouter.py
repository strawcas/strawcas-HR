import re
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import ceil
from time import time
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

from backend.config import LUNA, Settings
from backend.errors import Problem

ROOT = "https://openrouter.ai/api"
FREE_PER_MINUTE = 20
UNAVAILABLE = "AI processing is unavailable. You can continue manually."
BUDGET_LIMITS = {
    "openrouter_guardrail_budget",
    "openrouter_workspace_budget",
    "openrouter_key_limit",
}
REPORTED_MODELS = {LUNA: "openai/gpt-6-luna"}


class RateLimited(Problem):
    def __init__(self, retry_after: int | None = None):
        super().__init__(429, "AI is busy. You can continue manually or try again later.")
        self.retry_after = retry_after


class CreditsUnavailable(Problem):
    def __init__(self, detail: str = UNAVAILABLE):
        super().__init__(503, detail)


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
                ceil(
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


def check_capacity(response: httpx.Response) -> None:
    if response.status_code == 429:
        raise RateLimited(retry_delay(response.headers))
    if response.status_code not in (402, 403):
        return
    try:
        metadata = response.json()["error"]["metadata"]
        source = metadata.get("limit_source")
        reason = metadata.get("reason")
    except (ValueError, KeyError, TypeError, AttributeError):
        source = reason = None
    if response.status_code == 402:
        if source == "openrouter_in_flight_budget" and reason == "in_flight_budget_exhausted":
            delay = retry_delay(
                httpx.Headers({"Retry-After": response.headers.get("Retry-After", "")})
            )
            if delay is not None:
                raise RateLimited(delay)
        raise CreditsUnavailable()
    if isinstance(source, str) and source in BUDGET_LIMITS:
        raise CreditsUnavailable()


class Usage(BaseModel):
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)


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


class InvalidCompletion(Problem):
    def __init__(self, usage: Usage | None):
        super().__init__(503, UNAVAILABLE)
        self.usage = usage


class FreeAllowance(BaseModel):
    limit: int


class KeyInfo(BaseModel):
    free_model_daily_requests: FreeAllowance | None = None


Post = Callable[..., httpx.Response]


class OpenRouter:
    def __init__(
        self, settings: Settings, post: Post | None = None, *, key: SecretStr | None = None
    ):
        self.settings = settings
        self.post = post or httpx.post
        self.key = settings.openrouter_key if key is None else key

    @classmethod
    def for_evaluation(cls, settings: Settings):
        key = settings.openrouter_eval_key
        if not key.get_secret_value() or key == settings.openrouter_key:
            raise Problem(409, "A dedicated OpenRouter evaluation key is required.")
        return cls(settings, key=key)

    def headers(self) -> dict[str, str]:
        key = self.key.get_secret_value()
        if not key:
            raise Problem(503, UNAVAILABLE)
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
        provider = self.settings.provider_for(extraction=schema is not None)
        if (
            not provider
            or "/" not in model
            or model.startswith("openrouter/")
            or (":" in model and not model.endswith(":free"))
        ):
            raise Problem(503, "The configured AI route is unavailable.")
        verified_model = (
            self.settings.openrouter_verified_extraction_model
            if schema
            else self.settings.openrouter_verified_screening_model
        )
        if not synthetic and (
            not self.settings.openrouter_privacy_verified
            or provider != self.settings.openrouter_verified_provider
            or model != verified_model
        ):
            raise Problem(503, "This AI route is unavailable for applicant data.")
        routing: dict[str, object] = {
            "only": [provider],
            "allow_fallbacks": False,
            "require_parameters": True,
        }
        free = model.endswith(":free")
        if free:
            routing["max_price"] = {"prompt": 0, "completion": 0, "request": 0}
        if not synthetic:
            routing.update(data_collection="deny", zdr=True)
        body: dict[str, object] = {
            "model": model,
            "messages": messages,
            "provider": routing,
            "max_tokens": max_tokens,
        }
        if free:
            body.update(temperature=0, reasoning={"enabled": False})
        elif model.startswith("openai/gpt-6-"):
            body["reasoning"] = {"effort": "none"}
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
        usage = None
        try:
            response = self.post(
                f"{ROOT}/v1/chat/completions", json=body, headers=self.headers(), timeout=timeout
            )
            check_capacity(response)
            data = response.json()
            if isinstance(data, dict) and data.get("usage") is not None:
                usage = Usage.model_validate(data["usage"])
            response.raise_for_status()
            reply = Completion.model_validate(data)
        except (httpx.HTTPError, ValidationError, ValueError):
            raise InvalidCompletion(usage) from None
        expected_provider = re.sub(r"[^a-z0-9]", "", provider.partition("/")[0].casefold())
        actual_provider = re.sub(r"[^a-z0-9]", "", (reply.provider or "").casefold())
        if (
            reply.model not in (model, REPORTED_MODELS.get(model))
            or (actual_provider and actual_provider != expected_provider)
            or (not free and not actual_provider)
            or (free and reply.usage.cost)
        ):
            raise InvalidCompletion(reply.usage)
        return reply
