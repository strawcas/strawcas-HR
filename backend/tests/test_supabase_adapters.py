import json

import httpx
import pytest
from backend.config import Settings
from backend.errors import Problem
from backend.resumes import Resume
from backend.storage import SupabaseStorage
from backend.supabase_auth import Identity, SupabaseAuth, publishable


@pytest.fixture
def provider(monkeypatch):
    settings = Settings.isolated()
    settings.supabase_url = "https://pilot-test.example.com"
    settings.supabase_publishable_key = "sb_publishable_test"
    settings.supabase_service_role_key = "synthetic-service-key"
    settings.supabase_bucket = "test"
    seen = []
    responses = []

    def handler(request):
        seen.append(request)
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        status, body = result
        if isinstance(body, bytes):
            return httpx.Response(status, content=body)
        return httpx.Response(status, json=body)

    real_client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw)
    )
    return settings, responses, seen


def test_verified_identity(provider):
    settings, replies, seen = provider
    auth = SupabaseAuth(settings)
    user = {"id": "verified-id", "email": "User@example.com", "email_confirmed_at": "timestamp"}
    replies.extend(
        [
            (200, user),
            (401, {}),
            (200, {**user, "email_confirmed_at": None}),
            (500, {}),
            httpx.ConnectError("offline"),
        ]
    )
    assert auth.identity("verified") == Identity("verified-id", "user@example.com")
    for status in [401, 403, 503, 503]:
        with pytest.raises(Problem) as error:
            auth.identity("token")
        assert error.value.status == status
    assert seen[0].url.path == "/auth/v1/user"
    assert seen[0].headers["authorization"] == "Bearer verified"
    assert publishable("sb_secret_wrong") == ""
    assert publishable("x.eyJyb2xlIjoiYW5vbiJ9.y")
    assert publishable("x.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.y") == ""


def test_auth_signup_resend_and_verify_use_publishable_key(provider):
    settings, replies, seen = provider
    auth = SupabaseAuth(settings)
    email = "staff@example.com"
    replies.extend(
        [
            (200, {}),
            (200, {}),
            (200, {"access_token": "access", "refresh_token": "refresh"}),
            (403, {"error_code": "otp_expired"}),
            (429, {}),
            (500, {}),
        ]
    )
    auth.signup(email, "synthetic-password")
    auth.resend(email)
    assert auth.verify(email, "012345").access_token == "access"
    assert [call.url.path for call in seen] == [
        "/auth/v1/signup",
        "/auth/v1/resend",
        "/auth/v1/verify",
    ]
    assert all(call.headers["apikey"] == "sb_publishable_test" for call in seen)
    assert json.loads(seen[2].content) == {"email": email, "token": "012345", "type": "signup"}
    for status in (422, 429, 503):
        with pytest.raises(Problem) as error:
            auth.verify(email, "012345")
        assert error.value.status == status


def test_private_storage_adapter(provider):
    settings, replies, seen = provider
    storage = SupabaseStorage(settings)
    key, resume = "resumes/opaque", Resume("pdf", b"document bytes")
    replies.extend(
        [
            (200, {"public": True}),
            (200, {"public": False}),
            (200, {}),
            (200, resume.data),
            (404, {}),
            (500, {}),
            (500, {}),
        ]
    )
    with pytest.raises(Problem, match="private"):
        storage.upload(key, resume)
    storage.upload(key, resume)
    assert seen[2].url.path == "/storage/v1/object/test/resumes/opaque"
    assert seen[2].headers["x-upsert"] == "false"
    assert storage.download(key) == resume.data
    storage.delete(key)
    with pytest.raises(Problem):
        storage.delete(key)
    with pytest.raises(Problem):
        storage.download(key)
