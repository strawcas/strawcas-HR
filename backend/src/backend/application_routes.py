from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    StringConstraints,
    ValidationError,
)
from sqlalchemy import select

from backend.application_models import Application, Note, Source
from backend.applications import (
    Intake,
    add_note,
    get_application,
    listing,
    register,
    replace_resume,
    update_contact,
)
from backend.dependencies import Db, Staff
from backend.documents import current_document, object_key
from backend.errors import Problem, missing
from backend.forms import bounded_form, resume_field, safe_validation
from backend.intake_ai import intake_ai
from backend.job_models import Job, Stage
from backend.jobs import get_job, public_job
from backend.resumes import MIME
from backend.staff_routes import EventView, Name, events
from backend.storage import Storage

router = APIRouter(prefix="/api")
CONFIRMATION = "Thank you. Your application has been received."


def storage_client(request: Request) -> Storage:
    return request.app.state.storage


StorageClient = Annotated[Storage, Depends(storage_client)]


class Contact(BaseModel):
    name: Name
    email: EmailStr
    phone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=50)]
    additional_info: Annotated[str, StringConstraints(strip_whitespace=True, max_length=8000)] = ""

    def values(self) -> dict[str, object]:
        return {**self.model_dump(), "email": self.email.strip().lower()}


class ManualContact(Contact):
    source: Source


class ApplicationView(Contact):
    model_config = ConfigDict(from_attributes=True)
    id: str
    job_id: str
    stage_id: str
    stage_revision: int
    source: Source
    created_at: datetime


class ListApplication(ApplicationView):
    job_title: str
    stage_label: str


class NoteInput(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class NoteView(NoteInput):
    model_config = ConfigDict(from_attributes=True)
    id: str
    author_id: str
    created_at: datetime


class ApplicationDetail(ListApplication):
    has_resume: bool
    notes: list[NoteView]
    history: list[EventView]


def summary(row: Application, job: Job, stage: Stage) -> ListApplication:
    return ListApplication(
        **ApplicationView.model_validate(row).model_dump(),
        job_title=job.title,
        stage_label=stage.label,
    )


def details(db: Db, org: str, row: Application) -> ApplicationDetail:
    job = get_job(db, org, row.job_id)
    stage = db.scalars(select(Stage).where(Stage.id == row.stage_id)).one()
    notes = db.scalars(
        select(Note)
        .where(Note.application_id == row.id)
        .order_by(
            Note.created_at.desc(),
            Note.id.desc(),
        )
    )
    return ApplicationDetail(
        **summary(row, job, stage).model_dump(),
        has_resume=current_document(db, row.id) is not None,
        notes=[NoteView.model_validate(note) for note in notes],
        history=events(db, org, row.id),
    )


def intake(contact: Contact, source: Source) -> Intake:
    return Intake(
        contact.name, contact.email.strip().lower(), contact.phone, contact.additional_info, source
    )


@router.post("/public/jobs/{public_id}/applications")
async def submit(
    public_id: str, request: Request, db: Db, storage: StorageClient
) -> dict[str, str]:
    job = await run_in_threadpool(public_job, db, public_id)
    request.app.state.rate_limit.submit(request.client.host if request.client else "unknown")
    form = await bounded_form(request)
    try:
        try:
            contact = Contact.model_validate(dict(form))
        except ValidationError as error:
            raise safe_validation(error) from None
        resume = await resume_field(form, True)
        ai = intake_ai(form, request, staff=False)
    finally:
        await form.close()
    await run_in_threadpool(
        register, db, storage, job, intake(contact, Source.PUBLIC), resume, ai=ai
    )
    return {"message": CONFIRMATION}


@router.post("/jobs/{job_id}/applications", status_code=201, response_model=ApplicationView)
async def manual(job_id: str, request: Request, db: Db, actor: Staff, storage: StorageClient):
    job = await run_in_threadpool(get_job, db, actor.organization_id, job_id)
    form = await bounded_form(request)
    try:
        try:
            contact = ManualContact.model_validate(dict(form))
        except ValidationError as error:
            raise safe_validation(error) from None
        if contact.source == Source.PUBLIC:
            raise Problem(422, "Choose a manual application source.")
        resume = await resume_field(form, False)
        ai = intake_ai(form, request, staff=True)
    finally:
        await form.close()
    return await run_in_threadpool(
        register, db, storage, job, intake(contact, contact.source), resume, actor, ai
    )


@router.get("/applications", response_model=list[ListApplication])
def applications(
    db: Db,
    actor: Staff,
    search: str = "",
    job_id: str | None = None,
    stage_id: str | None = None,
    source: Source | None = None,
    stage_kind: str | None = None,
    since: AwareDatetime | None = None,
    stage_label: str | None = None,
    until: AwareDatetime | None = None,
    default_stage: bool = False,
):
    rows = listing(
        db,
        actor.organization_id,
        search,
        job_id,
        stage_id,
        source,
        stage_kind,
        since,
        stage_label,
        until,
        default_stage,
    )
    if not rows:
        return []
    jobs = {
        job.id: job for job in db.scalars(select(Job).where(Job.id.in_({r.job_id for r in rows})))
    }
    stages = {
        stage.id: stage
        for stage in db.scalars(select(Stage).where(Stage.id.in_({r.stage_id for r in rows})))
    }
    return [summary(row, jobs[row.job_id], stages[row.stage_id]) for row in rows]


@router.get("/applications/{application_id}", response_model=ApplicationDetail)
def application(application_id: str, db: Db, actor: Staff):
    return details(
        db, actor.organization_id, get_application(db, actor.organization_id, application_id)
    )


@router.put("/applications/{application_id}", response_model=ApplicationDetail)
def edit(application_id: str, payload: Contact, db: Db, actor: Staff):
    row = get_application(db, actor.organization_id, application_id)
    return details(db, actor.organization_id, update_contact(db, actor, row, payload.values()))


@router.post("/applications/{application_id}/notes", status_code=201, response_model=NoteView)
def note(application_id: str, payload: NoteInput, db: Db, actor: Staff):
    return add_note(
        db, actor, get_application(db, actor.organization_id, application_id), payload.text
    )


@router.get("/applications/{application_id}/resume")
def download(application_id: str, db: Db, actor: Staff, storage: StorageClient) -> Response:
    row = get_application(db, actor.organization_id, application_id)
    doc = current_document(db, row.id)
    if doc is None:
        raise missing()
    return Response(
        storage.download(object_key(doc)),
        media_type=MIME[doc.kind],
        headers={
            "Content-Disposition": f'attachment; filename="resume.{doc.kind}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.put("/applications/{application_id}/resume", status_code=204)
async def upload(
    application_id: str, request: Request, db: Db, actor: Staff, storage: StorageClient
):
    row = await run_in_threadpool(get_application, db, actor.organization_id, application_id)
    form = await bounded_form(request)
    try:
        resume = await resume_field(form, True)
    finally:
        await form.close()
    if resume is not None:
        await run_in_threadpool(replace_resume, db, storage, actor, row, resume)
