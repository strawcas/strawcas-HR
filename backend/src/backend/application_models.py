from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, ForeignKeyConstraint, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from backend.audit import new_id
from backend.db import Base, UTCDateTime, utcnow


class Source(StrEnum):
    PUBLIC = "Public application form"
    JOB_BOARD = "Job board"
    EMAIL = "Email"
    REFERRAL = "Referral"
    WALK_IN = "Walk-in"
    OTHER = "Other"


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("job_id", "email"),
        ForeignKeyConstraint(["job_id", "stage_id"], ["stages.job_id", "stages.id"]),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    stage_id: Mapped[str] = mapped_column(String(32))
    stage_revision: Mapped[int] = mapped_column(default=0)
    name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str] = mapped_column(String(50))
    additional_info: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(32))
    ai_screening: Mapped[bool | None]
    ai_notice: Mapped[str | None] = mapped_column(String(32))
    screening_pending: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    seed_key: Mapped[str | None] = mapped_column(String(130), unique=True)


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey("memberships.id"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    application_id: Mapped[str | None] = mapped_column(ForeignKey("applications.id"), index=True)
    kind: Mapped[str] = mapped_column(String(4))
    state: Mapped[str] = mapped_column(String(10), index=True, default="pending")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
