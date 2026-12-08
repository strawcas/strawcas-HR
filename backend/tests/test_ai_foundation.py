from io import BytesIO

import httpx
import pytest
from backend.ai_quota import Quota
from backend.ai_telemetry import Measurement, recorder
from backend.config import NEMOTRON_FREE, Settings
from backend.db import Base, engine_for
from backend.decisions import judge_request
from backend.errors import Problem
from backend.extraction import Extraction, Fact, Qualifications, extract, validate_sources
from backend.openrouter import OpenRouter, RateLimited, retry_delay
from backend.resume_text import extract_text
from backend.resumes import Resume, validate_resume
from docx import Document
from pydantic import SecretStr
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy.orm import sessionmaker

FIELDS = {
    "name": "Casey Example",
    "email": "casey@example.com",
    "phone": "+1 202 555 0147",
    "skills": [{"value": "SQL", "evidence": "Skills: SQL"}],
    "experience": [],
    "education": [],
    "certifications": [],
}


def response(body: dict[str, object], status: int = 200, **headers: str) -> httpx.Response:
    return httpx.Response(
        status, json=body, headers=headers, request=httpx.Request("POST", "https://example.test")
    )


def test_resume_parsing():
    document = Document()
    document.add_paragraph("Experience with SQL")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "Data modeling"
    data = BytesIO()
    document.save(data)
    resume = validate_resume("resume.docx", data.getvalue())
    assert extract_text(resume) == "Experience with SQL\nData modeling"
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 150 Td (Experience with SQL) Tj ET")
    page[NameObject("/Contents")] = stream
    pdf = BytesIO()
    writer.write(pdf)
    assert extract_text(validate_resume("sample.pdf", pdf.getvalue())) == "Experience with SQL"
    writer = PdfWriter()
    writer.add_blank_page(width=20, height=20)
    blank = BytesIO()
    writer.write(blank)
    with pytest.raises(Problem, match="readable"):
        extract_text(Resume("pdf", blank.getvalue()))
    with pytest.raises(Problem, match="readable"):
        extract_text(Resume("docx", b"invalid"))
    writer = PdfWriter()
    for _ in range(31):
        writer.add_blank_page(width=20, height=20)
    long_pdf = BytesIO()
    writer.write(long_pdf)
    with pytest.raises(Problem, match="too long"):
        extract_text(Resume("pdf", long_pdf.getvalue()))
    writer.encrypt("test-password")
    encrypted = BytesIO()
    writer.write(encrypted)
    with pytest.raises(Problem, match="readable"):
        extract_text(Resume("pdf", encrypted.getvalue()))


def test_quota_counts_attempts_and_limits_active_requests():
    settings = Settings.isolated()
    settings.openrouter_requests_per_minute = 2
    settings.openrouter_max_concurrent_requests = 1
    engine = engine_for(settings.database_url)
    Base.metadata.create_all(engine)
    quota = Quota(sessionmaker(engine), settings)
    with quota.reserve():
        with pytest.raises(RateLimited) as overlap:
            with quota.reserve():
                pytest.fail("Concurrent admission exceeded the cap.")
        assert overlap.value.retry_after == 2
    with pytest.raises(RateLimited) as limited:
        with quota.reserve():
            raise RateLimited(3)
    assert limited.value.retry_after == 3
    with pytest.raises(RateLimited):
        with quota.reserve():
            pytest.fail("Shared cooldown was bypassed.")
    engine.dispose()


def test_extract_and_validate_source():
    settings = Settings.isolated()
    settings.openrouter_key = SecretStr("synthetic-secret")
    captured: list[object] = []

    def post(_url, **kwargs):
        import json

        captured.append(kwargs["json"])
        return response(
            {
                "model": NEMOTRON_FREE,
                "choices": [{"message": {"content": json.dumps(FIELDS)}}],
                "usage": {"prompt_tokens": 15, "completion_tokens": 10, "cost": 0},
            }
        )

    records: list[Measurement] = []
    router = OpenRouter(settings, post)
    source = (
        "Casey Example\ncasey@example.com\n+1 202 555 0147\nSkills: SQL\nReligion: secret-value"
    )
    result = extract(router, source, Extraction, synthetic=True, record=records.append)
    assert result.name == "Casey Example"
    assert records[1].input_tokens == 15
    assert "Casey Example" not in repr(records)
    assert "secret-value" not in repr(captured)
    with pytest.raises(Problem, match="verify the résumé"):
        extract(router, source.replace("SQL", "Python"), Extraction, synthetic=True)
    with pytest.raises(Problem, match="verify the résumé"):
        extract(router, source, Qualifications, synthetic=True)
    with pytest.raises(Problem, match="applicant data"):
        extract(router, source, Extraction, synthetic=False)
    assert len(captured) == 3
    recorder(settings)(records[0])


