"""Question, Paper, Exam, Grading, Learning Schema"""

import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, field_validator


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
    source_image_asset_id: str | None = None
    source_image_url: str | None = None
    source_context_image_url: str | None = None
    source_section_title: str | None = None
    generation_provider: str | None = None
    generation_model: str | None = None
    generation_prompt_version: str | None = None
    generation_time: datetime | None = None
    is_ai_generated: bool = False
    manually_modified: bool = False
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


class QuestionGenerationTaskCreate(BaseModel):
    course_id: str | None = None
    knowledge_point_ids: list[str] = []
    question_type: str = "single_choice"
    count: int = 5
    difficulty_min: float = 0.3
    difficulty_max: float = 0.7
    style_profile_id: str | None = None


class QuestionGenerationTaskOut(BaseModel):
    id: str
    status: str
    progress: int
    stage: str
    question_type: str
    count: int
    generated_count: int
    accepted_count: int
    error_message: str | None
    model_used: str | None
    created_at: datetime | None = None
    model_config = {"from_attributes": True}


class ReviewRequest(BaseModel):
    decision: str  # approved / rejected / changes_requested
    comment: str | None = None


# ===== Paper =====
class PaperBlueprintCreate(BaseModel):
    course_id: str | None = None
    name: str
    description: str | None = None
    total_score: float = 100.0
    duration_minutes: int = 120
    config: dict[str, Any] = {}


class PaperBlueprintOut(BaseModel):
    id: str
    course_id: str | None
    name: str
    description: str | None
    total_score: float
    duration_minutes: int
    config: dict[str, Any] = {}
    status: str

    @field_validator("config", mode="before")
    @classmethod
    def parse_config(cls, v):
        return _parse_json_field(v, {})

    model_config = {"from_attributes": True}


class PaperGenerateRequest(BaseModel):
    blueprint_id: str
    name: str
    count: int = 1  # 生成几套卷


class PaperOut(BaseModel):
    id: str
    blueprint_id: str | None
    course_id: str | None
    name: str
    description: str | None
    total_score: float
    duration_minutes: int
    status: str
    current_version: int
    is_generated: bool
    model_config = {"from_attributes": True}


class PaperItemOut(BaseModel):
    id: str
    paper_id: str
    question_id: str
    section_name: str | None
    sort_order: int
    score: float
    question_snapshot: dict[str, Any] = {}

    @field_validator("question_snapshot", mode="before")
    @classmethod
    def parse_snapshot(cls, v):
        return _parse_json_field(v, {})

    model_config = {"from_attributes": True}


# ===== Exam =====
class ExamCreate(BaseModel):
    paper_id: str
    class_id: str | None = None
    name: str
    description: str | None = None
    exam_type: str = "formal"
    start_time: datetime | None = None
    end_time: datetime | None = None
    duration_minutes: int = 120
    max_attempts: int = 1
    passing_score: float = 60.0
    is_timed: bool = True
    show_result_immediately: bool = False
    allow_review: bool = True
    shuffle_questions: bool = False
    shuffle_options: bool = False


class ExamOut(BaseModel):
    id: str
    paper_id: str
    class_id: str | None
    name: str
    description: str | None
    exam_type: str
    status: str
    start_time: datetime | None
    end_time: datetime | None
    duration_minutes: int
    max_attempts: int
    passing_score: float
    is_timed: bool
    show_result_immediately: bool
    allow_review: bool
    total_participants: int
    submitted_count: int
    model_config = {"from_attributes": True}


class ExamAttemptOut(BaseModel):
    id: str
    exam_id: str
    user_id: str
    attempt_number: int
    status: str
    started_at: datetime | None
    deadline: datetime | None
    submitted_at: datetime | None
    spent_seconds: int
    answer_version: int
    total_score: float | None
    grading_status: str
    model_config = {"from_attributes": True}


class AnswerSave(BaseModel):
    answer: dict[str, Any]
    client_seq: int = 0
    base_version: int = 1
    spent_seconds: int = 0
    marked: bool = False


class ExamEventCreate(BaseModel):
    event_type: str
    event_data: dict[str, Any] = {}


class SubmitExam(BaseModel):
    idempotency_key: str | None = None


# ===== Grading =====
class GradingTaskOut(BaseModel):
    id: str
    exam_id: str
    attempt_id: str
    question_id: str
    question_type: str
    student_answer: str
    max_score: float
    status: str
    score: float | None
    grade_source: str
    confidence: float | None
    ai_feedback: str | None
    reviewer_id: str | None
    model_config = {"from_attributes": True}


class ReviewGrade(BaseModel):
    score: float
    comment: str | None = None


class AppealCreate(BaseModel):
    reason: str


# ===== Learning =====
class WrongQuestionOut(BaseModel):
    id: str
    user_id: str
    question_id: str
    exam_id: str | None
    wrong_answer: str
    correct_answer: str
    wrong_count: int
    is_mastered: bool
    knowledge_point_ids: list[str] = []
    last_wrong_at: datetime | None

    @field_validator("knowledge_point_ids", mode="before")
    @classmethod
    def parse_list_field(cls, v):
        return _parse_json_field(v, [])

    model_config = {"from_attributes": True}


class LearningReportOut(BaseModel):
    id: str
    user_id: str
    report_type: str
    total_exams: int
    avg_score: float | None
    total_practice: int
    practice_correct_rate: float | None
    weak_points: list[Any] = []
    strong_points: list[Any] = []
    recommendations: list[Any] = []
    summary: str | None

    @field_validator("weak_points", "strong_points", "recommendations", mode="before")
    @classmethod
    def parse_list_field(cls, v):
        return _parse_json_field(v, [])

    model_config = {"from_attributes": True}


class RecommendationOut(BaseModel):
    id: str
    user_id: str
    recommendation_type: str
    question_ids: list[str] = []
    knowledge_point_ids: list[str] = []
    reason: str | None
    priority: int
    is_completed: bool

    @field_validator("question_ids", "knowledge_point_ids", mode="before")
    @classmethod
    def parse_list_field(cls, v):
        return _parse_json_field(v, [])

    model_config = {"from_attributes": True}
