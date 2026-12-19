import json
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from paddle_billing.Environment import Environment

from backend.config import Settings

SANDBOX = Environment.SANDBOX.value
PAYMENT_UPDATE = "subscription_payment_method_change"
EVENTS = {
    "customer.created",
    "customer.updated",
    "subscription.created",
    "subscription.updated",
    "subscription.trialing",
    "subscription.activated",
    "subscription.past_due",
    "subscription.paused",
    "subscription.resumed",
    "subscription.canceled",
    "transaction.completed",
    "transaction.payment_failed",
    "transaction.past_due",
    "adjustment.created",
    "adjustment.updated",
}
UNAVAILABLE = "Billing is unavailable. The sandbox configuration could not be verified."


class Offer(StrEnum):
    PASS = "day_pass"
    MONTHLY = "monthly"
    SIX = "six_months"
    YEARLY = "yearly"


@dataclass(frozen=True)
class Price:
    offer: Offer
    amount: str
    cycle: dict[str, str | int] | None
    trial: bool

    def matches(self, data: dict[str, Any], product: str) -> bool:
        period = data["trial_period"]
        return (
            data["product_id"] == product
            and data["status"] == "active"
            and data["quantity"] == {"minimum": 1, "maximum": 1}
            and data["billing_cycle"] == self.cycle
            and not data.get("unit_price_overrides")
            and data["unit_price"] == {"amount": self.amount, "currency_code": "USD"}
            and (
                period is None
                if not self.trial
                else bool(period)
                and period["interval"] == "day"
                and period["frequency"] == 1
                and not period.get("unit_price")
                and not period.get("unit_price_overrides")
                and period.get("requires_payment_method") is True
            )
        )


PRICES = {"day_pass": Price(Offer.PASS, "100", None, False)}
for offer, amount, frequency, interval in (
    (Offer.MONTHLY, "1000", 1, "month"),
    (Offer.SIX, "4800", 6, "month"),
    (Offer.YEARLY, "7200", 1, "year"),
):
    for trial in (False, True):
        PRICES[offer + ("_trial" if trial else "")] = Price(
            offer, amount, {"interval": interval, "frequency": frequency}, trial
        )


@dataclass(frozen=True)
class Catalog:
    product: str
    ids: dict[str, str]
    environment: str = SANDBOX
    host: str = Environment.SANDBOX.base_url

    def price(self, price_id: str) -> Price:
        for key, value in self.ids.items():
            if value == price_id:
                return PRICES[key]
        raise ValueError("Unknown price")


def catalog_for(settings: Settings) -> Catalog | None:
    try:
        ids = json.loads(settings.paddle_sandbox_prices)
    except ValueError:
        return None
    if (
        settings.paddle_environment == SANDBOX
        and settings.paddle_client_token.startswith("test_")
        and re.fullmatch(
            r"pdl_sdbx_apikey_[a-zA-Z0-9_-]+", settings.paddle_api_key.get_secret_value()
        )
        and settings.paddle_webhook_secret.get_secret_value().startswith(
            "pdl_" + settings.paddle_sandbox_destination_id + "_"
        )
        and re.fullmatch(r"ntfset_[a-z0-9]{26}", settings.paddle_sandbox_destination_id)
        and re.fullmatch(r"pro_[a-z0-9]{26}", settings.paddle_sandbox_product_id)
        and re.fullmatch(
            r"https://[a-z0-9.-]+\.[a-z]+/checkout", settings.paddle_sandbox_checkout_url
        )
        and re.fullmatch(
            r"https://[a-z0-9.-]+\.[a-z]+/api/billing/webhook", settings.paddle_sandbox_webhook_url
        )
        and isinstance(ids, dict)
        and ids.keys() == PRICES.keys()
        and all(isinstance(i, str) and re.fullmatch(r"pri_[a-z0-9]{26}", i) for i in ids.values())
        and len(set(ids.values())) == len(PRICES)
    ):
        return Catalog(settings.paddle_sandbox_product_id, ids)
    return None
