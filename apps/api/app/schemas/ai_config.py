from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class AIConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    base_url: HttpUrl = Field(alias="baseUrl")
    api_key: str | None = Field(default=None, alias="apiKey", min_length=8, max_length=500)
    model: str = Field(min_length=1, max_length=100)
    reasoning_effort: Literal["", "low", "medium", "high"] = Field(default="", alias="reasoningEffort")
    thinking_type: Literal["", "disabled", "enabled"] = Field(default="", alias="thinkingType")
    timeout_seconds: int = Field(default=60, alias="timeoutSeconds", ge=5, le=300)


class AIConfigTest(AIConfigUpdate):
    pass


class ModelChannelConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    provider: Literal["minimax", "deepseek"]
    base_url: HttpUrl = Field(alias="baseUrl")
    api_key: str | None = Field(default=None, alias="apiKey", min_length=8, max_length=500)
    model: str = Field(min_length=1, max_length=100)
    timeout_seconds: int = Field(default=60, alias="timeoutSeconds", ge=5, le=300)


class ModelChannelConfigTest(ModelChannelConfigUpdate):
    pass
