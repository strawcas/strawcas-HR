import json
from base64 import urlsafe_b64encode
from datetime import datetime, timedelta
from io import BytesIO
from uuid import NAMESPACE_URL, uuid5

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
from sqlalchemy.orm import Session

from backend.db import utcnow
from backend.errors import Problem
from backend.resumes import Resume
from backend.staff_models import Membership, Organization, Role
from backend.subscriptions import Plan
from backend.supabase_auth import AuthSession, Identity

ADMIN = "admin@example.com"
RECRUITER = "recruiter@example.com"
OTHER = "other@example.com"


def staff_id(email: str) -> str:
    return str(uuid5(NAMESPACE_URL, email))


class OfflineAuth:
    def __init__(self):
        self.pending: dict[str, datetime] = {}
        self.verified_tokens: dict[str, str] = {}

    def identity(self, token: str) -> Identity:
        email = self.verified_tokens.get(token)
        if email is None and token.startswith("pilot:") and "@" in token:
            email = token.removeprefix("pilot:")
        if email is None:
            raise Problem(401, "Sign in to continue.")
        if email in self.pending:
            raise Problem(403, "Verify your staff email to continue.")
        return Identity(staff_id(email), email)

    def signup(self, email: str, password: str) -> None:
        self.pending[email] = utcnow() + timedelta(seconds=600)

    def resend(self, email: str) -> None:
        if email in self.pending:
            self.pending[email] = utcnow() + timedelta(seconds=600)

    def verify(self, email: str, code: str) -> AuthSession:
        expires = self.pending.get(email)
        if expires is None or utcnow() >= expires or code != "123456":
            raise Problem(422, "The verification code is invalid or expired.")
        del self.pending[email]
        claims = {"exp": int(utcnow().timestamp()) + 3600, "sub": staff_id(email), "email": email}
        encoded = urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        token = f"eyJhbGciOiJub25lIn0.{encoded}.offline"
        self.verified_tokens[token] = email
        return AuthSession(access_token=token, refresh_token=f"refresh-{email}")


class OfflineStorage:
    def __init__(self):
        self.documents: dict[str, bytes] = {}
        self.fail_upload = False
        self.fail_delete = False

    def upload(self, key: str, resume: Resume) -> None:
        self.documents[key] = resume.data
        if self.fail_upload:
            raise Problem(503, "The résumé could not be stored.")

    def download(self, key: str) -> bytes:
        return self.documents[key]

    def delete(self, key: str) -> None:
        if self.fail_delete:
            raise Problem(503, "The stored résumé could not be removed.")
        self.documents.pop(key, None)


def add_staff(db: Session, org: Organization, email: str, role: Role) -> Membership:
    member = Membership(
        organization_id=org.id, email=email, role=role, state="active", user_id=staff_id(email)
    )
    db.add(member)
    db.flush()
    return member


def demo_staff(db: Session) -> None:
    primary = active_fixture_organization("Studio People", setup_key="pilot-test")
    other = active_fixture_organization("Separate Studio")
    db.add_all([primary, other])
    db.flush()
    primary.management_id = add_staff(db, primary, ADMIN, Role.ADMIN).id
    add_staff(db, primary, RECRUITER, Role.RECRUITER)
    other.management_id = add_staff(db, other, OTHER, Role.ADMIN).id
    db.commit()


def active_fixture_organization(name: str, *, setup_key: str | None = None) -> Organization:
    return Organization(
        name=name,
        setup_key=setup_key,
        subscription_plan=Plan.MONTHLY,
        subscription_expires_at=utcnow() + timedelta(days=365),
    )


def scanned_pdf() -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(100, 100)
    image = DecodedStreamObject()
    image.set_data(b"\xff")
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(1),
            NameObject("/Height"): NumberObject(1),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Scan"): image})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"q 100 0 0 100 0 0 cm /Scan Do Q")
    page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)
    return output.getvalue()
