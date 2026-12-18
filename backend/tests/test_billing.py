import pytest
from backend.api import create_app
from backend.billing_catalog import catalog_for
from backend.errors import Problem
from billing_helpers import provider, sandbox
from fastapi.testclient import TestClient
from pydantic import SecretStr


def test_public_configuration_and_fail_closed(pilot):
    client, _, _ = pilot
    url = "/api/billing/config"
    assert client.get(url).json()["enabled"] is False
    for change in (
        {"paddle_environment": "live"},
        {"paddle_api_key": SecretStr("pdl_live_apikey_fake")},
        {"paddle_client_token": "live_wrong"},
        {"paddle_sandbox_prices": "{}"},
        {"paddle_sandbox_checkout_url": "http://localhost/checkout"},
    ):
        assert catalog_for(sandbox().model_copy(update=change)) is None
    settings = sandbox()
    paddle, data = provider(settings)
    with TestClient(create_app(settings, paddle=paddle)) as client:
        result = client.get(url)
        assert result.status_code == 200 and len(result.json()["prices"]) == 7
        assert result.json()["environment"] == "sandbox"
        assert "pdl_" not in result.text and "secret" not in result.text
    for issue in ("mixed", "destination", "paid_trial", "token", "events"):
        paddle, data = provider(settings)
        if issue == "mixed":
            data["/prices"][0]["id"] = "foreign"
        elif issue == "token":
            data["/client-tokens"][0]["status"] = "revoked"
        elif issue == "events":
            data["/notification-settings/" + settings.paddle_sandbox_destination_id][
                "subscribed_events"
            ] = []
        elif issue == "destination":
            data["/notification-settings/" + settings.paddle_sandbox_destination_id][
                "destination"
            ] = "https://live.example.com"
        else:
            data["/prices"][2]["trial_period"]["unit_price"] = {"amount": "10"}
        with pytest.raises(Problem) as error:
            paddle.verify_configuration()
        assert error.value.status == 503 and "pdl_" not in str(error.value)
