"""Factory for model providers used by PDF Visual Parse V2."""

from __future__ import annotations

from app.config import settings
from app.services.model_providers.base import (
    QuestionGenerationProvider,
    QuestionReviewProvider,
    VisualUnderstandingProvider,
)
from app.services.model_providers.question_provider import (
    DeepSeekQuestionGenerationProvider,
    MockQuestionGenerationProvider,
)
from app.services.model_providers.review_provider import DeepSeekQuestionReviewProvider, MockQuestionReviewProvider
from app.services.model_providers.visual_provider import (
    DoubaoVisualUnderstandingProvider,
    MockVisualUnderstandingProvider,
)


def _provider_name(value: str | None) -> str:
    return str(value or "mock").strip().lower()


def create_visual_understanding_provider() -> VisualUnderstandingProvider:
    provider = _provider_name(settings.VISUAL_MODEL_PROVIDER)
    if provider == "doubao" and settings.VISUAL_MODEL_BASE_URL and settings.VISUAL_MODEL_API_KEY:
        return DoubaoVisualUnderstandingProvider(
            base_url=settings.VISUAL_MODEL_BASE_URL,
            api_key=settings.VISUAL_MODEL_API_KEY,
            model_name=settings.VISUAL_MODEL_NAME,
            timeout_seconds=settings.VISUAL_MODEL_TIMEOUT_SECONDS,
            max_retries=settings.VISUAL_MODEL_MAX_RETRIES,
        )
    return MockVisualUnderstandingProvider()


def create_question_generation_provider() -> QuestionGenerationProvider:
    provider = _provider_name(settings.QUESTION_MODEL_PROVIDER)
    if provider == "deepseek" and settings.QUESTION_MODEL_BASE_URL and settings.QUESTION_MODEL_API_KEY:
        return DeepSeekQuestionGenerationProvider(
            base_url=settings.QUESTION_MODEL_BASE_URL,
            api_key=settings.QUESTION_MODEL_API_KEY,
            model_name=settings.QUESTION_MODEL_NAME,
            timeout_seconds=settings.QUESTION_MODEL_TIMEOUT_SECONDS,
            max_retries=settings.QUESTION_MODEL_MAX_RETRIES,
        )
    return MockQuestionGenerationProvider()


def create_question_review_provider() -> QuestionReviewProvider:
    provider = _provider_name(settings.REVIEW_MODEL_PROVIDER)
    if provider == "deepseek" and settings.REVIEW_MODEL_BASE_URL and settings.REVIEW_MODEL_API_KEY:
        return DeepSeekQuestionReviewProvider(
            base_url=settings.REVIEW_MODEL_BASE_URL,
            api_key=settings.REVIEW_MODEL_API_KEY,
            model_name=settings.REVIEW_MODEL_NAME,
            timeout_seconds=settings.REVIEW_MODEL_TIMEOUT_SECONDS,
            max_retries=settings.REVIEW_MODEL_MAX_RETRIES,
        )
    return MockQuestionReviewProvider()
