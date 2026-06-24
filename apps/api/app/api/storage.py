"""Signed object download endpoints."""

import mimetypes
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response

from app.services.storage_service import get_object, verify_object_signature

router = APIRouter(prefix="/storage", tags=["文件访问"])


@router.get("/objects")
async def get_signed_object(
    key: Annotated[str, Query(min_length=1, max_length=1024)],
    expires: int,
    signature: Annotated[str, Query(min_length=64, max_length=128)],
):
    if not verify_object_signature(key, expires, signature):
        raise HTTPException(status_code=403, detail="文件访问链接无效或已过期")
    try:
        content = await get_object(key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="文件不存在") from exc
    media_type = mimetypes.guess_type(key)[0] or "application/octet-stream"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=300"},
    )
