from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import Date, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.audit import new_id
from backend.db import Base, UTCDateTime, utcnow


class Role(StrEnum):
    ADMIN = "admin"
    RECRUITER = "recruiter"
    VIEWER = "viewer"


class Profile(Base):
    __tablename__ = "staff_profiles"

    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    birthday: Mapped[date | None] = mapped_column(Date)


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160))
    setup_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    management_id: Mapped[str | None] = mapped_column(String(32), unique=True)
    subscription_plan: Mapped[str | None] = mapped_column(String(12))
    subscription_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "management_id"],
            ["memberships.organization_id", "memberships.id"],
            name="fk_organization_management",
            use_alter=True,
        ),
    )


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "id", name="uq_membership_org_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str | None] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20), default="active")
    user_id: Mapped[str | None] = mapped_column(String(36), unique=True)
    provider_id: Mapped[str | None] = mapped_column(String(36), unique=True)
    invite_nonce: Mapped[str | None] = mapped_column(String(32), unique=True)


class JoinCode(Base):
    __tablename__ = "organization_join_codes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class JoinRequest(Base):
    __tablename__ = "organization_join_requests"
    __table_args__ = (
        Index(
            "uq_join_request_pending",
            "organization_id",
            "user_id",
            unique=True,
            postgresql_where=text("state = 'pending'"),
            sqlite_where=text("state = 'pending'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    email: Mapped[str] = mapped_column(String(254))
    state: Mapped[str] = mapped_column(String(20), default="pending")
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ViewerRecruiter(Base):
    __tablename__ = "viewer_recruiters"

    viewer_id: Mapped[str] = mapped_column(ForeignKey("memberships.id"), primary_key=True)
    recruiter_id: Mapped[str] = mapped_column(ForeignKey("memberships.id"), primary_key=True)


class SubscriptionLockout(Base):
    __tablename__ = "subscription_lockouts"

    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), primary_key=True)
    ended_at: Mapped[datetime] = mapped_column(UTCDateTime())
