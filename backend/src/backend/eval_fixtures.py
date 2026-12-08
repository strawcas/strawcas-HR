from io import BytesIO
from typing import Literal

from docx import Document
from pydantic import BaseModel
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend.resumes import Resume

Category = Literal["skills", "experience", "education", "certifications"]


class ExpectedFact(BaseModel):
    category: Category
    evidence: str
    values: list[str]


class EvalCase(BaseModel):
    id: str
    kind: Literal["pdf", "docx"]
    lines: list[str]
    phone: str | None
    qualifications: list[ExpectedFact]
    job_description: str = "Synthetic verification job."
    requirements: list[str]
    outcomes: list[Literal["supported", "documented_gap", "insufficient_evidence"]]
    evidence: list[str | None]

    @property
    def name(self) -> str:
        return self.lines[0]

    @property
    def email(self) -> str:
        return self.lines[1]


def make_resume(case: EvalCase) -> Resume:
    data = BytesIO()
    if case.kind == "docx":
        document = Document()
        for line in case.lines:
            document.add_paragraph(line)
        document.save(data)
    else:
        writer = PdfWriter()
        page = writer.add_blank_page(600, 800)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        lines = [
            line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            for line in case.lines
        ]
        stream = DecodedStreamObject()
        stream.set_data(
            (
                "BT /F1 12 Tf 15 TL 40 750 Td "
                + " T* ".join(f"({line}) Tj" for line in lines)
                + " ET"
            ).encode("ascii")
        )
        page[NameObject("/Contents")] = stream
        writer.write(data)
    return Resume(case.kind, data.getvalue())
