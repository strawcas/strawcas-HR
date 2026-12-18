from typing import Annotated

from fastapi import APIRouter, Depends, Request

from backend.billing_catalog import UNAVAILABLE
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
