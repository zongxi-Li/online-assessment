import pytest
from pydantic import ValidationError

from app.config import Settings


def test_visual_parse_retry_delay_settings_use_requested_defaults_and_parse_csv():
    settings = Settings(_env_file=None, VISUAL_MODEL_RETRY_DELAYS="15")

    assert settings.VISUAL_MODEL_PAGE_CONCURRENCY == 1
    assert settings.VISUAL_MODEL_CONNECT_TIMEOUT_SECONDS == 10
    assert settings.VISUAL_MODEL_READ_TIMEOUT_SECONDS == 90
    assert settings.VISUAL_MODEL_MAX_ATTEMPTS == 2
    assert settings.VISUAL_MODEL_RETRY_DELAYS == [15]
    assert settings.PDF_VISUAL_RENDER_DPI == 120
    assert settings.PDF_VISUAL_IMAGE_MAX_SIDE == 1400
    assert settings.PDF_VISUAL_IMAGE_QUALITY == 75
    assert settings.VISUAL_MODEL_MAX_OUTPUT_TOKENS == 1536


def test_visual_parse_legacy_max_retries_env_remains_compatible():
    settings = Settings(_env_file=None, VISUAL_MODEL_MAX_RETRIES=2)

    assert settings.VISUAL_MODEL_MAX_ATTEMPTS == 2


def test_four_page_worst_case_model_wait_stays_within_celery_limits():
    settings = Settings(_env_file=None)
    per_page_seconds = 90 + settings.VISUAL_MODEL_RETRY_DELAYS[0] + 75
    four_page_seconds = per_page_seconds * 4

    assert four_page_seconds == 720
    assert four_page_seconds < settings.CELERY_TASK_SOFT_TIME_LIMIT
    assert settings.CELERY_TASK_SOFT_TIME_LIMIT < settings.CELERY_TASK_TIME_LIMIT


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("VISUAL_MODEL_PAGE_CONCURRENCY", 2),
        ("VISUAL_MODEL_RETRY_DELAYS", "15,nope,60"),
        ("VISUAL_MODEL_READ_TIMEOUT_SECONDS", 0),
    ],
)
def test_visual_parse_settings_reject_invalid_values(field, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})
