from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from backend.db import Base, UTCDateTime, utcnow


def new_id() -> str:
    return uuid4().hex


class Audit(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_organization_time", "organization_id", "created_at"),
        Index("ix_audit_entity", "organization_id", "entity_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("memberships.id"))
    action: Mapped[str] = mapped_column(String(48))
    entity_type: Mapped[str] = mapped_column(String(24))
    entity_id: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


def record(
    db: Session, org: str, actor: str | None, action: str, kind: str, entity: str, **details: str
) -> None:
    db.add(
        Audit(
            organization_id=org,
            actor_id=actor,
            action=action,
            entity_type=kind,
            entity_id=entity,
            details=details,
        )
    )
