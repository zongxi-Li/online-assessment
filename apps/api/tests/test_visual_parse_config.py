import pytest
from pydantic import ValidationError

from app.config import Settings


def test_visual_parse_retry_delay_settings_use_requested_defaults_and_parse_csv():
    settings = Settings(_env_file=None, VISUAL_MODEL_RETRY_DELAYS="15, 30,60")

    assert settings.VISUAL_MODEL_PAGE_CONCURRENCY == 1
    assert settings.VISUAL_MODEL_CONNECT_TIMEOUT_SECONDS == 10
    assert settings.VISUAL_MODEL_READ_TIMEOUT_SECONDS == 90
    assert settings.VISUAL_MODEL_MAX_RETRIES == 3
    assert settings.VISUAL_MODEL_RETRY_DELAYS == [15, 30, 60]
    assert settings.PDF_VISUAL_RENDER_DPI == 120
    assert settings.PDF_VISUAL_IMAGE_MAX_SIDE == 1400
    assert settings.PDF_VISUAL_IMAGE_QUALITY == 75
    assert settings.VISUAL_MODEL_MAX_OUTPUT_TOKENS == 2048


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
