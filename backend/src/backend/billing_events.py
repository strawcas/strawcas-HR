from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.billing_catalog import PAYMENT_UPDATE, Catalog, Offer, Price
from backend.billing_models import (
    Adjustment,
    BillingEvent,
    Customer,
    Purchase,
    Subscription,
    Transaction,
)
from backend.billing_store import timestamp
from backend.db import utcnow
from backend.screening_pause import resume_queue
from backend.staff import organization
from backend.subscriptions import access


class MissingLink(Exception):
    """A prerequisite event or local reservation may still be in flight."""


def require(match: object) -> None:
    if not match:
        raise ValueError("Inconsistent provider record")


def optional_time(value: str | None) -> datetime | None:
    return timestamp(value) if value else None


def apply_event(db: Session, event: BillingEvent, catalog: Catalog) -> str:
    data, env = event.data, event.environment
    require(env == catalog.environment)
    customer_event = event.kind.startswith("customer.")
    customer_id = data["id"] if customer_event else data["customer_id"]
    customer = db.get(Customer, (env, customer_id))
    if not customer:
        raise MissingLink
    org = organization(db, customer.organization_id, lock=True)
    event.organization_id = org.id
    db.refresh(customer)
    if customer_event:
        if event.occurred_at > customer.occurred_at:
            customer.email = data["email"]
            customer.occurred_at = event.occurred_at
        return "processed"
    if event.kind.startswith("adjustment."):
        return adjustment(db, event, org.id)
    price = catalog.price(data["price_id"])
    require(data["product_id"] == catalog.product and data["quantity"] == 1)
    require(data["collection_mode"] == "automatic")
    db.info["billing_environment"] = env
    now = utcnow()
    before = access(db, org, now)
    handler = subscription if event.kind.startswith("subscription.") else transaction
    result = handler(db, event, price, org.id)
    db.flush()
    after = access(db, org, now)
    if before.state != after.state or before.locked_at != after.locked_at:
        event.access_change = f"{before.state} to {after.state}, access ends {after.locked_at}"
    gap = customer.locked_since or before.locked_at
    if not before.allowed and after.allowed and gap and gap < now:
        resume_queue(db, org.id, gap, now)
    if after.allowed:
        customer.locked_since = None
    elif before.allowed:
        customer.locked_since = now
    elif gap:
        customer.locked_since = gap
    return result


def adjustment(db: Session, event: BillingEvent, org: str) -> str:
    d = event.data
    txn = db.get(Transaction, (event.environment, d["transaction_id"]))
    if txn is None:
        raise MissingLink
    require(txn.organization_id == org and txn.currency == d["currency_code"])
    row = db.get(Adjustment, (event.environment, d["id"]))
    if row:
        require(row.transaction_id == txn.id)
        if row.occurred_at >= event.occurred_at:
            return "stale"
    db.merge(
        Adjustment(
            environment=event.environment,
            id=d["id"],
            organization_id=org,
            transaction_id=txn.id,
            action=d["action"],
            status=d["status"],
            currency=txn.currency,
            amount=int(d["amount"]),
            occurred_at=event.occurred_at,
        )
    )
    return "processed" if d["status"] in ("pending_approval", "rejected") else "policy_review"


def purchase_for(db: Session, env: str, txn: str, org: str, data: dict[str, Any]) -> Purchase:
    attempt = db.scalar(select(Purchase).filter_by(environment=env, transaction_id=txn))
    if attempt is None:
        raise MissingLink
    require(
        attempt.organization_id == org
        and attempt.customer_id == data["customer_id"]
        and attempt.price_id == data["price_id"]
        and attempt.product_id == data["product_id"]
    )
    return attempt


def confirm(attempt: Purchase) -> None:
    attempt.outcome = "confirmed"
    attempt.open = False


