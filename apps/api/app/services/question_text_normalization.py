"""Normalize model-facing wording before it becomes public question content."""

from __future__ import annotations

import re

_META_STEM_PREFIX = re.compile(
    "^\\s*(?:\\u8bf7)?(?:\\u6839\\u636e|\\u57fa\\u4e8e)\\s*"
    "(?:\\u4e0a\\u8ff0|\\u4ee5\\u4e0a|\\u6240\\u7ed9|\\u7ed9\\u5b9a|\\u4ee5\\u4e0b)?\\s*"
    "(?:\\u77e5\\u8bc6\\u5757|\\u8d44\\u6599|\\u6750\\u6599|\\u4fe1\\u606f|\\u5185\\u5bb9)"
    "(?:\\u4e2d?\\u7684?\\u8981\\u6c42)?\\s*[,\\uff0c:\\uff1a\\u3002]?\\s*",
    re.IGNORECASE,
)


def normalize_public_question_stem(value: str | None) -> str:
    """Remove internal source/process wording from an otherwise valid stem."""

    original = str(value or "").strip()
    if not original:
        return original
    normalized = _META_STEM_PREFIX.sub("", original, count=1).strip()
    return normalized or original
