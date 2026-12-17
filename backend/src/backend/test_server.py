import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import httpx
import uvicorn
from fastapi import Response
from pydantic import SecretStr
from sqlalchemy import select

from backend.api import create_app
from backend.config import NEMOTRON_FREE, Settings
from backend.db import Base, utcnow
from backend.dependencies import Db
from backend.eval_fixtures import EvalCase, make_resume
from backend.offline import (
    OfflineAuth,
    OfflineStorage,
    active_fixture_organization,
    add_staff,
    demo_staff,
    scanned_pdf,
)
from backend.openrouter import OpenRouter
from backend.resumes import MIME
from backend.screening_worker import Worker
from backend.seed import renew_monthly
from backend.staff_models import Organization, Role
from backend.subscriptions import GRACE

SQL = "Skills: SQL"
BROWSER_NAME = "Browser Screening Candidate"
BROWSER_EMAIL = "browser-screening@example.com"


def offline_model(url: str, **kwargs) -> httpx.Response:
    body = kwargs["json"]
    if "response_format" in body:
        autofill = body["response_format"]["json_schema"]["name"] == "Extraction"
        if autofill:
            skill = {"value": "SQL", "evidence": SQL}
        else:
            source = body["messages"][1]["content"]
            line = next(
                int(line.split(":")[0]) for line in source.splitlines() if line.endswith(SQL)
            )
            skill = {"value": "SQL", "line": line}
        fields: dict[str, object] = {
            "skills": [skill],
            "experience": [],
            "education": [],
            "certifications": [],
        }
        if autofill:
            fields.update(name=BROWSER_NAME, email=BROWSER_EMAIL, phone=None)
        message = {"content": json.dumps(fields)}
    else:
        name = body["tool_choice"]["function"]["name"]
        payload: dict[str, object] = {}
        if name == "submit_assessment":
            sources = json.loads(body["messages"][-1]["content"])
            evidence_id = next(
                key for key, quote in sources["resume"]["evidence"].items() if quote == SQL
            )
            citation = {"evidence_ids": [evidence_id]}
            payload = {
                "summary": [citation],
                "experience": [],
                "skills": [citation],
                "education_and_certifications": [],
                "requirements": [
                    {"requirement_id": key, "outcome": "supported", **citation}
                    if requirement == "SQL experience"
                    else {
                        "requirement_id": key,
                        "outcome": "insufficient_evidence",
                        "evidence_ids": [],
                    }
                    for key, requirement in sources["job"]["requirements"].items()
                ],
                "missing_information": [],
                "interview_questions": [],
            }
        message = {
            "tool_calls": [
                {
                    "id": name,
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(payload)},
                }
            ]
        }
    return httpx.Response(
        200,
        json={
            "model": NEMOTRON_FREE,
            "provider": "NVIDIA",
            "choices": [{"message": message}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20, "cost": 0},
        },
        request=httpx.Request("POST", url),
    )


def screening_resume(kind: Literal["pdf", "docx", "scanned"]) -> Response:
    if kind == "scanned":
        return Response(scanned_pdf(), media_type=MIME["pdf"])
    case = EvalCase(
        id="browser-screening",
        kind=kind,
        lines=[BROWSER_NAME, BROWSER_EMAIL, SQL],
        phone=None,
        qualifications=[],
        requirements=[],
        outcomes=[],
        evidence=[],
    )
    return Response(make_resume(case).data, media_type=MIME[kind])


def main() -> None:
    with TemporaryDirectory(prefix="strawcas-browser-") as folder:
        settings = Settings.isolated(Path(folder) / "pilot.sqlite3")
        settings.supabase_url = "http://localhost:5181"
        settings.supabase_publishable_key = "sb_publishable_offline"
        settings.openrouter_key = SecretStr("offline-browser-key")
        router = OpenRouter(settings, offline_model)
        storage = OfflineStorage()
        app = create_app(settings, OfflineAuth(), storage, openrouter=router)
        with app.state.session_factory() as db:
            Base.metadata.create_all(db.get_bind())
            demo_staff(db)
            settings.screening_synthetic_organization_id = db.scalars(
                select(Organization.id).where(Organization.setup_key == "pilot-test")
            ).one()
            intake = active_fixture_organization("Public intake test")
            db.add(intake)
            db.flush()
            intake.management_id = add_staff(db, intake, "intake@example.com", Role.ADMIN).id
            intake_id = intake.id
            db.commit()

        @app.post("/api/test/intake/{state}")
        def change_intake_access(state: Literal["grace", "locked", "renewed"], db: Db) -> None:
            org = db.get_one(Organization, intake_id)
            if state == "renewed":
                renew_monthly(db, org)
            else:
                age = GRACE if state == "locked" else timedelta(days=1)
                org.subscription_expires_at = utcnow() - age
            db.commit()

        worker = Worker(app.state.session_factory, router, storage, app.state.ai_record)
        app.add_api_route("/api/test/screening/process", worker.process_one, methods=["POST"])
        app.add_api_route("/api/test/screening/resume/{kind}", screening_resume)
        uvicorn.run(app, host="127.0.0.1", port=8011, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
