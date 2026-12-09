from io import BytesIO
from uuid import NAMESPACE_URL, uuid5

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
from sqlalchemy.orm import Session

from backend.errors import Problem
from backend.resumes import Resume
from backend.staff_models import Membership, Organization, Role
from backend.supabase_auth import Identity

ADMIN = "admin@example.com"
RECRUITER = "recruiter@example.com"
OTHER = "other@example.com"


def staff_id(email: str) -> str:
    return str(uuid5(NAMESPACE_URL, email))


class OfflineAuth:
    def __init__(self):
        self.fail = False
        self.invited: set[str] = set()

    def identity(self, token: str) -> Identity:
        if not token.startswith("pilot:") or "@" not in token:
            raise Problem(401, "Sign in to continue.")
        email = token.removeprefix("pilot:")
        return Identity(staff_id(email), email)

    def invite(self, email: str, nonce: str) -> str:
        if self.fail:
            raise Problem(503, "The invitation could not be sent. Please retry.")
        self.invited.add(nonce)
        return staff_id(email)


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
    primary = Organization(name="Studio People", setup_key="pilot-test")
    other = Organization(name="Separate Studio")
    db.add_all([primary, other])
    db.flush()
    add_staff(db, primary, ADMIN, Role.ADMIN)
    add_staff(db, primary, RECRUITER, Role.RECRUITER)
    add_staff(db, other, OTHER, Role.ADMIN)
    db.commit()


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
