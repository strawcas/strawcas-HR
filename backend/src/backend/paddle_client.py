from hmac import compare_digest
from threading import Lock
from time import monotonic, time
from typing import Any

import httpx
from paddle_billing.Notifications.PaddleSignature import PaddleSignature
from paddle_billing.Notifications.Secret import Secret
from paddle_billing.Notifications.Verifier import Verifier

from backend.billing_catalog import EVENTS, PRICES, UNAVAILABLE, Catalog
from backend.config import Settings
from backend.errors import Problem


class Paddle:
    def __init__(
        self, settings: Settings, catalog: Catalog, transport: httpx.BaseTransport | None = None
    ):
        self.catalog = catalog
        self.settings = settings
        self.http = httpx.Client(
            base_url=catalog.host,
            transport=transport,
            timeout=8,
            headers={"Authorization": "Bearer " + settings.paddle_api_key.get_secret_value()},
        )
        self._until = 0.0
        self._retry = 0.0
        self._lock = Lock()
        self.minimums: dict[str, int] = {}

    def verify(self, raw: bytes, signature: str) -> bool:
        try:
            request = httpx.Request(
                "POST",
                self.settings.paddle_sandbox_webhook_url,
                headers={"Paddle-Signature": signature},
                content=raw,
            )
            stamp, _ = PaddleSignature.parse(signature)
            secret = Secret(self.settings.paddle_webhook_secret.get_secret_value())
            return abs(time() - stamp) <= 5 and Verifier().verify(request, secret)
        except (ValueError, TypeError, OverflowError):
            return False

    def request(
        self, path: str, body: dict[str, Any] | None = None, /, **params: str
    ) -> dict[str, Any]:
        try:
            response = self.http.request(
                "POST" if body is not None else "GET", path, json=body, params=params
            )
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            raise Problem(503, UNAVAILABLE) from None

    def pages(self, path: str, **params: str):
        while True:
            page = self.request(path, **params)
            yield from page["data"]
            pagination = page.get("meta", {}).get("pagination", {})
            if not pagination.get("has_more"):
                return
            params["after"] = httpx.URL(pagination["next"]).params["after"]

    def verify_configuration(self) -> None:
        if monotonic() < self._retry or not self._lock.acquire(blocking=False):
            raise Problem(503, UNAVAILABLE)
        try:
            if monotonic() < self._until:
                return
            try:
                self.minimums = self._read_configuration()
            except (KeyError, TypeError, ValueError, AttributeError, Problem):
                self._retry = monotonic() + 15
                raise Problem(503, UNAVAILABLE) from None
            self._until = monotonic() + 300
        finally:
            self._lock.release()

    def _read_configuration(self) -> dict[str, int]:
        settings = self.settings
        link = self.request("/settings/checkout-url")["data"]
        destination = self.request(
            "/notification-settings/" + settings.paddle_sandbox_destination_id
        )["data"]
        if (
            link["default_url"] != settings.paddle_sandbox_checkout_url
            or not destination["active"]
            or destination["destination"] != settings.paddle_sandbox_webhook_url
            or destination["traffic_source"] != "platform"
            or not EVENTS.issubset({event["name"] for event in destination["subscribed_events"]})
            or not any(
                row["token"] == settings.paddle_client_token and row["status"] == "active"
                for row in self.pages("/client-tokens", status="active")
            )
            or not compare_digest(
                destination["endpoint_secret_key"],
                settings.paddle_webhook_secret.get_secret_value(),
            )
        ):
            raise ValueError
        prices = self.request("/prices", id=",".join(self.catalog.ids.values()))["data"]
        by_id = {price["id"]: price for price in prices}
        for key, price_id in self.catalog.ids.items():
            if not PRICES[key].matches(by_id[price_id], self.catalog.product):
                raise ValueError
        return {
            c["code"]: int(c["minimum_payment_amount"]) for c in self.request("/currencies")["data"]
        }
