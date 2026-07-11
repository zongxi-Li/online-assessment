"""Application settings."""

from functools import lru_cache
from typing import Annotated

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    APP_ENV: str = "dev"
    APP_NAME: str = "smart-exam-platform"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    APP_DEBUG: bool = True
    APP_SECRET_KEY: str = "change-me-in-production"
    CORS_ALLOWED_ORIGINS: str = "http://localhost,http://localhost:5173,http://127.0.0.1,http://127.0.0.1:5173"

    # Database
    DATABASE_URL: str = "postgresql+psycopg://smartexam:smartexam@localhost:5432/smartexam"
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    CELERY_DOCUMENT_QUEUE: str = "document"
    CELERY_LAYOUT_QUEUE: str = "layout"
    CELERY_TASK_SOFT_TIME_LIMIT: int = 900
    CELERY_TASK_TIME_LIMIT: int = 1200
    DOCUMENT_WORKER_CONCURRENCY: int = 2
    LAYOUT_WORKER_CONCURRENCY: int = 1
    LAYOUT_WORKER_MODE: str = "cpu-fallback"
    PDF_VISUAL_PARSE_EXECUTOR: str = "background"  # background/celery

    # MinIO
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "smart-exam"
    MINIO_SECURE: bool = False

    # JWT
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # WeChat
    WECHAT_APP_ID: str = ""
    WECHAT_APP_SECRET: str = ""

    # AI model gateway
    MODEL_GATEWAY_URL: str = ""
    MODEL_GATEWAY_TOKEN: str = ""
    DEFAULT_CHAT_MODEL: str = "mock-gpt-4"
    MODEL_REASONING_EFFORT: str = ""
    MODEL_THINKING_TYPE: str = ""
    DEFAULT_EMBEDDING_MODEL: str = "mock-embedding"
    AI_BUDGET_DAILY: float = 100.0
    AI_REQUEST_TIMEOUT: int = 60
    VISUAL_MODEL_PROVIDER: str = "minimax"
    VISUAL_MODEL_BASE_URL: str = "https://api.minimax.chat/v1"
    VISUAL_MODEL_API_KEY: str = ""
    VISUAL_MODEL_NAME: str = "MiniMax-M3"
    VISUAL_MODEL_TIMEOUT_SECONDS: int = 90
    VISUAL_MODEL_CONNECT_TIMEOUT_SECONDS: int = 10
    VISUAL_MODEL_WRITE_TIMEOUT_SECONDS: int = 60
    VISUAL_MODEL_READ_TIMEOUT_SECONDS: int = 90
    VISUAL_MODEL_POOL_TIMEOUT_SECONDS: int = 30
    # Total calls allowed for one page. MAX_RETRIES remains an environment-only
    # compatibility alias for deployments created before this setting was renamed.
    VISUAL_MODEL_MAX_ATTEMPTS: int = 2
    VISUAL_MODEL_MAX_RETRIES: int | None = None
    VISUAL_MODEL_RETRY_DELAYS: Annotated[list[int], NoDecode] = [15]
    VISUAL_MODEL_RETRY_BACKOFF_SECONDS: int = 2
    VISUAL_MODEL_PAGE_CONCURRENCY: int = 1
    VISUAL_MODEL_MAX_OUTPUT_TOKENS: int = 1536

    QUESTION_MODEL_PROVIDER: str = "mock"
    QUESTION_MODEL_BASE_URL: str = "https://api.deepseek.com"
    QUESTION_MODEL_API_KEY: str = ""
    QUESTION_MODEL_NAME: str = "deepseek-chat"
    QUESTION_MODEL_TIMEOUT_SECONDS: int = 60
    QUESTION_MODEL_MAX_RETRIES: int = 2

    REVIEW_MODEL_PROVIDER: str = "mock"
    REVIEW_MODEL_BASE_URL: str = "https://api.deepseek.com"
    REVIEW_MODEL_API_KEY: str = ""
    REVIEW_MODEL_NAME: str = "deepseek-chat"
    REVIEW_MODEL_TIMEOUT_SECONDS: int = 60
    REVIEW_MODEL_MAX_RETRIES: int = 2

    # Files
    FILE_MAX_SIZE_MB: int = 100
    PDF_PARSE_MODE: str = "auto"  # auto/text/ocr
    PDF_OCR_SCALE: float = 2.5
    PDF_OCR_LANG: str = "chi_sim+eng"
    DOCUMENT_IMAGE_RENDER_DPI: int = 220
    PDF_VISUAL_RENDER_DPI: int = 120
    PDF_VISUAL_IMAGE_MAX_SIDE: int = 1400
    PDF_VISUAL_IMAGE_FORMAT: str = "jpeg"
    PDF_VISUAL_IMAGE_QUALITY: int = 75
    PDF_EMBEDDED_IMAGE_MIN_WIDTH: int = 80
    PDF_EMBEDDED_IMAGE_MIN_HEIGHT: int = 80
    PDF_EMBEDDED_IMAGE_MIN_BYTES: int = 5 * 1024
    IMAGE_BINDING_MODE: str = "VISUAL_MODEL_ANNOTATED_PAGE"
    IMAGE_BINDING_MIN_CONFIDENCE: float = 0.55
    IMAGE_BINDING_HIGH_CONFIDENCE: float = 0.75
    IMAGE_BINDING_MAX_CANDIDATES_PER_BLOCK: int = 4
    IMAGE_BINDING_SAVE_DEBUG_IMAGES: bool = False
    IMAGE_BINDING_DEBUG_IMAGE_FORMAT: str = "jpeg"
    IMAGE_BINDING_MODEL_MAX_OUTPUT_TOKENS: int = 2048
    IMAGE_BINDING_MODEL_TIMEOUT_SECONDS: int = 120
    DOCUMENT_IMAGE_MAX_PAGES: int = 300
    DOCUMENT_IMAGE_MAX_PIXELS: int = 25_000_000
    # Exam
    EXAM_SAVE_INTERVAL_SECONDS: int = 5

    # Audit
    AUDIT_RETENTION_DAYS: int = 365

    # Initial admin is created only by CLI; no weak default credentials.
    INITIAL_ADMIN_USERNAME: str = ""
    INITIAL_ADMIN_PHONE: str = ""
    INITIAL_ADMIN_PASSWORD: str = ""

    # Observability
    SENTRY_DSN: str = ""
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""

    @property
    def is_mock_ai(self) -> bool:
        return not self.MODEL_GATEWAY_URL

    @property
    def is_dev(self) -> bool:
        return self.APP_ENV == "dev"

    @property
    def cors_allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ALLOWED_ORIGINS.split(",") if origin.strip()]

    @field_validator("VISUAL_MODEL_RETRY_DELAYS", mode="before")
    @classmethod
    def parse_visual_model_retry_delays(cls, value: object) -> list[int]:
        if isinstance(value, str):
            value = [item.strip() for item in value.split(",") if item.strip()]
        if not isinstance(value, (list, tuple)):
            raise ValueError("VISUAL_MODEL_RETRY_DELAYS must be a comma-separated integer list")
        try:
            delays = [int(item) for item in value]
        except (TypeError, ValueError) as exc:
            raise ValueError("VISUAL_MODEL_RETRY_DELAYS must contain integers") from exc
        if not delays or any(delay < 0 for delay in delays):
            raise ValueError("VISUAL_MODEL_RETRY_DELAYS must contain at least one non-negative delay")
        return delays

    @model_validator(mode="after")
    def validate_visual_parse_limits(self) -> "Settings":
        if self.VISUAL_MODEL_MAX_RETRIES is not None and "VISUAL_MODEL_MAX_ATTEMPTS" not in self.model_fields_set:
            self.VISUAL_MODEL_MAX_ATTEMPTS = self.VISUAL_MODEL_MAX_RETRIES
        positive_fields = (
            "CELERY_TASK_SOFT_TIME_LIMIT",
            "CELERY_TASK_TIME_LIMIT",
            "VISUAL_MODEL_TIMEOUT_SECONDS",
            "VISUAL_MODEL_CONNECT_TIMEOUT_SECONDS",
            "VISUAL_MODEL_READ_TIMEOUT_SECONDS",
            "VISUAL_MODEL_MAX_ATTEMPTS",
            "PDF_VISUAL_RENDER_DPI",
            "PDF_VISUAL_IMAGE_MAX_SIDE",
            "PDF_VISUAL_IMAGE_QUALITY",
            "VISUAL_MODEL_MAX_OUTPUT_TOKENS",
        )
        if any(getattr(self, field_name) <= 0 for field_name in positive_fields):
            raise ValueError("visual parse timeout and rendering settings must be positive")
        if self.CELERY_TASK_SOFT_TIME_LIMIT >= self.CELERY_TASK_TIME_LIMIT:
            raise ValueError("CELERY_TASK_SOFT_TIME_LIMIT must be smaller than CELERY_TASK_TIME_LIMIT")
        if self.VISUAL_MODEL_PAGE_CONCURRENCY != 1:
            raise ValueError("VISUAL_MODEL_PAGE_CONCURRENCY must be 1 for serial PDF visual parsing")
        if not 1 <= self.PDF_VISUAL_IMAGE_QUALITY <= 100:
            raise ValueError("PDF_VISUAL_IMAGE_QUALITY must be between 1 and 100")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