def subscription(db: Session, event: BillingEvent, price: Price, org: str) -> str:
    d, env = event.data, event.environment
    require(price.offer != Offer.PASS)
    row = db.get(Subscription, (env, d["id"]))
    if not row:
        if event.kind != "subscription.created":
            raise MissingLink
        attempt = purchase_for(db, env, d["transaction_id"], org, d)
        txn = db.get(Transaction, (env, attempt.transaction_id))
        if not txn or txn.status != "completed":
            raise MissingLink
        require(
            txn.subscription_id == d["id"] and txn.currency == d["currency_code"] and attempt.open
        )
        start = timestamp(d["started_at"])
        trial = optional_time(d.get("trial"))
        if price.trial:
            require(trial and start < trial <= start + timedelta(days=1) and txn.amount == 0)
            require(
                not db.scalar(
                    select(Subscription.id).filter_by(environment=env, organization_id=org)
                )
            )
        else:
            require(not trial and txn.amount > 0)
        row = Subscription(
            environment=env,
            id=d["id"],
            organization_id=org,
            transaction_id=txn.id,
            customer_id=txn.customer_id,
            product_id=txn.product_id,
            started_at=start,
            trial_end=trial,
            paid_until=txn.period_end if txn.amount else None,
        )
        if txn.amount and not row.paid_until:
            row.paid_until = timestamp(d["current_billing_period"]["ends_at"])
        db.add(row)
        confirm(attempt)
    else:
        require(row.organization_id == org and row.customer_id == d["customer_id"])
        if row.occurred_at > event.occurred_at or row.status == "canceled":
            return "stale"
        if (
            row.occurred_at == event.occurred_at
            and d["status"] not in ("paused", "canceled")
            and not event.id.startswith("snapshot-")
        ):
            return "reconcile"
    status = d["status"]
    require(status in ("active", "trialing", "past_due", "paused", "canceled"))
    if status == "trialing":
        require(row.trial_end is not None and row.paid_until is None)
    row.status, row.price_id, row.offer = status, d["price_id"], price.offer
    row.amount, row.currency = int(d["unit"]), d["currency_code"]
    row.occurred_at = event.occurred_at
    row.next_billed_at = optional_time(d.get("next_billed_at"))
    change = d.get("scheduled_change") or {}
    row.action = change.get("action")
    row.effective_at = optional_time(change.get("effective_at"))
    if row.action in ("pause", "cancel"):
        require(row.effective_at)
    if status in ("canceled", "paused"):
        row.action = "cancel" if status == "canceled" else "pause"
        row.effective_at = optional_time(d.get(status + "_at")) or event.occurred_at
    return "processed"


def transaction(db: Session, event: BillingEvent, price: Price, org: str) -> str:
    d, env = event.data, event.environment
    row = db.get(Transaction, (env, d["id"]))
    if row:
        require(row.organization_id == org and row.price_id == d["price_id"])
        if row.status == "completed" or row.occurred_at >= event.occurred_at:
            return "stale"
    amount = int(d["amount"])
    subtotal = int(d["subtotal"])
    require(amount == subtotal + int(d["tax"]) and int(d["tax"]) >= 0)
    if d["currency"] == "USD" and amount:
        require(int(price.amount) in (subtotal, amount) and d["unit"] == price.amount)
    require(
        d["currency_code"] == d["currency"]
        and amount == int(d["line_total"])
        and d["line_price"] == d["price_id"]
        and d["line_quantity"] == 1
        and amount >= 0
        and int(d["discount"]) == 0
    )
    completed = event.kind == "transaction.completed"
    require((d["status"] == "completed") == completed)
    sub_id = d.get("subscription_id")
    period = d.get("billing_period") or {}
    start, end = optional_time(period.get("starts_at")), optional_time(period.get("ends_at"))
    pass_until = None
    if d["origin"] in ("subscription_recurring", PAYMENT_UPDATE):
        sub = db.get(Subscription, (env, sub_id)) if sub_id else None
        if not sub:
            raise MissingLink
        require(
            sub.organization_id == org
            and sub.customer_id == d["customer_id"]
            and (sub.price_id == d["price_id"] or event.occurred_at < sub.occurred_at)
            and price.offer != Offer.PASS
            and sub.currency == d["currency"]
        )
        if d["origin"] == PAYMENT_UPDATE:
            require(amount == 0)
        elif completed:
            if not (amount > 0 and start and end and sub.started_at <= start < end):
                raise ValueError
            sub.paid_until = max(sub.paid_until or end, end)
    else:
        attempt = purchase_for(db, env, d["id"], org, d)
        require(attempt.currency == d["currency"] and attempt.quoted_amount in (subtotal, amount))
        require(attempt.open and attempt.id == d["reference"] and d["origin"] == "api")
        if not completed:
            attempt.outcome = "failed"
        elif price.offer == Offer.PASS:
            require(not sub_id and amount > 0)
            pass_until = event.occurred_at + timedelta(days=1)
            confirm(attempt)
        else:
            require(sub_id and (amount == 0) == price.trial)
            attempt.outcome = "pending"
    db.merge(
        Transaction(
            environment=env,
            id=d["id"],
            organization_id=org,
            occurred_at=event.occurred_at,
            subscription_id=sub_id,
            price_id=d["price_id"],
            product_id=d["product_id"],
            customer_id=d["customer_id"],
            amount=amount,
            currency=d["currency"],
            status=d["status"] if completed else event.kind.split(".")[1],
            offer=price.offer,
            period_start=start,
            period_end=end,
            pass_until=pass_until,
        )
    )
    return "processed"
