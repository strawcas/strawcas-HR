import json
from datetime import timedelta

import httpx
from backend.billing_catalog import EVENTS, PRICES, catalog_for
from backend.billing_models import Customer, Purchase
from backend.billing_store import Envelope, receive
from backend.billing_worker import process_one
from backend.config import Settings
from backend.db import utcnow
from backend.paddle_client import Paddle
from backend.staff_models import Organization
from pydantic import SecretStr
from sqlalchemy import select


def sandbox():
    settings = Settings.isolated()
    settings.paddle_environment = "sandbox"
    settings.paddle_client_token = "test_offline"
    settings.paddle_api_key = SecretStr("pdl_sdbx_apikey_offline")
    settings.paddle_webhook_secret = SecretStr("pdl_ntfset_" + "b" * 26 + "_offline")
    settings.paddle_sandbox_product_id = "pro_" + "a" * 26
    settings.paddle_sandbox_destination_id = "ntfset_" + "b" * 26
    settings.paddle_sandbox_checkout_url = "https://sandbox.example.com/checkout"
    settings.paddle_sandbox_webhook_url = "https://api.example.com/api/billing/webhook"
    settings.paddle_sandbox_prices = json.dumps(
        {key: f"pri_{i:026}" for i, key in enumerate(PRICES)}
    )
    return settings


def provider(settings, handler=None):
    catalog = catalog_for(settings)
    assert catalog
    prices = [
        {
            "id": catalog.ids[key],
            "product_id": catalog.product,
            "status": "active",
            "quantity": {"minimum": 1, "maximum": 1},
            "billing_cycle": price.cycle,
            "trial_period": {"interval": "day", "frequency": 1, "requires_payment_method": True}
            if price.trial
            else None,
            "unit_price": {"amount": price.amount, "currency_code": "USD"},
        }
        for key, price in PRICES.items()
    ]
    data = {
        "/client-tokens": [{"token": settings.paddle_client_token, "status": "active"}],
        "/settings/checkout-url": {"default_url": settings.paddle_sandbox_checkout_url},
        "/notification-settings/" + settings.paddle_sandbox_destination_id: {
            "destination": settings.paddle_sandbox_webhook_url,
            "active": True,
            "traffic_source": "platform",
            "subscribed_events": [{"name": name} for name in EVENTS],
            "endpoint_secret_key": settings.paddle_webhook_secret.get_secret_value(),
        },
        "/prices": prices,
        "/currencies": [
            {"code": "USD", "minimum_payment_amount": "50"},
            {"code": "EUR", "minimum_payment_amount": "50"},
        ],
    }

    def respond(request):
        assert request.url.host == "sandbox-api.paddle.com"
        if request.url.path in data:
            return httpx.Response(200, json={"data": data[request.url.path]})
        assert handler
        return handler(request)

    return Paddle(settings, catalog, httpx.MockTransport(respond)), data


def reserve(factory, catalog, key="day_pass", org=None):
    now = utcnow() - timedelta(minutes=5)
    with factory.begin() as db:
        org = org or db.scalar(select(Organization.id).filter_by(setup_key="pilot-test"))
        db.add(
            Customer(
                id="ctm_test",
                environment="sandbox",
                organization_id=org,
                email="admin@example.com",
                occurred_at=now,
            )
        )
        db.add(
            Purchase(
                id="attempt",
                currency="USD",
                quoted_amount=0 if PRICES[key].trial else int(PRICES[key].amount),
                environment="sandbox",
                organization_id=org,
                offer=PRICES[key].offer,
                product_id=catalog.product,
                price_id=catalog.ids[key],
                customer_id="ctm_test",
                transaction_id="txn_test",
                admin_id="admin",
            )
        )
    return org


