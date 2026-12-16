import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from math import ceil
from pathlib import Path
from time import monotonic, sleep
from typing import TypedDict

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import inspect, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from backend.ai_quota import Quota
from backend.ai_telemetry import Measurement, discard
from backend.application_models import Application, Source
from backend.applications import Intake, register
from backend.config import Settings
from backend.db import Base, engine_for
from backend.decisions import RUBRIC, DecisionsUsage, JudgeModel, judge_request, resolve_judge_model
from backend.documents import current_document, object_key
from backend.errors import Problem
from backend.eval_budget import EvaluationBudget, dollars
from backend.eval_fixtures import EvalCase, make_resume
from backend.extraction import Extraction, digits, extract, normalized
from backend.extraction_models import ResumeQualifications
from backend.intake_ai import NOTICE, IntakeAI
from backend.job_models import Job, Publication
from backend.jobs import new_job
from backend.maintenance import development_target
from backend.offline import OfflineStorage, active_fixture_organization
from backend.openrouter import ROOT, CreditsUnavailable, OpenRouter, RateLimited
from backend.resume_text import extract_text
from backend.resumes import Resume
from backend.screening_models import ScreeningRun, Status
from backend.screening_worker import Worker
from backend.staff_models import Membership, Organization, Role

DATA = Path("data/evals")
OUTCOMES = ("supported", "documented_gap", "insufficient_evidence")


class HoldoutContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirements: list[str] = Field(min_length=1)
    evidence: list[str]
    questions: list[str] = Field(min_length=1)


class Holdout(BaseModel):
    id: str
    state: HoldoutContext
    labels: dict[str, StrictInt] | None


class AgreementResult(TypedDict):
    agreement: float
    recall: dict[str, float]
    counts: dict[str, int]
    passed: bool


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    for delay in (0.05, 0.1, 0.2, 0.4):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            sleep(delay)
    temporary.replace(path)


def ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def f1(tp: int, fp: int, fn: int) -> float:
    return ratio(2 * tp, 2 * tp + fp + fn)


def p95(values: list[float]) -> float | None:
    return sorted(values)[ceil(len(values) * 0.95) - 1] if values else None


