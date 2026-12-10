from collections import deque
from threading import Lock
from time import monotonic

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from python_multipart.exceptions import MultipartParseError
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException

from backend.errors import Problem
from backend.resumes import MAX_REQUEST_BYTES, MAX_RESUME_BYTES, Resume, validate_resume


class RateLimit:
    def __init__(self, count: int, window: int):
        self.count = count
        self.window = window
        self.entries: dict[str, deque[float]] = {}
        self.lock = Lock()

    def submit(self, key: str) -> None:
        now = monotonic()
        cutoff = now - self.window
        with self.lock:
            for client, times in list(self.entries.items()):
                while times and times[0] <= cutoff:
                    times.popleft()
                if not times:
                    del self.entries[client]
            if key not in self.entries and len(self.entries) >= 20000:
                raise Problem(429, "Too many submissions. Please try again later.")
            times = self.entries.setdefault(key, deque())
            if len(times) >= self.count:
                raise Problem(429, "Too many submissions. Please try again later.")
            times.append(now)


async def bounded_body(request: Request, max_bytes: int) -> bytes:
    buffer = bytearray()
    length = request.headers.get("content-length", "").lstrip("0")
    if (
        length
        and length.isascii()
        and length.isdecimal()
        and (len(length) > len(str(max_bytes)) or int(length) > max_bytes)
    ):
        raise Problem(413, "The submission is too large.")
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > max_bytes:
            raise Problem(413, "The submission is too large.")
        buffer.extend(chunk)
    return bytes(buffer)


async def bounded_form(request: Request) -> FormData:
    body = await bounded_body(request, MAX_REQUEST_BYTES)

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    try:
        return await Request(request.scope, receive).form(
            max_files=1, max_fields=8, max_part_size=16000
        )
    except (MultipartParseError, HTTPException):
        raise Problem(422, "Check the application form and résumé.") from None


async def resume_field(form: FormData, required: bool) -> Resume | None:
    upload = form.get("resume")
    if isinstance(upload, UploadFile):
        if upload.filename:
            return await run_in_threadpool(
                validate_resume, upload.filename, await upload.read(MAX_RESUME_BYTES + 1)
            )
        if not required and not await upload.read(1):
            return None
    if required or upload:
        raise Problem(422, "A PDF or DOCX résumé is required.")
    return None


def safe_validation(error: ValidationError) -> Problem:
    fields = ", ".join(str(item["loc"][0]).replace("_", " ") for item in error.errors())
    return Problem(422, f"Check the following fields: {fields}.")
