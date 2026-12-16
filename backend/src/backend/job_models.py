from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, ForeignKeyConstraint, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.audit import new_id
from backend.db import Base, UTCDateTime, utcnow


class Publication(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"


class StageKind(StrEnum):
    APPLIED = "applied"
    INTERMEDIATE = "intermediate"
    HIRED = "hired"
    REJECTED = "rejected"


DECISIONS = {StageKind.HIRED, StageKind.REJECTED}
DEFAULT_STAGES = (
    ("Applied", StageKind.APPLIED),
    ("Screening", StageKind.INTERMEDIATE),
    ("Interview", StageKind.INTERMEDIATE),
    ("Offer", StageKind.INTERMEDIATE),
    ("Hired", StageKind.HIRED),
    ("Rejected", StageKind.REJECTED),
)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "creator_id"],
            ["memberships.organization_id", "memberships.id"],
            name="fk_job_creator",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    creator_id: Mapped[str | None] = mapped_column(String(32), index=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True, default=new_id)
    title: Mapped[str] = mapped_column(String(160))
    department: Mapped[str] = mapped_column(String(160))
    location: Mapped[str] = mapped_column(String(160))
    employment_type: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)
    responsibilities: Mapped[str] = mapped_column(Text)
    qualifications: Mapped[str] = mapped_column(Text)
    deadline: Mapped[datetime | None] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(12), default=Publication.DRAFT)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    seed_key: Mapped[str | None] = mapped_column(String(130), unique=True)


class Stage(Base):
    __tablename__ = "stages"
    __table_args__ = (UniqueConstraint("job_id", "id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    label: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(16))
    position: Mapped[int]
    archived: Mapped[bool] = mapped_column(default=False)
    is_default: Mapped[bool] = mapped_column(default=False)
