from datetime import UTC, datetime
from typing import Any

from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.billing_catalog import EVENTS
from backend.billing_models import BillingEvent


class Envelope(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    event_type: str
    occurred_at: AwareDatetime
    data: dict[str, Any]


def timestamp(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError
    return dt.astimezone(UTC)


def project(event: Envelope) -> dict[str, Any]:
    data = event.data
    keys = (
        "id",
        "status",
        "customer_id",
        "transaction_id",
        "subscription_id",
        "currency_code",
        "origin",
        "collection_mode",
        "started_at",
        "next_billed_at",
        "paused_at",
        "canceled_at",
        "action",
    )
    safe = {k: data[k] for k in keys if k in data}
    if event.event_type.startswith("customer."):
        return {"id": data["id"], "email": data["email"]}
    for field in ("current_billing_period", "billing_period", "scheduled_change"):
        if data.get(field):
            safe[field] = {
                k: v
                for k, v in data[field].items()
                if k in ("action", "effective_at", "starts_at", "ends_at")
            }
    if event.event_type.startswith("adjustment."):
        safe["amount"] = data["totals"]["total"]
        return safe
    items = data.get("items", [])
    if len(items) == 1:
        item = items[0]
        price = item["price"]
        safe.update(
            quantity=item["quantity"],
            price_id=price["id"],
            product_id=price["product_id"],
            unit=price["unit_price"]["amount"],
            trial=(item.get("trial_dates") or {}).get("ends_at"),
        )
    if event.event_type.startswith("transaction."):
        reference = (data.get("custom_data") or {}).get("purchase")
        if isinstance(reference, str) and len(reference) <= 32 and reference.isalnum():
            safe["reference"] = reference
        details = data["details"]
        totals = details["totals"]
        lines = details["line_items"]
        if len(lines) == 1:
            line = lines[0]
            safe.update(
                amount=totals["grand_total"],
                currency=totals["currency_code"],
                line_price=line["price_id"],
                line_quantity=line["quantity"],
                line_total=line["totals"]["total"],
                tax=line["totals"]["tax"],
                subtotal=line["totals"]["subtotal"],
                discount=totals["discount"],
            )
    return safe


def receive(db: Session, env: str, event: Envelope) -> None:
    if event.event_type not in EVENTS or db.get(BillingEvent, (env, event.event_id)):
        return
    try:
        safe = project(event)
    except (KeyError, ValueError, TypeError, AttributeError):
        safe = {}
    db.add(
        BillingEvent(
            environment=env,
            id=event.event_id,
            kind=event.event_type,
            occurred_at=event.occurred_at.astimezone(UTC),
            data=safe,
            outcome="pending" if safe else "malformed",
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.get(BillingEvent, (env, event.event_id)) is None:
            raise
