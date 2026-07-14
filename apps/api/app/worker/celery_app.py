"""Celery Worker - 异步任务处理"""

from celery import Celery

from app.config import settings

celery_app = Celery(
    "smart-exam",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=settings.CELERY_TASK_TIME_LIMIT,
    task_soft_time_limit=settings.CELERY_TASK_SOFT_TIME_LIMIT,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_default_queue=settings.CELERY_DOCUMENT_QUEUE,
    task_routes={
        "generate_question_candidates": {"queue": settings.CELERY_DOCUMENT_QUEUE},
        "parse_visual_document_v2": {"queue": settings.CELERY_LAYOUT_QUEUE},
    },
)


@celery_app.task(name="generate_question_candidates", bind=True, max_retries=2)
def generate_question_candidates_task(self, task_id: str, tenant_id: str, user_id: str, payload: dict):
    """Generate phase-3 isolated document-AI question candidates."""
    import asyncio

    from app.database import async_session_factory
    from app.models.question import QuestionGenerationTask
    from app.services.candidate_generation_service import QuestionCandidateGenerationService

    async def _run():
        async with async_session_factory() as db:
            from app.services.ai_config_service import apply_model_configs_from_db

            await apply_model_configs_from_db(db)
            task = await db.get(QuestionGenerationTask, task_id)
            if task is None or task.tenant_id != tenant_id:
                return
            await QuestionCandidateGenerationService().generate_for_task(
                db,
                task,
                user_id,
                knowledge_point_ids=payload.get("knowledgePointIds") or None,
                option_count=payload.get("optionCount", 4),
            )
            await db.commit()

    asyncio.run(_run())


@celery_app.task(name="parse_visual_document_v2", bind=True, max_retries=2)
def parse_visual_document_v2_task(self, parse_task_id: str, enable_visual: bool = True, force_reparse: bool = False):
    """Run PDF Visual Parse V2 in the dedicated layout queue."""
    import asyncio

    from app.services.document_parse_task_service import DocumentParseTaskService

    async def _run():
        from app.database import async_session_factory
        from app.services.ai_config_service import apply_model_configs_from_db

        async with async_session_factory() as db:
            await apply_model_configs_from_db(db)
        await DocumentParseTaskService().run_visual_parse_v2_task(
            parse_task_id,
            enable_visual=enable_visual,
            force_reparse=force_reparse,
        )

    asyncio.run(_run())