def grade(cases: list[EvalCase], records: dict) -> dict[str, object]:
    contacts = Counter()
    qualifications = Counter()
    classes: dict[str, Counter] = {label: Counter() for label in OUTCOMES}
    evidence = Counter()
    valid = Counter()
    statuses = Counter()
    usage = Counter()
    extraction_usage = Counter()
    first_attempts = Counter()
    extraction_times: list[float] = []
    screening_times: list[float] = []
    queue_times: list[float] = []
    observed = {"extraction": Counter(), "screening": Counter()}
    for case in cases:
        row = records.get(case.id, {})
        extraction = row.get("extraction") or {}
        report = row.get("report") or {}
        statuses[row.get("status", "pending")] += 1
        for task in observed:
            for attempt in row.get(f"{task}_calls", []):
                observed[task]["attempts"] += 1
                if attempt["cost"] is None:
                    observed[task]["cost_unavailable"] += 1
                else:
                    observed[task]["reported_cost_usd"] += attempt["cost"]
        for field in ("input_tokens", "output_tokens", "cost"):
            if row.get(field) is not None:
                usage[field] += row[field]
            value = row.get("extraction_usage", {}).get(field)
            if value is not None:
                extraction_usage[field] += value
        for task in ("extraction", "screening"):
            key = f"{task}_first_attempt_valid"
            if key in row:
                first_attempts[f"{task}_recorded"] += 1
                first_attempts[f"{task}_valid"] += row[key]
        valid["extraction"] += bool(extraction)
        valid["screening"] += bool(report)
        if "extraction_seconds" in row:
            extraction_times.append(row["extraction_seconds"])
        if "active_seconds" in row:
            screening_times.append(row["active_seconds"])
        if row.get("queue_seconds") is not None:
            queue_times.append(row["queue_seconds"])
        for field in ("name", "email", "phone"):
            expected = getattr(case, field)
            actual = extraction.get(field)
            if expected is None:
                contacts["unexpected_missing_value"] += actual is not None
            else:
                contacts["present"] += 1
                compare = digits if field == "phone" else normalized
                contacts["matched"] += bool(actual and compare(actual) == compare(expected))
        expected_facts = {
            (fact.category, normalized(fact.evidence), normalized(value)): index
            for index, fact in enumerate(case.qualifications)
            for value in fact.values
        }
        actual_facts = {
            (category, normalized(fact["evidence"]), normalized(fact["value"]))
            for category in ("skills", "experience", "education", "certifications")
            for fact in extraction.get(category, [])
        }
        matched = {expected_facts[fact] for fact in actual_facts if fact in expected_facts}
        qualifications.update(
            tp=len(matched),
            fp=len(actual_facts - expected_facts.keys()),
            fn=len(case.qualifications) - len(matched),
        )
        requirements = {
            finding["requirement_id"]: finding
            for finding in report.get("findings", {}).get("requirements", [])
        }
        for i, expected in enumerate(case.outcomes, 1):
            finding = requirements.get(f"j{i}", {})
            actual = finding.get("outcome")
            classes[expected]["tp" if actual == expected else "fn"] += 1
            if actual in classes and actual != expected:
                classes[actual]["fp"] += 1
            if expected == "insufficient_evidence" and actual == "documented_gap":
                evidence["false_gaps"] += 1
            for key in finding.get("evidence_ids", []):
                excerpt = report["evidence"].get(key)
                evidence["cited"] += 1
                evidence["resolved"] += excerpt is not None
                evidence["matched"] += excerpt == case.evidence[i - 1] and excerpt is not None
    missing = classes["insufficient_evidence"]
    results: dict[str, object] = {
        "expected_cases": len(cases),
        "case_statuses": dict(statuses),
        "extraction_usage": dict(extraction_usage),
        "screening_usage": dict(usage),
        "chat_billing": {task: dict(counts) for task, counts in observed.items()},
        "valid_results": dict(valid),
        "first_attempt_validity": dict(first_attempts),
        "contacts": dict(contacts),
        "contact_accuracy": ratio(contacts["matched"], contacts["present"]),
        "qualification_f1": f1(qualifications["tp"], qualifications["fp"], qualifications["fn"]),
        "requirement_macro_f1": sum(f1(c["tp"], c["fp"], c["fn"]) for c in classes.values())
        / len(classes),
        "insufficient_evidence_recall": ratio(missing["tp"], missing["tp"] + missing["fn"]),
        "requirement_confusion": {key: dict(count) for key, count in classes.items()},
        "evidence": dict(evidence),
        "evidence_accuracy": ratio(evidence["matched"], evidence["cited"]),
        "extraction_p95_seconds": p95(extraction_times),
        "screening_p95_active_seconds": p95(screening_times),
        "screening_p95_queue_seconds": p95(queue_times),
    }
    complete = statuses[Status.COMPLETED] + statuses[Status.FAILED] == len(cases)
    measured = {
        "contact_accuracy": (
            ratio(contacts["matched"], contacts["present"]) >= 0.95
            and not contacts["unexpected_missing_value"]
        ),
        "qualification_f1": f1(qualifications["tp"], qualifications["fp"], qualifications["fn"])
        >= 0.90,
        "structured_outputs": valid["extraction"] == valid["screening"] == len(cases),
        "requirement_macro_f1": sum(f1(c["tp"], c["fp"], c["fn"]) for c in classes.values())
        / len(classes)
        >= 0.90,
        "insufficient_evidence": ratio(missing["tp"], missing["tp"] + missing["fn"]) >= 0.95
        and not evidence["false_gaps"],
        "requirement_evidence": ratio(evidence["matched"], evidence["cited"]) >= 0.95
        and evidence["resolved"] == evidence["cited"],
        "extraction_latency": bool(
            extraction_times
            and sorted(extraction_times)[ceil(len(extraction_times) * 0.95) - 1] <= 45
        ),
        "screening_latency": bool(
            screening_times
            and sorted(screening_times)[ceil(len(screening_times) * 0.95) - 1] <= 150
        ),
    }
    results["thresholds"] = {
        name: ("pass" if passed else "fail")
        if complete
        or (
            valid["extraction"] == len(cases)
            and name in {"contact_accuracy", "qualification_f1", "extraction_latency"}
        )
        else "unverified"
        for name, passed in measured.items()
    }
    return results


