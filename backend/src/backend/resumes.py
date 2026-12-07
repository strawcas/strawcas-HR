import logging
from dataclasses import dataclass
from io import BytesIO
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from backend.errors import Problem

pdf_logger = logging.getLogger("pypdf")
pdf_logger.addHandler(logging.NullHandler())
pdf_logger.propagate = False

MAX_RESUME_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_RESUME_BYTES + 64 * 1024
MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CONTENT = "{http://schemas.openxmlformats.org/package/2006/content-types}"


@dataclass(frozen=True)
class Resume:
    kind: str
    data: bytes


def _xml(archive: ZipFile, name: str) -> ElementTree.Element:
    size = 8 * 1024 * 1024
    with archive.open(name) as entry:
        data = entry.read(size + 1)
    if len(data) > size or b"<!DOCTYPE" in data.upper().replace(b"\x00", b""):
        raise ValueError
    return ElementTree.fromstring(data)


def _docx(data: bytes) -> bool:
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 1000 or sum(entry.file_size for entry in entries) > 32 * 1024 * 1024:
            return False
        if len(archive.namelist()) != len(set(archive.namelist())):
            return False
        types = _xml(archive, "[Content_Types].xml")
        document = _xml(archive, "word/document.xml")
        return (
            types.tag == f"{CONTENT}Types"
            and any(
                node.get("PartName") == "/word/document.xml"
                and node.get("ContentType")
                == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
                for node in types.findall(f"{CONTENT}Override")
            )
            and document.tag == f"{WORD}document"
            and document.find(f"{WORD}body") is not None
        )


def validate_resume(filename: str, data: bytes) -> Resume:
    if len(data) > MAX_RESUME_BYTES:
        raise Problem(413, "Résumés must be 10 MB or smaller.")
    kind = filename.rsplit(".", 1)[-1].lower()
    try:
        if kind == "pdf" and data.startswith(b"%PDF-"):
            reader = PdfReader(BytesIO(data), strict=True)
            if not reader.is_encrypted and len(reader.pages) > 0:
                return Resume(kind, data)
        if kind == "docx" and _docx(data):
            return Resume(kind, data)
    except (
        PyPdfError,
        BadZipFile,
        ElementTree.ParseError,
        KeyError,
        ValueError,
        OSError,
        RuntimeError,
        RecursionError,
        NotImplementedError,
    ):
        pass
    raise Problem(422, "Upload a valid PDF or DOCX résumé.")
