"""Printable Word export for versioned papers."""

import logging
import re
from io import BytesIO
from typing import Any

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)

TYPE_LABELS = {
    "single_choice": "单项选择题",
    "multiple_choice": "多项选择题",
    "true_false": "判断题",
    "fill_blank": "填空题",
    "ordering": "排序题",
    "scenario_choice": "情境选择题",
    "short_answer": "简答题",
}

SECTION_ORDER = (
    "single_choice",
    "multiple_choice",
    "true_false",
    "fill_blank",
    "ordering",
    "scenario_choice",
    "short_answer",
)
NAVY = RGBColor(31, 78, 121)
BLUE = RGBColor(47, 117, 181)
MUTED = RGBColor(89, 89, 89)
LIGHT_FILL = "E8EEF5"
ANSWER_HEADING = "参考答案与解析"
ANSWER_PREFIX = "答案："
QUESTION_SCORE_PATTERN = re.compile(r"（\s*\d+(?:\.\d+)?\s*分\s*）")
QUESTION_PAGE_PREFIX_PATTERN = re.compile(r"第\s*\d+\s*(页|項|项|条|目)")
MAX_QUESTION_IMAGE_WIDTH_INCHES = 3.6
MAX_QUESTION_IMAGE_HEIGHT_INCHES = 2.4


def _set_font(run, size: float = 11, *, bold: bool = False, color: RGBColor | None = None) -> None:
    run.font.name = "Microsoft YaHei"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Arial")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Arial")
    run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = color


def _shade_cell(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    tc_pr.append(shading)


def _set_cell_margins(cell, top: int = 80, start: int = 120, bottom: int = 80, end: int = 120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def _set_table_geometry(table, widths_dxa: list[int]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths_dxa)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = OxmlElement("w:tblInd")
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    tbl_pr.append(tbl_ind)
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            tc_w = cell._tc.get_or_add_tcPr().first_child_found_in("w:tcW")
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                cell._tc.get_or_add_tcPr().append(tc_w)
            tc_w.set(qn("w:w"), str(widths_dxa[index]))
            tc_w.set(qn("w:type"), "dxa")
            _set_cell_margins(cell)


def _add_numbering(document: Document, num_format: str, text: str, left: int, hanging: int) -> int:
    numbering = document.part.numbering_part.element
    abstract_ids = [int(node.get(qn("w:abstractNumId"))) for node in numbering.findall(qn("w:abstractNum"))]
    num_ids = [int(node.get(qn("w:numId"))) for node in numbering.findall(qn("w:num"))]
    abstract_id = max(abstract_ids, default=0) + 1
    num_id = max(num_ids, default=0) + 1
    abstract = OxmlElement("w:abstractNum")
    abstract.set(qn("w:abstractNumId"), str(abstract_id))
    level = OxmlElement("w:lvl")
    level.set(qn("w:ilvl"), "0")
    start = OxmlElement("w:start")
    start.set(qn("w:val"), "1")
    fmt = OxmlElement("w:numFmt")
    fmt.set(qn("w:val"), num_format)
    lvl_text = OxmlElement("w:lvlText")
    lvl_text.set(qn("w:val"), text)
    suffix = OxmlElement("w:suff")
    suffix.set(qn("w:val"), "space")
    paragraph_properties = OxmlElement("w:pPr")
    indent = OxmlElement("w:ind")
    indent.set(qn("w:left"), str(left))
    indent.set(qn("w:hanging"), str(hanging))
    paragraph_properties.append(indent)
    level.extend((start, fmt, lvl_text, suffix, paragraph_properties))
    abstract.append(level)
    numbering.append(abstract)
    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(num_id))
    abstract_ref = OxmlElement("w:abstractNumId")
    abstract_ref.set(qn("w:val"), str(abstract_id))
    num.append(abstract_ref)
    numbering.append(num)
    return num_id


def _apply_numbering(paragraph, num_id: int) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    num_pr = OxmlElement("w:numPr")
    level = OxmlElement("w:ilvl")
    level.set(qn("w:val"), "0")
    num = OxmlElement("w:numId")
    num.set(qn("w:val"), str(num_id))
    num_pr.extend((level, num))
    p_pr.append(num_pr)


def _add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    _set_font(run, 9, color=MUTED)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instruction, end))
    tail = paragraph.add_run(" 页")
    _set_font(tail, 9, color=MUTED)


