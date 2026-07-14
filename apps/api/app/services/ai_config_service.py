import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import RealAIProvider, gateway
from app.config import settings
from app.models.platform import SystemConfig
from app.schemas.ai_config import AIConfigUpdate, ModelChannelConfigUpdate

PREFIX = "ai.shared."
KEYS = {
    "base_url": f"{PREFIX}base_url",
    "api_key": f"{PREFIX}api_key",
    "model": f"{PREFIX}model",
    "reasoning_effort": f"{PREFIX}reasoning_effort",
    "thinking_type": f"{PREFIX}thinking_type",
    "timeout_seconds": f"{PREFIX}timeout_seconds",
}

CHANNEL_KEYS = {
    channel: {
        field: f"ai.{channel}.{field}"
        for field in ("provider", "base_url", "api_key", "model", "timeout_seconds")
    }
    for channel in ("visual", "question")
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


def _channel_defaults(channel: str) -> dict:
    if channel == "visual":
        return {
            "provider": settings.VISUAL_MODEL_PROVIDER,
            "base_url": settings.VISUAL_MODEL_BASE_URL,
            "api_key": settings.VISUAL_MODEL_API_KEY,
            "model": settings.VISUAL_MODEL_NAME,
            "timeout_seconds": settings.VISUAL_MODEL_READ_TIMEOUT_SECONDS,
        }
    if channel == "question":
        return {
            "provider": settings.QUESTION_MODEL_PROVIDER,
            "base_url": settings.QUESTION_MODEL_BASE_URL,
            "api_key": settings.QUESTION_MODEL_API_KEY,
            "model": settings.QUESTION_MODEL_NAME,
            "timeout_seconds": settings.QUESTION_MODEL_TIMEOUT_SECONDS,
        }
    raise ValueError("不支持的模型通道")


async def get_model_channel_config(db: AsyncSession, channel: str) -> dict:
    keys = CHANNEL_KEYS.get(channel)
    if keys is None:
        raise ValueError("不支持的模型通道")
    rows = (
        await db.execute(select(SystemConfig).where(SystemConfig.key.in_(keys.values())))
    ).scalars().all()
    values = {row.key: row.value for row in rows}
    defaults = _channel_defaults(channel)
    api_key = decrypt_secret(values.get(keys["api_key"], "")) or defaults["api_key"]
    return {
        "provider": values.get(keys["provider"], defaults["provider"]),
        "base_url": values.get(keys["base_url"], defaults["base_url"]).rstrip("/"),
        "api_key": api_key,
        "model": values.get(keys["model"], defaults["model"]),
        "timeout_seconds": int(values.get(keys["timeout_seconds"], defaults["timeout_seconds"])),
        "source": "database" if rows else "environment",
    }


def _public_model_channel(config: dict) -> dict:
    return {
        "provider": config["provider"],
        "base_url": config["base_url"],
        "model": config["model"],
        "timeout_seconds": config["timeout_seconds"],
        "configured": bool(config["provider"] != "mock" and config["base_url"] and config["api_key"]),
        "api_key_masked": mask_secret(config["api_key"]),
        "source": config["source"],
    }


async def public_model_configs(db: AsyncSession) -> dict:
    return {
        channel: _public_model_channel(await get_model_channel_config(db, channel))
        for channel in ("visual", "question")
    }


async def apply_model_configs_from_db(db: AsyncSession) -> None:
    visual = await get_model_channel_config(db, "visual")
    question = await get_model_channel_config(db, "question")
    settings.VISUAL_MODEL_PROVIDER = visual["provider"]
    settings.VISUAL_MODEL_BASE_URL = visual["base_url"]
    settings.VISUAL_MODEL_API_KEY = visual["api_key"]
    settings.VISUAL_MODEL_NAME = visual["model"]
    settings.VISUAL_MODEL_TIMEOUT_SECONDS = visual["timeout_seconds"]
    settings.VISUAL_MODEL_READ_TIMEOUT_SECONDS = visual["timeout_seconds"]
    settings.QUESTION_MODEL_PROVIDER = question["provider"]
    settings.QUESTION_MODEL_BASE_URL = question["base_url"]
    settings.QUESTION_MODEL_API_KEY = question["api_key"]
    settings.QUESTION_MODEL_NAME = question["model"]
    settings.QUESTION_MODEL_TIMEOUT_SECONDS = question["timeout_seconds"]
    settings.REVIEW_MODEL_PROVIDER = question["provider"]
    settings.REVIEW_MODEL_BASE_URL = question["base_url"]
    settings.REVIEW_MODEL_API_KEY = question["api_key"]
    settings.REVIEW_MODEL_NAME = question["model"]
    settings.REVIEW_MODEL_TIMEOUT_SECONDS = question["timeout_seconds"]


async def save_model_channel_config(
    db: AsyncSession, channel: str, data: ModelChannelConfigUpdate
) -> dict:
    keys = CHANNEL_KEYS.get(channel)
    if keys is None:
        raise ValueError("不支持的模型通道")
    current = await get_model_channel_config(db, channel)
    values = {
        keys["provider"]: data.provider,
        keys["base_url"]: str(data.base_url).rstrip("/"),
        keys["model"]: data.model,
        keys["timeout_seconds"]: str(data.timeout_seconds),
    }
    if data.api_key:
        values[keys["api_key"]] = encrypt_secret(data.api_key)
    elif current["api_key"] and not await db.scalar(
        select(SystemConfig.id).where(SystemConfig.key == keys["api_key"])
    ):
        values[keys["api_key"]] = encrypt_secret(current["api_key"])
    existing = {
        row.key: row
        for row in (
            await db.execute(select(SystemConfig).where(SystemConfig.key.in_(values)))
        ).scalars().all()
    }
    for key, value in values.items():
        row = existing.get(key)
        if row:
            row.value = value
        else:
            db.add(SystemConfig(key=key, value=value, category="ai", description="AI 模型通道配置"))
    await db.flush()
    await apply_model_configs_from_db(db)
    return _public_model_channel(await get_model_channel_config(db, channel))


async def test_model_channel_config(
    db: AsyncSession, channel: str, data: ModelChannelConfigUpdate
) -> dict:
    current = await get_model_channel_config(db, channel)
    api_key = data.api_key or current["api_key"]
    if not api_key:
        raise ValueError("请填写 API 密钥")
    provider = RealAIProvider(
        base_url=str(data.base_url).rstrip("/"),
        token=api_key,
        default_model=data.model,
        timeout=data.timeout_seconds,
    )
    response = await provider.chat([
        {"role": "system", "content": "你是模型通道连通性检测助手。"},
        {"role": "user", "content": "只回复 OK"},
    ])
    return {
        "success": True,
        "channel": channel,
        "model": response.model,
        "latency_ms": response.latency_ms,
    }
