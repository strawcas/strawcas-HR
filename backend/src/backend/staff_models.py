from enum import StrEnum

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.audit import new_id
from backend.db import Base


class Role(StrEnum):
    ADMIN = "admin"
    RECRUITER = "recruiter"


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160))
    setup_key: Mapped[str | None] = mapped_column(String(64), unique=True)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "email"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20), default="invited")
    user_id: Mapped[str | None] = mapped_column(String(36), unique=True)
    provider_id: Mapped[str | None] = mapped_column(String(36), unique=True)
    invite_nonce: Mapped[str | None] = mapped_column(String(32), unique=True)
