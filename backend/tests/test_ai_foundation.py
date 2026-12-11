from datetime import timedelta
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from backend.ai_quota import Quota
from backend.ai_telemetry import Measurement, recorder
from backend.config import LUNA, NEMOTRON_FREE, Settings
from backend.db import Base, engine_for, utcnow
from backend.decisions import judge_request
from backend.errors import Problem
from backend.extraction import (
    Extraction,
    Fact,
    Qualifications,
    UnverifiedExtraction,
    extract,
    validate_sources,
)
from backend.offline import scanned_pdf
from backend.openrouter import OpenRouter, RateLimited, retry_delay
from backend.resume_text import MAX_DECODED, extract_text
from backend.resumes import MAX_RESUME_BYTES, Resume, validate_resume
from docx import Document
from pydantic import SecretStr
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy.orm import sessionmaker

from backend import ai_quota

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


def test_parser_rejects_oversized_and_expanded_documents():
    with pytest.raises(Problem) as too_large:
        validate_resume("resume.pdf", b" " * (MAX_RESUME_BYTES + 1))
    assert too_large.value.status == 413

    writer = PdfWriter()
    page = writer.add_blank_page(100, 100)
    stream = DecodedStreamObject()
    stream.set_data(b" " * (MAX_DECODED + 1))
    page[NameObject("/Contents")] = stream.flate_encode()
    output = BytesIO()
    writer.write(output)
    with pytest.raises(Problem) as expanded:
        extract_text(validate_resume("resume.pdf", output.getvalue()))
    assert expanded.value.status == 422

    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b" " * (32 * 1024 * 1024 + 1))
    with pytest.raises(Problem, match="valid PDF or DOCX"):
        validate_resume("resume.docx", output.getvalue())


def test_image_only_pdf_is_accepted_for_manual_intake():
    scanned = validate_resume("scanned.pdf", scanned_pdf())
    with pytest.raises(Problem, match="no readable résumé text"):
        extract_text(scanned)


def test_quota_backs_off_with_jitter_and_resets_after_success(monkeypatch):
    now = utcnow()
    monkeypatch.setattr(ai_quota, "utcnow", lambda: now)
    bounds = []

    def jitter(low, high):
        bounds.append((low, high))
        return high

    monkeypatch.setattr(ai_quota, "randint", jitter)
    settings = Settings.isolated()
    engine = engine_for(settings.database_url)
    Base.metadata.create_all(engine)
    quota = Quota(sessionmaker(engine), settings)
    for delay in (2, 4):
        with pytest.raises(RateLimited) as failure:
            with quota.reserve():
                raise RateLimited()
        assert failure.value.retry_after == delay
        now += timedelta(seconds=delay)
    with quota.reserve():
        pass
    with pytest.raises(RateLimited) as failure:
        with quota.reserve():
            raise RateLimited()
    assert failure.value.retry_after == 2
    assert bounds == [(1, 2), (2, 4), (1, 2)]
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


@pytest.mark.parametrize(
    "content",
    [
        '{"phone":"+1 202 555 0000","name":"Casey Example',
        '{"name":"Casey' + " " * 161 + 'Example","skills":[',
    ],
)
def test_recovery_rejects_unusable_and_unfinished_contact_strings(content):
    settings = Settings.isolated()
    settings.openrouter_key = SecretStr("synthetic")

    def post(_url, **_kwargs):
        return response(
            {
                "model": NEMOTRON_FREE,
                "choices": [{"message": {"content": content}}],
            }
        )

    with pytest.raises(UnverifiedExtraction, match="verify the résumé") as failed:
        extract(
            OpenRouter(settings, post), "Casey Example\nSkills: SQL", Extraction, synthetic=True
        )
    assert failed.value.contact is None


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
    with pytest.raises(Problem, match="configured AI route"):
        router.complete("openrouter/auto", [], synthetic=True, timeout=1, max_tokens=10)
    router = OpenRouter(settings, lambda *_args, **_kwargs: response({}, 503))
    with pytest.raises(Problem, match="unavailable"):
        router.complete(NEMOTRON_FREE, [], synthetic=True, timeout=1, max_tokens=10)


def test_extraction_model_can_change_without_changing_screening_and_times_out_safely():
    settings = Settings.isolated()
    settings.openrouter_key = SecretStr("test")
    settings.openrouter_extraction_model = "example/extraction:free"
    routed = []

    def post(url, **kwargs):
        routed.append(kwargs["json"]["model"])
        raise httpx.ReadTimeout("Synthetic transport error", request=httpx.Request("POST", url))

    with pytest.raises(Problem, match="AI processing is unavailable"):
        extract(OpenRouter(settings, post), "Skills: SQL", Extraction, synthetic=True)
    assert routed == ["example/extraction:free"]
    assert settings.openrouter_screening_model == NEMOTRON_FREE


