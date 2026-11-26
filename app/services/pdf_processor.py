from dataclasses import dataclass
from pathlib import Path

import pymupdf


class PDFProcessingError(Exception):
    """A PDF we cannot or will not process. The message is safe to show to users."""


@dataclass
class ExtractionResult:
    page_count: int
    pages: list[tuple[int, str]]  # (1-based page number, text), text pages only


def extract_pages(path: Path, max_pages: int) -> ExtractionResult:
    # Read the bytes and open from memory: PyMuPDF never holds a handle on the file,
    # so the caller can always delete it afterwards (Windows refuses to delete open
    # files). Memory use is bounded by the upload size cap.
    data = path.read_bytes()
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PDFProcessingError("File is not a readable PDF") from exc

    with doc:
        if doc.needs_pass:
            raise PDFProcessingError("Password-protected PDFs are not supported")
        page_count = doc.page_count
        if page_count == 0:
            raise PDFProcessingError("PDF contains no pages")
        if page_count > max_pages:
            raise PDFProcessingError(
                f"PDF has {page_count} pages; the limit is {max_pages}"
            )
        pages: list[tuple[int, str]] = []
        try:
            for number, page in enumerate(doc, start=1):
                text = page.get_text("text").strip()
                if text:
                    pages.append((number, text))
        except Exception as exc:
            raise PDFProcessingError("Failed to extract text from this PDF") from exc

    return ExtractionResult(page_count=page_count, pages=pages)