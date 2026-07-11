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
    MiniMaxVisualUnderstandingProvider,
    MockVisualUnderstandingProvider,
)


def _provider_name(value: str | None) -> str:
    return str(value or "mock").strip().lower()


def create_visual_understanding_provider() -> VisualUnderstandingProvider:
    provider = _provider_name(settings.VISUAL_MODEL_PROVIDER)
    if provider == "minimax" and settings.VISUAL_MODEL_BASE_URL and settings.VISUAL_MODEL_API_KEY:
        return MiniMaxVisualUnderstandingProvider(
            base_url=settings.VISUAL_MODEL_BASE_URL,
            api_key=settings.VISUAL_MODEL_API_KEY,
            model_name=settings.VISUAL_MODEL_NAME,
            timeout_seconds=settings.VISUAL_MODEL_TIMEOUT_SECONDS,
            connect_timeout_seconds=settings.VISUAL_MODEL_CONNECT_TIMEOUT_SECONDS,
            write_timeout_seconds=settings.VISUAL_MODEL_WRITE_TIMEOUT_SECONDS,
            read_timeout_seconds=settings.VISUAL_MODEL_READ_TIMEOUT_SECONDS,
            pool_timeout_seconds=settings.VISUAL_MODEL_POOL_TIMEOUT_SECONDS,
            # Page-level retries are owned by PdfVisualParseV2Service so each
            # backoff is persisted to DocumentParseTask metadata.
            max_retries=0,
            retry_backoff_seconds=settings.VISUAL_MODEL_RETRY_BACKOFF_SECONDS,
            image_max_side=settings.PDF_VISUAL_IMAGE_MAX_SIDE,
            image_quality=settings.PDF_VISUAL_IMAGE_QUALITY,
            image_format=settings.PDF_VISUAL_IMAGE_FORMAT,
            max_output_tokens=settings.VISUAL_MODEL_MAX_OUTPUT_TOKENS,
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
