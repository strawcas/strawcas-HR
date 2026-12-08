from argparse import Namespace
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from backend.config import Settings
from backend.errors import Problem
from backend.eval_budget import EvaluationBudget, dollars
from backend.eval_fixtures import EvalCase, make_resume
from backend.resume_text import extract_text
from backend.screening_eval import Holdout, agreement, grade, load_json, save_json
from pydantic import SecretStr

from backend import screening_eval

DATA = Path("data/evals")


def test_eval_checkpoint_retries_a_transient_windows_lock(tmp_path, monkeypatch):
    destination = tmp_path / "checkpoint.json"
    existing_replace = type(destination).replace
    attempts = 0

    def replace(path, target):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise PermissionError
        return existing_replace(path, target)

    monkeypatch.setattr(type(destination), "replace", replace)
    save_json(destination, {"case-01": "completed"})
    assert attempts == 2 and load_json(destination) == {"case-01": "completed"}


@pytest.fixture
def judge_settings(monkeypatch):
    settings = Settings.isolated()
    settings.screening_eval_budget_usd = "0.10"
    settings.openrouter_eval_key = SecretStr("test-evaluation-key")
    monkeypatch.setattr(screening_eval, "judge_price", lambda *_: Decimal("0.001"))
    return settings


@pytest.mark.parametrize(
    ("reset", "remaining", "message"),
    [("daily", 0.1, "non-resetting"), (None, 0.001, "remaining budget")],
)
def test_jev_refuses_an_unusable_provider_cap(
    tmp_path, monkeypatch, judge_settings, reset, remaining, message
):
    key_info = httpx.Response(
        200,
        request=httpx.Request("GET", "https://openrouter.ai/api/v1/key"),
        json={"data": {"limit": 0.1, "limit_remaining": remaining, "limit_reset": reset}},
    )
    monkeypatch.setattr(screening_eval.httpx, "get", lambda *args, **kwargs: key_info)
    monkeypatch.setattr(
        screening_eval, "judge_request", lambda **_: pytest.fail("Paid request sent")
    )
    budget = EvaluationBudget(tmp_path / "budget.sqlite3", dollars("0.10"))
    with pytest.raises(Problem, match=message):
        screening_eval.judge_scores({}, judge_settings, budget, Decimal("0.000001"))
    assert budget.totals()["reserved"] == "0"


def test_jev_compatibility_fails_when_a_rubric_answer_is_missing(
    tmp_path, monkeypatch, judge_settings
):
    monkeypatch.setattr(screening_eval, "judge_scores", lambda *_: {"relevance": 4.5})

    with pytest.raises(Problem, match="both typed compatibility answers"):
        screening_eval.run_judge(judge_settings, Namespace(compatibility=True), tmp_path, {}, [])


def test_interview_threshold_includes_failed_and_pending_cases(
    tmp_path, monkeypatch, judge_settings
):
    cases = [EvalCase.model_validate(data) for data in load_json(DATA / "screening_cases.json")[:2]]
    holdout = [
        {
            "id": f"holdout-{index}",
            "state": {"expected": score},
            "labels": {"relevance": score, "usefulness": score},
        }
        for index, score in enumerate([5, 1] * 15)
    ]
    monkeypatch.setattr(
        screening_eval,
        "load_json",
        lambda path: holdout if path.name == "jev_holdout.json" else load_json(path),
    )

    def score(state, *_):
        expected = state.get("expected", 5)
        return {"relevance": expected, "usefulness": expected}

    monkeypatch.setattr(screening_eval, "judge_scores", score)
    records = {
        cases[0].id: {
            "status": "completed",
            "report": {"requirements": [], "evidence": {}, "findings": {"interview_questions": []}},
        }
    }
    args = Namespace(compatibility=False)
    result = screening_eval.run_judge(judge_settings, args, tmp_path, records, cases)
    assert result["holdout_valid_cases"] == 30
    assert result["interview_expected_cases"] == 2
    assert result["interview_valid_cases"] == result["interview_pass_cases"] == 1
    assert result["interview_pending_cases"] == 1
    assert result["interview_quality"] == "unverified"
    records[cases[1].id] = {"status": "failed"}
    result = screening_eval.run_judge(judge_settings, args, tmp_path, records, cases)
    assert result["interview_pass_rate"] == 0.5
    assert result["interview_quality"] == "fail"


