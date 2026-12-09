from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from random import randint

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from backend.config import Settings
from backend.db import Base, UTCDateTime, utcnow
from backend.openrouter import FREE_PER_MINUTE, RateLimited


class QuotaGuard(Base):
    __tablename__ = "ai_quota_guard"

    id: Mapped[int] = mapped_column(primary_key=True)
    retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    failures: Mapped[int] = mapped_column(default=0)


class ModelRequest(Base):
    __tablename__ = "ai_model_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    peer: Mapped[str | None]
    job_id: Mapped[str | None]


def guard(db: Session) -> QuotaGuard:
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert
    db.execute(
        insert(QuotaGuard).values(id=1, failures=0).on_conflict_do_nothing(index_elements=["id"])
    )
    return db.scalars(select(QuotaGuard).where(QuotaGuard.id == 1).with_for_update()).one()


def check_window(db: Session, now: datetime, window: int, limit: int, *conditions) -> None:
    query = (
        select(ModelRequest.requested_at)
        .where(ModelRequest.requested_at > now - timedelta(seconds=window), *conditions)
        .order_by(ModelRequest.requested_at.desc())
        .offset(limit - 1)
        .limit(1)
    )
    oldest = db.scalar(query)
    if oldest:
        raise RateLimited(max(1, int((oldest - now).total_seconds()) + window + 1))


class Quota:
    def __init__(self, factory: sessionmaker[Session], settings: Settings):
        self.factory = factory
        self.settings = settings

    @contextmanager
    def reserve(
        self, *, peer: str | None = None, job_id: str | None = None, free: bool | None = None
    ) -> Iterator[None]:
        now = utcnow()
        with self.factory.begin() as db:
            shared = guard(db)
            if shared.retry_at and shared.retry_at > now:
                raise RateLimited(1 + int((shared.retry_at - now).total_seconds()))
            recovering = shared.failures > 0
            db.execute(
                delete(ModelRequest).where(ModelRequest.requested_at < now - timedelta(days=1))
            )
            settings = self.settings
            minute = settings.openrouter_requests_per_minute
            day = settings.openrouter_requests_per_24_hours
            free_route = settings.uses_free_model() if free is None else free
            if free_route:
                minute = min(minute, FREE_PER_MINUTE)
                day = min(day, settings.openrouter_free_account_daily_limit)
            check_window(db, now, 60, minute)
            check_window(db, now, 86400, day)
            if peer:
                check_window(db, now, 600, 4, ModelRequest.peer == peer)
            if job_id:
                check_window(db, now, 600, 12, ModelRequest.job_id == job_id)
            active = (
                db.scalar(
                    select(func.count())
                    .select_from(ModelRequest)
                    .where(ModelRequest.lease_until > now)
                )
                or 0
            )
            if active >= settings.openrouter_max_concurrent_requests:
                raise RateLimited(2)
            request = ModelRequest(
                requested_at=now,
                lease_until=now + timedelta(seconds=settings.screening_model_timeout_seconds + 15),
                peer=peer,
                job_id=job_id,
            )
            db.add(request)
            db.flush()
            request_id = request.id
        try:
            yield
        except RateLimited as error:
            with self.factory.begin() as db:
                shared = guard(db)
                shared.failures = min(6, shared.failures + 1)
                maximum = 2**shared.failures
                delay = error.retry_after or randint(maximum // 2, maximum)
                retry_at = utcnow() + timedelta(seconds=delay)
                if shared.retry_at is None or retry_at > shared.retry_at:
                    shared.retry_at = retry_at
            raise RateLimited(delay) from None
        else:
            if recovering:
                with self.factory.begin() as db:
                    shared = guard(db)
                    if shared.retry_at is not None and shared.retry_at <= now:
                        shared.failures = 0
                        shared.retry_at = None
        finally:
            with self.factory.begin() as db:
                db.execute(
                    update(ModelRequest)
                    .where(ModelRequest.id == request_id)
                    .values(lease_until=None)
                )
