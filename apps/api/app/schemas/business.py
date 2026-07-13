"""Question, Paper, Exam, Grading, Learning Schema"""

import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.image_generation_modes import get_image_generation_mode_spec, normalize_image_generation_mode
from app.core.text_generation_modes import get_text_generation_mode_spec, normalize_text_generation_mode


def _parse_json_field(v: Any, default: Any = None) -> Any:
    """将 JSON 字符串解析为 Python 对象"""
    if default is None:
        default = []
    if v is None:
        return default
    if isinstance(v, (list, dict)):
        return v
    if isinstance(v, str):
        try:
            return json.loads(v)
        except (json.JSONDecodeError, TypeError):
            return default
    return default


def _get_candidate_generation_mode_spec(mode: str | None):
    normalized_text = normalize_text_generation_mode(mode)
    if normalized_text is not None:
        try:
            return get_text_generation_mode_spec(normalized_text)
        except ValueError:
            pass
    normalized_image = normalize_image_generation_mode(mode)
    if normalized_image is not None:
        return get_image_generation_mode_spec(normalized_image)
    return None


# ===== Question =====
class QuestionCreate(BaseModel):
    course_id: str | None = None
    workshop_id: str | None = None
    question_type: str
    stem: str
    options: list[dict[str, Any]] = []
    answer: str
    accepted_answers: list[str] = []
    analysis: str | None = None
    difficulty: float = 0.5
    cognitive_level: str | None = None
    score: float = 1.0
    required_selection_count: int | None = Field(default=None, ge=1)
    knowledge_point_ids: list[str] = []
    tags: list[str] = []


class QuestionUpdate(BaseModel):
    stem: str | None = None
    options: list[dict[str, Any]] | None = None
    answer: str | None = None
    accepted_answers: list[str] | None = None
    analysis: str | None = None
    difficulty: float | None = None
    cognitive_level: str | None = None
    score: float | None = None
    required_selection_count: int | None = Field(default=None, ge=1)
    knowledge_point_ids: list[str] | None = None
    tags: list[str] | None = None


class QuestionOut(BaseModel):
    id: str
    course_id: str | None
    workshop_id: str | None = None
    question_type: str
    stem: str
    options: list[dict[str, Any]] = []
    answer: str
    accepted_answers: list[str] = []
    analysis: str | None
    difficulty: float
    cognitive_level: str | None
    score: float
    status: str
    current_version: int
    source: str
    source_document_id: str | None = None
    source_document_version_id: str | None = None
    source_page: int | None = None
    source_quote: str | None = None
    source_section_title: str | None = None
    generation_provider: str | None = None
    generation_model: str | None = None
    generation_prompt_version: str | None = None
    generation_time: datetime | None = None
    is_ai_generated: bool = False
    manually_modified: bool = False
    required_selection_count: int | None = None
    knowledge_point_ids: list[str] = []
    tags: list[str] = []
    quality_score: float | None = None
    usage_count: int
    correct_rate: float | None = None
    created_at: datetime | None = None

    @field_validator("accepted_answers", "knowledge_point_ids", "tags", mode="before")
    @classmethod
    def parse_list_field(cls, v):
        return _parse_json_field(v, [])

    model_config = {"from_attributes": True}


QUESTION_GENERATION_TASK_STATUSES = {
    "PENDING",
    "PROCESSING",
    "VALIDATING",
    "PENDING_REVIEW",
    "REVIEWING",
    "READY_TO_PUBLISH",
    "PUBLISHING",
    "COMPLETED",
    "PARTIALLY_COMPLETED",
    "FAILED",
}

GENERATED_QUESTION_CANDIDATE_STATUSES = {
    "DRAFT",
    "VALIDATING",
    "PENDING_REVIEW",
    "APPROVED",
    "REJECTED",
    "FAILED",
    "PUBLISHED",
}

QUESTION_CANDIDATE_VALIDATION_STATUSES = {
    "PENDING",
    "PASSED",
    "FAILED",
}


