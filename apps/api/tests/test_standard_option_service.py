from app.services.standard_option_service import (
    OptionCompressor,
    OptionHardValidator,
    StandardClauseAtomizer,
    StandardTextCleaner,
)


def _codes(issues: list[dict]) -> set[str]:
    return {issue["code"] for issue in issues}


def test_standard_text_cleaner_splits_mixed_numbered_clauses():
    text = "目视外观无脏污，里布无暗纹，无 3.手顶内袋边位不爆边，目视内观无 脏污，无线头 8.手带眼转缝位一圈不跳针，无线头"

    clauses = StandardTextCleaner().split_numbered_clauses(text)

    assert any("手顶内袋边位不爆边" in clause for clause in clauses)
    assert any("手带眼转缝位一圈不跳针" in clause for clause in clauses)
    assert all(not clause.startswith(("3.", "8.")) for clause in clauses)


def test_standard_clause_atomizer_outputs_atomic_clauses():
    atoms = StandardClauseAtomizer().atomize("8.手带眼转缝位一圈不跳针，无线头，包边不暴口，不空边。")

    assert {"part": "转缝位", "check_item": "跳针", "requirement": "不跳针", "source_text": "手带眼转缝位一圈不跳针"} in atoms
    assert any(atom["requirement"] == "无线头" for atom in atoms)
    assert all("，" not in atom["requirement"] for atom in atoms)


def test_option_compressor_shortens_long_standard_clause():
    compressed = OptionCompressor().compress(
        "手带眼转缝位一圈不跳针，无线头，包边不暴口，不空边",
        max_length=20,
    )

    assert compressed == "转缝位不跳针"


def test_option_hard_validator_rejects_bad_options_and_accepts_short_labels():
    issues = OptionHardValidator.validate_options(
        [
            {"key": "A", "content": "1.手带眼转缝位一圈不跳针"},
            {"key": "B", "content": "目视外观无脏污，里布无暗纹，手顶内袋边位不爆边，目视内观无脏污，无线头"},
            {"key": "C", "content": "包边不暴口，不空边，无线头，转缝位不跳针"},
            {"key": "D", "content": "目视内观无 脏污"},
        ],
        max_length=30,
    )

    codes = _codes(issues)
    assert "REJECTED_OPTION_CONTAINS_NUMBERED_CLAUSE" in codes
    assert "REJECTED_OPTION_TOO_LONG" in codes
    assert "REJECTED_OPTION_TOO_MANY_CLAUSES" in codes
    assert "REJECTED_OPTION_OCR_NOISE" in codes

    assert OptionHardValidator.validate_options(
        [
            {"key": "A", "content": "转缝位不跳针"},
            {"key": "B", "content": "边缘位置对齐"},
            {"key": "C", "content": "表面无污渍"},
            {"key": "D", "content": "标识清晰可辨"},
        ],
        max_length=30,
    ) == []


def test_option_hard_validator_rejects_length_limits_for_normal_and_image_options():
    normal_issues = OptionHardValidator.validate_options(
        [{"key": "A", "content": "手带眼转缝位一圈不跳针无线头包边不暴口不空边边位平整外观无脏污"}],
        max_length=30,
    )
    image_issues = OptionHardValidator.validate_options(
        [{"key": "A", "content": "手带眼转缝位一圈不跳针无线头包边不暴口边位平整"}],
        max_length=20,
    )

    assert "REJECTED_OPTION_TOO_LONG" in _codes(normal_issues)
    assert "REJECTED_OPTION_TOO_LONG" in _codes(image_issues)
