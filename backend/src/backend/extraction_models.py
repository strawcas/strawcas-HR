from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.db import Base, UTCDateTime


class ExtractionReceipt(Base):
    __tablename__ = "resume_extractions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    owner: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    qualifications: Mapped[dict[str, object]] = mapped_column(JSON)


class ResumeQualifications(Base):
    __tablename__ = "resume_qualifications"

    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    qualifications: Mapped[dict[str, object]] = mapped_column(JSON)
