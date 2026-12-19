from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.billing_catalog import PAYMENT_UPDATE, Offer
from backend.billing_models import Customer, Purchase, Subscription, Transaction
from backend.db import utcnow
from backend.errors import Problem, conflict, missing
from backend.paddle_client import Paddle, Rejected
from backend.staff import lock_admin
from backend.staff_models import Membership
from backend.subscriptions import access, environment

PENDING = "A checkout is already in progress. Return to Subscription and retry the same option."
MISMATCH = "Billing history could not be matched to this organization. Contact support."


def validate_transaction(attempt: Purchase, row: dict[str, Any]) -> None:
    items = row["items"]
    if not (
        row["customer_id"] == attempt.customer_id
        and row["origin"] == "api"
        and (not attempt.transaction_id or attempt.transaction_id == row["id"])
        and row["collection_mode"] == "automatic"
        and (row.get("custom_data") or {}).get("purchase") == attempt.id
        and len(items) == 1
        and items[0]["quantity"] == 1
        and items[0]["price"]["id"] == attempt.price_id
        and items[0]["price"]["product_id"] == attempt.product_id
    ):
        raise conflict(MISMATCH)


def selection(db: Session, actor: Membership, paddle: Paddle, offer: Offer, trial: bool) -> str:
    org = lock_admin(db, actor.organization_id, actor.id)
    view = access(db, org, utcnow())
    if not (view.can_buy_pass if offer == Offer.PASS else view.can_subscribe):
        raise conflict("Review your current access or manage billing before purchasing.")
    if trial != (offer != Offer.PASS and view.trial_eligible):
        raise conflict("Trial eligibility changed. Refresh prices before continuing.")
    return paddle.catalog.ids[offer + ("_trial" if trial else "")]


def customer_for(db: Session, actor: Membership, paddle: Paddle) -> Customer | None:
    return db.scalar(
        select(Customer).filter_by(
            environment=paddle.catalog.environment, organization_id=actor.organization_id
        )
    )


def checkout(
    db: Session,
    actor: Membership,
    email: str,
    paddle: Paddle,
    offer: Offer,
    trial: bool,
    currency: str,
) -> Purchase:
    env = paddle.catalog.environment
    price = selection(db, actor, paddle, offer, trial)
    attempt = db.scalar(
        select(Purchase).filter_by(
            environment=env, organization_id=actor.organization_id, open=True
        )
    )
    customer = customer_for(db, actor, paddle)
    if attempt and not attempt.customer_id and attempt.outcome == "failed":
        db.commit()
        restore_customer(db, actor, email, paddle, attempt)
        return checkout(db, actor, email, paddle, offer, trial, currency)
    if attempt:
        db.commit()
        return resume(db, actor, paddle, attempt, price, trial, currency)
    attempt = Purchase(
        environment=env,
        organization_id=actor.organization_id,
        admin_id=actor.id,
        currency=currency,
        customer_id=customer.id if customer else None,
        offer=offer,
        price_id=price,
        product_id=paddle.catalog.product,
    )
    db.add(attempt)
    db.commit()
    try:
        if currency not in paddle.minimums:
            raise conflict("Refresh prices to check this currency.")
        attempt.quoted_amount = paddle.quote(price, currency)
        db.commit()
        if customer:
            check_history(db, actor, paddle, customer)
        elif paddle.customers(email):
            raise conflict(MISMATCH)
    except Problem:
        attempt.open = False
        attempt.outcome = "failed"
        db.commit()
        raise
    if not customer:
        try:
            created = paddle.new_customer(email, attempt.id)
        except Problem as error:
            attempt.outcome = "failed"
            attempt.open = not isinstance(error, Rejected)
            db.commit()
            raise
        if (
            created["email"].casefold() != email.casefold()
            or created["custom_data"]["purchase"] != attempt.id
        ):
            raise conflict(MISMATCH)
        customer = Customer(
            environment=env,
            organization_id=actor.organization_id,
            id=created["id"],
            email=email,
            occurred_at=utcnow(),
        )
        db.add(customer)
        attempt.customer_id = customer.id
        db.commit()
    try:
        row = paddle.new_transaction(customer.id, price, currency, attempt.id)
    except Rejected:
        attempt.open = False
        attempt.outcome = "failed"
        db.commit()
        raise
    validate_transaction(attempt, row)
    attempt.transaction_id = row["id"]
    db.commit()
    if row["currency_code"] != currency:
        raise conflict("Checkout currency changed. Refresh prices.")
    selection(db, actor, paddle, offer, trial)
    return attempt


def restore_customer(
    db: Session, actor: Membership, email: str, paddle: Paddle, attempt: Purchase
) -> None:
    if attempt.admin_id != actor.id:
        raise conflict(PENDING)
    matches = paddle.customers(email)
    lock_admin(db, actor.organization_id, actor.id)
    db.refresh(attempt)
    if not attempt.open or attempt.customer_id:
        raise conflict(PENDING)
    if matches:
        if (
            len(matches) != 1
            or (matches[0].get("custom_data") or {}).get("purchase") != attempt.id
            or matches[0]["email"].casefold() != email.casefold()
        ):
            raise conflict(MISMATCH)
        db.add(
            Customer(
                environment=attempt.environment,
                organization_id=actor.organization_id,
                id=matches[0]["id"],
                email=email,
                occurred_at=utcnow(),
            )
        )
    attempt.open = False
    db.commit()


