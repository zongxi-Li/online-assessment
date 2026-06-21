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
