"""Private ledger. Provider IDs are unique only within one Paddle environment."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.audit import new_id
from backend.db import Base, UTCDateTime, utcnow


class Entity:
    environment: Mapped[str] = mapped_column(primary_key=True)
    id: Mapped[str] = mapped_column(primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime())


class Customer(Entity, Base):
    __tablename__ = "billing_customers"
    __table_args__ = (UniqueConstraint("environment", "organization_id"),)

    email: Mapped[str]
    locked_since: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Purchase(Base):
    __tablename__ = "billing_purchases"
    __table_args__ = (
        UniqueConstraint("environment", "transaction_id"),
        Index(
            "uq_open_purchase",
            "environment",
            "organization_id",
            unique=True,
            sqlite_where=text("open"),
            postgresql_where=text("open"),
        ),
    )

    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    environment: Mapped[str]
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    admin_id: Mapped[str]
    currency: Mapped[str | None] = mapped_column(String(3))
    quoted_amount: Mapped[int | None]
    offer: Mapped[str]
    price_id: Mapped[str]
    product_id: Mapped[str]
    customer_id: Mapped[str | None]
    transaction_id: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    open: Mapped[bool] = mapped_column(default=True)
    outcome: Mapped[str] = mapped_column(default="pending")


class Line:
    product_id: Mapped[str]
    price_id: Mapped[str]
    customer_id: Mapped[str]
    status: Mapped[str]
    offer: Mapped[str]
    currency: Mapped[str]
    amount: Mapped[int]


class Subscription(Entity, Line, Base):
    __tablename__ = "billing_subscriptions"
    __table_args__ = (
        Index(
            "uq_current_subscription",
            "environment",
            "organization_id",
            unique=True,
            sqlite_where=text("status <> 'canceled'"),
            postgresql_where=text("status <> 'canceled'"),
        ),
    )

    transaction_id: Mapped[str]
    started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    trial_end: Mapped[datetime | None] = mapped_column(UTCDateTime())
    paid_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    next_billed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    action: Mapped[str | None]
    effective_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Transaction(Entity, Line, Base):
    __tablename__ = "billing_transactions"

    subscription_id: Mapped[str | None]
    period_start: Mapped[datetime | None] = mapped_column(UTCDateTime())
    period_end: Mapped[datetime | None] = mapped_column(UTCDateTime())
    pass_until: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Adjustment(Entity, Base):
    __tablename__ = "billing_adjustments"

    transaction_id: Mapped[str]
    action: Mapped[str]
    status: Mapped[str]
    amount: Mapped[int]
    currency: Mapped[str]


class BillingEvent(Base):
    __tablename__ = "billing_events"
    __table_args__ = (Index("ix_billing_queue", "environment", "outcome", "available_at"),)

    environment: Mapped[str] = mapped_column(primary_key=True)
    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime())
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    outcome: Mapped[str] = mapped_column(default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    available_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    access_change: Mapped[str | None]
