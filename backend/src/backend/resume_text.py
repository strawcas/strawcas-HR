import re
from collections.abc import Iterator
from io import BytesIO
from zipfile import BadZipFile

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader, apply_configuration
from pypdf.errors import PyPdfError

from backend.errors import Problem
from backend.resumes import Resume

MAX_PAGES = 30
MAX_DECODED = 4 * 1024 * 1024
MAX_TEXT = 24_000
UNREADABLE = "There is no readable résumé text. You can continue manually."
LIMIT = "The résumé is too long for autofill. You can continue manually."


def _pdf_pages(stream: BytesIO) -> Iterator[str]:
    reader = PdfReader(stream, strict=True)
    if reader.is_encrypted:
        raise Problem(422, UNREADABLE)
    if len(reader.pages) > MAX_PAGES:
        raise Problem(422, LIMIT)
    decoded = 0
    for page in reader.pages:
        content = page.get_contents()
        if content is not None:
            decoded += len(content.get_data())
            if decoded > MAX_DECODED:
                raise Problem(422, LIMIT)
        yield page.extract_text()


def pdf_pages(stream: BytesIO) -> Iterator[str]:
    with apply_configuration(
        zlib_maximum_output_length=MAX_DECODED,
        lzw_maximum_output_length=MAX_DECODED,
        run_length_maximum_output_length=MAX_DECODED,
        jbig2_maximum_output_length=MAX_DECODED,
    ):
        yield from _pdf_pages(stream)


def docx_blocks(stream: BytesIO) -> Iterator[str]:
    document = Document(stream)
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            yield block.text
        elif isinstance(block, Table):
            for row in block.rows:
                yield " ".join(dict.fromkeys(cell.text for cell in row.cells))


def extract_text(resume: Resume) -> str:
    stream = BytesIO(resume.data)
    chunks: list[str] = []
    length = 0
    try:
        for chunk in pdf_pages(stream) if resume.kind == "pdf" else docx_blocks(stream):
            length += len(chunk) + 1
            if length > MAX_TEXT:
                raise Problem(422, LIMIT)
            chunks.append(chunk.strip())
    except (PyPdfError, BadZipFile, XMLSyntaxError, OSError, ValueError, KeyError, RecursionError):
        raise Problem(422, UNREADABLE) from None
    result = "\n".join(filter(None, chunks))
    if not any(character.isalnum() for character in result):
        raise Problem(422, UNREADABLE)
    return result


SENSITIVE = re.compile(
    r"\b(?:age|birth(?:day|place)?|marital status|religion|race|ethnicity|gender|sex|"
    r"disabilit(?:y|ies)|nationality|citizenship|civil status|home address)\s*:",
    re.IGNORECASE,
)
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
PHONE = re.compile(r"(?<!\w)\+?\d[\d ()\-]{7,}\d(?!\w)")


def minimized_text(text: str, *, contact: bool) -> str:
    lines = [line for line in text.splitlines() if not SENSITIVE.search(line)]
    if contact:
        return "\n".join(lines)
    return "\n".join(PHONE.sub("[phone]", EMAIL.sub("[email]", line)) for line in lines)
