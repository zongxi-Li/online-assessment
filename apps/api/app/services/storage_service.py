"""MinIO object storage adapter with an in-memory test backend."""

import asyncio
from io import BytesIO

from minio import Minio

from app.config import settings

_test_objects: dict[str, bytes] = {}


def _client() -> Minio:
    return Minio(
        settings.MINIO_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY,
        secret_key=settings.MINIO_SECRET_KEY,
        secure=settings.MINIO_SECURE,
    )


def _ensure_bucket(client: Minio) -> None:
    if not client.bucket_exists(settings.MINIO_BUCKET):
        client.make_bucket(settings.MINIO_BUCKET)


async def put_object(storage_key: str, content: bytes, content_type: str | None = None) -> None:
    if settings.APP_ENV == "test":
        _test_objects[storage_key] = content
        return

    def upload() -> None:
        client = _client()
        _ensure_bucket(client)
        client.put_object(
            settings.MINIO_BUCKET,
            storage_key,
            BytesIO(content),
            length=len(content),
            content_type=content_type or "application/octet-stream",
        )

    await asyncio.to_thread(upload)


async def get_object(storage_key: str) -> bytes:
    if settings.APP_ENV == "test":
        if storage_key not in _test_objects:
            raise FileNotFoundError(storage_key)
        return _test_objects[storage_key]

    def download() -> bytes:
        response = _client().get_object(settings.MINIO_BUCKET, storage_key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    return await asyncio.to_thread(download)


async def remove_object(storage_key: str) -> None:
    if settings.APP_ENV == "test":
        _test_objects.pop(storage_key, None)
        return
    await asyncio.to_thread(_client().remove_object, settings.MINIO_BUCKET, storage_key)


async def presigned_get_object(storage_key: str, expires_seconds: int = 3600) -> str:
    if settings.APP_ENV == "test":
        return f"memory://{storage_key}"

    def sign() -> str:
        from datetime import timedelta

        return _client().presigned_get_object(
            settings.MINIO_BUCKET,
            storage_key,
            expires=timedelta(seconds=expires_seconds),
        )

    return await asyncio.to_thread(sign)
