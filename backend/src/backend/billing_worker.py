"""Apply signed events under short database locks and backfill missed notifications."""

import sys
from datetime import timedelta
from time import monotonic, sleep

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.billing_catalog import EVENTS, Catalog, catalog_for
from backend.billing_events import MissingLink, apply_event
from backend.billing_models import BillingEvent
from backend.billing_store import Envelope, receive, timestamp
from backend.config import Settings
from backend.db import engine_for, utcnow
from backend.errors import Problem
from backend.paddle_client import Paddle


def process_one(db: Session, catalog: Catalog) -> bool:
    # The row lock is the claim. A crashed worker releases it on rollback.
    now = utcnow()
    event = db.scalar(
        select(BillingEvent)
        .where(
            BillingEvent.environment == catalog.environment,
            BillingEvent.outcome == "pending",
            BillingEvent.available_at <= now,
        )
        .order_by(BillingEvent.occurred_at, BillingEvent.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if event is None:
        return False
    event.attempts += 1
    try:
        with db.begin_nested():
            event.outcome = apply_event(db, event, catalog)
    except (MissingLink, IntegrityError):
        event.available_at = now + timedelta(seconds=min(300, 2**event.attempts))
        if event.attempts >= 12:
            event.outcome = "missing_link"
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        event.outcome = "conflict"
    return True


def recover(factory: sessionmaker[Session], paddle: Paddle, cursor: str = "") -> str:
    params = {"order_by": "id[ASC]", "event_type": ",".join(sorted(EVENTS))}
    if cursor:
        params["after"] = cursor
    for raw in paddle.pages("/events", **params):
        event = Envelope.model_validate(raw)
        with factory() as db:
            receive(db, paddle.catalog.environment, event)
        cursor = event.event_id
    return cursor


def reconcile(factory: sessionmaker[Session], paddle: Paddle) -> None:
    env = paddle.catalog.environment
    with factory() as db:
        pending = db.execute(
            select(BillingEvent.id, BillingEvent.data, BillingEvent.occurred_at)
            .filter_by(environment=env, outcome="reconcile")
            .limit(20)
        ).all()
    for key, data, occurred in pending:
        current = paddle.request("/subscriptions/" + data["id"])["data"]
        if current["id"] != data["id"] or current["customer_id"] != data["customer_id"]:
            continue
        snapshot = Envelope(
            event_id="snapshot-" + key,
            event_type="subscription.updated",
            occurred_at=max(occurred, timestamp(current["updated_at"])),
            data=current,
        )
        with factory() as db:
            receive(db, env, snapshot)
        with factory.begin() as db:
            db.get_one(BillingEvent, (env, key)).outcome = "reconciled"


def run(factory: sessionmaker[Session], paddle: Paddle) -> None:
    cursor = ""
    next_sync = 0.0
    while True:
        try:
            paddle.verify_configuration()
            if monotonic() >= next_sync:
                next_sync = monotonic() + 120
                try:
                    cursor = recover(factory, paddle, cursor)
                    reconcile(factory, paddle)
                except (Problem, ValueError, KeyError, TypeError):
                    print(
                        "Paddle event synchronization unavailable. Retrying in two minutes.",
                        flush=True,
                    )
            with factory.begin() as db:
                busy = process_one(db, paddle.catalog)
            if not busy:
                sleep(1)
        except Problem:
            print("Paddle configuration unavailable. Retrying.", flush=True)
            sleep(30)
        except SQLAlchemyError:
            print("Billing database unavailable. Retrying.", flush=True)
            sleep(5)


def main() -> None:
    settings = Settings()
    catalog = catalog_for(settings)
    if not catalog or not settings.database_url:
        print("Billing disabled. Waiting for a restart with sandbox settings.", flush=True)
        while True:
            sleep(3600)
    engine = engine_for(settings.database_url)
    paddle = Paddle(settings, catalog)
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--retry":
            with Session(engine) as db:
                event = db.get_one(BillingEvent, (catalog.environment, sys.argv[2]))
                if event.outcome not in ("missing_link", "conflict"):
                    raise ValueError("Only unresolved events can be retried.")
                event.outcome, event.available_at, event.attempts = "pending", utcnow(), 0
                db.commit()
            return
        run(sessionmaker(engine, expire_on_commit=False), paddle)
    finally:
        paddle.http.close()
        engine.dispose()


if __name__ == "__main__":
    main()