class QuestionGenerationTaskCreate(BaseModel):
    workshop_id: str | None = None
    course_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    knowledge_point_ids: list[str] = Field(default_factory=list)
    question_type: str = "document_ai"
    count: int = 0
    difficulty_min: float = 0.3
    difficulty_max: float = 0.7
    style_profile_id: str | None = None


class QuestionGenerationTaskOut(BaseModel):
    id: str
    workshop_id: str | None = None
    course_id: str | None = None
    paper_id: str | None = None
    paper_version_id: str | None = None
    status: str
    progress: int
    stage: str
    question_type: str
    count: int
    generated_count: int
    accepted_count: int
    total_candidate_count: int = 0
    passed_candidate_count: int = 0
    failed_candidate_count: int = 0
    error_message: str | None
    model_used: str | None
    created_by: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict, validation_alias="metadata_json")
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @field_validator("metadata", mode="before")
    @classmethod
    def parse_metadata(cls, v):
        return _parse_json_field(v, {})

    model_config = {"from_attributes": True, "populate_by_name": True}


class GeneratedQuestionCandidateCreate(BaseModel):
    source_document_id: str | None = None
    question_type: str
    stem: str
    options: list[dict[str, Any]] = Field(default_factory=list)
    correct_answers: list[Any] = Field(default_factory=list)
    generation_mode: str | None = None
    required_selection_count: int | None = Field(default=None, ge=1)
    status: str = "DRAFT"
    validation_status: str = "PENDING"
    validation_result: dict[str, Any] = Field(default_factory=dict)
    generation_attempts: int = 0
    knowledge_point_ids: list[str] = Field(default_factory=list)
    source_evidence: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value):
        normalized = value.upper()
        if normalized not in GENERATED_QUESTION_CANDIDATE_STATUSES:
            raise ValueError("候选题状态非法")
        return normalized

    @field_validator("validation_status")
    @classmethod
    def validate_validation_status(cls, value):
        normalized = value.upper()
        if normalized not in QUESTION_CANDIDATE_VALIDATION_STATUSES:
            raise ValueError("候选题校验状态非法")
        return normalized

    @model_validator(mode="after")
    def validate_generation_mode_spec(self):
        spec = _get_candidate_generation_mode_spec(self.generation_mode)
        if spec is None:
            return self
        if self.question_type != spec.question_type:
            raise ValueError("question_type 与 generation_mode 不一致")
        if self.options and len(self.options) != spec.option_count:
            raise ValueError("options 数量与 generation_mode 不一致")
        if self.correct_answers and len(self.correct_answers) != spec.correct_answer_count:
            raise ValueError("correct_answers 数量与 generation_mode 不一致")
        if self.required_selection_count is not None and self.required_selection_count != spec.required_selection_count:
            raise ValueError("required_selection_count 与 generation_mode 不一致")
        self.generation_mode = spec.generation_mode
        self.required_selection_count = spec.required_selection_count
        return self


class GeneratedQuestionCandidateOut(BaseModel):
    id: str
    generation_task_id: str
    source_document_id: str | None = None
    question_type: str
    stem: str
    options: list[dict[str, Any]] = Field(default_factory=list)
    correct_answers: list[Any] = Field(default_factory=list)
    generation_mode: str | None = None
    option_count: int | None = None
    required_selection_count: int | None = None
    status: str
    validation_status: str
    validation_result: dict[str, Any] = Field(default_factory=dict)
    generation_attempts: int
    knowledge_point_ids: list[str] = Field(default_factory=list)
    source_evidence: list[dict[str, Any]] = Field(default_factory=list)
    generation_prompt_version: str | None = None
    review_prompt_version: str | None = None
    model_metadata: dict[str, Any] = Field(default_factory=dict)
    generated_at: datetime | None = None
    validated_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    model_config = {"from_attributes": True}

    @field_validator("options", "correct_answers", "knowledge_point_ids", "source_evidence", mode="before")
    @classmethod
    def parse_candidate_lists(cls, v):
        return _parse_json_field(v, [])

    @field_validator("validation_result", "model_metadata", mode="before")
    @classmethod
    def parse_validation_result(cls, v):
        return _parse_json_field(v, {})


class ReviewRequest(BaseModel):
    decision: str  # approved / rejected / changes_requested
    comment: str | None = None
