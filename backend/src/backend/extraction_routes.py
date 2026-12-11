from secrets import token_urlsafe

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool

from backend.ai_quota import Quota
from backend.applications import eligible
from backend.dependencies import Db, Staff
from backend.errors import Problem
from backend.extraction import Extraction, UnverifiedExtraction, extract
from backend.forms import bounded_form, resume_field
from backend.intake_ai import COOKIE, NOTICE, RECEIPT_AGE, digest, owner_for, store_receipt
from backend.job_models import Job
from backend.jobs import get_job, public_job
from backend.openrouter import OpenRouter
from backend.resume_text import extract_text

router = APIRouter(prefix="/api")


async def autofill(job: Job, request: Request, response: Response, db: Db, *, staff: bool):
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
    synthetic = job.organization_id == client.settings.screening_synthetic_organization_id
    db.rollback()

    def process():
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
            return {**error.contact.model_dump(), "receipt": ""}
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
    return await autofill(job, request, response, db, staff=False)


@router.post("/jobs/{job_id}/resume-extraction")
async def staff_autofill(job_id: str, request: Request, response: Response, db: Db, actor: Staff):
    job = await run_in_threadpool(get_job, db, actor.organization_id, job_id)
    eligible(job, actor)
    return await autofill(job, request, response, db, staff=True)
