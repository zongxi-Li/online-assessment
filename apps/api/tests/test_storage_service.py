from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest

from app.config import settings
from app.services import storage_service


@pytest.mark.asyncio
async def test_signed_object_proxy_returns_memory_object(client):
    storage_key = "documents/test/preview.png"
    await storage_service.put_object(storage_key, b"png-bytes", "image/png")
    url = storage_service.signed_object_proxy_url(storage_key)

    response = await client.get(url)

    assert response.status_code == 200
    assert response.content == b"png-bytes"
    assert response.headers["content-type"].startswith("image/png")


@pytest.mark.asyncio
async def test_signed_object_proxy_rejects_tampered_signature(client):
    storage_key = "documents/test/thumbnail.jpg"
    await storage_service.put_object(storage_key, b"jpg-bytes", "image/jpeg")
    parsed = urlparse(storage_service.signed_object_proxy_url(storage_key))
    query = parse_qs(parsed.query)

    response = await client.get(
        "/api/storage/objects",
        params={
            "key": storage_key,
            "expires": query["expires"][0],
            "signature": "0" * 64,
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_presigned_get_object_uses_api_proxy_outside_test(monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "dev")

    url = await storage_service.presigned_get_object("documents/test/raw.jpg")

    assert url.startswith("/api/storage/objects?")
    assert "minio:9000" not in url
    assert "localhost:9000" not in url