def notification(
    catalog, key="day_pass", kind="transaction.completed", at=None, event_id="evt_test", **changes
):
    at = at or utcnow()
    price = PRICES[key]
    amount = "0" if price.trial else price.amount
    item = {
        "quantity": 1,
        "price": {
            "id": catalog.ids[key],
            "product_id": catalog.product,
            "unit_price": {"amount": price.amount},
        },
    }
    data = {
        "customer_id": "ctm_test",
        "items": [item],
        "currency_code": "USD",
        "collection_mode": "automatic",
    }
    if kind.startswith("subscription."):
        if price.trial:
            item["trial_dates"] = {"ends_at": (at + timedelta(days=1)).isoformat()}
        data.update(
            id="sub_test",
            transaction_id="txn_test",
            status="trialing" if price.trial else "active",
            started_at=at.isoformat(),
            current_billing_period={"ends_at": (at + timedelta(days=30)).isoformat()},
        )
    else:
        data.update(
            id="txn_test",
            origin="api",
            status="completed",
            custom_data={"purchase": "attempt"},
            subscription_id="sub_test" if price.cycle else None,
            details={
                "totals": {"currency_code": "USD", "grand_total": amount, "discount": "0"},
                "line_items": [
                    {
                        "price_id": catalog.ids[key],
                        "quantity": 1,
                        "totals": {"total": amount, "subtotal": amount, "tax": "0"},
                    }
                ],
            },
            payments=[{"card": "secret-card"}],
        )
    data.update(changes)
    return {"event_type": kind, "event_id": event_id, "occurred_at": at.isoformat(), "data": data}


def deliver(factory, catalog, *events):
    for raw in events:
        with factory() as db:
            receive(db, catalog.environment, Envelope.model_validate(raw))
    with factory.begin() as db:
        while process_one(db, catalog):
            pass


class SandboxAPI:
    def __init__(self):
        self.settings = sandbox()
        self.paddle, _ = provider(self.settings, self.respond)
        self.customers = {}
        self.transactions = {}
        self.subscriptions = {}
        self.timeout = False
        self.sessions = 0

    def respond(self, request):
        path = request.url.path
        body = json.loads(request.content) if request.content else {}

        def ok(data):
            return httpx.Response(200, json={"data": data})

        if path == "/pricing-preview":
            return ok(
                {
                    "currency_code": body["currency_code"],
                    "details": {
                        "line_items": [
                            {
                                "price": {"id": body["items"][0]["price_id"]},
                                "totals": {"total": "89"},
                            }
                        ]
                    },
                }
            )
        if path == "/customers":
            if not body:
                return ok(
                    [
                        row
                        for row in self.customers.values()
                        if row["email"] == request.url.params["email"]
                    ]
                )
            cid = f"ctm_{len(self.customers)}"
            self.customers[cid] = {"id": cid, **body}
            return ok(self.customers[cid])
        if path == "/transactions" and body:
            tid = f"txn_checkout{len(self.transactions)}"
            (item,) = body.pop("items")
            assert item["quantity"] == 1
            self.transactions[tid] = {
                "id": tid,
                "origin": "api",
                "status": "ready",
                **body,
                "items": [
                    {
                        "quantity": 1,
                        "price": {
                            "id": item["price_id"],
                            "product_id": self.paddle.catalog.product,
                        },
                    }
                ],
            }
            if self.timeout:
                raise httpx.ReadTimeout("lost")
            return ok(self.transactions[tid])
        if path in ("/transactions", "/subscriptions"):
            store = self.transactions if path == "/transactions" else self.subscriptions
            return ok(
                [
                    row
                    for row in store.values()
                    if row["customer_id"] == request.url.params["customer_id"]
                ]
            )
        if path.endswith("/invoice"):
            return ok({"url": "https://invoice.example.com/receipt"})
        if path.startswith("/transactions/"):
            return ok(self.transactions[path.split("/")[-1]])
        if path.endswith("/portal-sessions"):
            self.sessions += 1
            assert body["subscription_ids"] == ["sub_test"]
            return ok(
                {"urls": {"general": {"overview": f"https://portal.example.com/{self.sessions}"}}}
            )
        raise AssertionError(path)
