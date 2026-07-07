"""Model provider adapters for visual parsing and question generation."""

from app.services.model_providers.base import (
    GeneratedQuestionDraft,
    KnowledgeBlockDraft,
    ProviderCallMetadata,
    ProviderResponseError,
    QuestionGenerationResult,
    QuestionReviewResult,
    VisualBlockResult,
    VisualPageResult,
)
from app.services.model_providers.provider_factory import (
    create_question_generation_provider,
    create_question_review_provider,
    create_visual_understanding_provider,
)

__all__ = [
    "GeneratedQuestionDraft",
    "KnowledgeBlockDraft",
    "ProviderCallMetadata",
    "ProviderResponseError",
    "QuestionGenerationResult",
    "QuestionReviewResult",
    "VisualBlockResult",
    "VisualPageResult",
    "create_question_generation_provider",
    "create_question_review_provider",
    "create_visual_understanding_provider",
]
