from datetime import datetime, timedelta
from time import monotonic, sleep

from langgraph.errors import GraphRecursionError
from screening_agent.workflow import Call, assess
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.ai_quota import Quota
from backend.ai_telemetry import Measurement, Record, recorder
from backend.audit import new_id, record
from backend.config import Settings
from backend.db import engine_for, utcnow
from backend.documents import object_key
from backend.errors import Problem, conflict
from backend.extraction import Qualifications, extract
from backend.extraction_models import ResumeQualifications
from backend.intake_ai import purge_receipts
from backend.openrouter import Completion, OpenRouter, RateLimited
from backend.resume_text import extract_text
from backend.resumes import Resume
from backend.screening import context, input_versions, opted_in, reconcile_one
from backend.screening_evidence import evidence, redact, validate_assessment
from backend.screening_models import ScreeningRun, Status
from backend.storage import Storage, SupabaseStorage


def config(run: ScreeningRun, key: str) -> int:
    return int(run.configuration[key])


def elapsed(start: datetime, end: datetime) -> int:
    return max(0, int((end - start).total_seconds() * 1000))


def finish_attempt(run: ScreeningRun, now: datetime, outcome: str) -> None:
    if run.attempts and "finished_at" not in run.attempts[-1]:
        attempt = run.attempts[-1]
        run.active_ms += elapsed(datetime.fromisoformat(attempt["started_at"]), now)
        run.attempts = [
            *run.attempts[:-1],
            {**attempt, "finished_at": now.isoformat(), "outcome": outcome},
        ]


def end(run: ScreeningRun, now: datetime, status: Status, error: str | None = None) -> None:
    finish_attempt(run, now, status)
    run.status = status
    run.error = error
    run.claim = None
    run.lease_until = None
    run.finished_at = now if status != Status.PENDING else None