def extract_case(case: EvalCase, worker: Worker, quota: Quota, row: dict) -> Resume:
    resume = make_resume(case)
    text = extract_text(resume)
    if "extraction" not in row:
        started = monotonic()

        def observe(measurement: Measurement) -> None:
            if measurement.activity == "openrouter.extraction":
                record_call(row, "extraction", measurement)

        try:
            with quota.reserve(
                free=worker.router.settings.openrouter_extraction_model.endswith(":free")
            ):
                extracted = extract(worker.router, text, Extraction, synthetic=True, record=observe)
        finally:
            row["extraction_seconds"] = row.get("extraction_seconds", 0) + monotonic() - started
        row["extraction_first_attempt_valid"] = len(row["extraction_calls"]) == 1
        row["extraction"] = extracted.model_dump()
    return resume


def record_call(row: dict, task: str, measurement: Measurement) -> None:
    attempt = {
        "model": measurement.model,
        "provider": measurement.provider,
        "input_tokens": measurement.input_tokens,
        "output_tokens": measurement.output_tokens,
        "cost": measurement.cost,
        "status": measurement.status,
    }
    row.setdefault(f"{task}_calls", []).append(attempt)
    if task == "extraction":
        usage = row.setdefault("extraction_usage", {})
        usage.update(model=measurement.model, provider=measurement.provider)
        for field in ("input_tokens", "output_tokens", "cost"):
            if attempt[field] is not None:
                usage[field] = usage.get(field, 0) + attempt[field]


def eval_case(
    case: EvalCase, worker: Worker, quota: Quota, row: dict, checkpoint: Callable[[], None]
) -> None:
    resume = extract_case(case, worker, quota, row)
    checkpoint()
    with worker.factory() as db:
        application = db.scalar(select(Application).where(Application.email == case.email))
        if application is None:
            staff = db.scalars(select(Membership)).one()
            job = new_job(
                db,
                staff.organization_id,
                dict(
                    creator_id=staff.id,
                    title=case.id,
                    department="Synthetic",
                    location="Local",
                    employment_type="Fixture",
                    description=case.job_description,
                    responsibilities="Assess evidence.",
                    qualifications="\n".join(case.requirements),
                ),
            )
            job.status = Publication.PUBLISHED
            db.commit()
            application = register(
                db,
                worker.storage,
                job,
                Intake(case.name, case.email, case.phone or "01000", "", Source.OTHER),
                resume,
                staff,
                IntakeAI(choice=True, notice=NOTICE),
            )
        assert application is not None
        application_id = application.id
        document = current_document(db, application_id)
        assert document is not None
        assert isinstance(worker.storage, OfflineStorage)
        worker.storage.documents[object_key(document)] = resume.data
        if db.get(ResumeQualifications, document.id) is None:
            db.add(
                ResumeQualifications(
                    document_id=document.id,
                    qualifications={
                        key: value
                        for key, value in row["extraction"].items()
                        if key not in {"name", "email", "phone"}
                    },
                )
            )
            db.commit()

    def observe(measurement: Measurement) -> None:
        if measurement.activity == "openrouter.screening":
            record_call(row, "screening", measurement)

    worker.observe = observe
    try:
        worker.process_one(pause_on_credits=True, application_id=application_id)
    finally:
        worker.observe = discard
    with worker.factory() as db:
        run = db.scalar(select(ScreeningRun).where(ScreeningRun.application_id == application_id))
        if run is None:
            return
        row.update(
            status=run.status,
            error=run.error,
            actual_model=run.model_used,
            input_tokens=run.input_tokens,
            output_tokens=run.output_tokens,
            cost=run.cost,
            active_seconds=run.active_ms / 1000,
            report=run.assessment,
        )
        if run.finished_at is not None:
            row["screening_first_attempt_valid"] = (
                run.status == Status.COMPLETED and len(run.attempts) == 1
            )
            row["queue_seconds"] = max(
                0.0, (run.finished_at - run.created_at).total_seconds() - row["active_seconds"]
            )


