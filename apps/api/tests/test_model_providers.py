import json

import pytest

from app.config import settings
from app.services.model_providers.provider_factory import (
    create_question_generation_provider,
    create_question_review_provider,
    create_visual_understanding_provider,
)
from app.services.model_providers.question_provider import DeepSeekQuestionGenerationProvider
from app.services.model_providers.review_provider import DeepSeekQuestionReviewProvider
from app.services.model_providers.visual_provider import (
    DoubaoVisualUnderstandingProvider,
    MockVisualUnderstandingProvider,
)


def test_provider_factory_defaults_to_mock(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_MODEL_PROVIDER", "mock")
    monkeypatch.setattr(settings, "QUESTION_MODEL_PROVIDER", "mock")
    monkeypatch.setattr(settings, "REVIEW_MODEL_PROVIDER", "mock")

    assert create_visual_understanding_provider().provider_name == "mock"
    assert create_question_generation_provider().provider_name == "mock"
    assert create_question_review_provider().provider_name == "mock"


def test_provider_factory_can_create_real_provider_adapters_without_network(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_MODEL_PROVIDER", "doubao")
    monkeypatch.setattr(settings, "VISUAL_MODEL_BASE_URL", "https://ark.example.com/api/v3")
    monkeypatch.setattr(settings, "VISUAL_MODEL_API_KEY", "test-key")
    monkeypatch.setattr(settings, "QUESTION_MODEL_PROVIDER", "deepseek")
    monkeypatch.setattr(settings, "QUESTION_MODEL_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setattr(settings, "QUESTION_MODEL_API_KEY", "test-key")
    monkeypatch.setattr(settings, "REVIEW_MODEL_PROVIDER", "deepseek")
    monkeypatch.setattr(settings, "REVIEW_MODEL_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setattr(settings, "REVIEW_MODEL_API_KEY", "test-key")

    assert create_visual_understanding_provider().provider_name == "doubao"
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


def test_doubao_visual_adapter_parses_valid_response():
    provider = DoubaoVisualUnderstandingProvider(base_url="https://example.com", api_key="k", model_name="m")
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


def test_doubao_visual_adapter_rejects_invalid_json_bbox_and_empty_text():
    provider = DoubaoVisualUnderstandingProvider(base_url="https://example.com", api_key="k", model_name="m")
    with pytest.raises(ValueError):
        provider.parse_model_output("not-json")
    with pytest.raises(ValueError):
        provider.parse_model_output(json.dumps({"page_index": 1, "visual_blocks": [{"block_type": "STANDARD", "bbox": [1.2, 0, 2, 1], "text": "x"}]}))
    with pytest.raises(ValueError):
        provider.parse_model_output(json.dumps({"page_index": 1, "visual_blocks": [{"block_type": "STANDARD", "bbox": [0, 0, 1, 1], "text": ""}]}))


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
