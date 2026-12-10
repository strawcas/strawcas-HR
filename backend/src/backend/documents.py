from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.application_models import Document
from backend.db import utcnow
from backend.errors import Problem
from backend.resumes import Resume
from backend.storage import Storage

RESUME_KEY_PREFIX = "resumes/"


def current_document(db: Session, application_id: str) -> Document | None:
    return db.scalar(
        select(Document).where(
            Document.application_id == application_id,
            Document.state == "current",
        )
    )


def object_key(doc: Document) -> str:
    return f"{RESUME_KEY_PREFIX}{doc.id}"


def cleanup_document(db: Session, storage: Storage, doc_id: str) -> bool:
    try:
        doc = db.scalar(select(Document).where(Document.id == doc_id).with_for_update())
        if doc is None or doc.state == "current":
            db.rollback()
            return True
        try:
            storage.delete(object_key(doc))
        except Problem:
            doc.state = "cleanup"
            db.commit()
            return False
        db.delete(doc)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        return False
    return True


def upload_pending(db: Session, storage: Storage, job_id: str, resume: Resume) -> Document:
    doc = Document(job_id=job_id, kind=resume.kind)
    db.add(doc)
    db.commit()
    doc = db.scalars(select(Document).where(Document.id == doc.id).with_for_update()).one()
    try:
        storage.upload(object_key(doc), resume)
    except Problem:
        db.rollback()
        cleanup_document(db, storage, doc.id)
        raise
    return doc


def publish_document(doc: Document, application_id: str) -> None:
    doc.application_id = application_id
    doc.state = "current"


def retry_cleanup(db: Session, storage: Storage) -> int:
    deadline = utcnow() - timedelta(hours=1)
    ids = list(
        db.scalars(
            select(Document.id).where(
                (Document.state == "cleanup")
                | ((Document.state == "pending") & (Document.created_at < deadline)),
            )
        )
    )
    return sum(not cleanup_document(db, storage, doc_id) for doc_id in ids)
