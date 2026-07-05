"""Standard text cleanup, atomization, and option hard validation."""

from __future__ import annotations

import re
import string
from dataclasses import dataclass
from typing import Any

REJECTED_OPTION_TOO_LONG = "REJECTED_OPTION_TOO_LONG"
REJECTED_OPTION_CONTAINS_NUMBERED_CLAUSE = "REJECTED_OPTION_CONTAINS_NUMBERED_CLAUSE"
REJECTED_OPTION_TOO_MANY_CLAUSES = "REJECTED_OPTION_TOO_MANY_CLAUSES"
REJECTED_OPTION_NOT_ATOMIC = "REJECTED_OPTION_NOT_ATOMIC"
REJECTED_OPTION_OCR_NOISE = "REJECTED_OPTION_OCR_NOISE"
REJECTED_OPTION_NOT_HOMOGENEOUS = "REJECTED_OPTION_NOT_HOMOGENEOUS"

NUMBERED_CLAUSE_RE = re.compile(
    r"(^|[\s。；;，,、])([（(]?\s*(?:\d{1,2}|[一二三四五六七八九十])\s*[）).、．]\s*)(?!\d)"
)
LEADING_NUMBERED_CLAUSE_RE = re.compile(
    r"^\s*[（(]?\s*(?:\d{1,2}|[一二三四五六七八九十])\s*[）).、．]\s*(?!\d)\S+"
)
INTERNAL_NUMBERED_CLAUSE_RE = re.compile(
    r"[\s。；;，,、][（(]?\s*(?:\d{1,2}|[一二三四五六七八九十])\s*[）).、．]\s*(?!\d)\S+"
)

PART_TOKENS = (
    "手带眼",
    "转缝位",
    "包边",
    "内袋",
    "袋口",
    "后幅",
    "拉链",
    "拉尾",
    "织唛",
    "内唛",
    "里布",
    "内观",
    "外观",
    "剪口",
    "边缘",
    "边位",
    "表面",
    "缝位",
    "车缝",
    "暗线",
    "刺绣",
    "磁铁扣",
    "标识",
    "型号",
    "尺寸",
)
CHECK_TOKENS = (
    "脏污",
    "暗纹",
    "爆边",
    "暴口",
    "空边",
    "跳针",
    "线头",
    "断线",
    "松线",
    "散口",
    "破损",
    "错位",
    "色差",
    "抽纱",
    "褶皱",
    "卡顿",
    "平整",
    "牢固",
    "清晰",
    "顺畅",
    "一致",
    "正确",
    "居中",
)
REQUIREMENT_MARKERS = ("无", "不", "不得", "不能", "正确", "平整", "一致", "清晰", "顺畅", "牢固", "符合", "到位", "范围")
COMMA_CHARS = "，,、；;"


def _issue(code: str, field: str, reason: str) -> dict[str, Any]:
    return {"code": code, "field": field, "reason": reason, "repairable": False}


def visible_length(value: str) -> int:
    """Count option-visible content, ignoring spaces and punctuation."""
    text = re.sub(r"\s+", "", value or "")
    count = 0
    for char in text.translate(str.maketrans("", "", string.punctuation + "，。！？、；：“”‘’（）【】《》—－-~～")):
        count += 2 if ord(char) < 128 else 1
    return count


def normalize_for_compare(value: str) -> str:
    return re.sub(r"[\s，。！？、；：“”‘’（）【】《》,.!?;:'\"()[\]{}<>-]+", "", value or "").lower()


