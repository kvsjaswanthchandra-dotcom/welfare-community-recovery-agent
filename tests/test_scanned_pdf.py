"""Scanned (image-only) PDFs are rasterised and OCRed; limits and missing tools are reported honestly."""

import io

import pytest
from PIL import Image

from src import document_intelligence as di
from tests.test_staff_workflow import text_image


def scanned_pdf(pages: list[list[str]]) -> bytes:
    """An image-only PDF: each page is a picture of text, with no text layer."""
    images = [Image.open(io.BytesIO(text_image(lines))).convert("RGB") for lines in pages]
    buffer = io.BytesIO()
    images[0].save(buffer, "PDF", save_all=True, append_images=images[1:])
    return buffer.getvalue()


@pytest.fixture
def engines():
    pytest.importorskip("rapidocr")
    pytest.importorskip("pypdfium2")


def test_scanned_pdf_fields_are_extracted_by_python(engines):
    result = di.run_ocr(scanned_pdf([["INCOME CERTIFICATE", "Name: Priya Test", "Date of issue: 01/10/2026"]]), ".pdf")
    assert result["status"] == "DONE" and result["method"] == "IMAGE_OCR" and result["confidence"] > 0.5
    fields = di.extract_fields(result["text"], "INCOME_CERTIFICATE")
    assert fields["matches_required_type"] and fields["issue_date"] == "2026-10-01"


def test_only_the_first_pages_are_ocred_and_the_note_says_so(engines, monkeypatch):
    monkeypatch.setattr(di, "PDF_OCR_PAGE_LIMIT", 2)
    result = di.run_ocr(scanned_pdf([["PAGE ONE TEXT"], ["PAGE TWO TEXT"], ["PAGE THREE TEXT"]]), ".pdf")
    assert result["status"] == "DONE"
    assert "ONE" in result["text"].upper() and "THREE" not in result["text"].upper()
    assert "2 of 3" in result["note"] and "first 2 pages" in result["note"]


def test_blank_scan_is_no_text_not_invented(engines):
    result = di.run_ocr(scanned_pdf([[]]), ".pdf")
    assert result["status"] == "NO_TEXT" and result["text"] == ""


def test_missing_pdf_renderer_is_reported(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def no_pdfium(name, *args, **kwargs):
        if name == "pypdfium2":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(di, "ocr_available", lambda: True)
    monkeypatch.setattr(builtins, "__import__", no_pdfium)
    result = di._ocr_scanned_pdf(b"%PDF-1.4")
    assert result["status"] == "NO_TEXT" and "pypdfium2" in result["note"]


def test_corrupt_pdf_fails_cleanly(engines):
    result = di._ocr_scanned_pdf(b"%PDF-1.4 not really a pdf")
    assert result["status"] == "FAILED" and result["text"] == ""
