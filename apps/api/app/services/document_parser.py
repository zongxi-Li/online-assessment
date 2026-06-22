"""Deterministic extraction for supported training document formats."""

from io import BytesIO
from pathlib import Path

from app.config import settings


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("文本编码无法识别")


def _text_is_usable(text: str) -> bool:
    compact = "".join(text.split())
    if len(compact) < 30:
        return False
    replacement_ratio = compact.count("\ufffd") / len(compact)
    readable_ratio = sum(character.isalnum() for character in compact) / len(compact)
    return replacement_ratio < 0.01 and readable_ratio >= 0.2


def _extract_pdf_text_pages(content: bytes) -> list[tuple[int, str]]:
    from PyPDF2 import PdfReader

    reader = PdfReader(BytesIO(content))
    return [(index, page.extract_text() or "") for index, page in enumerate(reader.pages, start=1)]


def _ocr_pdf_pages(content: bytes) -> list[tuple[int, str]]:
    import pypdfium2 as pdfium
    import pytesseract

    document = pdfium.PdfDocument(content)
    pages: list[tuple[int, str]] = []
    try:
        for index in range(len(document)):
            page = document[index]
            bitmap = page.render(scale=settings.PDF_OCR_SCALE)
            image = bitmap.to_pil()
            try:
                text = pytesseract.image_to_string(
                    image,
                    lang=settings.PDF_OCR_LANG,
                    config="--psm 6",
                )
            finally:
                image.close()
                bitmap.close()
                page.close()
            pages.append((index + 1, text))
    finally:
        document.close()
    return pages


def extract_pages(content: bytes, file_type: str) -> list[tuple[int, str]]:
    extension = file_type.lower().lstrip(".")
    if extension in {"txt", "md"}:
        return [(1, _decode_text(content))]
    if extension == "pdf":
        mode = settings.PDF_PARSE_MODE.strip().lower()
        if mode not in {"auto", "text", "ocr"}:
            raise ValueError("PDF_PARSE_MODE 必须为 auto、text 或 ocr")
        if mode == "ocr":
            return _ocr_pdf_pages(content)
        text_pages = _extract_pdf_text_pages(content)
        if mode == "text" or all(_text_is_usable(text) for _, text in text_pages):
            return text_pages
        return _ocr_pdf_pages(content)
    if extension in {"doc", "docx"}:
        if extension == "doc":
            raise ValueError("旧版 .doc 暂不支持，请另存为 .docx")
        from docx import Document

        document = Document(BytesIO(content))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip())
        for table in document.tables:
            text += "\n" + "\n".join("\t".join(cell.text for cell in row.cells) for row in table.rows)
        return [(1, text)]
    if extension in {"xls", "xlsx"}:
        if extension == "xls":
            raise ValueError("旧版 .xls 暂不支持，请另存为 .xlsx")
        from openpyxl import load_workbook

        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        pages: list[tuple[int, str]] = []
        try:
            for index, sheet in enumerate(workbook.worksheets, start=1):
                rows = []
                for row in sheet.iter_rows(values_only=True):
                    values = ["" if value is None else str(value) for value in row]
                    if any(values):
                        rows.append("\t".join(values))
                pages.append((index, f"工作表：{sheet.title}\n" + "\n".join(rows)))
        finally:
            workbook.close()
        return pages
    if extension in {"png", "jpg", "jpeg", "bmp", "tif", "tiff", "webp"}:
        import pytesseract
        from PIL import Image

        with Image.open(BytesIO(content)) as image:
            text = pytesseract.image_to_string(image, lang="chi_sim+eng")
        return [(1, text)]
    if extension == "pptx":
        from pptx import Presentation

        presentation = Presentation(BytesIO(content))
        pages = []
        for index, slide in enumerate(presentation.slides, start=1):
            parts = [shape.text for shape in slide.shapes if hasattr(shape, "text") and shape.text.strip()]
            pages.append((index, "\n".join(parts)))
        return pages
    raise ValueError(f"不支持的文件类型: {Path('file.' + extension).suffix}")


def chunk_pages(pages: list[tuple[int, str]], max_chars: int = 1600) -> list[tuple[int, str]]:
    chunks: list[tuple[int, str]] = []
    for page_number, page_text in pages:
        normalized = "\n".join(line.strip() for line in page_text.splitlines() if line.strip())
        if not normalized:
            continue
        start = 0
        while start < len(normalized):
            end = min(start + max_chars, len(normalized))
            if end < len(normalized):
                break_at = normalized.rfind("\n", start, end)
                if break_at > start + max_chars // 2:
                    end = break_at
            chunks.append((page_number, normalized[start:end].strip()))
            start = end
    return chunks