class StandardTextCleaner:
    """Clean OCR-ish standard text and split numbered clauses."""

    def clean(self, text: str) -> str:
        value = str(text or "")
        value = value.replace("\u3000", " ").replace("\xa0", " ")
        value = re.sub(r"[\r\n\t]+", " ", value)
        value = re.sub(r"\s*([，,。；;：:、])\s*", r"\1", value)
        value = re.sub(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])", r"\1\2", value)
        value = re.sub(r"\s+", " ", value).strip()
        value = self.repair_mixed_numbering(value)
        return value.strip(" ;；")

    def repair_mixed_numbering(self, text: str) -> str:
        value = str(text or "")
        value = re.sub(r"\b([A-Za-z])\s+(\d+[A-Za-z0-9-]*)\b", r"\1\2", value)
        value = NUMBERED_CLAUSE_RE.sub(lambda m: f"{m.group(1).rstrip()}\n{m.group(2).strip()} ", value)
        value = re.sub(r"\n+", "\n", value)
        return value.strip()

    def split_numbered_clauses(self, text: str) -> list[str]:
        cleaned = self.clean(text)
        if not cleaned:
            return []
        if "\n" not in cleaned and LEADING_NUMBERED_CLAUSE_RE.search(cleaned):
            cleaned = NUMBERED_CLAUSE_RE.sub(lambda m: f"{m.group(1).rstrip()}\n{m.group(2).strip()} ", cleaned)
        parts = [self.strip_numbering(part) for part in cleaned.splitlines()]
        if len(parts) <= 1:
            parts = [self.strip_numbering(part) for part in re.split(r"(?<=。)|(?<=；)|(?<=;)", cleaned)]
        return [part.strip(" ，,。；;、") for part in parts if visible_length(part) >= 2]

    def strip_numbering(self, text: str) -> str:
        value = str(text or "").strip()
        value = re.sub(r"^\s*[（(]?\s*(?:\d{1,2}|[一二三四五六七八九十])\s*[）).、．]\s*(?!\d)", "", value)
        value = re.sub(r"^第\s*\d+\s*(页|項|项|条|目)\s*", "", value)
        return value.strip()


@dataclass(frozen=True)
class AtomicClause:
    part: str
    check_item: str
    requirement: str
    source_text: str

    def to_dict(self) -> dict[str, str]:
        return {
            "part": self.part,
            "check_item": self.check_item,
            "requirement": self.requirement,
            "source_text": self.source_text,
        }


class StandardClauseAtomizer:
    """Split long standard clauses into inspectable atomic clauses."""

    def __init__(self, cleaner: StandardTextCleaner | None = None) -> None:
        self.cleaner = cleaner or StandardTextCleaner()

    def atomize(self, text: str) -> list[dict[str, str]]:
        atoms: list[AtomicClause] = []
        current_part = ""
        for clause in self.cleaner.split_numbered_clauses(text):
            for unit in self._split_clause_units(clause):
                source = unit.strip(" ，,。；;、")
                if visible_length(source) < 2 or source in {"无", "不", "不得"}:
                    continue
                part = self._extract_part(source) or current_part
                if part:
                    current_part = part
                check_item = self._extract_check_item(source)
                requirement = self._extract_requirement(source, part, check_item)
                if not requirement or visible_length(requirement) < 2:
                    continue
                atoms.append(AtomicClause(part=part, check_item=check_item, requirement=requirement, source_text=source))
        return [atom.to_dict() for atom in atoms]

    def _split_clause_units(self, clause: str) -> list[str]:
        cleaned = self.cleaner.strip_numbering(self.cleaner.clean(clause))
        if not cleaned:
            return []
        units = [cleaned]
        if sum(cleaned.count(char) for char in COMMA_CHARS) >= 1:
            raw_parts = [part.strip(" ，,。；;、") for part in re.split(r"[，,、；;]", cleaned) if part.strip(" ，,。；;、")]
            if raw_parts and all(visible_length(part) >= 2 for part in raw_parts):
                units = raw_parts
        merged: list[str] = []
        pending = ""
        for unit in units:
            if unit in {"无", "不", "不得", "不能"}:
                pending = unit
                continue
            if pending:
                unit = pending + unit
                pending = ""
            merged.append(unit)
        return merged

    def _extract_part(self, text: str) -> str:
        if "转缝位" in text:
            return "转缝位"
        hits = [token for token in PART_TOKENS if token in text]
        if not hits:
            return ""
        hits.sort(key=len, reverse=True)
        return hits[0]

    def _extract_check_item(self, text: str) -> str:
        hits = [token for token in CHECK_TOKENS if token in text]
        if not hits:
            return ""
        hits.sort(key=len, reverse=True)
        return hits[0]

    def _extract_requirement(self, text: str, part: str, check_item: str) -> str:
        value = text.strip(" ，,。；;、")
        if part and value.startswith(part):
            value = value[len(part) :].strip(" 的：:，,、")
        value = re.sub(r"^(一圈|边位|位置|部位|目视|检查|确认|要求|标准|需|需要|应|为|是)+", "", value)
        if part == "转缝位" and "不跳针" in text:
            return "不跳针"
        if check_item:
            marker_match = re.search(rf"(无|不|不得|不能).{{0,4}}{re.escape(check_item)}", text)
            if marker_match:
                return marker_match.group(0)
        for marker in REQUIREMENT_MARKERS:
            index = value.find(marker)
            if index >= 0:
                return value[index:].strip(" ，,。；;、")
        return value


