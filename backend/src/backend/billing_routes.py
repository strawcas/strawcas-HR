from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from backend import billing
from backend.billing_catalog import UNAVAILABLE, Offer
from backend.billing_models import Purchase
from backend.billing_store import Envelope, receive
from backend.dependencies import Admin, Db, Verified
from backend.errors import Problem
from backend.paddle_client import Paddle

router = APIRouter(prefix="/api/billing")


def configured(request: Request) -> Paddle:
    paddle: Paddle | None = request.app.state.paddle
    if paddle is None:
        raise Problem(503, UNAVAILABLE)
    paddle.verify_configuration()
    return paddle


@router.post("/webhook")
async def webhook(request: Request, db: Db):
    paddle: Paddle | None = request.app.state.paddle
    if paddle is None:
        raise Problem(503, UNAVAILABLE)
    raw = await request.body()
    if not paddle.verify(raw, request.headers.get("Paddle-Signature", "")):
        raise Problem(400, "Invalid notification signature.")
    try:
        event = Envelope.model_validate_json(raw)
        await run_in_threadpool(receive, db, paddle.catalog.environment, event)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Problem(400, "Invalid notification.") from None
    return {"received": True}


@router.get("/config")
def configuration(request: Request):
    try:
        paddle = configured(request)
    except Problem:
        return {"enabled": False, "reason": UNAVAILABLE}
    return {
        "enabled": True,
        "environment": paddle.catalog.environment,
        "token": paddle.settings.paddle_client_token,
        "prices": paddle.catalog.ids,
        "minimums": paddle.minimums,
    }


class EmptyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Choice(EmptyRequest):
    offer: Offer
    trial: StrictBool
    currency: str = Field(pattern="^[A-Z]{3}$")


def result(row: Purchase) -> dict[str, str | None]:
    return {"attempt_id": row.id, "transaction_id": row.transaction_id, "outcome": row.outcome}


@router.post("/checkout", status_code=201)
def checkout(choice: Choice, db: Db, actor: Admin, identity: Verified, request: Request):
    return result(
        billing.checkout(
            db,
            actor,
            identity.email,
            configured(request),
            choice.offer,
            choice.trial,
            choice.currency,
        )
    )


@router.get("/checkout/{attempt_id}")
def status(attempt_id: str, db: Db, actor: Admin):
    return result(billing.lookup(db, actor, attempt_id))


@router.get("/link/{transaction_id}")
def payment_link(transaction_id: str, db: Db, actor: Admin, request: Request):
    return result(billing.linked(db, actor, transaction_id, configured(request)))


@router.post("/portal")
def portal(
    db: Db, actor: Admin, request: Request, response: Response, body: EmptyRequest | None = None
):
    response.headers["Cache-Control"] = "no-store"
    return {"url": billing.billing_link(db, actor, configured(request), invoice=False)}


@router.post("/invoice")
def invoice(
    db: Db, actor: Admin, request: Request, response: Response, body: EmptyRequest | None = None
):
    response.headers["Cache-Control"] = "no-store"
    return {"url": billing.billing_link(db, actor, configured(request), invoice=True)}
