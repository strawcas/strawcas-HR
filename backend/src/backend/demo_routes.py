from typing import Annotated, Literal

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, StringConstraints, ValidationError, field_validator
from pydantic_core import from_json

from backend.demo_requests import submit_request
from backend.dependencies import Db
from backend.forms import bounded_body

router = APIRouter(prefix="/api")
MAX_DEMO_BYTES = 32 * 1024
RECEIPT = "Thank you. Your demo request has been received."
CHECK_FIELDS = "Check the demo request fields."
NO_NULL_BYTES = r"^[^\x00]*$"
ShortText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=NO_NULL_BYTES),
]


class DemoInput(BaseModel):
    full_name: ShortText
    work_email: EmailStr
    company_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=160, pattern=NO_NULL_BYTES
        ),
    ]
    company_size: Literal["1-10", "11-50", "51-200", "201-500", "501+"]
    job_title: ShortText
    additional_info: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, max_length=2000, pattern=NO_NULL_BYTES)
        ]
        | None
    ) = None

    @field_validator("work_email", mode="before")
    @classmethod
    def plain_email(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Enter a work email address.")
        email = value.strip()
        if len(email) > 254 or "<" in email or ">" in email:
            raise ValueError("Enter a work email address.")
        return email

    @field_validator("work_email")
    @classmethod
    def check_email_length(cls, value: str) -> str:
        if len(value.casefold()) > 254:
            raise ValueError("Enter a work email address.")
        return value


@router.post("/demo-requests", status_code=202, response_model=dict[str, str])
async def submit_demo_request(request: Request, db: Db) -> dict[str, str] | JSONResponse:
    peer = request.client.host if request.client else "unknown"
    request.app.state.demo_rate_limit.submit(peer)
    body = await bounded_body(request, MAX_DEMO_BYTES)
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        return JSONResponse({"detail": CHECK_FIELDS}, status_code=422)
    try:
        values = from_json(body, allow_inf_nan=False)
    except ValueError:
        return JSONResponse({"detail": CHECK_FIELDS}, status_code=422)
    if isinstance(values, dict) and values.get("website"):
        return {"message": RECEIPT}
    try:
        form = DemoInput.model_validate(values)
    except ValidationError as error:
        fields = [["body", *item["loc"]] for item in error.errors() if item["loc"]]
        return JSONResponse({"detail": CHECK_FIELDS, "fields": fields}, status_code=422)
    record: dict[str, object] = form.model_dump()
    record["work_email"] = form.work_email.casefold()
    await run_in_threadpool(
        submit_request, db, record, form.work_email, request.app.state.send_demo_confirmation
    )
    return {"message": RECEIPT}
