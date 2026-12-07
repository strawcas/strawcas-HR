from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from backend.db import utcnow
from backend.extraction import Extraction
from backend.extraction_models import ExtractionReceipt, ResumeQualifications
from backend.resumes import Resume

NOTICE = "screening-v1"
COOKIE = "strawcas_resume_session"
RECEIPT_AGE = timedelta(minutes=30)


def digest(value: str | bytes) -> str:
    return sha256(value.encode() if isinstance(value, str) else value).hexdigest()


@dataclass(frozen=True)
class IntakeAI:
    choice: bool | None = None
    notice: str | None = None
    receipt: str = ""
    owner: str = ""


def owner_for(request: Request, staff: bool) -> str:
    return request.headers.get("Authorization", "") if staff else request.cookies.get(COOKIE, "")


def intake_ai(form: FormData, request: Request, *, staff: bool) -> IntakeAI:
    choice = form.get("ai_screening")
    noticed = form.get("ai_notice") == NOTICE
    token = form.get("extraction_receipt")
    return IntakeAI(
        choice=(choice == "yes") if noticed and choice in ("yes", "no") else None,
        notice=NOTICE if noticed else None,
        receipt=token if isinstance(token, str) else "",
        owner=owner_for(request, staff),
    )


def store_receipt(
    db: Session, job_id: str, resume: Resume, owner: str, extraction: Extraction
) -> str:
    now = utcnow()
    purge_receipts(db)
    token = token_urlsafe(32)
    db.add(
        ExtractionReceipt(
            id=digest(token),
            job_id=job_id,
            digest=digest(resume.data),
            owner=digest(owner),
            expires_at=now + RECEIPT_AGE,
            qualifications=extraction.model_dump(exclude={"name", "email", "phone"}),
        )
    )
    db.commit()
    return token


def purge_receipts(db: Session) -> None:
    db.execute(delete(ExtractionReceipt).where(ExtractionReceipt.expires_at <= utcnow()))


def consume_receipt(db: Session, job_id: str, doc_id: str, resume: Resume, ai: IntakeAI) -> None:
    if not ai.receipt or not ai.owner:
        return
    row = db.scalar(
        select(ExtractionReceipt)
        .where(
            ExtractionReceipt.id == digest(ai.receipt),
            ExtractionReceipt.job_id == job_id,
            ExtractionReceipt.owner == digest(ai.owner),
            ExtractionReceipt.digest == digest(resume.data),
            ExtractionReceipt.expires_at > utcnow(),
        )
        .with_for_update()
    )
    if row is not None:
        if ai.choice is True:
            db.add(ResumeQualifications(document_id=doc_id, qualifications=row.qualifications))
        db.delete(row)
