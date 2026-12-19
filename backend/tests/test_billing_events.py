import hmac
import json
from datetime import timedelta
from time import monotonic, time

import httpx
import pytest
from backend.billing_models import BillingEvent, Customer, Purchase, Subscription, Transaction
from backend.billing_worker import process_one, reconcile, recover
from backend.db import utcnow
from billing_helpers import deliver, notification, provider, reserve, sandbox
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session


def test_webhook_raw_signature_receipt_crash_and_replay(pilot, monkeypatch):
    client, _, _ = pilot
    settings = sandbox()
    paddle, _ = provider(settings)
    factory = client.app.state.session_factory
    client.app.state.paddle = paddle
    reserve(factory, paddle.catalog)
    at = utcnow() - timedelta(minutes=5)
    raw = notification(paddle.catalog, at=at)

    secret = settings.paddle_webhook_secret.get_secret_value()

    def send(
        raw,
        key=secret,
        age=0,
        tamper=False,
        missing=False,
    ):
        body = json.dumps(raw, indent=3).encode()
        stamp = int(time()) - age
        digest = hmac.digest(key.encode(), str(stamp).encode() + b":" + body, "sha256").hex()
        return client.post(
            "/api/billing/webhook",
            content=body + (b" " if tamper else b""),
            headers={} if missing else {"Paddle-Signature": f"ts={stamp};h1={digest}"},
        ).status_code

    assert (
        send(raw, missing=True)
        == send(raw, tamper=True)
        == send(raw, key="wrong")
        == send(raw, age=60)
        == 400
    )
    assert send(dict(raw, event_type="other.event")) == 200
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(BillingEvent)) == 0
    with monkeypatch.context() as patch:

        def fail(_):
            raise OperationalError("commit", None, Exception())

        patch.setattr(Session, "commit", fail)
        assert send(raw) == 503
    started = monotonic()
    assert send(raw) == send(dict(raw, notification_id="new")) == 200 and monotonic() - started < 5
    with factory() as db:
        assert "secret-card" not in str(db.get_one(BillingEvent, ("sandbox", "evt_test")).data)
        assert process_one(db, paddle.catalog)
        db.rollback()
    with factory.begin() as db:
        assert process_one(db, paddle.catalog)
        assert not process_one(db, paddle.catalog)
    deliver(factory, paddle.catalog, notification(paddle.catalog, event_id="evt_again"))
    with factory() as db:
        row = db.get_one(Transaction, ("sandbox", "txn_test"))
        assert row.pass_until == at + timedelta(hours=24)
        assert db.get_one(Purchase, "attempt").outcome == "confirmed"
        assert not db.scalar(select(Subscription))


@pytest.mark.parametrize("first", [True, False])
def test_trial_out_of_order_and_stale_after_cancel(pilot, first):
    factory = pilot[0].app.state.session_factory
    paddle, _ = provider(sandbox())
    cat = paddle.catalog
    key = "monthly_trial"
    reserve(factory, cat, key)
    at = utcnow() - timedelta(minutes=1)
    txn = notification(cat, key, at=at)
    start = notification(cat, key, "subscription.created", at, "start")
    for raw in [start, txn] if first else [txn, start]:
        deliver(factory, cat, raw)
    with factory.begin() as db:
        db.get_one(BillingEvent, ("sandbox", "start")).available_at = at
    deliver(factory, cat)
    deliver(
        factory,
        cat,
        notification(cat, key, "subscription.canceled", utcnow(), "end", status="canceled"),
    )
    deliver(factory, cat, notification(cat, key, "subscription.updated", at, "late"))
    with factory() as db:
        sub = db.get_one(Subscription, ("sandbox", "sub_test"))
        assert (
            sub.status == "canceled"
            and sub.paid_until is None
            and sub.trial_end == at + timedelta(days=1)
        )
        assert db.get_one(BillingEvent, ("sandbox", "late")).outcome == "stale"


def test_conflicts_and_reconciliation(pilot):
    factory = pilot[0].app.state.session_factory

    def handler(request):
        assert request.url.path == "/events"
        return httpx.Response(200, json={"data": [notification(cat, event_id="recovered")]})

    paddle, _ = provider(sandbox(), handler)
    cat = paddle.catalog
    reserve(factory, cat)
    for idx, changes in enumerate(
        (
            {"custom_data": {"purchase": "fake"}},
            {"currency_code": "GBP"},
            {"items": []},
            {"customer_id": "other"},
            {"id": "wrong"},
        )
    ):
        raw = notification(cat, event_id=str(idx))
        raw["data"].update(changes)
        deliver(factory, cat, raw)
    with factory() as db:
        assert not db.scalar(select(Transaction))
    low = notification(cat, event_id="underpaid")
    low["data"]["details"]["totals"]["grand_total"] = "1"
    low["data"]["details"]["line_items"][0]["totals"].update(total="1", subtotal="1")
    deliver(factory, cat, low)
    with factory() as db:
        assert db.get_one(BillingEvent, ("sandbox", "underpaid")).outcome == "conflict"
    low["event_id"] = "foreign_currency"
    low["data"]["currency_code"] = "EUR"
    low["data"]["details"]["totals"]["currency_code"] = "EUR"
    deliver(factory, cat, low)
    with factory() as db:
        assert db.get_one(BillingEvent, ("sandbox", "foreign_currency")).outcome == "conflict"
        assert not db.scalar(select(Transaction))
    assert recover(factory, paddle) == "recovered"
    deliver(
        factory,
        cat,
        notification(
            cat,
            kind="customer.updated",
            event_id="contact",
            id="ctm_test",
            email="updated@example.com",
        ),
    )
    for status in ("pending_approval", "approved"):
        deliver(
            factory,
            cat,
            notification(
                cat,
                kind="adjustment.updated",
                event_id=status,
                id="adj",
                transaction_id="txn_test",
                action="refund",
                status=status,
                totals={"total": "100"},
            ),
        )
    with factory() as db:
        assert db.get_one(Transaction, ("sandbox", "txn_test")).pass_until
        assert db.get_one(Customer, ("sandbox", "ctm_test")).email == "updated@example.com"
        assert db.get_one(BillingEvent, ("sandbox", "approved")).outcome == "policy_review"


def test_tie_rechecks_subscription(pilot):
    factory = pilot[0].app.state.session_factory
    at = utcnow()

    def handler(request):
        assert request.url.path == "/subscriptions/sub_test"
        return httpx.Response(200, json={"data": updated["data"]})

    paddle, _ = provider(sandbox(), handler)
    cat = paddle.catalog
    reserve(factory, cat, "monthly")
    deliver(factory, cat, notification(cat, "monthly", at=at))
    deliver(factory, cat, notification(cat, "monthly", "subscription.created", at, "started"))
    updated = notification(
        cat,
        "monthly",
        "subscription.updated",
        at,
        "tie",
        updated_at=at.isoformat(),
        scheduled_change={
            "action": "cancel",
            "effective_at": (at + timedelta(days=30)).isoformat(),
        },
    )
    deliver(factory, cat, updated)
    reconcile(factory, paddle)
    deliver(factory, cat)
    with factory() as db:
        assert db.get_one(Subscription, ("sandbox", "sub_test")).action == "cancel"
