"""Offline pilot tests. Run with uv run --no-sync pytest labs/aws."""

import json
import sys
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import fix_screening as fix
import pytest
import screening_dispatch as dispatch
import screening_package as packaging
from backend.application_models import Application, Document
from backend.audit import Audit
from backend.db import Base, utcnow
from backend.extraction_models import ExtractionReceipt
from backend.intake_ai import NOTICE
from backend.screening_models import ScreeningRun, Status
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture
def factory(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(
        engine,
        tables=[
            Application.__table__,
            Document.__table__,
            ScreeningRun.__table__,
            ExtractionReceipt.__table__,
            Audit.__table__,
        ],
    )
    sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setitem(sys.modules, "aws_settings", SimpleNamespace(settings=lambda: None))
    monkeypatch.setattr(dispatch, "database", lambda: sessions)
    monkeypatch.setattr(dispatch, "reconcile_one", lambda *args: False)
    yield sessions
    engine.dispose()


def applicant(key: str, *, consent: bool = True, pending: bool = False) -> Application:
    return Application(
        id=key,
        job_id="job",
        stage_id="stage",
        name="Synthetic",
        phone="000",
        email=f"{key}@example.test",
        source="test",
        ai_screening=consent,
        ai_notice=NOTICE,
        screening_pending=pending,
    )


def add_job(db: Session, key: str, *, consent: bool = True) -> ScreeningRun:
    db.add(applicant(key, consent=consent))
    db.add(Document(job_id="job", application_id=key, kind="pdf", state="current"))
    run = ScreeningRun(
        application_id=key,
        organization_id="org",
        job_id="job",
        request_key=key,
        input_versions={},
        configuration={},
    )
    db.add(run)
    return run


def test_notify_only_committed_work(factory):
    sent = []
    dispatch.watch_commits(factory, sent.append)
    with factory() as db:
        db.add(applicant("rolled-back", pending=True))
        db.flush()
        db.rollback()
        db.add(applicant("manual", consent=False))
        db.commit()
        assert not sent
        db.add(applicant("automatic", pending=True))
        db.flush()
        assert not sent
        db.commit()
        assert sent == ["automatic"]
        run = add_job(db, "requested")
        db.commit()
        run.status = Status.COMPLETED
        db.commit()
        assert sent == ["automatic", "requested"]


def test_delivery_error_preserves_marker(factory):
    def disconnected(_: str) -> None:
        raise TimeoutError()

    dispatch.watch_commits(factory, disconnected)
    with factory.begin() as db:
        db.add(applicant("queued", pending=True))
    with factory.begin() as db:
        assert dispatch.recovery_batch(db) == ["queued"]


CONTEXT = SimpleNamespace(get_remaining_time_in_millis=lambda: 299_000)


def test_idle_cleanup_retry_and_recovery(factory, monkeypatch):
    calls = []

    def invoke(key, run_id):
        calls.append(key)
        return True

    monkeypatch.setattr(dispatch, "invoke", invoke)
    with factory.begin() as db:
        db.add(
            ExtractionReceipt(
                id="expired",
                owner="test",
                digest="digest",
                job_id="job",
                qualifications={},
                expires_at=utcnow() - timedelta(hours=1),
            )
        )
        add_job(db, "later").available_at = utcnow() + timedelta(hours=1)
        add_job(db, "done").status = Status.COMPLETED
        active = add_job(db, "active")
        active.status = Status.RUNNING
        active.lease_until = utcnow() + timedelta(minutes=1)
    assert dispatch.handler({}, CONTEXT)["invocations"] == 0
    with factory.begin() as db:
        assert db.get(ExtractionReceipt, "expired") is None
        add_job(db, "due")
        lost = add_job(db, "lost")
        lost.status = Status.RUNNING
        lost.lease_until = utcnow() - timedelta(seconds=1)
        withdrawn = add_job(db, "withdrawn", consent=False)
    assert dispatch.handler({"action": "check"}, CONTEXT)["invocations"] == 0
    assert dispatch.handler({"application_id": "due"}, CONTEXT)["invocations"] == 1
    assert calls == ["due"]
    calls.clear()
    assert dispatch.handler({}, CONTEXT)["invocations"] == 2
    assert sorted(calls) == ["due", "lost"]
    with factory() as db:
        assert db.get(ScreeningRun, withdrawn.id).status == Status.FAILED


def test_one_failure_does_not_stop_batch(factory, monkeypatch):
    calls = []

    def invoke(key, run_id):
        calls.append(key)
        if key == "first":
            raise TimeoutError()
        return True

    monkeypatch.setattr(dispatch, "invoke", invoke)
    with factory.begin() as db:
        add_job(db, "first").available_at = utcnow() - timedelta(minutes=1)
        add_job(db, "second")
    with pytest.raises(RuntimeError):
        dispatch.handler({}, CONTEXT)
    assert calls == ["first", "second"]


def test_unknown_template_and_packages_blocked(tmp_path):
    with pytest.raises(ValueError):
        packaging.upgrade_template("unrelated")
    path = tmp_path / "pilot.zip"
    with ZipFile(path, "w") as z:
        z.writestr("aws_web.py", "unrecognized")
    with pytest.raises(ValueError, match="Unexpected deployed"):
        packaging.package(path, tmp_path / "web.zip", web=True)


def test_update_preserves_other_parameters():
    stack = {
        "StackId": "pilot",
        "StackStatus": "UPDATE_COMPLETE",
        "Parameters": [
            {"ParameterKey": "WebEnabled", "ParameterValue": "true"},
            {"ParameterKey": "ScheduleState", "ParameterValue": "ENABLED"},
        ],
    }

    def aws(*args):
        if args[1] == "describe-stacks":
            return json.dumps(stack)
        if args[1] == "update-stack":
            assert "--use-previous-template" in args
            assert json.loads(args[args.index("--parameters") + 1]) == [
                {"ParameterKey": "WebEnabled", "UsePreviousValue": True},
                {"ParameterKey": "ScheduleState", "ParameterValue": "DISABLED"},
            ]
            stack["Parameters"][1]["ParameterValue"] = "DISABLED"
        else:
            assert args[1:3] == ("wait", "stack-update-complete")
        return ""

    fix.update(aws, stack, {"ScheduleState": "DISABLED"})


def test_verify_only_probes_upgraded_dispatcher(tmp_path, monkeypatch):
    monkeypatch.setattr(fix, "urlopen", lambda *a, **kw: BytesIO(b'{"status":"ok"}'))
    outputs = {"WebUrl": "https://example.test", "RuntimeId": "agent", "DispatchFunction": "test"}
    params = {"ArtifactBucket": "bucket", "AgentKey": "key", "AgentVersion": "zip"}
    stack = {
        "Outputs": [{"OutputKey": k, "OutputValue": v} for k, v in outputs.items()],
        "Parameters": [{"ParameterKey": k, "ParameterValue": v} for k, v in params.items()],
    }
    endpoint = {"status": "READY", "liveVersion": "1"}
    handler = "aws_dispatch.handler"
    probes = []

    def aws(*args):
        if args[1] == "get-agent-runtime-endpoint":
            return json.dumps(endpoint)
        if args[1] == "get-agent-runtime":
            return json.dumps(
                {"version": "2", "code": {"bucket": "bucket", "prefix": "key", "versionId": "zip"}}
            )
        if args[1] == "get-function-configuration":
            return json.dumps(handler)
        assert args[:2] == ("lambda", "invoke")
        probes.append(json.loads((tmp_path / "check.json").read_bytes()))
        Path(args[-1]).write_text('{"checked": 1, "invocations": 0}')
        return "{}"

    with pytest.raises(RuntimeError, match="endpoint"):
        fix.verify(aws, stack, tmp_path)
    endpoint["liveVersion"] = "2"
    with pytest.raises(RuntimeError, match="dispatcher"):
        fix.verify(aws, stack, tmp_path)
    assert not probes
    handler = "screening_dispatch.handler"
    fix.verify(aws, stack, tmp_path)
    assert probes == [{"action": "check"}]


def test_notebook_order_and_resume(tmp_path, monkeypatch):
    operations = []
    folder = tmp_path / "dist/aws/demo"
    folder.mkdir(parents=True)
    (folder / "release.json").write_text("{}")
    stack = {"Parameters": [{"ParameterKey": "ScheduleState", "ParameterValue": "ENABLED"}]}
    template = fix.ORIGINAL

    def change(aws, stack, changes):
        operations.append(changes["ScheduleState"])
        stack["Parameters"][0]["ParameterValue"] = changes["ScheduleState"]
        return stack

    def install(*args):
        nonlocal template
        operations.append("install")
        template = fix.UPGRADED
        return stack

    monkeypatch.setattr(fix, "inspect_pilot", lambda *args: (stack, template))
    monkeypatch.setattr(fix, "digest", lambda body: body)
    monkeypatch.setattr(fix, "check_schedule", lambda *args: None)
    monkeypatch.setattr(fix, "update", change)
    monkeypatch.setattr(fix, "install", install)
    monkeypatch.setattr(fix, "verify", lambda *args: operations.append("check"))
    for _ in range(2):
        for pause in (True, False):
            fix.fix_screening(tmp_path, deployment="demo", profile="test", pause_only=pause)
    assert operations == ["DISABLED", "install", "check", "ENABLED", "check"]
    notebook = json.loads(
        (Path(__file__).parents[1] / "aws_fix_screening.ipynb").read_text(encoding="utf-8")
    )
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            compile("".join(cell["source"]), cell["id"], "exec")
