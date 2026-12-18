import json

import httpx
from backend.billing_catalog import EVENTS, PRICES, catalog_for
from backend.config import Settings
from backend.paddle_client import Paddle
from pydantic import SecretStr


def sandbox():
    settings = Settings.isolated()
    settings.paddle_environment = "sandbox"
    settings.paddle_client_token = "test_offline"
    settings.paddle_api_key = SecretStr("pdl_sdbx_apikey_offline")
    settings.paddle_webhook_secret = SecretStr("pdl_ntfset_offline")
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
        "/currencies": [{"code": "USD", "minimum_payment_amount": "50"}],
    }

    def respond(request):
        assert request.url.host == "sandbox-api.paddle.com"
        if request.url.path in data:
            return httpx.Response(200, json={"data": data[request.url.path]})
        assert handler
        return handler(request)

    return Paddle(settings, catalog, httpx.MockTransport(respond)), data
