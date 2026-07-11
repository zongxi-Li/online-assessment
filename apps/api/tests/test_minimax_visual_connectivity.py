import json
import os
import re
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image

from app.config import Settings
from app.models.document_knowledge import DocumentPage
from app.services.model_providers.visual_provider import MiniMaxVisualUnderstandingProvider
from app.services.storage_service import put_object

RUN_REAL_MINIMAX = os.getenv("RUN_MINIMAX_CONNECTIVITY_TESTS") == "1"


pytestmark = pytest.mark.skipif(
    not RUN_REAL_MINIMAX,
    reason="set RUN_MINIMAX_CONNECTIVITY_TESTS=1 to run real MiniMax connectivity checks",
)


def _visual_settings() -> Settings:
    repo_env = Path(__file__).resolve().parents[3] / ".env"
    settings = Settings(_env_file=repo_env)
    if not settings.VISUAL_MODEL_API_KEY:
        pytest.fail("VISUAL_MODEL_API_KEY is required for MiniMax connectivity checks")
    if settings.VISUAL_MODEL_PROVIDER.lower() != "minimax":
        pytest.fail("VISUAL_MODEL_PROVIDER must be minimax for MiniMax connectivity checks")
    return settings


def _loads_json_object(raw: str) -> dict:
    text = str(raw or "").strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    return json.loads(text)


def _small_jpeg(width: int = 320, height: int = 180) -> bytes:
    image = Image.new("RGB", (width, height), "white")
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=75)
    return buffer.getvalue()


def _tiny_image_data_url() -> str:
    import base64

    return "data:image/jpeg;base64," + base64.b64encode(_small_jpeg()).decode("ascii")


@pytest.mark.asyncio
async def test_minimax_text_request_returns_json():
    settings = _visual_settings()
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            f"{settings.VISUAL_MODEL_BASE_URL.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.VISUAL_MODEL_API_KEY}"},
            json={
                "model": settings.VISUAL_MODEL_NAME,
                "messages": [
                    {"role": "system", "content": "Return strict JSON only."},
                    {"role": "user", "content": "Return exactly {\"ok\":true} as JSON."},
                ],
                "temperature": 0.1,
                "max_completion_tokens": 128,
                "thinking": {"type": "disabled"},
            },
        )
    assert response.status_code == 200, response.text[:500]
    content = response.json()["choices"][0]["message"]["content"]
    assert _loads_json_object(content)["ok"] is True


@pytest.mark.asyncio
async def test_minimax_single_small_image_request_returns_json():
    settings = _visual_settings()
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            f"{settings.VISUAL_MODEL_BASE_URL.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.VISUAL_MODEL_API_KEY}"},
            json={
                "model": settings.VISUAL_MODEL_NAME,
                "messages": [
                    {"role": "system", "content": "Return strict JSON only."},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Describe this simple image as {\"image_seen\":true} JSON."},
                            {"type": "image_url", "image_url": {"url": _tiny_image_data_url()}},
                        ],
                    },
                ],
                "temperature": 0.1,
                "max_completion_tokens": 128,
                "thinking": {"type": "disabled"},
            },
        )
    assert response.status_code == 200, response.text[:500]
    content = response.json()["choices"][0]["message"]["content"]
    assert _loads_json_object(content)["image_seen"] is True


@pytest.mark.asyncio
async def test_minimax_provider_single_page_visual_parse_returns_schema():
    settings = _visual_settings()
    image_key = "test/minimax/connectivity-page.jpg"
    await put_object(image_key, _small_jpeg(900, 500), "image/jpeg")
    provider = MiniMaxVisualUnderstandingProvider(
        base_url=settings.VISUAL_MODEL_BASE_URL,
        api_key=settings.VISUAL_MODEL_API_KEY,
        model_name=settings.VISUAL_MODEL_NAME,
        read_timeout_seconds=settings.VISUAL_MODEL_READ_TIMEOUT_SECONDS,
        max_retries=0,
    )
    page = DocumentPage(
        id="minimax-connectivity-page",
        tenant_id="test-tenant",
        document_id="test-document",
        page_number=1,
        rendered_image_key=image_key,
        raw_text="A28 inspection standard: visual inspection requires no obvious stains.",
    )
    result = await provider.understand_page(page, attempt=1, max_attempts=1)

    assert result.page_index == 1
    assert result.visual_blocks
    assert result.metadata.provider == "minimax"
    assert result.metadata.raw_request["max_completion_tokens"] <= settings.VISUAL_MODEL_MAX_OUTPUT_TOKENS