class OptionCompressor:
    """Compress raw standard text into short exam-style option labels."""

    def __init__(self, atomizer: StandardClauseAtomizer | None = None) -> None:
        self.atomizer = atomizer or StandardClauseAtomizer()
        self.cleaner = self.atomizer.cleaner

    def compress(self, text: str, *, max_length: int) -> str | None:
        cleaned = self._basic_clean(text)
        if not cleaned:
            return None
        if self._is_short_atomic(cleaned, max_length=max_length):
            return cleaned
        candidates = self._candidate_labels(cleaned)
        for candidate in candidates:
            candidate = self._basic_clean(candidate)
            if self._is_short_atomic(candidate, max_length=max_length):
                return candidate
        return None

    def compress_or_original(self, text: str, *, max_length: int) -> str:
        compressed = self.compress(text, max_length=max_length)
        return compressed if compressed is not None else self._basic_clean(text)

    def _candidate_labels(self, cleaned: str) -> list[str]:
        labels: list[str] = []
        for atom in self.atomizer.atomize(cleaned):
            part = atom.get("part", "")
            requirement = atom.get("requirement", "")
            check_item = atom.get("check_item", "")
            if part == "转缝位" and "不跳针" in requirement:
                labels.append("转缝位不跳针")
            if part and requirement:
                labels.append(f"{part}{requirement}")
            if requirement:
                labels.append(requirement)
            if part and check_item:
                prefix = "无" if f"无{check_item}" in atom.get("source_text", "") else "不" if f"不{check_item}" in atom.get("source_text", "") else ""
                labels.append(f"{part}{prefix}{check_item}")
        first = re.split(r"[，,、；;\n]", cleaned)[0].strip(" ，,。；;、")
        labels.append(first)
        labels.append(cleaned)
        deduped: list[str] = []
        seen: set[str] = set()
        for label in labels:
            value = self._basic_clean(label)
            key = normalize_for_compare(value)
            if key and key not in seen:
                deduped.append(value)
                seen.add(key)
        return deduped

    def _basic_clean(self, text: str) -> str:
        value = self.cleaner.strip_numbering(self.cleaner.clean(text))
        value = re.sub(r"(?<![A-Za-z0-9])A\d+[A-Z0-9-]*(?![A-Za-z0-9])", "", value, flags=re.IGNORECASE)
        value = re.sub(r"^(产品|该产品|对应|相关|检验|检查|确认|要求|标准|应|需|需要|必须|为|是|目视)+", "", value)
        value = value.replace("手带眼转缝位一圈", "转缝位")
        value = value.replace("手带眼", "")
        value = value.replace("一圈", "")
        value = re.sub(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])", r"\1\2", value)
        value = re.sub(r"\s+", " ", value)
        return value.strip(" ：:，,、；;。.")

    def _is_short_atomic(self, text: str, *, max_length: int) -> bool:
        if not text or visible_length(text) > max_length:
            return False
        if "\n" in text or NUMBERED_CLAUSE_RE.search(text):
            return False
        if sum(text.count(char) for char in COMMA_CHARS) > 2:
            return False
        if OptionHardValidator.looks_like_ocr_noise(text):
            return False
        if OptionHardValidator.too_many_parts_or_checks(text):
            return False
        return True


