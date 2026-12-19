import pytest
from backend.api import create_app
from backend.billing_models import Purchase, Subscription, Transaction
from backend.db import Base
from backend.offline import ADMIN, OfflineAuth, demo_staff
from backend.paddle_client import Rejected
from backend.staff_models import Membership, Organization
from billing_helpers import SandboxAPI, deliver, notification
from fastapi.testclient import TestClient
from pilot_helpers import OUTSIDER, A, R
from sqlalchemy import select

CHECKOUT = "/api/billing/checkout"
PORTAL = "/api/billing/portal"
INVOICE = "/api/billing/invoice"
PASS = {"offer": "day_pass", "trial": False, "currency": "USD"}
TRIAL = dict(PASS, offer="monthly", trial=True)


@pytest.fixture
def shop():
    fake = SandboxAPI()
    app = create_app(fake.settings, OfflineAuth(), paddle=fake.paddle)
    with app.state.session_factory() as db:
        Base.metadata.create_all(db.get_bind())
        demo_staff(db)
        org = db.scalar(select(Organization).filter_by(setup_key="pilot-test"))
        org.subscription_plan = org.subscription_expires_at = None
        db.commit()
    with TestClient(app) as client:
        yield client, fake


def test_checkout_authorization_and_payload(shop, pilot):
    client, fake = shop
    assert pilot[0].post(CHECKOUT, headers=A, json=PASS).status_code == 503
    for path in (CHECKOUT, PORTAL, INVOICE):
        for headers, expected in ((None, 401), (R, 403)):
            assert (
                client.post(
                    path, json=PASS if path == CHECKOUT else {}, headers=headers
                ).status_code
                == expected
            )
        for field in ("organization_id", "customer_id", "price_id", "quantity", "amount"):
            payload = PASS if path == CHECKOUT else {}
            assert client.post(path, headers=A, json={**payload, field: 1}).status_code == 422
    assert client.post(CHECKOUT, headers=A, json=dict(TRIAL, trial=False)).status_code == 409
    client.app.state.auth.pending[ADMIN] = True
    assert client.post(CHECKOUT, headers=A, json=PASS).status_code == 403
    del client.app.state.auth.pending[ADMIN]
    for state, role in (("active", "viewer"), ("suspended", "admin"), ("removed", "admin")):
        with client.app.state.session_factory.begin() as db:
            admin = db.scalar(select(Membership).filter_by(email=ADMIN))
            admin.role, admin.state = role, state
        for path in (CHECKOUT, PORTAL, INVOICE):
            assert (
                client.post(path, headers=A, json=PASS if path == CHECKOUT else {}).status_code
                == 403
            )
    assert not fake.customers


def test_lost_response_decline_pass_trial_and_portal(shop):
    client, fake = shop
    cat = fake.paddle.catalog
    factory = client.app.state.session_factory
    fake.timeout = True

    def pay(body):
        return client.post(CHECKOUT, headers=A, json=body)

    assert pay(PASS).status_code == 503
    fake.timeout = False
    assert pay(TRIAL).status_code == 409
    response = pay(PASS)
    assert response.status_code == 201
    attempt = response.json()
    assert pay(PASS).json() == attempt and len(fake.transactions) == 1
    tid = attempt["transaction_id"]
    assert fake.customers["ctm_0"]["email"] == ADMIN
    path = CHECKOUT + "/" + attempt["attempt_id"]
    assert client.get(path, headers=OUTSIDER).status_code == 404
    assert client.get("/api/billing/link/" + tid, headers=OUTSIDER).status_code == 404
    assert client.get("/api/billing/link/" + tid, headers=A).json() == attempt

    def payment(attempt, key, kind="transaction.completed", status="completed"):
        tid = attempt["transaction_id"]
        fake.transactions[tid]["status"] = status
        deliver(
            factory,
            cat,
            notification(
                cat,
                key,
                kind,
                event_id=tid + kind,
                id=tid,
                customer_id="ctm_0",
                custom_data={"purchase": attempt["attempt_id"]},
                status=status,
            ),
        )

    payment(attempt, "day_pass", "transaction.payment_failed", "ready")
    assert client.get(path, headers=A).json()["outcome"] == "failed"
    assert pay(PASS).json()["transaction_id"] == tid
    assert client.get(path, headers=A).json()["outcome"] == "pending"
    payment(attempt, "day_pass")
    assert client.get(path, headers=A).json()["outcome"] == "confirmed"
    assert pay(PASS).status_code == 409
    assert client.post(PORTAL, headers=A).status_code == 404
    assert client.post(INVOICE, headers=OUTSIDER).status_code == 404
    receipt = client.post(INVOICE, headers=A)
    assert receipt.headers["Cache-Control"] == "no-store" and receipt.json()["url"].endswith(
        "receipt"
    )
    trial = pay(TRIAL).json()
    assert trial["outcome"] == "pending"
    payment(trial, "monthly_trial")
    deliver(
        factory,
        cat,
        notification(
            cat,
            "monthly_trial",
            "subscription.created",
            transaction_id=trial["transaction_id"],
            customer_id="ctm_0",
        ),
    )
    fake.subscriptions["sub_test"] = {"id": "sub_test", "customer_id": "ctm_0"}
    assert pay(TRIAL).status_code == 409
    original = client.post(PORTAL, headers=A).json()["url"]
    update = notification(
        cat,
        "monthly_trial",
        event_id="update",
        id="txn_update",
        customer_id="ctm_0",
        origin="subscription_payment_method_change",
    )
    fake.transactions["txn_update"] = update["data"]
    assert client.post(PORTAL, headers=A).status_code == 200
    deliver(factory, cat, update)
    with factory() as db:
        assert db.get_one(Transaction, ("sandbox", "txn_update")).amount == 0
        assert db.get_one(Subscription, ("sandbox", "sub_test")).paid_until is None
    assert client.post(PORTAL, headers=A).json()["url"] != original
    deliver(
        factory,
        cat,
        notification(
            cat,
            "monthly_trial",
            "subscription.canceled",
            event_id="end",
            status="canceled",
            customer_id="ctm_0",
        ),
    )
    assert pay(TRIAL).status_code == 409
    assert pay(dict(TRIAL, trial=False)).status_code == 201
    with factory() as db:
        assert db.scalar(select(Purchase.price_id).filter_by(open=True)) == cat.ids["monthly"]
    fake.transactions["foreign"] = {"id": "foreign", "customer_id": "ctm_0"}
    assert client.post(PORTAL, headers=A).status_code == 409
    assert fake.sessions == 3