def test_free_route_errors():
    settings = Settings.isolated()
    settings.openrouter_key = SecretStr("test")
    router = OpenRouter(
        settings, lambda *_args, **_kwargs: response({}, 429, **{"Retry-After": "17"})
    )
    with pytest.raises(RateLimited) as limited:
        router.complete(NEMOTRON_FREE, [], synthetic=True, timeout=1, max_tokens=10)
    assert limited.value.retry_after == 17
    assert retry_delay(httpx.Headers({"Retry-After": "invalid"}), now=100) is None
    assert retry_delay(httpx.Headers({"X-RateLimit-Reset": "120000"}), now=100) == 20
    with pytest.raises(Problem, match="free route"):
        router.complete("provider/paid", [], synthetic=True, timeout=1, max_tokens=10)
    router = OpenRouter(settings, lambda *_args, **_kwargs: response({}, 503))
    with pytest.raises(Problem, match="unavailable"):
        router.complete(NEMOTRON_FREE, [], synthetic=True, timeout=1, max_tokens=10)


def test_unambiguous_contact_hints_use_only_literal_source_values():
    empty = Extraction(
        name=None, email=None, phone=None, skills=[], experience=[], education=[], certifications=[]
    )
    validate_sources(empty, "Full name: Casey Example\ncasey@example.com\nPhone: +1 202 555 0147")
    assert (empty.name, empty.email, empty.phone) == (
        "Casey Example",
        "casey@example.com",
        "+1 202 555 0147",
    )
    ambiguous = Extraction(
        name=None, email=None, phone=None, skills=[], experience=[], education=[], certifications=[]
    )
    validate_sources(ambiguous, "2020-2024\nfirst@example.com\nsecond@example.com")
    assert ambiguous.name is ambiguous.email is ambiguous.phone is None


def test_duration_entry_can_ground_both_a_skill_and_experience():
    skill = Fact(value="Excel", evidence="Excel: 1 year")
    duration = Fact(value="Excel: 1 year", evidence="Excel: 1 year")
    result = Qualifications(skills=[skill], experience=[duration], education=[], certifications=[])
    validate_sources(result, "Excel: 1 year")
    assert result.skills == [skill]
    assert result.experience == [duration]


def test_decisions_contract():
    score = {"type": "score", "score": 3.4}
    answers = {"relevance": score, "usefulness": score}

    def post(url, **kwargs):
        assert url.endswith("/api/alpha/decisions")
        assert kwargs["json"]["model"] == "typesafe/jev-1.14"
        return response(
            {
                "model": "typesafe/jev-1.14",
                "provider": "TypeSafe",
                "answers": answers,
                "usage": {"input_tokens": 20, "output_tokens": 5, "cost": 0.000001},
            }
        )

    result = judge_request(model="typesafe/jev-1.14", key="test", state={}, post=post)
    assert result.scores() == {"relevance": 4.4, "usefulness": 4.4}
    for invalid in ("3.4", True):
        answers["relevance"] = {"type": "score", "score": invalid}
        with pytest.raises(Problem, match="invalid judge scores"):
            judge_request(model="typesafe/jev-1.14", key="test", state={}, post=post)
    answers["relevance"] = {"type": "refusal"}
    with pytest.raises(Problem, match="invalid judge scores"):
        judge_request(model="typesafe/jev-1.14", key="test", state={}, post=post)
    del answers["relevance"]
    with pytest.raises(Problem, match="invalid judge scores"):
        judge_request(model="typesafe/jev-1.14", key="test", state={}, post=post)
