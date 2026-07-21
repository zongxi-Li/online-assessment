"""Explicit text candidate generation modes."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TextGenerationMode(str, Enum):
    TEXT_BINARY_SINGLE = "TEXT_BINARY_SINGLE"
    TEXT_FOUR_CHOOSE_TWO = "TEXT_FOUR_CHOOSE_TWO"


class QuestionGenerationDifficulty(str, Enum):
    STANDARD = "STANDARD"
    EASY = "EASY"


def normalize_question_generation_difficulty(
    difficulty: str | QuestionGenerationDifficulty | None,
) -> QuestionGenerationDifficulty:
    if difficulty is None:
        return QuestionGenerationDifficulty.STANDARD
    value = str(difficulty.value if isinstance(difficulty, QuestionGenerationDifficulty) else difficulty).strip().upper()
    try:
        return QuestionGenerationDifficulty(value)
    except ValueError as exc:
        raise ValueError(f"invalid difficulty: {difficulty}") from exc


LEGACY_TEXT_SINGLE_FOUR = "LEGACY_TEXT_SINGLE_FOUR"


@dataclass(frozen=True)
class TextGenerationModeSpec:
    generation_mode: str
    question_type: str
    option_count: int
    correct_answer_count: int
    required_selection_count: int
    multiple_choice_scoring: str = "ALL_OR_NOTHING"
    persist_generation_mode: bool = True

    @property
    def scoring_mode(self) -> str:
        return self.multiple_choice_scoring


TEXT_GENERATION_MODE_SPECS: dict[str, TextGenerationModeSpec] = {
    TextGenerationMode.TEXT_BINARY_SINGLE.value: TextGenerationModeSpec(
        generation_mode=TextGenerationMode.TEXT_BINARY_SINGLE.value,
        question_type="single_choice",
        option_count=2,
        correct_answer_count=1,
        required_selection_count=1,
    ),
    TextGenerationMode.TEXT_FOUR_CHOOSE_TWO.value: TextGenerationModeSpec(
        generation_mode=TextGenerationMode.TEXT_FOUR_CHOOSE_TWO.value,
        question_type="multiple_choice",
        option_count=4,
        correct_answer_count=2,
        required_selection_count=2,
        multiple_choice_scoring="ALL_OR_NOTHING",
    ),
}


LEGACY_TEXT_SINGLE_FOUR_SPEC = TextGenerationModeSpec(
    generation_mode=LEGACY_TEXT_SINGLE_FOUR,
    question_type="single_choice",
    option_count=4,
    correct_answer_count=1,
    required_selection_count=1,
    multiple_choice_scoring="ALL_OR_NOTHING",
    persist_generation_mode=False,
)


def normalize_text_generation_mode(mode: str | TextGenerationMode | None) -> str | None:
    if mode is None:
        return None
    value = str(mode.value if isinstance(mode, TextGenerationMode) else mode).strip().upper()
    return value or None


def get_text_generation_mode_spec(mode: str | TextGenerationMode) -> TextGenerationModeSpec:
    normalized = normalize_text_generation_mode(mode)
    if normalized not in TEXT_GENERATION_MODE_SPECS:
        raise ValueError(f"invalid generation_mode: {mode}")
    return TEXT_GENERATION_MODE_SPECS[normalized]


def get_legacy_text_single_four_spec() -> TextGenerationModeSpec:
    return LEGACY_TEXT_SINGLE_FOUR_SPEC


def resolve_required_selection_count(question_type: str | None, stored_value: int | None) -> int | None:
    if stored_value is not None:
        return stored_value
    if question_type in {"single_choice", "scenario_choice"}:
        return 1
    return None