def test_localized_reservation_requires_full_quote(shop):
    client, fake = shop
    factory = client.app.state.session_factory
    attempt = client.post(CHECKOUT, headers=A, json=dict(PASS, currency="EUR")).json()
    for amount in ("1", "89"):
        raw = notification(
            fake.paddle.catalog,
            id=attempt["transaction_id"],
            event_id="eur" + amount,
            customer_id="ctm_0",
            currency_code="EUR",
            custom_data={"purchase": attempt["attempt_id"]},
        )
        details = raw["data"]["details"]
        details["totals"].update(currency_code="EUR", grand_total=amount)
        details["line_items"][0]["totals"].update(subtotal=amount, total=amount)
        deliver(factory, fake.paddle.catalog, raw)
        with factory() as db:
            purchase = db.get_one(Purchase, attempt["attempt_id"])
            assert (purchase.currency, purchase.quoted_amount) == ("EUR", 89)
            assert purchase.outcome == ("pending" if amount == "1" else "confirmed")


def test_unlinked_customer_and_abandonment(shop):
    client, fake = shop
    fake.customers["old"] = {"email": ADMIN, "id": "old"}
    assert client.post(CHECKOUT, headers=A, json=TRIAL).status_code == 409
    assert not fake.transactions
    fake.customers.clear()
    attempt = client.post(CHECKOUT, headers=A, json=TRIAL).json()
    fake.transactions[attempt["transaction_id"]]["status"] = "canceled"
    assert client.post(CHECKOUT, headers=A, json=TRIAL).status_code == 409
    assert client.post(CHECKOUT, headers=A, json=TRIAL).status_code == 201


def test_customer_timeout_and_definitive_rejection(shop, monkeypatch):
    client, fake = shop
    create = fake.paddle.new_customer

    def lost(email, reference):
        create(email, reference)
        from backend.errors import Problem

        raise Problem(503, "timeout")

    with monkeypatch.context() as patch:
        patch.setattr(fake.paddle, "new_customer", lost)
        assert client.post(CHECKOUT, headers=A, json=TRIAL).status_code == 503

    def reject(*args):
        raise Rejected(503, "rejected")

    with monkeypatch.context() as patch:
        patch.setattr(fake.paddle, "new_transaction", reject)
        assert client.post(CHECKOUT, headers=A, json=TRIAL).status_code == 503
    assert client.post(CHECKOUT, headers=A, json=TRIAL).status_code == 201
    assert len(fake.customers) == len(fake.transactions) == 1
    assert client.post(CHECKOUT, headers=A, json=dict(TRIAL, currency="GBP")).status_code == 409


def test_moving_admin_loses_old_links(shop):
    client, _ = shop
    attempt = client.post(CHECKOUT, headers=A, json=PASS).json()
    with client.app.state.session_factory.begin() as db:
        member = db.scalar(select(Membership).filter_by(email=ADMIN))
        org = db.get_one(Organization, member.organization_id)
        org.management_id = None
        db.flush()
        member.organization_id = db.scalar(select(Organization.id).where(Organization.id != org.id))
    assert client.get(CHECKOUT + "/" + attempt["attempt_id"], headers=A).status_code == 404
    assert (
        client.get("/api/billing/link/" + attempt["transaction_id"], headers=A).status_code == 404
    )
    assert client.post(PORTAL, headers=A).status_code == 404
    assert client.post(INVOICE, headers=A).status_code == 404