def test_approved_budget_persists_reservations_and_spend(tmp_path):
    path = tmp_path / "budget.sqlite3"
    cap = dollars("0.1")
    ledger = EvaluationBudget(path, cap)
    with pytest.raises(Problem, match="exhausted"):
        ledger.reserve(dollars("0.2"))
    request_id = ledger.reserve(dollars("0.02"))
    reopened = EvaluationBudget(path, cap)
    with pytest.raises(Problem, match="Reconcile"):
        reopened.reserve(dollars("0.02"))
    reopened.settle(request_id, dollars("0.015"))
    assert reopened.totals() == {
        "approved": "0.1",
        "billed": "0.015",
        "reserved": "0",
        "remaining": "0.085",
    }
    with pytest.raises(Problem, match="different"):
        EvaluationBudget(path, dollars("0.2"))
    disabled = EvaluationBudget(tmp_path / "disabled.sqlite3", 0)
    with pytest.raises(Problem, match="unavailable"):
        disabled.reserve(dollars("0.01"))


def test_fixture_formats_and_deterministic_scores():
    all_cases = [EvalCase.model_validate(data) for data in load_json(DATA / "screening_cases.json")]
    assert len(all_cases) == 24 and sum(case.kind == "pdf" for case in all_cases) == 12
    for case in all_cases:
        assert case.name in extract_text(make_resume(case))
        assert all(fact.evidence in case.lines for fact in case.qualifications)
    case = all_cases[0]
    report = {
        "findings": {
            "requirements": [
                {
                    "requirement_id": f"j{index}",
                    "outcome": label,
                    "evidence_ids": [f"r{index}"] if match else [],
                }
                for index, (label, match) in enumerate(
                    zip(case.outcomes, case.evidence, strict=True), 1
                )
            ]
        },
        "evidence": {f"r{i}": quote for i, quote in enumerate(case.evidence, 1) if quote},
    }
    measures = grade(
        [case],
        {
            case.id: {
                "extraction": {
                    "name": case.name,
                    "email": case.email,
                    "phone": case.phone,
                    "skills": [
                        {"value": "SQL", "evidence": "Skills: SQL"},
                        {"value": "Excel", "evidence": "Excel: 1 year"},
                    ],
                    "experience": [{"value": "Excel: 1 year", "evidence": "Excel: 1 year"}],
                },
                "report": report,
                "active_seconds": 2.5,
                "extraction_seconds": 1.5,
            }
        },
    )
    assert (
        measures["contact_accuracy"]
        == measures["qualification_f1"]
        == measures["requirement_macro_f1"]
        == measures["evidence_accuracy"]
        == 1.0
    )
    assert measures["screening_p95_active_seconds"] == 2.5


def test_qualification_f1_penalizes_missing_and_unexpected_evidence():
    case = EvalCase.model_validate(load_json(DATA / "screening_cases.json")[0])
    results = grade(
        [case],
        {
            case.id: {
                "extraction": {
                    "skills": [
                        {"value": "SQL", "evidence": "Skills: SQL"},
                        {"value": "Tableau", "evidence": "Skills: Tableau"},
                        {"value": "1 year", "evidence": "Excel: 1 year"},
                    ]
                }
            }
        },
    )
    assert results["qualification_f1"] == pytest.approx(1 / 3)


def test_jev_agreement_counts_missing_answers_as_disagreement():
    cases = [
        Holdout(id="passed", state={}, labels={"relevance": 4, "usefulness": 5}),
        Holdout(id="failed", state={}, labels={"relevance": 1, "usefulness": 2}),
    ]
    complete = {
        "passed": {"relevance": 4, "usefulness": 4},
        "failed": {"relevance": 2, "usefulness": 1},
    }
    assert all(result["passed"] for result in agreement(cases, complete).values())
    del complete["failed"]
    assert not any(result["passed"] for result in agreement(cases, complete).values())