def judge_scores(
    state: dict, settings: Settings, budget: EvaluationBudget, model: JudgeModel
) -> dict[str, float]:
    body = json.dumps({"state": state, "questions": RUBRIC}).encode()
    if len(body) > 8000:
        raise Problem(409, "The evaluation case exceeds the paid request size budget.")
    key = settings.openrouter_eval_key.get_secret_value()
    amount = dollars(model.input_price * (len(body) * len(RUBRIC) + 4096))
    key_info = httpx.get(f"{ROOT}/v1/key", headers={"Authorization": f"Bearer {key}"}, timeout=10)
    key_info.raise_for_status()
    info = key_info.json()["data"]
    if (
        info.get("limit") is None
        or dollars(info["limit"]) > budget.cap
        or "limit_reset" not in info
        or info["limit_reset"] is not None
        or info.get("limit_remaining") is None
    ):
        raise Problem(
            409, "The dedicated OpenRouter key needs a verified, non-resetting spending limit."
        )
    remaining = dollars(info["limit_remaining"])
    effective = info.get("effective_budget") or {}
    if effective.get("remaining_usd") is not None:
        remaining = min(remaining, dollars(effective["remaining_usd"]))
    if amount > remaining:
        raise CreditsUnavailable(
            "The next Jev request would exceed the OpenRouter key's remaining budget."
        )
    attempt = budget.reserve(amount)
    billed = False
    usage_received = None
    started = monotonic()

    def account(usage: DecisionsUsage):
        nonlocal billed, usage_received
        usage_received = usage
        if usage.cost is None:
            raise Problem(409, "Reconcile the Jev request in OpenRouter activity before resuming.")
        budget.settle(attempt, dollars(usage.cost))
        billed = True

    try:
        decision = judge_request(model=model.slug, key=key, state=state, on_usage=account)
    except (CreditsUnavailable, RateLimited):
        budget.settle(attempt, 0)
        raise
    except Problem as error:
        if billed and error.status == 503:
            return {}
        raise
    finally:
        budget.measure(
            attempt,
            int((monotonic() - started) * 1000),
            usage_received.input_tokens if usage_received else None,
            usage_received.output_tokens if usage_received else None,
        )
    return decision.scores()


def agreement(holdout: list[Holdout], answers: dict[str, dict]) -> dict[str, AgreementResult]:
    report: dict[str, AgreementResult] = {}
    for dimension in RUBRIC:
        counts = Counter()
        for case in holdout:
            assert case.labels is not None
            expected = "pass" if case.labels[dimension] >= 4 else "fail"
            value = answers.get(case.id, {}).get(dimension)
            actual = "missing" if value is None else "pass" if value >= 4 else "fail"
            counts[f"{expected}_{actual}"] += 1
        accuracy = ratio(counts["pass_pass"] + counts["fail_fail"], len(holdout))
        recalls = {
            label: ratio(
                counts[f"{label}_{label}"],
                sum(counts[f"{label}_{actual}"] for actual in ("pass", "fail", "missing")),
            )
            for label in ("pass", "fail")
        }
        report[dimension] = {
            "agreement": accuracy,
            "recall": recalls,
            "counts": {
                f"{expected}_{actual}": counts[f"{expected}_{actual}"]
                for expected in ("pass", "fail")
                for actual in ("pass", "fail", "missing")
            },
            "passed": accuracy >= 0.90 and min(recalls.values()) >= 0.85,
        }
    return report


def judge_usage(budget: EvaluationBudget) -> dict[str, object]:
    calls = budget.measurements()
    return {
        "budget_usd": budget.totals(),
        "judge_latency_p95_seconds": p95([duration / 1000 for duration, _, _ in calls]),
        "judge_tokens": {
            "input": sum(input_tokens or 0 for _, input_tokens, _ in calls),
            "output": sum(output_tokens or 0 for _, _, output_tokens in calls),
            "unavailable": sum(input_tokens is None for _, input_tokens, _ in calls),
        },
    }


