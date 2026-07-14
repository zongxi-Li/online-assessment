from sqlalchemy import select

from app.ai.gateway import AIResponse, RealAIProvider
from app.database import async_session_factory
from app.models.platform import SystemConfig

CONFIG_PAYLOAD = {
    "baseUrl": "https://api.deepseek.com",
    "apiKey": "sk-test-shared-secret",
    "model": "deepseek-chat",
    "reasoningEffort": "low",
    "thinkingType": "disabled",
    "timeoutSeconds": 60,
}


async def test_system_admin_can_save_shared_ai_config_without_exposing_secret(auth_client):
    response = await auth_client.put("/api/system/ai-config", json=CONFIG_PAYLOAD)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["configured"] is True
    assert data["api_key_masked"] == "sk-...cret"
    assert "shared-secret" not in response.text

    async with async_session_factory() as db:
        row = await db.scalar(select(SystemConfig).where(SystemConfig.key == "ai.shared.api_key"))
        assert row is not None
        assert row.value.startswith("fernet:")
        assert "shared-secret" not in row.value

    fetched = await auth_client.get("/api/system/ai-config")
    assert fetched.status_code == 200
    assert fetched.json()["data"]["api_key_masked"] == "sk-...cret"
    assert "shared-secret" not in fetched.text


async def test_updating_shared_ai_config_keeps_existing_key_when_omitted(auth_client):
    await auth_client.put("/api/system/ai-config", json=CONFIG_PAYLOAD)
    update = {**CONFIG_PAYLOAD, "apiKey": None, "model": "deepseek-reasoner"}

    response = await auth_client.put("/api/system/ai-config", json=update)

    assert response.status_code == 200
    assert response.json()["data"]["model"] == "deepseek-reasoner"
    assert response.json()["data"]["configured"] is True


async def test_ai_config_connection_uses_entered_or_saved_secret(auth_client, monkeypatch):
    await auth_client.put("/api/system/ai-config", json=CONFIG_PAYLOAD)

    async def fake_chat(self, messages, model=None):
        assert self.token == "sk-test-shared-secret"
        assert self.default_model == "deepseek-chat"
        return AIResponse(content="OK", model="deepseek-chat", latency_ms=18)

    monkeypatch.setattr(RealAIProvider, "chat", fake_chat)
    payload = {**CONFIG_PAYLOAD, "apiKey": None}
    response = await auth_client.post("/api/system/ai-config/test", json=payload)

    assert response.status_code == 200
    assert response.json()["data"] == {"success": True, "model": "deepseek-chat", "latency_ms": 18}


async def test_ai_config_rejects_extra_privileged_fields(auth_client):
    response = await auth_client.put(
        "/api/system/ai-config", json={**CONFIG_PAYLOAD, "tenantId": "another-tenant"}
    )

    assert response.status_code == 422


async def test_admin_can_configure_independent_visual_and_question_channels(auth_client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "VISUAL_MODEL_API_KEY", settings.VISUAL_MODEL_API_KEY)
    monkeypatch.setattr(settings, "QUESTION_MODEL_API_KEY", settings.QUESTION_MODEL_API_KEY)
    monkeypatch.setattr(settings, "REVIEW_MODEL_API_KEY", settings.REVIEW_MODEL_API_KEY)
    visual_payload = {
        "provider": "minimax",
        "baseUrl": "https://api.minimax.chat/v1",
        "apiKey": "minimax-secret-key",
        "model": "MiniMax-M3",
        "timeoutSeconds": 90,
    }
    question_payload = {
        "provider": "deepseek",
        "baseUrl": "https://api.deepseek.com",
        "apiKey": "deepseek-secret-key",
        "model": "deepseek-chat",
        "timeoutSeconds": 60,
    }

    visual = await auth_client.put("/api/system/model-configs/visual", json=visual_payload)
    question = await auth_client.put("/api/system/model-configs/question", json=question_payload)

    assert visual.status_code == 200
    assert question.status_code == 200
    assert visual.json()["data"]["api_key_masked"] == "min...-key"
    assert question.json()["data"]["api_key_masked"] == "dee...-key"
    fetched = (await auth_client.get("/api/system/model-configs")).json()["data"]
    assert fetched["visual"]["model"] == "MiniMax-M3"
    assert fetched["question"]["model"] == "deepseek-chat"
    assert "secret-key" not in str(fetched)
    assert settings.VISUAL_MODEL_API_KEY == "minimax-secret-key"
    assert settings.QUESTION_MODEL_API_KEY == "deepseek-secret-key"
    assert settings.REVIEW_MODEL_API_KEY == "deepseek-secret-key"

    kept = await auth_client.put(
        "/api/system/model-configs/question",
        json={**question_payload, "apiKey": None, "model": "deepseek-reasoner"},
    )
    assert kept.status_code == 200
    assert kept.json()["data"]["configured"] is True


async def test_model_channel_connection_uses_saved_secret(auth_client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "QUESTION_MODEL_API_KEY", settings.QUESTION_MODEL_API_KEY)
    monkeypatch.setattr(settings, "REVIEW_MODEL_API_KEY", settings.REVIEW_MODEL_API_KEY)
    payload = {
        "provider": "deepseek",
        "baseUrl": "https://api.deepseek.com",
        "apiKey": "deepseek-secret-key",
        "model": "deepseek-chat",
        "timeoutSeconds": 60,
    }
    await auth_client.put("/api/system/model-configs/question", json=payload)

    async def fake_chat(self, messages, model=None):
        assert self.token == "deepseek-secret-key"
        return AIResponse(content="OK", model="deepseek-chat", latency_ms=21)

    monkeypatch.setattr(RealAIProvider, "chat", fake_chat)
    response = await auth_client.post(
        "/api/system/model-configs/question/test", json={**payload, "apiKey": None}
    )

    assert response.status_code == 200
    assert response.json()["data"] == {
        "success": True,
        "channel": "question",
        "model": "deepseek-chat",
        "latency_ms": 21,
    }


async def test_model_channel_config_rejects_unknown_channel_and_extra_fields(auth_client):
    payload = {
        "provider": "deepseek",
        "baseUrl": "https://api.deepseek.com",
        "apiKey": "deepseek-secret-key",
        "model": "deepseek-chat",
        "timeoutSeconds": 60,
    }
    unknown = await auth_client.put("/api/system/model-configs/other", json=payload)
    extra = await auth_client.put(
        "/api/system/model-configs/question", json={**payload, "tenantId": "another-tenant"}
    )

    assert unknown.status_code == 404
    assert extra.status_code == 422
