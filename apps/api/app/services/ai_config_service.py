import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import RealAIProvider, gateway
from app.config import settings
from app.models.platform import SystemConfig
from app.schemas.ai_config import AIConfigUpdate

PREFIX = "ai.shared."
KEYS = {
    "base_url": f"{PREFIX}base_url",
    "api_key": f"{PREFIX}api_key",
    "model": f"{PREFIX}model",
    "reasoning_effort": f"{PREFIX}reasoning_effort",
    "thinking_type": f"{PREFIX}thinking_type",
    "timeout_seconds": f"{PREFIX}timeout_seconds",
}


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.APP_SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    return f"fernet:{_fernet().encrypt(value.encode()).decode()}"


def decrypt_secret(value: str) -> str:
    if not value:
        return ""
    if not value.startswith("fernet:"):
        return value
    try:
        return _fernet().decrypt(value.removeprefix("fernet:").encode()).decode()
    except InvalidToken:
        return ""


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "********"
    return f"{value[:3]}...{value[-4:]}"


async def get_ai_config(db: AsyncSession) -> dict:
    rows = (
        await db.execute(select(SystemConfig).where(SystemConfig.key.in_(KEYS.values())))
    ).scalars().all()
    values = {row.key: row.value for row in rows}
    api_key = decrypt_secret(values.get(KEYS["api_key"], "")) or settings.MODEL_GATEWAY_TOKEN
    return {
        "base_url": values.get(KEYS["base_url"], settings.MODEL_GATEWAY_URL).rstrip("/"),
        "api_key": api_key,
        "model": values.get(KEYS["model"], settings.DEFAULT_CHAT_MODEL),
        "reasoning_effort": values.get(KEYS["reasoning_effort"], settings.MODEL_REASONING_EFFORT),
        "thinking_type": values.get(KEYS["thinking_type"], settings.MODEL_THINKING_TYPE),
        "timeout_seconds": int(values.get(KEYS["timeout_seconds"], settings.AI_REQUEST_TIMEOUT)),
        "source": "database" if rows else "environment",
    }


async def public_ai_config(db: AsyncSession) -> dict:
    config = await get_ai_config(db)
    return {
        "base_url": config["base_url"],
        "model": config["model"],
        "reasoning_effort": config["reasoning_effort"],
        "thinking_type": config["thinking_type"],
        "timeout_seconds": config["timeout_seconds"],
        "configured": bool(config["base_url"] and config["api_key"]),
        "vision_configured": bool(config["base_url"] and config["api_key"]),
        "vision_capability": "UNKNOWN" if config["base_url"] and config["api_key"] else "UNAVAILABLE",
        "api_key_masked": mask_secret(config["api_key"]),
        "source": config["source"],
    }


async def save_ai_config(db: AsyncSession, data: AIConfigUpdate) -> dict:
    current = await get_ai_config(db)
    values = {
        KEYS["base_url"]: str(data.base_url).rstrip("/"),
        KEYS["model"]: data.model,
        KEYS["reasoning_effort"]: data.reasoning_effort,
        KEYS["thinking_type"]: data.thinking_type,
        KEYS["timeout_seconds"]: str(data.timeout_seconds),
    }
    if data.api_key:
        values[KEYS["api_key"]] = encrypt_secret(data.api_key)
    elif current["api_key"] and not await db.scalar(select(SystemConfig.id).where(SystemConfig.key == KEYS["api_key"])):
        values[KEYS["api_key"]] = encrypt_secret(current["api_key"])

    existing = {
        row.key: row for row in (
            await db.execute(select(SystemConfig).where(SystemConfig.key.in_(values)))
        ).scalars().all()
    }
    for key, value in values.items():
        row = existing.get(key)
        if row:
            row.value = value
        else:
            db.add(SystemConfig(key=key, value=value, category="ai", description="共享 AI 模型配置"))
    await db.flush()
    await configure_gateway_from_db(db)
    return await public_ai_config(db)


async def configure_gateway_from_db(db: AsyncSession) -> dict:
    config = await get_ai_config(db)
    gateway.configure(
        base_url=config["base_url"], token=config["api_key"], default_model=config["model"],
        timeout=config["timeout_seconds"],
        reasoning_effort=config["reasoning_effort"], thinking_type=config["thinking_type"],
    )
    return config


async def test_ai_config(db: AsyncSession, data: AIConfigUpdate) -> dict:
    current = await get_ai_config(db)
    api_key = data.api_key or current["api_key"]
    if not api_key:
        raise ValueError("请填写 API 密钥")
    provider = RealAIProvider(
        base_url=str(data.base_url).rstrip("/"), token=api_key, default_model=data.model,
        timeout=data.timeout_seconds, reasoning_effort=data.reasoning_effort, thinking_type=data.thinking_type,
    )
    response = await provider.chat([
        {"role": "system", "content": "你是连通性检测助手。"},
        {"role": "user", "content": "只回复 OK"},
    ])
    return {"success": True, "model": response.model, "latency_ms": response.latency_ms}


async def probe_ai_vision_config(db: AsyncSession) -> dict:
    await configure_gateway_from_db(db)
    result = await gateway.probe_vision()
    result["capability"] = "SUPPORTED" if result.get("supported") else "UNSUPPORTED"
    return result
