from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from backend.billing_catalog import SANDBOX, Offer
from backend.billing_models import Subscription, Transaction
from backend.staff_models import Organization

GRACE = timedelta(days=7)


class Plan(StrEnum):
    MONTHLY = "monthly"
    SIX_MONTHS = "six_months"
    YEARLY = "yearly"


class SubscriptionState(StrEnum):
    UNSUBSCRIBED = "unsubscribed"
    ACTIVE = "active"
    GRACE = "grace"
    LOCKED = "locked"


class Access(BaseModel):
    plan: Offer | None = None
    state: SubscriptionState = SubscriptionState.UNSUBSCRIBED
    expires_at: datetime | None = None
    locked_at: datetime | None = None
    next_transition: datetime | None = None
    reason: str = "Choose a plan to start recruiting."
    trial_eligible: bool = True
    trial_end: datetime | None = None
    pass_until: datetime | None = None
    next_billed_at: datetime | None = None
    scheduled_action: str | None = None
    effective_at: datetime | None = None
    status: str | None = None
    can_subscribe: bool = True
    can_buy_pass: bool = True
    portal: bool = False
    invoice: bool = False

    @property
    def allowed(self) -> bool:
        return self.state in (SubscriptionState.ACTIVE, SubscriptionState.GRACE)


def environment(db: Session) -> str:
    return SANDBOX if db.info.get("billing_environment") == SANDBOX else ""


def access(db: Session, org: Organization, now: datetime) -> Access:
    view = Access()
    terms: list[tuple[datetime, datetime, Offer, str]] = []
    if org.subscription_plan and org.subscription_expires_at:
        end = org.subscription_expires_at
        terms.append((end + GRACE, end, Offer(org.subscription_plan), "Development term expired."))
    env = environment(db)
    if env:
        scope = dict(organization_id=org.id, environment=env)
        purchase = db.scalar(
            select(Transaction)
            .filter_by(**scope, status="completed", offer=Offer.PASS)
            .where(Transaction.occurred_at <= now, Transaction.pass_until.is_not(None))
            .order_by(Transaction.pass_until.desc())
            .limit(1)
        )
        if purchase and purchase.pass_until:
            view.invoice = True
            view.pass_until = purchase.pass_until
            terms.append(
                (purchase.pass_until, purchase.pass_until, Offer.PASS, "Day Pass expired.")
            )
        subs = db.scalars(
            select(Subscription).filter_by(**scope).order_by(Subscription.started_at.desc())
        )
        for sub in subs:
            current = sub.status != "canceled"
            if not view.portal or current:
                view.portal = True
                view.trial_eligible = False
                view.can_subscribe = not current
                view.trial_end = sub.trial_end
                view.next_billed_at = sub.next_billed_at
                view.status = sub.status
                view.scheduled_action = sub.action
                view.effective_at = sub.effective_at
            until = sub.paid_until or sub.trial_end
            if not until or sub.started_at > now:
                continue
            lock = until + GRACE if sub.paid_until else until
            reason = "Renewal overdue." if sub.paid_until else "Trial ended without a paid term."
            if sub.action in ("cancel", "pause"):
                if sub.effective_at is None:
                    continue
                if sub.effective_at <= lock:
                    lock = sub.effective_at
                    reason = (
                        "Subscription canceled."
                        if sub.action == "cancel"
                        else "Subscription paused."
                    )
            terms.append((lock, min(lock, until), Offer(sub.offer), reason))
    if terms:
        lock, end, plan, reason = max(terms, key=lambda term: (term[1] > now, term[0]))
        view.plan, view.expires_at = plan, end
        view.locked_at = max(term[0] for term in terms)
        view.next_transition = min((t for term in terms for t in term[:2] if t > now), default=None)
        view.state = (
            SubscriptionState.ACTIVE
            if now < end
            else SubscriptionState.GRACE
            if now < lock
            else SubscriptionState.LOCKED
        )
        view.reason = "Recruitment is available." if now < end else reason
    view.can_buy_pass = view.can_subscribe and not view.allowed
    return view


def permits_recruitment(db: Session, org: Organization, now: datetime) -> bool:
    return access(db, org, now).allowed


def recruiting_organizations(db: Session, now: datetime):
    fixture = and_(
        Organization.subscription_plan.is_not(None),
        Organization.subscription_expires_at > now - GRACE,
    )
    env = environment(db)
    if not env:
        return fixture
    passes = (
        select(Transaction.id)
        .where(
            Transaction.organization_id == Organization.id,
            Transaction.environment == env,
            Transaction.offer == Offer.PASS,
            Transaction.status == "completed",
            Transaction.occurred_at <= now,
            Transaction.pass_until > now,
        )
        .exists()
    )
    recurring = (
        select(Subscription.id)
        .where(
            Subscription.organization_id == Organization.id,
            Subscription.environment == env,
            Subscription.started_at <= now,
            or_(
                Subscription.paid_until > now - GRACE,
                and_(Subscription.paid_until.is_(None), Subscription.trial_end > now),
            ),
            or_(
                Subscription.action.is_(None),
                Subscription.action.not_in(("cancel", "pause")),
                Subscription.effective_at > now,
            ),
        )
        .exists()
    )
    return or_(fixture, passes, recurring)
