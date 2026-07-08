"""Image preparation helpers for PDF Visual Parse V2."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

from PIL import Image

DEFAULT_VISUAL_IMAGE_MAX_BYTES = 1_500_000


@dataclass(slots=True)
class PreparedVisualImage:
    content: bytes
    width: int
    height: int
    image_bytes: int
    format: str
    quality: int
    max_side: int

    @property
    def content_type(self) -> str:
        if self.format == "jpeg":
            return "image/jpeg"
        return f"image/{self.format}"


def normalize_image_format(image_format: str | None) -> str:
    normalized = str(image_format or "jpeg").strip().lower()
    if normalized in {"jpg", "jpeg"}:
        return "jpeg"
    if normalized == "png":
        return "png"
    return "jpeg"


def prepare_visual_image_from_bytes(
    content: bytes,
    *,
    max_side: int,
    quality: int,
    image_format: str = "jpeg",
    max_bytes: int = DEFAULT_VISUAL_IMAGE_MAX_BYTES,
) -> PreparedVisualImage:
    with Image.open(BytesIO(content)) as image:
        return prepare_visual_image(
            image.copy(),
            max_side=max_side,
            quality=quality,
            image_format=image_format,
            max_bytes=max_bytes,
        )


def prepare_visual_image(
    image: Image.Image,
    *,
    max_side: int,
    quality: int,
    image_format: str = "jpeg",
    max_bytes: int = DEFAULT_VISUAL_IMAGE_MAX_BYTES,
) -> PreparedVisualImage:
    normalized_format = normalize_image_format(image_format)
    target_max_side = max(1, int(max_side))
    target_quality = max(1, min(95, int(quality)))
    prepared = _resize_to_max_side(_coerce_image_mode(image, normalized_format), target_max_side)

    encoded = _encode_image(prepared, normalized_format, target_quality)
    actual_quality = target_quality
    actual_max_side = target_max_side
    if normalized_format == "jpeg" and max_bytes > 0:
        while len(encoded) > max_bytes and actual_quality > 60:
            actual_quality -= 5
            encoded = _encode_image(prepared, normalized_format, actual_quality)
        while len(encoded) > max_bytes and max(prepared.size) > 900:
            actual_max_side = max(900, int(max(prepared.size) * 0.9))
            prepared = _resize_to_max_side(prepared, actual_max_side)
            encoded = _encode_image(prepared, normalized_format, actual_quality)

    return PreparedVisualImage(
        content=encoded,
        width=int(prepared.width),
        height=int(prepared.height),
        image_bytes=len(encoded),
        format=normalized_format,
        quality=actual_quality,
        max_side=actual_max_side,
    )


def _coerce_image_mode(image: Image.Image, image_format: str) -> Image.Image:
    if image_format == "jpeg" and image.mode not in {"RGB", "L"}:
        return image.convert("RGB")
    if image_format == "jpeg" and image.mode == "L":
        return image.convert("RGB")
    return image


def _resize_to_max_side(image: Image.Image, max_side: int) -> Image.Image:
    longest = max(image.size)
    if longest <= max_side:
        return image
    ratio = max_side / float(longest)
    width = max(1, int(round(image.width * ratio)))
    height = max(1, int(round(image.height * ratio)))
    return image.resize((width, height), Image.Resampling.LANCZOS)


def _encode_image(image: Image.Image, image_format: str, quality: int) -> bytes:
    buffer = BytesIO()
    if image_format == "jpeg":
        image.save(buffer, format="JPEG", quality=quality, optimize=True, progressive=True)
    else:
        image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
