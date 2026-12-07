from io import BytesIO
from zipfile import ZipFile

from backend.offline import ADMIN, OTHER, RECRUITER
from fastapi.testclient import TestClient
from pypdf import PdfWriter


def headers(email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer pilot:{email}"}


A, R, OUTSIDER = headers(ADMIN), headers(RECRUITER), headers(OTHER)
JOB = {
    "title": "Operations Coordinator",
    "department": "Operations",
    "location": "Manila",
    "employment_type": "Full time",
    "description": "Coordinate operations.",
    "responsibilities": "Manage projects.",
    "qualifications": "Scheduling experience.",
}
CONTACT = {"name": "Sample Applicant", "email": "candidate@example.com", "phone": "5550100"}


def pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


def docx() -> bytes:
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>""",
        )
        archive.writestr(
            "word/document.xml",
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p/></w:body></w:document>""",
        )
    return output.getvalue()


def make_job(client: TestClient, staff: dict[str, str] = R, publish: bool = True, **values):
    response = client.post("/api/jobs", headers=staff, json={**JOB, **values})
    assert response.status_code == 201, response.text
    job = response.json()
    if publish:
        assert (
            client.post(f"/api/jobs/{job['id']}/publication/publish", headers=staff).status_code
            == 200
        )
    return job


def register(
    client: TestClient, job: str, email: str = CONTACT["email"], staff: dict[str, str] = R
):
    return client.post(
        f"/api/jobs/{job}/applications",
        headers=staff,
        data={**CONTACT, "email": email, "source": "Referral"},
    )