class OptionHardValidator:
    """Reject options that look like raw standard clauses rather than exam options."""

    @classmethod
    def validate_options(cls, options: list[dict[str, Any]], *, max_length: int, field: str = "options") -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        texts = [str(option.get("content") or option.get("text") or "").strip() for option in options]
        for index, text in enumerate(texts):
            option_key = str(options[index].get("key") or index)
            option_field = f"{field}.{option_key}"
            if visible_length(text) > max_length:
                issues.append(_issue(REJECTED_OPTION_TOO_LONG, option_field, f"选项超过{max_length}个中文字符限制"))
            if "\n" in text or LEADING_NUMBERED_CLAUSE_RE.search(text) or INTERNAL_NUMBERED_CLAUSE_RE.search(text):
                issues.append(_issue(REJECTED_OPTION_CONTAINS_NUMBERED_CLAUSE, option_field, "选项包含编号条款"))
            if sum(text.count(char) for char in COMMA_CHARS) > 2:
                issues.append(_issue(REJECTED_OPTION_TOO_MANY_CLAUSES, option_field, "选项拼接了过多条款"))
            if cls.too_many_parts_or_checks(text):
                issues.append(_issue(REJECTED_OPTION_NOT_ATOMIC, option_field, "选项混入多个部位或多个检查项"))
            if cls.looks_like_ocr_noise(text):
                issues.append(_issue(REJECTED_OPTION_OCR_NOISE, option_field, "选项疑似包含 OCR 残片"))
        issues.extend(cls._homogeneous_issues(texts, field=field))
        return issues

    @staticmethod
    def looks_like_ocr_noise(text: str) -> bool:
        value = str(text or "")
        if re.search(r"�|□|■|▯|▢", value):
            return True
        if INTERNAL_NUMBERED_CLAUSE_RE.search(value):
            return True
        if re.search(r"[\u4e00-\u9fff]\s+[\u4e00-\u9fff]", value):
            return True
        if re.search(r"(无|不|不得)\s*$", value):
            return True
        return bool(re.search(r"\b[a-zA-Z]\s+[a-zA-Z]\s+[a-zA-Z]\b", value) and visible_length(value) > 30)

    @staticmethod
    def too_many_parts_or_checks(text: str) -> bool:
        value = str(text or "")
        part_hits = {token for token in PART_TOKENS if token in value}
        check_hits = {token for token in CHECK_TOKENS if token in value}
        if len(part_hits) >= 3 or len(check_hits) >= 3:
            return True
        if len(part_hits) >= 2 and len(check_hits) >= 2:
            return True
        return False

    @classmethod
    def _homogeneous_issues(cls, texts: list[str], *, field: str) -> list[dict[str, Any]]:
        normalized = [text for text in texts if normalize_for_compare(text)]
        if len(normalized) < 2:
            return []
        lengths = [visible_length(text) for text in normalized]
        if min(lengths) > 0 and max(lengths) > 12 and max(lengths) > min(lengths) * 3 + 8:
            return [_issue(REJECTED_OPTION_NOT_HOMOGENEOUS, field, "选项之间长度差异过大")]
        categories = {cls._category(text) for text in normalized}
        categories.discard("generic")
        if "boolean" in categories:
            return [_issue(REJECTED_OPTION_NOT_HOMOGENEOUS, field, "选项不能混入判断题式内容")]
        if "numeric" in categories and len(categories) > 1:
            return [_issue(REJECTED_OPTION_NOT_HOMOGENEOUS, field, "数值选项不能与非数值选项混用")]
        return []

    @staticmethod
    def _category(text: str) -> str:
        value = str(text or "").strip().lower()
        norm = normalize_for_compare(value)
        if norm in {"是", "否", "正确", "错误", "对", "错", "true", "false", "yes", "no"}:
            return "boolean"
        if re.search(r"\d+(?:\.\d+)?\s*(mm|cm|m|次|times|pcs|%)?", value, flags=re.IGNORECASE):
            return "numeric"
        if any(token in value for token in ("位置", "部位", "边位", "居中", "方向")):
            return "position"
        if any(token in value for token in CHECK_TOKENS):
            return "requirement"
        return "generic"
