from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import and_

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


def subscription_state(org: Organization, now: datetime) -> SubscriptionState:
    expires = org.subscription_expires_at
    if org.subscription_plan is None or expires is None:
        return SubscriptionState.UNSUBSCRIBED
    if now < expires:
        return SubscriptionState.ACTIVE
    if now < expires + GRACE:
        return SubscriptionState.GRACE
    return SubscriptionState.LOCKED


def permits_recruitment(org: Organization, now: datetime) -> bool:
    return subscription_state(org, now) in (SubscriptionState.ACTIVE, SubscriptionState.GRACE)


def recruiting_organizations(now: datetime):
    return and_(
        Organization.subscription_plan.is_not(None),
        Organization.subscription_expires_at > now - GRACE,
    )
