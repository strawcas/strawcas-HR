from secrets import token_urlsafe

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool

from backend.ai_quota import Quota
from backend.applications import eligible
from backend.dependencies import Db, RecruitmentWriter
from backend.errors import Problem
from backend.extraction import Extraction, UnverifiedExtraction, extract
from backend.forms import bounded_form, resume_field
from backend.intake_ai import COOKIE, NOTICE, RECEIPT_AGE, digest, owner_for, store_receipt
from backend.job_models import Job
from backend.jobs import get_job, public_job
from backend.openrouter import OpenRouter
from backend.recruitment_access import require_recruitment
from backend.resume_text import extract_text
from backend.staff_models import Membership

router = APIRouter(prefix="/api")


async def autofill(
    job: Job, request: Request, response: Response, db: Db, *, actor: Membership | None = None
):
    staff = actor is not None
    peer = request.client.host if request.client else "unknown"
    request.app.state.extraction_rate_limit.submit(peer)
    form = await bounded_form(request)
    try:
        if form.get("ai_autofill") != "yes" or form.get("ai_notice") != NOTICE:
            raise Problem(422, "Choose AI autofill before uploading your résumé for extraction.")
        resume = await resume_field(form, True)
    finally:
        await form.close()
    assert resume is not None
    client: OpenRouter = request.app.state.openrouter
    quota: Quota = request.app.state.ai_quota
    owner = owner_for(request, staff) or token_urlsafe(32)
    job_id = job.id
    public_id = job.public_id
    synthetic = job.organization_id == client.settings.screening_synthetic_organization_id
    db.rollback()

    def check_access() -> None:
        if actor is None:
            public_job(db, public_id)
        else:
            require_recruitment(db, actor, write=True, fresh=True)
            eligible(db, get_job(db, actor, job_id), actor)

    def process():
        check_access()
        client.headers()
        text = extract_text(resume)
        try:
            with quota.reserve(
                peer=digest(peer),
                job_id=job_id,
                free=client.settings.openrouter_extraction_model.endswith(":free"),
            ):
                result = extract(
                    client,
                    text,
                    Extraction,
                    synthetic=synthetic,
                    record=request.app.state.ai_record,
                )
        except UnverifiedExtraction as error:
            if error.contact is None:
                raise
            db.expire_all()
            check_access()
            return {**error.contact.model_dump(), "receipt": ""}
        db.expire_all()
        check_access()
        return {
            "name": result.name,
            "email": result.email,
            "phone": result.phone,
            "receipt": store_receipt(db, job_id, resume, owner, result),
        }

    result = await run_in_threadpool(process)
    if not staff and result["receipt"]:
        response.set_cookie(
            COOKIE,
            owner,
            max_age=int(RECEIPT_AGE.total_seconds()),
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
            path="/api",
        )
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post("/public/jobs/{public_id}/resume-extraction")
async def public_autofill(public_id: str, request: Request, response: Response, db: Db):
    job = await run_in_threadpool(public_job, db, public_id)
    return await autofill(job, request, response, db)


@router.post("/jobs/{job_id}/resume-extraction")
async def staff_autofill(
    job_id: str, request: Request, response: Response, db: Db, actor: RecruitmentWriter
):
    job = await run_in_threadpool(get_job, db, actor, job_id)
    eligible(db, job, actor)
    return await autofill(job, request, response, db, actor=actor)
