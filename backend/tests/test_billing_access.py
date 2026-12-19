from datetime import UTC, datetime, timedelta

from backend.billing_models import Purchase, Subscription, Transaction
from backend.db import utcnow
from backend.staff_models import Organization, SubscriptionLockout
from backend.subscriptions import GRACE, access, recruiting_organizations
from billing_helpers import deliver, notification, provider, reserve, sandbox
from pilot_helpers import A, R, make_job
from sqlalchemy import select


def decision(db, org, now, state):
    result = access(db, org, now)
    assert result.state == state
    assert (
        bool(
            db.scalar(
                select(Organization.id).where(
                    Organization.id == org.id, recruiting_organizations(db, now)
                )
            )
        )
        == result.allowed
    )
    return result


def test_exact_pass_and_trial_boundaries(pilot):
    client = pilot[0]
    factory = client.app.state.session_factory
    factory.configure(info={"billing_environment": "sandbox"})
    cat = provider(sandbox())[0].catalog
    org_id = reserve(factory, cat)
    start = datetime(2026, 12, 14, 1, 15, tzinfo=UTC)
    end = start + timedelta(days=1)
    before = end - timedelta(microseconds=1)
    with factory.begin() as db:
        org = db.get_one(Organization, org_id)
        org.subscription_plan = org.subscription_expires_at = None
    deliver(factory, cat, notification(cat, at=start))
    with factory.begin() as db:
        org = db.get_one(Organization, org_id)
        assert decision(db, org, start + timedelta(minutes=5), "active").pass_until == end
        assert decision(db, org, before, "active").trial_eligible
        assert decision(db, org, end, "locked").can_buy_pass
        decision(db, org, end + timedelta(days=4), "locked")
        db.add(
            Purchase(
                id="trial",
                currency="USD",
                quoted_amount=0,
                customer_id="ctm_test",
                organization_id=org_id,
                environment="sandbox",
                price_id=cat.ids["monthly_trial"],
                product_id=cat.product,
                offer="monthly",
                transaction_id="txn_trial",
                admin_id="admin",
            )
        )
    trial = start + timedelta(hours=12)
    key = "monthly_trial"
    deliver(
        factory,
        cat,
        notification(
            cat, key, at=trial, event_id="trial", id="txn_trial", custom_data={"purchase": "trial"}
        ),
    )
    deliver(
        factory,
        cat,
        notification(
            cat, key, "subscription.created", trial, "subscription", transaction_id="txn_trial"
        ),
    )
    deadline = trial + timedelta(days=1)
    deliver(
        factory,
        cat,
        notification(cat, key, "subscription.past_due", deadline, "missed", status="past_due"),
    )
    with factory.begin() as db:
        org = db.get_one(Organization, org_id)
        assert not decision(db, org, end, "active").trial_eligible
        decision(db, org, deadline, "locked")
        sub = db.get_one(Subscription, ("sandbox", "sub_test"))
        sub.action, sub.effective_at = "cancel", trial + timedelta(minutes=1)
        decision(db, org, before, "active")
        decision(db, org, end, "locked")
        db.info["billing_environment"] = "live"
        decision(db, org, before, "unsubscribed")


def test_paid_grace_recovery_and_public_link(pilot):
    client = pilot[0]
    factory = client.app.state.session_factory
    factory.configure(info={"billing_environment": "sandbox"})
    cat = provider(sandbox())[0].catalog
    org_id = reserve(factory, cat, "monthly")
    job = make_job(client)
    public = "/api/public/jobs/" + job["public_id"]
    start = utcnow() - timedelta(days=41)
    end = start + timedelta(days=30)
    lock = end + GRACE
    with factory.begin() as db:
        org = db.get_one(Organization, org_id)
        org.subscription_plan = org.subscription_expires_at = None
    deliver(factory, cat, notification(cat, "monthly", at=start))
    deliver(factory, cat, notification(cat, "monthly", "subscription.created", start, "start"))
    for index in range(2):
        deliver(
            factory,
            cat,
            notification(
                cat,
                "monthly",
                "subscription.past_due",
                end + timedelta(days=index),
                "failed" + str(index),
                status="past_due",
            ),
        )
    with factory.begin() as db:
        org = db.get_one(Organization, org_id)
        decision(db, org, end - timedelta(microseconds=1), "active")
        assert decision(db, org, end, "grace").locked_at == lock
        decision(db, org, lock - timedelta(microseconds=1), "grace")
        decision(db, org, lock, "locked")
        sub = db.get_one(Subscription, ("sandbox", "sub_test"))
        sub.action, sub.effective_at = "pause", end
        decision(db, org, end, "locked")
        sub.action, sub.effective_at = None, None
    assert client.get(public).status_code == 404
    for headers in (A, R):
        assert client.get("/api/jobs", headers=headers).status_code == 403
        assert client.get("/api/me", headers=headers).json()["subscription"]["state"] == "locked"
    renewal = notification(
        cat,
        "monthly",
        event_id="paid",
        id="renewal",
        origin="subscription_recurring",
        billing_period={
            "starts_at": end.isoformat(),
            "ends_at": (end + timedelta(days=30)).isoformat(),
        },
    )
    deliver(factory, cat, renewal, renewal)
    assert client.get(public).status_code == 200
    assert client.get("/api/jobs", headers=R).status_code == 200
    with factory() as db:
        assert list(db.scalars(select(SubscriptionLockout.started_at))) == [lock]
        assert db.get_one(Transaction, ("sandbox", "renewal")).amount == 1000


def test_late_expired_pass_cannot_shorten_a_screening_pause(pilot):
    factory = pilot[0].app.state.session_factory
    cat = provider(sandbox())[0].catalog
    org_id = reserve(factory, cat)
    now = utcnow()
    gap = now - timedelta(days=6)
    with factory.begin() as db:
        org = db.get_one(Organization, org_id)
        org.subscription_expires_at = gap - GRACE
    deliver(factory, cat, notification(cat, at=now - timedelta(days=3)))
    with factory.begin() as db:
        db.add(
            Purchase(
                id="again",
                currency="USD",
                quoted_amount=100,
                customer_id="ctm_test",
                organization_id=org_id,
                environment="sandbox",
                price_id=cat.ids["day_pass"],
                product_id=cat.product,
                offer="day_pass",
                transaction_id="txn_next",
                admin_id="admin",
            )
        )
    deliver(
        factory,
        cat,
        notification(
            cat, at=now, id="txn_next", event_id="again", custom_data={"purchase": "again"}
        ),
    )
    with factory() as db:
        assert list(db.scalars(select(SubscriptionLockout.started_at))) == [gap]
