from typing import Protocol
from urllib.parse import quote

import httpx

from backend.config import Settings
from backend.errors import Problem
from backend.resumes import MIME, Resume


class Storage(Protocol):
    def upload(self, key: str, resume: Resume) -> None: ...
    def download(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class SupabaseStorage:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def bucket(self) -> str:
        return quote(self.settings.supabase_bucket, safe="")

    def request(
        self,
        method: str,
        path: str,
        *,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        settings = self.settings
        key = settings.supabase_service_role_key
        if not (settings.supabase_url and self.bucket and key):
            raise Problem(503, "Document storage is unavailable.")
        try:
            with httpx.Client(
                base_url=f"{settings.supabase_url.rstrip('/')}/storage/v1",
                headers={"apikey": key, "Authorization": f"Bearer {key}"},
                timeout=20,
            ) as client:
                return client.request(method, path, content=content, headers=headers)
        except httpx.RequestError:
            raise Problem(503, "Document storage is unavailable.") from None

    def upload(self, key: str, resume: Resume) -> None:
        bucket = self.request("GET", f"/bucket/{self.bucket}")
        if bucket.is_error or bucket.json().get("public") is not False:
            raise Problem(503, "Configure a private résumé bucket before uploading documents.")
        response = self.request(
            "POST",
            f"/object/{self.bucket}/{key}",
            content=resume.data,
            headers={
                "Content-Type": MIME[resume.kind],
                "x-upsert": "false",
            },
        )
        if response.is_error:
            raise Problem(503, "The résumé could not be stored.")

    def download(self, key: str) -> bytes:
        response = self.request("GET", f"/object/{self.bucket}/{key}")
        if response.is_error:
            raise Problem(503, "The stored résumé could not be downloaded.")
        return response.content

    def delete(self, key: str) -> None:
        response = self.request("DELETE", f"/object/{self.bucket}/{key}")
        if response.is_error and response.status_code != 404:
            raise Problem(503, "The stored résumé could not be removed.")
