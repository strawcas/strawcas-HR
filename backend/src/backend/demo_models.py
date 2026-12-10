from datetime import datetime
from enum import StrEnum

from sqlalchemy import String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.audit import new_id
from backend.db import Base, UTCDateTime


class Confirmation(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    UNCONFIRMED = "unconfirmed"


class DemoRequest(Base):
    __tablename__ = "demo_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    full_name: Mapped[str] = mapped_column(String(120))
    work_email: Mapped[str] = mapped_column(String(254), unique=True)
    company_name: Mapped[str] = mapped_column(String(160))
    company_size: Mapped[str] = mapped_column(String(7))
    job_title: Mapped[str] = mapped_column(String(120))
    additional_info: Mapped[str | None] = mapped_column(String(2000))
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
    confirmation_status: Mapped[str] = mapped_column(
        String(12), server_default=Confirmation.PENDING
    )
