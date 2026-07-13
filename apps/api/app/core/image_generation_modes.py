"""Explicit image candidate generation modes."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ImageGenerationMode(str, Enum):
    IMAGE_BINARY_SINGLE = "IMAGE_BINARY_SINGLE"
    IMAGE_FOUR_CHOOSE_TWO = "IMAGE_FOUR_CHOOSE_TWO"


LEGACY_IMAGE_SINGLE_FOUR = "LEGACY_IMAGE_SINGLE_FOUR"


@dataclass(frozen=True)
class ImageGenerationModeSpec:
    generation_mode: str
    image_question_mode: str
    question_type: str
    option_count: int
    correct_answer_count: int
    required_selection_count: int
    persist_generation_mode: bool = True


IMAGE_GENERATION_MODE_SPECS: dict[str, ImageGenerationModeSpec] = {
    ImageGenerationMode.IMAGE_BINARY_SINGLE.value: ImageGenerationModeSpec(
        generation_mode=ImageGenerationMode.IMAGE_BINARY_SINGLE.value,
        image_question_mode="IMAGE_TO_TEXT",
        question_type="single_choice",
        option_count=2,
        correct_answer_count=1,
        required_selection_count=1,
    ),
    ImageGenerationMode.IMAGE_FOUR_CHOOSE_TWO.value: ImageGenerationModeSpec(
        generation_mode=ImageGenerationMode.IMAGE_FOUR_CHOOSE_TWO.value,
        image_question_mode="IMAGE_TO_TEXT",
        question_type="multiple_choice",
        option_count=4,
        correct_answer_count=2,
        required_selection_count=2,
    ),
}


LEGACY_IMAGE_SINGLE_FOUR_SPEC = ImageGenerationModeSpec(
    generation_mode=LEGACY_IMAGE_SINGLE_FOUR,
    image_question_mode="IMAGE_TO_TEXT",
    question_type="single_choice",
    option_count=4,
    correct_answer_count=1,
    required_selection_count=1,
    persist_generation_mode=False,
)


def normalize_image_generation_mode(mode: str | ImageGenerationMode | None) -> str | None:
    if mode is None:
        return None
    value = str(mode.value if isinstance(mode, ImageGenerationMode) else mode).strip().upper()
    return value or None


def get_image_generation_mode_spec(mode: str | ImageGenerationMode) -> ImageGenerationModeSpec:
    normalized = normalize_image_generation_mode(mode)
    if normalized not in IMAGE_GENERATION_MODE_SPECS:
        raise ValueError(f"invalid image generation_mode: {mode}")
    return IMAGE_GENERATION_MODE_SPECS[normalized]


def get_legacy_image_single_four_spec() -> ImageGenerationModeSpec:
    return LEGACY_IMAGE_SINGLE_FOUR_SPEC