def run_judge(
    settings: Settings, args, folder: Path, records: dict, cases: list[EvalCase]
) -> dict[str, object]:
    cap = dollars(settings.screening_eval_budget_usd)
    key = settings.openrouter_eval_key.get_secret_value()
    if not cap or not key or key == settings.openrouter_key.get_secret_value():
        raise Problem(409, "An explicit Jev budget and dedicated evaluation key are required.")
    model = resolve_judge_model(settings.openrouter_judge_model, key)
    budget = EvaluationBudget(folder / "judge_budget.sqlite3", cap)
    budget.pin_model(model.slug)
    scores_file = folder / "judge_scores.json"
    scores = load_json(scores_file) if scores_file.exists() else {}

    def cached(kind: str, state: dict[str, object]) -> dict[str, float]:
        signature = hashlib.sha256(
            json.dumps(
                {"state": state, "rubric": RUBRIC, "model": model.slug},
                sort_keys=True,
            ).encode()
        ).hexdigest()
        cache_key = f"{kind}:{signature}"
        if cache_key not in scores:
            scores[cache_key] = judge_scores(state, settings, budget, model)
            save_json(scores_file, scores)
        return scores[cache_key]

    if args.compatibility:
        smoke: dict[str, object] = {
            "requirements": ["SQL"],
            "evidence": ["Skills: SQL"],
            "questions": ["How did you use SQL?"],
        }
        smoke_scores = cached("compatibility", smoke)
        if smoke_scores.keys() != RUBRIC.keys():
            raise Problem(409, "Jev did not return both typed compatibility answers.")
        return {
            "judge_model": model.slug,
            "compatibility": smoke_scores,
            **judge_usage(budget),
        }
    holdout = [Holdout.model_validate(row) for row in load_json(DATA / "jev_holdout.json")]
    if (
        len(holdout) < 30
        or len({case.id for case in holdout}) != len(holdout)
        or any(
            case.labels is None
            or case.labels.keys() != RUBRIC.keys()
            or not all(1 <= score <= 5 for score in case.labels.values())
            for case in holdout
        )
    ):
        raise Problem(409, "The Jev holdout is awaiting human rubric labels.")
    contexts = {
        tuple(
            tuple(sorted(normalized(value) for value in group))
            for group in (
                case.state.requirements,
                case.state.evidence,
                case.state.questions,
            )
        )
        for case in holdout
    }
    if len(contexts) != len(holdout):
        raise Problem(
            409,
            "The Jev holdout needs at least 30 distinct human-labeled contexts with no duplicates.",
        )
    for dimension in RUBRIC:
        pass_count = sum(
            case.labels is not None and case.labels[dimension] >= 4 for case in holdout
        )
        if min(pass_count, len(holdout) - pass_count) < 10:
            raise Problem(
                409,
                "The Jev holdout needs at least ten passes and ten failures per rubric dimension.",
            )
    validation_path = folder / "holdout_manifest.json"
    heldout = {"cases": [case.model_dump() for case in holdout], "rubric": RUBRIC}
    if validation_path.exists() and load_json(validation_path) != heldout:
        raise Problem(
            409, "The human-labeled holdout or rubric changed. Start a new evaluation run."
        )
    save_json(validation_path, heldout)
    holdout_answers = {}
    paused = None
    for case in holdout:
        try:
            holdout_answers[case.id] = cached("holdout", case.state.model_dump())
        except (CreditsUnavailable, RateLimited) as error:
            paused = error.detail
            break
    validation = agreement(holdout, holdout_answers)
    holdout_valid = sum(answers.keys() == RUBRIC.keys() for answers in holdout_answers.values())
    report: dict[str, object] = {
        "judge_model": model.slug,
        "holdout": validation,
        "holdout_valid_cases": holdout_valid,
        "holdout_expected_cases": len(holdout),
        "holdout_pending_cases": len(holdout) - len(holdout_answers),
        "holdout_structured_outputs": (
            "unverified" if paused else "pass" if holdout_valid == len(holdout) else "fail"
        ),
        "interview_expected_cases": len(cases),
    }
    if paused:
        report["paused"] = paused
    if holdout_valid != len(holdout) or not all(result["passed"] for result in validation.values()):
        return report | {
            "interview_quality": "unverified",
            "interview_structured_outputs": "unverified",
            **judge_usage(budget),
        }
    accepted = 0
    valid = 0
    scored = 0
    terminal_without_assessment = 0
    for case in cases:
        record = records.get(case.id, {})
        if record.get("status") in (Status.COMPLETED, Status.FAILED) and not record.get("report"):
            terminal_without_assessment += 1
    for case in cases:
        record = records.get(case.id, {})
        assessment = record.get("report")
        if not assessment:
            continue
        state = {
            "requirements": assessment["requirements"],
            "evidence": assessment["evidence"],
            "questions": assessment["findings"]["interview_questions"],
        }
        try:
            answers = cached(case.id, state)
        except (CreditsUnavailable, RateLimited) as error:
            report["paused"] = error.detail
            break
        scored += 1
        if answers.keys() == RUBRIC.keys():
            valid += 1
            accepted += all(value >= 4 for value in answers.values())
    pass_rate = ratio(accepted, len(cases))
    pending = len(cases) - scored - terminal_without_assessment
    return report | {
        "interview_pass_cases": accepted,
        "interview_valid_cases": valid,
        "interview_pending_cases": pending,
        "interview_pass_rate": pass_rate,
        "interview_structured_outputs": (
            "unverified" if pending else "pass" if valid == len(cases) else "fail"
        ),
        "interview_quality": "unverified" if pending else ("pass" if pass_rate >= 0.90 else "fail"),
        **judge_usage(budget),
    }


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--judge", action="store_true")
    parser.add_argument("--compatibility", action="store_true")
    parser.add_argument("--extraction-only", action="store_true")
    parser.add_argument(
        "--case-limit", type=int, help="Run a bounded number of cases in this invocation."
    )
    parser.add_argument(
        "--run-id",
        default=None,
        type=lambda value: (
            value
            if value.isascii() and value.replace("-", "").isalnum()
            else parser.error("Use letters, digits, or hyphens for the run ID.")
        ),
    )
    args = parser.parse_args()
    if args.extraction_only and args.judge:
        parser.error("Extraction-only evaluation uses deterministic metrics without Jev.")
    if args.case_limit is not None and args.case_limit < 1:
        parser.error("The case limit must be positive.")
    cases = [EvalCase.model_validate(case) for case in load_json(DATA / "screening_cases.json")]
    if not args.live:
        print(json.dumps({"cases": len(cases), "live": False}, indent=2))
        return
    settings = Settings()
    manifest = {
        "extraction": settings.openrouter_extraction_model,
        "screening": settings.openrouter_screening_model,
        "judge": settings.openrouter_judge_model,
        "extraction_provider": settings.provider_for(extraction=True),
        "screening_provider": settings.provider_for(extraction=False),
        "cases": hashlib.sha256((DATA / "screening_cases.json").read_bytes()).hexdigest(),
    }
    signature = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:12]
    folder = Path(".screening-eval") / (args.run_id or signature)
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "run_guard.sqlite3", timeout=0)) as lock, lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            raise Problem(409, "This evaluation run is already active.") from None
        evaluate(settings, args, folder, manifest, cases)


