from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool

from backend.billing_catalog import UNAVAILABLE
from backend.billing_store import Envelope, receive
from backend.dependencies import Db
from backend.errors import Problem
from backend.paddle_client import Paddle

router = APIRouter(prefix="/api/billing")


def configured(request: Request) -> Paddle:
    paddle: Paddle | None = request.app.state.paddle
    if paddle is None:
        raise Problem(503, UNAVAILABLE)
    paddle.verify_configuration()
    return paddle


Provider = Annotated[Paddle, Depends(configured)]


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
