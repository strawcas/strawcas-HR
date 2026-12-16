import base64
import json
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from backend.config import Settings
from backend.errors import Problem


@dataclass(frozen=True)
class Identity:
    id: str
    email: str


class AuthSession(BaseModel):
    access_token: str
    refresh_token: str


class Auth(Protocol):
    def identity(self, token: str) -> Identity: ...
    def signup(self, email: str, password: str) -> None: ...
    def resend(self, email: str) -> None: ...
    def verify(self, email: str, code: str) -> AuthSession: ...


def publishable(key: str) -> str:
    if key.startswith("sb_publishable_"):
        return key
    if key.count(".") == 2:
        encoded = key.split(".")[1]
        try:
            claims = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
            if isinstance(claims, dict) and claims.get("role") == "anon":
                return key
        except (ValueError, UnicodeError):
            pass
    return ""


class SupabaseAuth:
    def __init__(self, settings: Settings):
        self.settings = settings

    def request(
        self,
        method: str,
        path: str,
        key: str,
        *,
        bearer: str,
        params: dict[str, str | int] | None = None,
        payload: dict[str, object] | None = None,
    ) -> httpx.Response:
        if not self.settings.supabase_url or not key:
            raise Problem(503, "Staff authentication is unavailable.")
        try:
            with httpx.Client(
                base_url=f"{self.settings.supabase_url.rstrip('/')}/auth/v1",
                headers={"apikey": key, "Authorization": f"Bearer {bearer}"},
                timeout=10,
            ) as client:
                return client.request(method, path, params=params, json=payload)
        except httpx.RequestError:
            raise Problem(503, "Staff authentication is unavailable.") from None

    def identity(self, token: str) -> Identity:
        response = self.request(
            "GET",
            "/user",
            publishable(self.settings.supabase_publishable_key),
            bearer=token,
        )
        if response.status_code in (400, 401, 403):
            raise Problem(401, "Sign in to continue.")
        if response.is_error:
            raise Problem(503, "Staff authentication is unavailable.")
        user = response.json()
        if not user.get("email_confirmed_at") or not user.get("email"):
            raise Problem(403, "Verify your staff email to continue.")
        return Identity(user["id"], user["email"].strip().lower())

    def send_signup(self, path: str, payload: dict[str, object]) -> httpx.Response:
        key = publishable(self.settings.supabase_publishable_key)
        response = self.request("POST", path, key, bearer=key, payload=payload)
        if response.status_code == 429:
            raise Problem(429, "Too many verification attempts. Wait before trying again.")
        if response.is_server_error:
            raise Problem(503, "Email verification is temporarily unavailable. Please try again.")
        return response

    def signup(self, email: str, password: str) -> None:
        response = self.send_signup("/signup", {"email": email, "password": password})
        if response.is_error:
            code = response.json().get("error_code")
            if code in {"user_already_exists", "email_exists"}:
                return
            if code == "weak_password":
                raise Problem(422, "Choose a stronger password and try again.")
            raise Problem(503, "Signup is temporarily unavailable. Please try again.")

    def resend(self, email: str) -> None:
        response = self.send_signup("/resend", {"email": email, "type": "signup"})
        if response.is_error:
            code = response.json().get("error_code")
            if code not in {"user_not_found", "email_exists", "user_already_exists"}:
                raise Problem(503, "The code could not be sent. Please try again.")

    def verify(self, email: str, code: str) -> AuthSession:
        response = self.send_signup("/verify", {"email": email, "token": code, "type": "signup"})
        if response.is_error:
            raise Problem(422, "The verification code is invalid or expired.")
        try:
            return AuthSession.model_validate_json(response.content)
        except ValidationError:
            raise Problem(503, "Email verification is temporarily unavailable.") from None