def prepare_evaluation_database(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    # Older evaluation checkpoints keep their own SQLite file.
    columns = {
        "organizations": {
            "management_id": "VARCHAR(32)",
            "subscription_plan": "VARCHAR(12)",
            "subscription_expires_at": "DATETIME",
        },
        "jobs": {"creator_id": "VARCHAR(32)"},
        "screening_runs": {"queued_at": "DATETIME", "paused_us": "BIGINT NOT NULL DEFAULT 0"},
    }
    with engine.begin() as db:
        for table, additions in columns.items():
            existing = {column["name"] for column in inspect(db).get_columns(table)}
            for name, definition in additions.items():
                if name not in existing:
                    db.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def evaluate(settings: Settings, args, folder: Path, manifest: dict, cases: list[EvalCase]) -> None:
    manifest_path = folder / "manifest.json"
    if manifest_path.exists() and load_json(manifest_path) != manifest:
        raise Problem(
            409, "Evaluation fixtures or model settings changed. Start a new evaluation run."
        )
    save_json(manifest_path, manifest)
    path = folder / "results.json"
    records = load_json(path) if path.exists() else {}
    if args.judge and args.compatibility:
        print(json.dumps(run_judge(settings, args, folder, records, cases), indent=2))
        return
    router = OpenRouter.for_evaluation(settings)
    router.headers()
    if settings.uses_free_model():
        settings.openrouter_free_account_daily_limit = router.daily_limit()
    engine = engine_for(Settings.isolated((folder / "screening.sqlite3").resolve()).database_url)
    prepare_evaluation_database(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as db:
        org = db.scalar(select(Organization))
        fixture = active_fixture_organization("Synthetic screening evaluation")
        if org is None:
            org = fixture
            db.add(org)
            db.flush()
            db.add(
                Membership(
                    organization_id=org.id,
                    email="eval@example.com",
                    role=Role.RECRUITER,
                    state="active",
                )
            )
        else:
            org.subscription_plan = fixture.subscription_plan
            org.subscription_expires_at = fixture.subscription_expires_at
            staff = db.scalars(select(Membership).where(Membership.organization_id == org.id)).one()
            db.execute(
                update(Job)
                .where(Job.organization_id == org.id, Job.creator_id.is_(None))
                .values(creator_id=staff.id)
            )
        settings.screening_synthetic_organization_id = org.id
    worker = Worker(factory, router, OfflineStorage(), discard)
    quota_engine: Engine | None = None
    if settings.database_url:
        try:
            target = development_target(settings)
        except ValueError:
            target = None
        if target is not None:
            quota_engine = engine_for(settings.database_url)
            if inspect(quota_engine).has_table("ai_model_requests"):
                worker.quota = Quota(sessionmaker(quota_engine, expire_on_commit=False), settings)
            else:
                quota_engine.dispose()
                quota_engine = None
    assert isinstance(worker.storage, OfflineStorage)
    by_email = {case.email: case for case in cases}
    with factory() as db:
        for applicant in db.scalars(select(Application)):
            document = current_document(db, applicant.id)
            if document and applicant.email in by_email:
                worker.storage.documents[object_key(document)] = make_resume(
                    by_email[applicant.email]
                ).data
    try:
        attempted = 0
        blocked = None

        def checkpoint() -> None:
            save_json(path, records)

        for case in cases:
            row = records.setdefault(case.id, {})
            if row.get("status") in (Status.COMPLETED, Status.FAILED):
                continue
            if args.extraction_only and "extraction" in row:
                continue
            if args.case_limit is not None and attempted >= args.case_limit:
                break
            attempted += 1
            try:
                if args.extraction_only:
                    extract_case(case, worker, worker.quota, row)
                    row["status"] = "extracted"
                else:
                    eval_case(case, worker, worker.quota, row, checkpoint)
            except (RateLimited, CreditsUnavailable) as error:
                row.update(status=Status.PENDING)
                blocked = error.detail
                break
            except Problem as error:
                row.update(status=Status.FAILED, error=error.detail)
            finally:
                checkpoint()
            if row.get("status") in (None, Status.PENDING, Status.RUNNING):
                blocked = row.get("error") or "Screening will resume from the saved execution."
                break
        report = grade(cases, records)
        report["quota_scope"] = (
            "shared development database" if quota_engine else "isolated evaluation database"
        )
        if blocked:
            report["paused"] = blocked
        if args.judge:
            pending = sum(
                records.get(case.id, {}).get("status") not in (Status.COMPLETED, Status.FAILED)
                for case in cases
            )
            try:
                report["judge"] = (
                    {"interview_quality": "unverified", "interview_pending_cases": pending}
                    if pending
                    else run_judge(settings, args, folder, records, cases)
                )
            except Problem as error:
                report["judge"] = {
                    "interview_quality": "unverified",
                    "blocked": error.detail,
                }
                save_json(folder / "report.json", report)
                print(json.dumps(report, indent=2))
                raise
        save_json(folder / "report.json", report)
        print(json.dumps(report, indent=2))
    finally:
        engine.dispose()
        if quota_engine:
            quota_engine.dispose()


def main() -> None:
    try:
        run()
    except (Problem, httpx.HTTPError, ValueError, OSError) as error:
        raise SystemExit(
            error.detail
            if isinstance(error, Problem)
            else "Screening evaluation could not complete. Review configuration and provider availability."
        ) from None


if __name__ == "__main__":
    main()
