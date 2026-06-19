"""Document parser strategy tests."""

from app.config import settings
from app.services import document_parser


def test_text_quality_detection():
    assert document_parser._text_is_usable("生产检验作业开始前必须确认设备处于安全状态。" * 2) is True
    assert document_parser._text_is_usable("\ufffd" * 100) is False
    assert document_parser._text_is_usable("too short") is False


def test_pdf_can_force_ocr(monkeypatch):
    monkeypatch.setattr(settings, "PDF_PARSE_MODE", "ocr")
    monkeypatch.setattr(
        document_parser,
        "_ocr_pdf_pages",
        lambda content: [(1, f"OCR 已处理 {len(content)} 字节")],
    )
    assert document_parser.extract_pages(b"pdf-content", "pdf") == [(1, "OCR 已处理 11 字节")]