def _answer_text(answer: Any) -> str:
    if not isinstance(answer, dict):
        return str(answer or "")
    if "selected_keys" in answer:
        return "、".join(str(item) for item in answer["selected_keys"])
    if "value" in answer:
        value = answer["value"]
        return "正确" if value is True else "错误" if value is False else str(value)
    if "blanks" in answer:
        return "；".join(str(item) for item in answer["blanks"])
    if "order" in answer:
        return " -> ".join(str(item) for item in answer["order"])
    if "reference" in answer:
        return str(answer["reference"])
    return "；".join(f"{key}: {value}" for key, value in answer.items())


def _group_questions(questions: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for item in questions:
        snapshot = item.get("snapshot", {})
        section_key = item.get("section_name") or snapshot.get("question_type")
        section = TYPE_LABELS.get(section_key, section_key or "其他题型")
        groups.setdefault(section, []).append(item)
    order = {TYPE_LABELS[key]: index for index, key in enumerate(SECTION_ORDER)}
    return sorted(groups.items(), key=lambda pair: order.get(pair[0], len(order)))


def _question_image_storage_key(snapshot: dict[str, Any]) -> str | None:
    image = snapshot.get("question_image") or snapshot.get("questionImage") or {}
    if not isinstance(image, dict):
        return None
    key = image.get("storage_key") or image.get("storageKey")
    text = str(key or "").strip()
    return text or None


def _fit_image_size(image_content: bytes) -> tuple[Any, Any]:
    try:
        with Image.open(BytesIO(image_content)) as image:
            width_px, height_px = image.size
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("invalid image bytes") from exc
    if width_px <= 0 or height_px <= 0:
        raise ValueError("invalid image dimensions")
    width = MAX_QUESTION_IMAGE_WIDTH_INCHES
    height = width * height_px / width_px
    if height > MAX_QUESTION_IMAGE_HEIGHT_INCHES:
        height = MAX_QUESTION_IMAGE_HEIGHT_INCHES
        width = height * width_px / height_px
    return Inches(width), Inches(height)


def _add_question_image(
    document: Document,
    snapshot: dict[str, Any],
    image_bytes_by_key: dict[str, bytes],
) -> None:
    storage_key = _question_image_storage_key(snapshot)
    if not storage_key:
        return
    image_content = image_bytes_by_key.get(storage_key)
    if not image_content:
        warning = document.add_paragraph()
        warning.paragraph_format.left_indent = Inches(0.28)
        warning.paragraph_format.keep_with_next = True
        _set_font(warning.add_run("题干图片暂不可用"), 9.5, color=MUTED)
        return
    try:
        width, height = _fit_image_size(image_content)
    except ValueError as exc:
        logger.warning("skip invalid question image in export for %s: %s", storage_key, exc)
        warning = document.add_paragraph()
        warning.paragraph_format.left_indent = Inches(0.28)
        warning.paragraph_format.keep_with_next = True
        _set_font(warning.add_run("题干图片格式暂不可用"), 9.5, color=MUTED)
        return
    label = document.add_paragraph()
    label.paragraph_format.left_indent = Inches(0.28)
    label.paragraph_format.space_before = Pt(4)
    label.paragraph_format.space_after = Pt(2)
    label.paragraph_format.keep_with_next = True
    _set_font(label.add_run("题干图片"), 9.5, color=MUTED)
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.left_indent = Inches(0.28)
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.keep_with_next = True
    paragraph.add_run().add_picture(BytesIO(image_content), width=width, height=height)


def build_paper_docx(
    paper: dict[str, Any],
    document_names: dict[str, str],
    image_bytes_by_key: dict[str, bytes] | None = None,
) -> bytes:
    image_bytes_by_key = image_bytes_by_key or {}
    document = Document()
    section = document.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.85)
    section.right_margin = Inches(0.85)
    section.header_distance = Inches(0.35)
    section.footer_distance = Inches(0.35)

    styles = document.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    for name, size, color, before, after in (
        ("Title", 24, NAVY, 0, 8),
        ("Heading 1", 16, BLUE, 18, 10),
        ("Heading 2", 13, BLUE, 14, 7),
    ):
        style = styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.color.rgb = color
        style.font.bold = True
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)

    header = section.header.paragraphs[0]
    header.text = f"生产培训考试 · {paper['name']} · V{paper['version_number']}"
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in header.runs:
        _set_font(run, 9, color=MUTED)
    _add_page_number(section.footer.paragraphs[0])

    title = document.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_font(title.add_run(paper["name"]), 24, bold=True, color=NAVY)
    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_after = Pt(18)
    _set_font(subtitle.add_run(f"生产培训考试试卷 · V{paper['version_number']}"), 12, color=MUTED)

    meta = document.add_table(rows=2, cols=4)
    meta.style = "Table Grid"
    meta_rows = [
        ("总分", f"{paper['total_score']:g} 分", "合格分", f"{paper['passing_score']:g} 分"),
        ("题目数", f"{len(paper['questions'])} 题", "试卷状态", paper["status"]),
    ]
    for row, values in zip(meta.rows, meta_rows):
        for index, (cell, value) in enumerate(zip(row.cells, values)):
            cell.text = value
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if index % 2 == 0:
                _shade_cell(cell, LIGHT_FILL)
            for run in cell.paragraphs[0].runs:
                _set_font(run, 10.5, bold=index % 2 == 0, color=NAVY if index % 2 == 0 else None)
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_table_geometry(meta, [1200, 3480, 1200, 3480])

    identity = document.add_paragraph()
    identity.paragraph_format.space_before = Pt(16)
    identity.paragraph_format.space_after = Pt(10)
    identity.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_font(identity.add_run("姓名：_______________    工号：_______________    班组：_______________"), 11)
    note = document.add_paragraph()
    note.paragraph_format.space_after = Pt(12)
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_font(note.add_run("请按题目要求作答；提交前检查是否存在漏答。"), 10, color=MUTED)

    question_num_id = _add_numbering(document, "decimal", "%1.", 360, 360)
    for section_name, items in _group_questions(paper["questions"]):
        section_score = sum(float(item.get("score", 0)) for item in items)
        heading = document.add_paragraph(style="Heading 1")
        _set_font(heading.add_run(f"{section_name}（共 {len(items)} 题，{section_score:g} 分）"), 16, bold=True, color=BLUE)
        for item in items:
            snapshot = item.get("snapshot", {})
            _add_question_image(document, snapshot, image_bytes_by_key)
            question = document.add_paragraph()
            question.paragraph_format.keep_with_next = bool(snapshot.get("options"))
            question.paragraph_format.space_before = Pt(6)
            question.paragraph_format.space_after = Pt(5)
            _apply_numbering(question, question_num_id)
            _set_font(question.add_run(snapshot.get("stem", "")), 11, bold=True)
            score_run = question.add_run(f"  （{float(item.get('score', 0)):g} 分）")
            _set_font(score_run, 10, color=MUTED)
            for option in snapshot.get("options", []):
                option_paragraph = document.add_paragraph()
                option_paragraph.paragraph_format.left_indent = Inches(0.28)
                option_paragraph.paragraph_format.first_line_indent = Inches(-0.02)
                option_paragraph.paragraph_format.space_after = Pt(3)
                key = option.get("key", "")
                text = option.get("text") or option.get("content") or ""
                _set_font(option_paragraph.add_run(f"{key}. {text}"), 10.5)
            if snapshot.get("question_type") in {"fill_blank", "short_answer"}:
                lines = 2 if snapshot.get("question_type") == "fill_blank" else 4
                for _ in range(lines):
                    blank = document.add_paragraph("____________________________________________________________________")
                    blank.paragraph_format.left_indent = Inches(0.28)
                    blank.paragraph_format.space_after = Pt(3)
                    for run in blank.runs:
                        _set_font(run, 10, color=MUTED)

    separator = document.add_paragraph()
    separator.paragraph_format.space_before = Pt(14)
    separator.paragraph_format.space_after = Pt(8)
    answer_title = document.add_paragraph(style="Title")
    answer_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_font(answer_title.add_run("参考答案与解析"), 22, bold=True, color=NAVY)
    warning = document.add_paragraph()
    warning.alignment = WD_ALIGN_PARAGRAPH.CENTER
    warning.paragraph_format.space_after = Pt(14)
    _set_font(warning.add_run("本部分供培训管理人员阅卷和复盘使用。"), 10, color=MUTED)

    answer_num_id = _add_numbering(document, "decimal", "%1.", 360, 360)
    for item in paper["questions"]:
        snapshot = item.get("snapshot", {})
        answer = document.add_paragraph()
        answer.paragraph_format.space_before = Pt(8)
        answer.paragraph_format.space_after = Pt(4)
        _apply_numbering(answer, answer_num_id)
        _set_font(answer.add_run(f"答案：{_answer_text(snapshot.get('answer', {}))}"), 11, bold=True, color=NAVY)
        accepted = snapshot.get("accepted_answers") or []
        if accepted:
            accepted_paragraph = document.add_paragraph()
            accepted_paragraph.paragraph_format.left_indent = Inches(0.25)
            _set_font(accepted_paragraph.add_run(f"可接受答案：{'；'.join(map(str, accepted))}"), 10.5)
        analysis = document.add_paragraph()
        analysis.paragraph_format.left_indent = Inches(0.25)
        _set_font(analysis.add_run("解析："), 10.5, bold=True)
        _set_font(analysis.add_run(snapshot.get("analysis") or "暂无解析"), 10.5)
        source_id = snapshot.get("source_document_id")
        source_parts = []
        if source_id:
            source_parts.append(document_names.get(source_id, "来源资料已归档"))
        if snapshot.get("source_page"):
            source_parts.append(f"第 {snapshot['source_page']} 页")
        if snapshot.get("source_quote"):
            source_parts.append(f"原文：{snapshot['source_quote']}")
        if source_parts:
            source = document.add_paragraph()
            source.paragraph_format.left_indent = Inches(0.25)
            source.paragraph_format.space_after = Pt(6)
            _set_font(source.add_run("来源：" + " · ".join(source_parts)), 9.5, color=MUTED)

    output = BytesIO()
    document.save(output)
    return output.getvalue()


def inspect_exported_paper_docx(content: bytes) -> dict[str, Any]:
    document = Document(BytesIO(content))
    paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    answer_index = next((index for index, text in enumerate(paragraphs) if ANSWER_HEADING in text), None)
    question_texts = paragraphs[:answer_index] if answer_index is not None else paragraphs
    answer_texts = paragraphs[answer_index + 1 :] if answer_index is not None else []
    questions = [text for text in question_texts if QUESTION_SCORE_PATTERN.search(text)]
    joined = "\n".join(paragraphs)
    return {
        "question_count": len(questions),
        "answer_count": sum(1 for text in answer_texts if text.startswith(ANSWER_PREFIX)),
        "section_count": len(document.sections),
        "image_count": len(document.inline_shapes),
        "has_answer_heading": answer_index is not None,
        "has_question_mark_garbage": "????" in joined or "\ufffd" in joined,
        "has_image_url_text": "memory://" in joined or "/api/storage/objects" in joined or "://" in joined,
        "bad_question_stems": [text for text in questions if QUESTION_PAGE_PREFIX_PATTERN.search(text)],
    }
