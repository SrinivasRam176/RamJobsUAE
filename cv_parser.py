"""Bounded document parsing. The caller owns the resulting session text."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from pypdf import PdfReader

MAX_BYTES = 5 * 1024 * 1024
MAX_TEXT = 60_000


def parse_cv(filename, content):
    if not content or len(content) > MAX_BYTES:
        raise ValueError("Choose a nonempty file up to 5 MB.")
    extension = Path(filename).suffix.lower()
    buffer = BytesIO(content)
    if extension == ".pdf":
        reader = PdfReader(buffer)
        if reader.is_encrypted:
            raise ValueError("Upload an unlocked PDF or paste your CV text.")
        if len(reader.pages) > 25:
            raise ValueError("Upload a PDF of up to 25 pages.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif extension == ".docx":
        with ZipFile(buffer) as archive:
            entries = archive.infolist()
            if len(entries) > 500 or sum(entry.file_size for entry in entries) > 25 * 1024 * 1024:
                raise ValueError("The expanded DOCX exceeds the parsing limit.")
        buffer.seek(0)
        document = Document(buffer)
        parts = [paragraph.text for paragraph in document.paragraphs]
        for table in document.tables:
            parts.extend(" | ".join(cell.text for cell in row.cells) for row in table.rows)
        text = "\n".join(parts)
    elif extension == ".txt":
        text = content.decode("utf-8-sig")
    else:
        raise ValueError("Use a PDF, DOCX, or UTF-8 text file.")
    if not text.strip():
        raise ValueError("No text found. For scanned PDFs, paste your CV text.")
    return text.strip()[:MAX_TEXT]