def resume(
    db: Session,
    actor: Membership,
    paddle: Paddle,
    attempt: Purchase,
    price: str,
    trial: bool,
    currency: str | None = None,
) -> Purchase:
    if not attempt.customer_id:
        raise conflict(PENDING)
    if attempt.transaction_id:
        row = paddle.transaction(attempt.transaction_id)
    else:
        candidates = [
            t
            for t in paddle.transactions(attempt.customer_id)
            if (t.get("custom_data") or {}).get("purchase") == attempt.id
        ]
        if len(candidates) != 1:
            raise conflict(PENDING)
        row = candidates[0]
    validate_transaction(attempt, row)
    if row["status"] != "canceled":
        if row["currency_code"] != attempt.currency or (
            currency and row["currency_code"] != currency
        ):
            raise conflict("Checkout currency changed. Refresh prices.")
        if (
            price == attempt.price_id
            and paddle.quote(price, row["currency_code"]) != attempt.quoted_amount
        ):
            raise conflict("Checkout amount changed. Refresh prices.")
    lock_admin(db, actor.organization_id, actor.id)
    db.refresh(attempt)
    customer = customer_for(db, actor, paddle)
    if not customer or attempt.customer_id != customer.id:
        raise conflict(MISMATCH)
    if not attempt.open:
        raise conflict("Checkout has finished. Refresh Subscription.")
    attempt.transaction_id = row["id"]
    if row["status"] == "canceled":
        attempt.open = False
        attempt.outcome = "failed"
        db.commit()
        raise conflict("Checkout was canceled. Refresh prices and try again.")
    db.commit()
    if attempt.price_id != price or row["status"] not in ("draft", "ready", "past_due"):
        raise conflict(PENDING)
    if selection(db, actor, paddle, Offer(attempt.offer), trial) != attempt.price_id:
        raise conflict("This price is no longer available. Refresh prices.")
    db.refresh(attempt)
    if not attempt.open:
        raise conflict(PENDING)
    attempt.outcome = "pending"
    db.commit()
    return attempt


def lookup(db: Session, actor: Membership, attempt_id: str) -> Purchase:
    row = db.get(Purchase, attempt_id)
    if (
        not row
        or row.environment != environment(db)
        or row.organization_id != actor.organization_id
    ):
        raise missing()
    return row


def linked(db: Session, actor: Membership, txn: str, paddle: Paddle) -> Purchase:
    attempt = db.scalar(
        select(Purchase).filter_by(
            environment=environment(db),
            transaction_id=txn,
            organization_id=actor.organization_id,
            open=True,
        )
    )
    if not attempt:
        raise missing()
    db.commit()
    try:
        price = paddle.catalog.price(attempt.price_id)
    except ValueError:
        raise conflict(MISMATCH) from None
    return resume(db, actor, paddle, attempt, attempt.price_id, price.trial)


def check_history(db: Session, actor: Membership, paddle: Paddle, customer: Customer) -> None:
    scope = dict(
        environment=customer.environment,
        organization_id=actor.organization_id,
        customer_id=customer.id,
    )
    txns = set(db.scalars(select(Transaction.id).filter_by(**scope)))
    txns.update(t for t in db.scalars(select(Purchase.transaction_id).filter_by(**scope)) if t)
    subs = set(db.scalars(select(Subscription.id).filter_by(**scope)))
    db.commit()
    for records, allowed in (
        (paddle.transactions(customer.id), txns),
        (paddle.subscriptions(customer.id), subs),
    ):
        for row in records:
            if (
                allowed is txns
                and row["id"] not in txns
                and row["customer_id"] == customer.id
                and row.get("subscription_id") in subs
                and row.get("origin") == PAYMENT_UPDATE
                and row.get("details", {}).get("totals", {}).get("grand_total") == "0"
            ):
                continue
            if row["id"] not in allowed or row["customer_id"] != customer.id:
                raise conflict(MISMATCH)
            allowed.remove(row["id"])
        if allowed:
            raise conflict(MISMATCH)


def billing_link(db: Session, actor: Membership, paddle: Paddle, *, invoice: bool) -> str:
    customer = customer_for(db, actor, paddle)
    if not customer:
        raise missing()
    scope = dict(
        organization_id=actor.organization_id,
        environment=customer.environment,
        customer_id=customer.id,
    )
    if invoice:
        txn = db.scalar(
            select(Transaction)
            .filter_by(**scope, status="completed", offer=Offer.PASS)
            .where(Transaction.pass_until.is_not(None))
            .order_by(Transaction.occurred_at.desc())
            .limit(1)
        )
        if not txn:
            raise missing()
        db.commit()
        fresh = paddle.transaction(txn.id)
        if (
            fresh["id"] != txn.id
            or fresh["customer_id"] != customer.id
            or fresh["status"] != "completed"
        ):
            raise conflict(MISMATCH)
        url = paddle.invoice(txn.id)
    else:
        sub = db.scalar(
            select(Subscription)
            .filter_by(**scope)
            .order_by(Subscription.started_at.desc())
            .limit(1)
        )
        if not sub:
            raise missing()
        check_history(db, actor, paddle, customer)
        url = paddle.portal(customer.id, sub.id)
    lock_admin(db, actor.organization_id, actor.id)
    if not url.startswith("https://"):
        raise Problem(503, "Billing link unavailable.")
    return url
