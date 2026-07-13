"""Tombstone endpoints for the removed legacy paper workflow."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query

from app.core.deps import CurrentUser, require_admin_role, require_permission
from app.core.errors import business_error

router = APIRouter(tags=["旧试卷管理"], dependencies=[Depends(require_admin_role)], deprecated=True)


def _legacy_paper_disabled():
    raise business_error(
        "LEGACY_PAPER_FEATURE_DISABLED",
        "旧 paper_blueprints/paper_items 组卷链路已停用，请使用 paper-versions、exam-tasks 和考试快照流程。",
        410,
    )


@router.post("/paper-blueprints", deprecated=True)
async def create_blueprint(
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("paper.create"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = data
    _legacy_paper_disabled()


@router.get("/paper-blueprints", deprecated=True)
async def list_blueprints(
    _: CurrentUser,
):
    _legacy_paper_disabled()


@router.post("/papers/generate", deprecated=True)
async def generate_paper(
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("paper.generate"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = data
    _legacy_paper_disabled()


@router.get("/papers", deprecated=True)
async def list_papers(
    _: CurrentUser,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    _ = (page, page_size)
    _legacy_paper_disabled()


@router.get("/papers/{paper_id}/preview", deprecated=True)
async def preview_paper(
    paper_id: str,
    _: CurrentUser,
):
    _ = paper_id
    _legacy_paper_disabled()


@router.post("/papers/{paper_id}/publish", deprecated=True)
async def publish_paper(
    paper_id: str,
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("paper.publish"))],
):
    _ = paper_id
    _legacy_paper_disabled()
