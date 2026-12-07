import base64
import json
from dataclasses import dataclass
from typing import Protocol

import httpx

from backend.config import Settings
from backend.errors import Problem, conflict


@dataclass(frozen=True)
class Identity:
    id: str
    email: str


class Auth(Protocol):
    def identity(self, token: str) -> Identity: ...
    def invite(self, email: str, nonce: str) -> str: ...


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

    @staticmethod
    def reconcile(user: dict[str, object], email: str, nonce: str) -> str:
        metadata = user.get("user_metadata")
        user_id = user.get("id")
        if (
            str(user.get("email", "")).lower() != email
            or not isinstance(user_id, str)
            or not isinstance(metadata, dict)
            or metadata.get("strawcas_invitation") != nonce
        ):
            raise conflict("This staff account cannot be assigned to the organization.")
        return user_id

    def invite(self, email: str, nonce: str) -> str:
        key = self.settings.supabase_service_role_key
        page = 1
        while True:
            result = self.request(
                "GET",
                "/admin/users",
                key,
                bearer=key,
                params={"page": page, "per_page": 100},
            )
            if result.is_error:
                raise Problem(503, "The invitation could not be reconciled.")
            users = result.json().get("users", [])
            for user in users:
                if user.get("email", "").lower() == email:
                    return self.reconcile(user, email, nonce)
            if len(users) < 100:
                break
            page += 1
        response = self.request(
            "POST",
            "/invite",
            key,
            bearer=key,
            params={"redirect_to": f"{self.settings.app_origin.rstrip('/')}/accept-invite"},
            payload={"email": email, "data": {"strawcas_invitation": nonce}},
        )
        if response.is_success:
            return self.reconcile(response.json(), email, nonce)
        if response.status_code in (409, 422):
            raise conflict("This staff account cannot be assigned to the organization.")
        raise Problem(503, "The invitation could not be sent. Please retry.")