def claim_one(db: Session, now: datetime) -> ScreeningRun | None:
    query = (
        select(ScreeningRun)
        .where(
            or_(
                and_(ScreeningRun.status == Status.PENDING, ScreeningRun.available_at <= now),
                and_(ScreeningRun.status == Status.RUNNING, ScreeningRun.lease_until <= now),
            )
        )
        .order_by(ScreeningRun.available_at, ScreeningRun.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    run = db.scalar(query)
    if run is None:
        return None
    if run.status == Status.RUNNING:
        finish_attempt(run, run.lease_until or now, "interrupted")
    if (
        now >= run.created_at + timedelta(seconds=config(run, "elapsed_seconds"))
        or run.active_ms >= config(run, "active_seconds") * 1000
        or len(run.attempts) >= config(run, "attempts")
    ):
        end(run, now, Status.FAILED, "Screening reached its execution deadline or retry limit.")
        record(
            db,
            run.organization_id,
            None,
            "screening.failed",
            "application",
            run.application_id,
            execution_id=run.id,
        )
        return None
    run.status = Status.RUNNING
    run.started_at = run.started_at or now
    run.error = None
    run.claim = new_id()
    run.lease_until = now + timedelta(seconds=config(run, "model_timeout") + 15)
    run.attempts = [*run.attempts, {"started_at": now.isoformat()}]
    return run


class RunModel(OpenRouter):
    def __init__(self, worker: "Worker", run: ScreeningRun):
        super().__init__(worker.router.settings, worker.router.post)
        self.worker = worker
        self.run = run
        self.started = monotonic()

    def remaining(self, row: ScreeningRun) -> float:
        return min(
            config(row, "active_seconds") - row.active_ms / 1000 - (monotonic() - self.started),
            (
                row.created_at + timedelta(seconds=config(row, "elapsed_seconds")) - utcnow()
            ).total_seconds(),
        )

    def complete(
        self,
        model,
        messages,
        *,
        synthetic,
        timeout,
        max_tokens,
        schema=None,
        tools=None,
        tool_choice=None,
    ) -> Completion:
        reserved_input = (
            len(str((messages, schema.model_json_schema() if schema else tools)).encode()) // 3
            + 128
        )
        max_tokens = min(max_tokens, config(self.run, "output_tokens"))
        reserved = reserved_input + max_tokens
        with self.worker.quota.reserve():
            with self.worker.factory.begin() as db:
                row = self.worker.owned(db, self.run)
                self.worker.check_inputs(db, row)
                remaining = self.remaining(row)
                if (
                    remaining <= 0
                    or row.model_calls >= config(row, "model_calls")
                    or reserved_input > config(row, "input_tokens")
                    or row.reserved_tokens + reserved > config(row, "total_tokens")
                ):
                    raise Problem(409, "Screening reached its time or model budget.")
                row.model_calls += 1
                row.reserved_tokens += reserved
                row.lease_until = utcnow() + timedelta(seconds=min(remaining, timeout) + 15)
            started = monotonic()
            try:
                reply = super().complete(
                    model,
                    messages,
                    synthetic=synthetic,
                    timeout=min(timeout, remaining, config(self.run, "model_timeout")),
                    max_tokens=max_tokens,
                    schema=schema,
                    tools=tools,
                    tool_choice=tool_choice,
                )
            except Problem as error:
                if schema is None:
                    self.worker.observe(
                        Measurement(
                            self.run.id,
                            "openrouter.screening",
                            int((monotonic() - started) * 1000),
                            model,
                            status=error.status,
                        )
                    )
                raise
        usage = reply.usage
        with self.worker.factory.begin() as db:
            row = self.worker.owned(db, self.run)
            row.model_used = reply.model
            row.input_tokens = (row.input_tokens or 0) + usage.prompt_tokens
            row.output_tokens = (row.output_tokens or 0) + usage.completion_tokens
            if usage.cost is not None:
                row.cost = (row.cost or 0) + usage.cost
            if usage.prompt_tokens:
                row.reserved_tokens += usage.prompt_tokens + usage.completion_tokens - reserved
        if schema is None:
            self.worker.observe(
                Measurement(
                    self.run.id,
                    "openrouter.screening",
                    int((monotonic() - started) * 1000),
                    reply.model,
                    usage.prompt_tokens,
                    usage.completion_tokens,
                    usage.cost,
                    200,
                    reply.provider,
                )
            )
        return reply

    def check_tool(self, name: str) -> None:
        with self.worker.factory.begin() as db:
            row = self.worker.owned(db, self.run)
            self.worker.check_inputs(db, row)
            if row.tool_calls >= config(row, "tool_calls") or self.remaining(row) <= 0:
                raise Problem(409, "Screening reached its time or tool budget.")
            row.tool_calls += 1
            row.lease_until = utcnow() + timedelta(
                seconds=min(config(row, "model_timeout"), self.remaining(row)) + 15
            )
        self.worker.observe(
            Measurement(
                self.run.id,
                f"screening.tool.{name}"
                if name
                in (
                    "applicant_information",
                    "resume_evidence",
                    "get_job_requirements",
                    "application_history",
                    "submit_assessment",
                    "read_screening_evidence",
                )
                else "screening.tool.unknown",
                0,
            )
        )


class Worker:
    def __init__(
        self, factory: sessionmaker[Session], router: OpenRouter, storage: Storage, observe: Record
    ):
        self.factory = factory
        self.router = router
        self.storage = storage
        self.observe = observe
        self.quota = Quota(factory, router.settings)

    def owned(self, db: Session, run: ScreeningRun) -> ScreeningRun:
        current = db.scalar(select(ScreeningRun).where(ScreeningRun.id == run.id).with_for_update())
        if (
            current is None
            or current.claim != run.claim
            or current.status != Status.RUNNING
            or current.lease_until is None
            or current.lease_until <= utcnow()
        ):
            raise conflict("The screening worker no longer has a valid claim.")
        return current

    def check_inputs(self, db: Session, run: ScreeningRun, *, lock: bool = False):
        applicant, job, document = context(db, run.organization_id, run.application_id, lock=lock)
        if not opted_in(applicant):
            raise conflict("The applicant has not opted into AI screening.")
        if (
            document is None
            or job.id != run.job_id
            or input_versions(applicant, job, document) != run.input_versions
        ):
            raise conflict("Screening inputs changed. Request a new assessment.")
        return applicant, job, document

    def execute(self, run: ScreeningRun) -> dict[str, object]:
        settings = self.router.settings
        if any(
            run.configuration[key] != expected
            for key, expected in (
                ("model", settings.openrouter_screening_model),
                ("extraction_model", settings.openrouter_extraction_model),
                ("provider", settings.openrouter_provider),
            )
        ):
            raise conflict("AI configuration changed. Request a new assessment.")
        synthetic = run.organization_id == settings.screening_synthetic_organization_id
        model = RunModel(self, run)
        with self.factory() as db:
            applicant, job, document = self.check_inputs(db, run)
            key, kind, doc_id = object_key(document), document.kind, document.id
            saved = db.get(ResumeQualifications, doc_id)
        text = extract_text(Resume(kind, self.storage.download(key)))
        if saved is None:
            qualifications = extract(
                model,
                redact(applicant, text),
                Qualifications,
                synthetic=synthetic,
                execution_id=run.id,
                record=self.observe,
            )
            with self.factory.begin() as db:
                row = self.owned(db, run)
                self.check_inputs(db, row, lock=True)
                db.merge(
                    ResumeQualifications(
                        document_id=doc_id, qualifications=qualifications.model_dump()
                    )
                )
        else:
            qualifications = Qualifications.model_validate(saved.qualifications)
        sources, citations, requirements = evidence(applicant, job, text, qualifications)

        def infer(
            messages: list[dict[str, object]], tools: list[dict[str, object]], expected: str
        ) -> list[Call]:
            reply = model.complete(
                settings.openrouter_screening_model,
                messages,
                synthetic=synthetic,
                timeout=config(run, "model_timeout"),
                max_tokens=config(run, "output_tokens"),
                tools=tools,
                tool_choice={"type": "function", "function": {"name": expected}},
            )
            return [
                Call(call.id, call.function.name, call.function.arguments)
                for call in reply.choices[0].message.tool_calls
            ]

        result = assess(sources, infer, model.check_tool, config(run, "model_calls"))
        return validate_assessment(result, citations, requirements)

    def process_one(self) -> bool:
        with self.factory() as db:
            reconciled = reconcile_one(db, self.router.settings)
        with self.factory.begin() as db:
            run = claim_one(db, utcnow())
        if run is None:
            return reconciled
        started = monotonic()
        status, error, defer, output = Status.COMPLETED, None, 0, None
        try:
            output = self.execute(run)
        except RateLimited as limit:
            status, error, defer = (
                Status.PENDING,
                "Waiting for free model capacity.",
                limit.retry_after or 5,
            )
        except Problem as problem:
            status, error = Status.FAILED, problem.detail
            if problem.status == 503 and len(run.attempts) < config(run, "attempts"):
                status, defer = Status.PENDING, 10
        except (GraphRecursionError, ValueError):
            status, error = (
                Status.FAILED,
                "The agent could not produce a valid evidence-based assessment.",
            )
        with self.factory.begin() as db:
            try:
                current = self.owned(db, run)
            except Problem:
                return True
            now = utcnow()
            if status == Status.COMPLETED:
                try:
                    self.check_inputs(db, current, lock=True)
                except Problem as conflict_error:
                    status, error = Status.FAILED, conflict_error.detail
                else:
                    current.assessment = output
            if defer:
                current.available_at = now + timedelta(seconds=defer)
                if current.available_at >= current.created_at + timedelta(
                    seconds=config(current, "elapsed_seconds")
                ):
                    status, error = (
                        Status.FAILED,
                        "Screening exceeded its deadline while waiting for the free model.",
                    )
            end(current, now, status, error)
            if (
                status == Status.PENDING
                and current.model_calls == run.model_calls
                and isinstance(error, str)
                and error.startswith("Waiting for free")
            ):
                current.attempts = current.attempts[:-1]
            if status != Status.PENDING:
                record(
                    db,
                    current.organization_id,
                    None,
                    f"screening.{status}",
                    "application",
                    current.application_id,
                    execution_id=current.id,
                )
        self.observe(
            Measurement(
                run.id,
                "screening.execution",
                int((monotonic() - started) * 1000),
                status=200 if status == Status.COMPLETED else 429 if defer else 503,
            )
        )
        return True


def main() -> None:
    settings = Settings()
    if not settings.database_url:
        raise SystemExit("Set DATABASE_URL before starting the screening worker.")
    router = OpenRouter(settings)
    if settings.openrouter_key.get_secret_value():
        settings.openrouter_free_account_daily_limit = router.daily_limit()
    engine = engine_for(settings.database_url)
    worker = Worker(
        sessionmaker(engine, expire_on_commit=False),
        router,
        SupabaseStorage(settings),
        recorder(settings),
    )
    try:
        last_cleanup = 0.0
        while True:
            try:
                if monotonic() - last_cleanup > 60:
                    with worker.factory.begin() as db:
                        purge_receipts(db)
                    last_cleanup = monotonic()
                if not worker.process_one():
                    sleep(1)
            except SQLAlchemyError:
                print("Screening database unavailable. Retrying.", flush=True)
                sleep(5)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
