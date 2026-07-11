"""Workshop training, paper version and exam task contracts."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class WorkshopCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=100)
    manager_id: str | None = None
    description: str | None = None


class TeamCreate(BaseModel):
    workshop_id: str
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=100)
    manager_id: str | None = None
    description: str | None = None


class PositionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=100)
    description: str | None = None


class WorkerCreate(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=100)
    employee_no: str | None = None
    phone: str | None = None
    password: str = Field(default="123456", min_length=6)
    workshop_id: str
    team_id: str | None = None
    position_id: str | None = None
    status: Literal["active", "disabled"] = "active"


class WorkerBatchImport(BaseModel):
    workers: list[WorkerCreate] = Field(min_length=1, max_length=1000)


class WorkerUpdate(BaseModel):
    display_name: str | None = None
    employee_no: str | None = None
    phone: str | None = None
    workshop_id: str | None = None
    team_id: str | None = None
    position_id: str | None = None
    status: Literal["active", "disabled"] | None = None


class QuestionTypeConfig(BaseModel):
    question_type: Literal[
        "single_choice",
        "multiple_choice",
        "true_false",
        "fill_blank",
        "ordering",
        "scenario_choice",
    ]
    source: Literal["text"] = "text"
    count: int = Field(ge=1, le=100)
    score: float = Field(gt=0, le=100)
    difficulty: Literal["easy", "medium", "hard"] = "medium"

    @model_validator(mode="after")
    def validate_source(self):
        return self


class DocumentQuestionGeneration(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=20)
    workshop_id: str
    paper_name: str = Field(min_length=1, max_length=200)
    question_types: list[QuestionTypeConfig] = Field(min_length=1)
    passing_score: float = Field(default=60, ge=0)
    generate_explanation: bool = True
    shuffle_questions: bool = False
    shuffle_options: bool = False


class QuestionRegenerateRequest(BaseModel):
    preserve_manual_changes: bool = True
    instruction: str | None = Field(default=None, max_length=500)


class PaperQuestionInput(BaseModel):
    question_id: str
    score: float = Field(gt=0)
    sort_order: int = Field(ge=0)
    section_name: str | None = None


class PaperVersionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    workshop_id: str
    description: str | None = None
    duration_minutes: int = Field(default=60, ge=1, le=1440)
    passing_score: float = Field(default=60, ge=0)
    config: dict[str, Any] = Field(default_factory=dict)
    questions: list[PaperQuestionInput] = Field(min_length=1)


class PaperQuestionsAdd(BaseModel):
    questions: list[PaperQuestionInput] = Field(min_length=1)


class PaperVersionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    passing_score: float | None = Field(default=None, ge=0)


class PaperVersionCopy(BaseModel):
    change_note: str | None = None


class PaperQuestionEdit(BaseModel):
    stem: str | None = Field(default=None, min_length=1)
    options: list[dict[str, Any]] | None = None
    answer: Any = None
    accepted_answers: list[str] | None = None
    analysis: str | None = None
    score: float | None = Field(default=None, gt=0)
    sort_order: int | None = Field(default=None, ge=0)


class ExamTargetInput(BaseModel):
    target_type: Literal["WORKSHOP", "TEAM", "POSITION", "WORKER"]
    target_id: str


class ExamTaskCreate(BaseModel):
    paper_version_id: str
    workshop_id: str
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    targets: list[ExamTargetInput] = Field(min_length=1)
    start_time: datetime | None = None
    end_time: datetime | None = None
    duration_minutes: int = Field(default=60, ge=1, le=1440)
    passing_score: float = Field(default=60, ge=0)
    max_attempts: int = Field(default=1, ge=1, le=10)
    allow_retake: bool = False
    show_result_immediately: bool = True
    show_answers: bool = False
    shuffle_questions: bool = False
    shuffle_options: bool = False
    multiple_choice_scoring: Literal["ALL_OR_NOTHING", "PARTIAL_NO_WRONG"] = "ALL_OR_NOTHING"
    ordering_scoring: Literal["EXACT", "POSITION_RATIO"] = "EXACT"

    @field_validator("end_time")
    @classmethod
    def validate_window(cls, value: datetime | None, info):
        start = info.data.get("start_time")
        if value and start and value <= start:
            raise ValueError("截止时间必须晚于开始时间")
        return value

    @model_validator(mode="after")
    def validate_retake_settings(self):
        if not self.allow_retake and self.max_attempts != 1:
            raise ValueError("不允许补考时最大考试次数必须为 1")
        return self


class SnapshotAnswerSave(BaseModel):
    paper_question_id: str
    answer: Any
    client_seq: int = Field(default=0, ge=0)


class SnapshotAnswerBatch(BaseModel):
    answers: list[SnapshotAnswerSave] = Field(min_length=1, max_length=200)


class SnapshotSubmit(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=100)