def test_paid_route_tracks_charges_even_when_the_completion_is_invalid():
    settings = Settings.isolated()
    settings.openrouter_extraction_model = LUNA
    settings.openrouter_extraction_provider = "openai"
    settings.openrouter_key = SecretStr("app-key")
    settings.openrouter_eval_key = SecretStr("evaluation-key")
    records: list[Measurement] = []

    def post(url, **kwargs):
        assert url.endswith("/v1/chat/completions")
        assert kwargs["headers"]["Authorization"] == "Bearer evaluation-key"
        body = kwargs["json"]
        assert body["model"] == LUNA and "models" not in body
        assert body["provider"] == {
            "only": ["openai"],
            "allow_fallbacks": False,
            "require_parameters": True,
        }
        return response(
            {
                "model": "openai/gpt-6-luna",
                "provider": "OpenAI",
                "choices": [],
                "usage": {"prompt_tokens": 100, "completion_tokens": 25, "cost": 0.003},
            }
        )

    router = OpenRouter.for_evaluation(settings)
    router.post = post
    with pytest.raises(Problem, match="unavailable"):
        extract(router, "Skills: SQL", Extraction, synthetic=True, record=records.append)
    assert records[-1].cost == 0.003 and records[-1].status == 503 and records[-1].call_id
    assert OpenRouter(settings).headers() == {"Authorization": "Bearer app-key"}
    settings.openrouter_eval_key = settings.openrouter_key
    with pytest.raises(Problem, match="dedicated"):
        OpenRouter.for_evaluation(settings)


def test_langfuse_error_observations_allow_only_measurements(monkeypatch, caplog):
    from backend import ai_telemetry

    stored = []

    class Sink:
        def __init__(self, **_settings):
            pass

        def create_trace_id(self, *, seed):
            return seed

        def start_observation(self, **fields):
            stored.append(fields)
            return self

        def end(self):
            raise RuntimeError("Private URL https://storage.invalid/resume TraceCanary")

    monkeypatch.setattr(ai_telemetry, "Langfuse", Sink)
    settings = Settings.isolated()
    settings.langfuse_public_key = "public-canary"
    settings.langfuse_secret_key = SecretStr("secret-canary")
    settings.langfuse_base_url = "https://telemetry.invalid"
    settings.openrouter_key = SecretStr("LLM-key-canary")

    def post(_url, **kwargs):
        assert "TraceCanary" in repr(kwargs["json"])
        return response({"choices": [], "usage": {"cost": 0.002}, "debug": "RawOutCanary"})

    with pytest.raises(Problem):
        extract(
            OpenRouter(settings, post),
            "TraceCanary\nSkills: SQL",
            Extraction,
            synthetic=True,
            record=recorder(settings),
            execution_id="test-run",
        )
    assert [item["trace_context"]["trace_id"] for item in stored] == ["test-run"] * 2
    assert all(set(item) == {"name", "trace_context", "metadata"} for item in stored)
    call = stored[1]["metadata"]
    assert call["cost"] == 0.002 and call["status"] == 503 and call["call_id"]
    assert call["duration_ms"] >= 0
    for canary in (
        "TraceCanary",
        "RawOutCanary",
        "LLM-key-canary",
        "secret-canary",
        "storage.invalid",
    ):
        assert canary not in repr(stored) and canary not in caplog.text


def test_real_route_requires_a_verified_model_provider_and_private_routing():
    settings = Settings.isolated()
    settings.openrouter_key = SecretStr("synthetic")
    requests = []

    def post(_url, **kwargs):
        requests.append(kwargs["json"])
        return response({}, 503)

    router = OpenRouter(settings, post)
    settings.openrouter_verified_screening_model = NEMOTRON_FREE
    with pytest.raises(Problem, match="applicant data"):
        router.complete(NEMOTRON_FREE, [], synthetic=False, timeout=1, max_tokens=10)
    settings.openrouter_verified_provider = settings.openrouter_provider
    with pytest.raises(Problem, match="applicant data"):
        router.complete(NEMOTRON_FREE, [], synthetic=False, timeout=1, max_tokens=10)
    settings.openrouter_privacy_verified = True
    with pytest.raises(Problem, match="applicant data"):
        router.complete(
            NEMOTRON_FREE, [], synthetic=False, timeout=1, max_tokens=10, schema=Extraction
        )
    assert requests == []
    with pytest.raises(Problem, match="unavailable"):
        router.complete(NEMOTRON_FREE, [], synthetic=False, timeout=1, max_tokens=10)
    assert requests[0]["provider"] == {
        "only": ["nvidia"],
        "allow_fallbacks": False,
        "require_parameters": True,
        "max_price": {"prompt": 0, "completion": 0, "request": 0},
        "data_collection": "deny",
        "zdr": True,
    }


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


def test_extraction_preserves_only_explicit_tenure_for_cited_facts():
    result = Qualifications(
        skills=[
            Fact(value="SQL: 3 years", evidence="SQL: 3 years"),
            Fact(value="Python", evidence="Python — 6 months"),
            Fact(value="Excel", evidence="Used Excel on reports"),
        ],
        experience=[
            Fact(value="6 months", evidence="Python — 6 months"),
            Fact(value="Analyst", evidence="Analyst: 2 years"),
        ],
        education=[],
        certifications=[],
    )
    validate_sources(
        result,
        "SQL: 3 years\nPython — 6 months\nUsed Excel on reports\nAnalyst: 2 years\nGo: 1 year",
    )
    assert [fact.value for fact in result.skills] == ["SQL", "Python", "Excel"]
    assert [fact.value for fact in result.experience] == [
        "6 months",
        "Analyst: 2 years",
        "SQL: 3 years",
    ]


@pytest.mark.parametrize("text", ["Python: 1 year planned for 2027", "No Python: 1 year"])
def test_partial_quotes_cannot_add_tenure(text):
    result = Qualifications(
        skills=[Fact(value="Python", evidence="Python: 1 year")],
        experience=[],
        education=[],
        certifications=[],
    )
    validate_sources(result, text)
    assert result.experience == []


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
