import json
from io import BytesIO

import httpx
import pytest
from PIL import Image

from app.config import settings
from app.models.document_knowledge import DocumentPage
from app.services.model_providers.provider_factory import (
    create_question_generation_provider,
    create_question_review_provider,
    create_visual_understanding_provider,
)
from app.services.model_providers.question_provider import DeepSeekQuestionGenerationProvider
from app.services.model_providers.review_provider import DeepSeekQuestionReviewProvider
from app.services.model_providers.visual_provider import (
    MiniMaxVisualUnderstandingProvider,
    MockVisualUnderstandingProvider,
)
from app.services.storage_service import put_object


def test_provider_factory_defaults_to_mock(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_MODEL_PROVIDER", "mock")
    monkeypatch.setattr(settings, "QUESTION_MODEL_PROVIDER", "mock")
    monkeypatch.setattr(settings, "REVIEW_MODEL_PROVIDER", "mock")

    assert create_visual_understanding_provider().provider_name == "mock"
    assert create_question_generation_provider().provider_name == "mock"
    assert create_question_review_provider().provider_name == "mock"


def test_provider_factory_can_create_real_provider_adapters_without_network(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_MODEL_PROVIDER", "minimax")
    monkeypatch.setattr(settings, "VISUAL_MODEL_BASE_URL", "https://api.minimax.chat/v1")
    monkeypatch.setattr(settings, "VISUAL_MODEL_API_KEY", "test-key")
    monkeypatch.setattr(settings, "QUESTION_MODEL_PROVIDER", "deepseek")
    monkeypatch.setattr(settings, "QUESTION_MODEL_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setattr(settings, "QUESTION_MODEL_API_KEY", "test-key")
    monkeypatch.setattr(settings, "REVIEW_MODEL_PROVIDER", "deepseek")
    monkeypatch.setattr(settings, "REVIEW_MODEL_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setattr(settings, "REVIEW_MODEL_API_KEY", "test-key")

    assert create_visual_understanding_provider().provider_name == "minimax"
    assert create_visual_understanding_provider().read_timeout_seconds == settings.VISUAL_MODEL_READ_TIMEOUT_SECONDS
    assert create_question_generation_provider().provider_name == "deepseek"
    assert create_question_review_provider().provider_name == "deepseek"


@pytest.mark.asyncio
async def test_mock_visual_provider_returns_structured_blocks():
    from app.models.document_knowledge import DocumentPage

    provider = MockVisualUnderstandingProvider()
    page = DocumentPage(
        tenant_id="t1",
        document_id="d1",
        page_number=1,
        raw_text="A28 standard\nScatter opening check: trim has no scatter opening and edge is flat.",
    )
    result = await provider.understand_page(page)
    assert result.visual_blocks
    assert result.metadata.provider == "mock"


def test_minimax_visual_adapter_parses_valid_response():
    provider = MiniMaxVisualUnderstandingProvider(base_url="https://example.com", api_key="k", model_name="m")
    payload = {
        "page_index": 1,
        "visual_blocks": [
            {
                "block_type": "standard_text",
                "bbox": [0.12, 0.18, 0.82, 0.31],
                "title": "检验要求",
                "text": "剪口部位成品检视时，应无散口，边位平整。",
                "confidence": 0.91,
                "relations": [],
                "quality_flags": [],
            }
        ],
        "knowledge_blocks": [
            {
                "knowledge_type": "inspection_requirement",
                "subject": "剪口部位",
                "condition": "成品检视时",
                "requirement": "无散口，边位平整",
                "source_visual_block_indexes": [0],
                "confidence": 0.88,
            }
        ],
    }
    result = provider.parse_model_output(json.dumps(payload, ensure_ascii=False))
    assert result.visual_blocks[0].block_type == "STANDARD"
    assert result.knowledge_blocks[0].requirement == "无散口，边位平整"


def test_minimax_visual_adapter_rejects_invalid_json_bbox_and_empty_text():
    provider = MiniMaxVisualUnderstandingProvider(base_url="https://example.com", api_key="k", model_name="m")
    with pytest.raises(ValueError):
        provider.parse_model_output("not-json")
    with pytest.raises(ValueError):
        provider.parse_model_output(json.dumps({"page_index": 1, "visual_blocks": [{"block_type": "STANDARD", "bbox": [1.2, 0, 2, 1], "text": "x"}]}))
    with pytest.raises(ValueError):
        provider.parse_model_output(json.dumps({"page_index": 1, "visual_blocks": [{"block_type": "STANDARD", "bbox": [0, 0, 1, 1], "text": ""}]}))


def _sample_jpeg(width: int = 2200, height: int = 1200) -> bytes:
    image = Image.new("RGB", (width, height), "white")
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def test_minimax_visual_retry_image_degrades_quality_and_size():
    provider = MiniMaxVisualUnderstandingProvider(
        base_url="https://api.minimax.chat/v1",
        api_key="k",
        model_name="m",
        image_max_side=1800,
        image_quality=85,
    )
    first = provider.prepare_image_for_attempt(_sample_jpeg(), attempt=1)
    second = provider.prepare_image_for_attempt(_sample_jpeg(), attempt=2)
    third = provider.prepare_image_for_attempt(_sample_jpeg(), attempt=3)
    assert first.max_side <= 1800
    assert second.max_side <= 1600
    assert third.max_side <= 1400
    assert first.quality >= second.quality >= third.quality
    assert first.width <= 1800
    assert second.width <= 1600
    assert third.width <= 1400
    assert provider.chat_completions_url == "https://api.minimax.chat/v1/chat/completions"


def test_minimax_visual_default_attempt_profiles_match_runtime_limits():
    provider = MiniMaxVisualUnderstandingProvider(
        base_url="https://api.minimax.chat/v1",
        api_key="k",
        model_name="m",
        image_max_side=1400,
        image_quality=75,
        max_output_tokens=1536,
        read_timeout_seconds=90,
        max_retries=0,
    )
    image = _sample_jpeg()
    first = provider.prepare_image_for_attempt(image, attempt=1)
    second = provider.prepare_image_for_attempt(image, attempt=2)

    assert (first.max_side, first.quality, provider._max_tokens_for_attempt(1), provider.timeout_for_attempt(1).read) == (
        1400,
        75,
        1536,
        90,
    )
    assert (second.max_side, second.quality, provider._max_tokens_for_attempt(2), provider.timeout_for_attempt(2).read) == (
        1100,
        70,
        1024,
        75,
    )
    assert second.width < first.width
    assert second.image_bytes < first.image_bytes
    assert "at most 8 visual_blocks" in provider._build_prompt(DocumentPage(page_number=1), attempt=1)
    assert "at most 5 visual_blocks" in provider._build_prompt(DocumentPage(page_number=1), attempt=2)


@pytest.mark.asyncio
async def test_minimax_visual_outer_attempt_degrades_after_timeout_and_succeeds(monkeypatch):
    image_key = "test/minimax/page.jpg"
    await put_object(image_key, _sample_jpeg(), "image/jpeg")
    page = DocumentPage(
        id="page-1",
        tenant_id="tenant-1",
        document_id="doc-1",
        page_number=1,
        rendered_image_key=image_key,
        raw_text="trim inspection standard",
    )
    payload = {
        "page_index": 1,
        "visual_blocks": [{"block_type": "standard_text", "bbox": [0.1, 0.1, 0.9, 0.2], "text": "no scatter opening", "confidence": 0.9}],
        "knowledge_blocks": [
            {
                "knowledge_type": "inspection_requirement",
                "subject": "trim",
                "condition": "inspection",
                "requirement": "no scatter opening",
                "source_visual_block_indexes": [0],
                "confidence": 0.9,
            }
        ],
    }
    calls: list[dict] = []

    class FakeResponse:
        def raise_for_status(self):  # noqa: ANN201
            return None

        def json(self):  # noqa: ANN201
            return {
                "model": "MiniMax-M3",
                "usage": {"total_tokens": 12},
                "choices": [{"message": {"content": json.dumps(payload)}}],
            }

    class FakeClient:
        def __init__(self, *, timeout):  # noqa: ANN001
            self.timeout = timeout

        async def __aenter__(self):  # noqa: ANN201
            return self

        async def __aexit__(self, *args):  # noqa: ANN002, ANN003, ANN201
            return None

        async def post(self, url, headers, json):  # noqa: ANN001, A002
            calls.append({"url": url, "timeout": self.timeout, "json": json})
            if len(calls) == 1:
                raise httpx.ReadTimeout("timed out")
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    provider = MiniMaxVisualUnderstandingProvider(
        base_url="https://api.minimax.chat/v1",
        api_key="k",
        model_name="m",
        read_timeout_seconds=90,
        max_retries=0,
        retry_backoff_seconds=0,
    )
    with pytest.raises(ValueError):
        await provider.understand_page(page, attempt=1, max_attempts=2)
    result = await provider.understand_page(page, attempt=2, max_attempts=2)
    assert len(calls) == 2
    assert result.visual_blocks[0].block_type == "STANDARD"
    assert result.metadata.raw_request["retry_count"] == 0
    assert result.metadata.raw_request["provider_timeout_count"] == 0
    assert calls[0]["timeout"].read == 90
    assert calls[1]["timeout"].read == 75
    assert calls[0]["json"]["max_completion_tokens"] == 1536
    assert calls[1]["json"]["max_completion_tokens"] == 1024
    assert calls[0]["json"]["thinking"] == {"type": "disabled"}
    assert "response_format" not in calls[0]["json"]
    first_image = calls[0]["json"]["messages"][1]["content"][1]["image_url"]["url"]
    second_image = calls[1]["json"]["messages"][1]["content"][1]["image_url"]["url"]
    assert len(second_image) < len(first_image)


@pytest.mark.asyncio
async def test_minimax_visual_invalid_json_after_retry_raises_provider_error(monkeypatch):
    image_key = "test/minimax/page-invalid.jpg"
    await put_object(image_key, _sample_jpeg(), "image/jpeg")
    page = DocumentPage(
        id="page-2",
        tenant_id="tenant-1",
        document_id="doc-1",
        page_number=1,
        rendered_image_key=image_key,
    )

    class FakeResponse:
        def raise_for_status(self):  # noqa: ANN201
            return None

        def json(self):  # noqa: ANN201
            return {"choices": [{"message": {"content": "{\"visual_blocks\":["}}]}

    class FakeClient:
        def __init__(self, *, timeout):  # noqa: ANN001
            self.timeout = timeout

        async def __aenter__(self):  # noqa: ANN201
            return self

        async def __aexit__(self, *args):  # noqa: ANN002, ANN003, ANN201
            return None

        async def post(self, url, headers, json):  # noqa: ANN001, A002
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    provider = MiniMaxVisualUnderstandingProvider(
        base_url="https://api.minimax.chat/v1",
        api_key="k",
        model_name="m",
        max_retries=2,
        retry_backoff_seconds=0,
    )
    with pytest.raises(ValueError):
        await provider.understand_page(page)


def test_deepseek_question_adapter_parses_valid_json_and_rejects_bad_json():
    provider = DeepSeekQuestionGenerationProvider(base_url="https://api.deepseek.com", api_key="k", model_name="deepseek-chat")
    payload = {
        "questions": [
            {
                "question_text": "A28产品剪口部位成品检视时，下列哪项符合检验要求？",
                "question_type": "single_choice",
                "option_count": 4,
                "options": [
                    {"key": "A", "text": "剪口无散口，边位平整"},
                    {"key": "B", "text": "剪口边位保持线迹完整"},
                    {"key": "C", "text": "剪口表面保持洁净"},
                    {"key": "D", "text": "剪口位置保持正确"},
                ],
                "correct_option_key": "A",
                "explanation": "来源知识块要求剪口部位成品检视时应无散口，边位平整。",
                "source_knowledge_block_ids": ["kb_001"],
                "quality_score": 0.86,
                "risk_flags": [],
            }
        ]
    }
    result = provider.parse_model_output(json.dumps(payload, ensure_ascii=False))
    assert result.questions[0].correct_option_key == "A"
    with pytest.raises(ValueError):
        provider.parse_model_output("{\"questions\":[")


def test_deepseek_review_adapter_parses_valid_json_and_rejects_invalid_json():
    provider = DeepSeekQuestionReviewProvider(base_url="https://api.deepseek.com", api_key="k", model_name="deepseek-chat")
    result = provider.parse_model_output('{"passed": true, "score": 0.87, "issues": [], "suggested_action": "accept"}')
    assert result.passed is True
    assert result.suggested_action == "accept"
    with pytest.raises(ValueError):
        provider.parse_model_output("not-json")
