from pathlib import Path

import pytest
from backend.errors import Problem
from backend.eval_budget import EvaluationBudget, dollars
from backend.eval_fixtures import EvalCase, make_resume
from backend.resume_text import extract_text
from backend.screening_eval import Holdout, agreement, grade, load_json

DATA = Path("data/evals")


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
                    "skills": [{"value": case.skill}],
                },
                "report": report,
                "active_seconds": 2.5,
                "extraction_seconds": 1.5,
            }
        },
    )
    assert (
        measures["contact_accuracy"]
        == measures["requirement_macro_f1"]
        == measures["evidence_accuracy"]
        == 1.0
    )
    assert measures["screening_p95_active_seconds"] == 2.5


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
