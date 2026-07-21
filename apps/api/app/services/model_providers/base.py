"""Provider contracts and normalized payloads."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.text_generation_modes import QuestionGenerationDifficulty, TextGenerationModeSpec
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage


class ProviderResponseError(ValueError):
    """Raised when a model provider returns unusable structured output."""

    def __init__(self, message: str, metadata: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.metadata = metadata or {}


@dataclass(slots=True)
class ProviderCallMetadata:
    provider: str
    model_name: str
    prompt_version: str
    latency_ms: int = 0
    token_usage: dict[str, Any] = field(default_factory=dict)
    raw_request: dict[str, Any] = field(default_factory=dict)
    raw_response: dict[str, Any] | str | None = None

    def model_dump(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model_name": self.model_name,
            "prompt_version": self.prompt_version,
            "latency_ms": self.latency_ms,
            "token_usage": self.token_usage,
            "raw_request": self.raw_request,
            "raw_response": self.raw_response,
        }


@dataclass(slots=True)
class VisualBlockResult:
    block_type: str
    bbox: list[float]
    text: str = ""
    title: str | None = None
    summary: str | None = None
    confidence: float | None = None
    relations: list[Any] = field(default_factory=list)
    quality_flags: list[str] = field(default_factory=list)


@dataclass(slots=True)
class KnowledgeBlockDraft:
    knowledge_type: str
    subject: str
    condition: str
    requirement: str
    source_visual_block_indexes: list[int]
    confidence: float | None = None
    quality_flags: list[str] = field(default_factory=list)


@dataclass(slots=True)
class VisualPageResult:
    page_index: int
    visual_blocks: list[VisualBlockResult]
    knowledge_blocks: list[KnowledgeBlockDraft] = field(default_factory=list)
    metadata: ProviderCallMetadata | None = None


@dataclass(slots=True)
class GeneratedQuestionDraft:
    question_text: str
    question_type: str
    option_count: int
    options: list[dict[str, Any]]
    correct_option_key: str
    explanation: str
    source_knowledge_block_ids: list[str]
    quality_score: float | None = None
    risk_flags: list[str] = field(default_factory=list)
    correct_option_keys: list[str] = field(default_factory=list)
    status: str = "GENERATED"
    skip_reason: str | None = None


@dataclass(slots=True)
class QuestionGenerationResult:
    questions: list[GeneratedQuestionDraft]
    metadata: ProviderCallMetadata | None = None


@dataclass(slots=True)
class QuestionReviewResult:
    passed: bool
    score: float
    issues: list[dict[str, Any]]
    suggested_action: str
    metadata: ProviderCallMetadata | None = None


class VisualUnderstandingProvider(Protocol):
    provider_name: str
    model_name: str
    prompt_version: str

    async def understand_page(
        self,
        page: DocumentPage,
        *,
        attempt: int = 1,
        max_attempts: int = 1,
    ) -> VisualPageResult:
        """Return normalized visual and knowledge block drafts for one PDF page."""


class QuestionGenerationProvider(Protocol):
    provider_name: str
    model_name: str
    prompt_version: str

    async def generate_questions(
        self,
        blocks: list[DocumentKnowledgeBlock],
        *,
        mode_spec: TextGenerationModeSpec,
        max_candidates: int,
        difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD,
    ) -> QuestionGenerationResult:
        """Generate isolated candidate questions from confirmed knowledge blocks."""


class QuestionReviewProvider(Protocol):
    provider_name: str
    model_name: str
    prompt_version: str

    async def review_question(
        self,
        question: GeneratedQuestionDraft,
        blocks: list[DocumentKnowledgeBlock],
    ) -> QuestionReviewResult:
        """Review a generated candidate question for quality and source grounding."""
