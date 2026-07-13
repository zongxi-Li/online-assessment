"""Question 模块 - 题目、版本、选项、标签、审核、质量评分"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import AuditMixin, SoftDeleteMixin, TenantMixin, TimestampMixin, gen_uuid


class Question(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """题目"""

    __tablename__ = "questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    course_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("courses.id"), nullable=True)
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    # single_choice / multiple_choice / true_false / fill_blank / ordering / scenario_choice
    stem: Mapped[str] = mapped_column(Text, nullable=False)  # 题干
    stem_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer: Mapped[str] = mapped_column(Text, nullable=False)  # JSON: 标准答案
    accepted_answers: Mapped[str] = mapped_column(Text, default="[]")
    analysis: Mapped[str | None] = mapped_column(Text, nullable=True)  # 解析
    difficulty: Mapped[float] = mapped_column(Float, default=0.5)  # 0-1
    cognitive_level: Mapped[str | None] = mapped_column(String(50), nullable=True)  # remember/understand/apply/...
    score: Mapped[float] = mapped_column(Float, default=1.0)  # 默认分值
    status: Mapped[str] = mapped_column(String(30), default="draft")
    # generating / draft / pending_review / published / disabled / archived
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    source: Mapped[str] = mapped_column(String(30), default="MANUAL")
    # MANUAL / LEGACY_AI / DOCUMENT_AI
    source_task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_document_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("documents.id"), index=True, nullable=True
    )
    source_document_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("document_versions.id"), nullable=True
    )
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_section_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    generation_provider: Mapped[str | None] = mapped_column(String(100), nullable=True)
    generation_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    generation_prompt_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    generation_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    manually_modified: Mapped[bool] = mapped_column(Boolean, default=False)
    required_selection_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    knowledge_point_ids: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    tags: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    correct_rate: Mapped[float | None] = mapped_column(Float, nullable=True)


class QuestionVersion(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """题目版本 - 每次修改创建新版本"""

    __tablename__ = "question_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    stem_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    options: Mapped[str] = mapped_column(Text, default="[]")  # JSON: 选项列表
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    accepted_answers: Mapped[str] = mapped_column(Text, default="[]")
    analysis: Mapped[str | None] = mapped_column(Text, nullable=True)
    difficulty: Mapped[float] = mapped_column(Float, default=0.5)
    cognitive_level: Mapped[str | None] = mapped_column(String(50), nullable=True)
    score: Mapped[float] = mapped_column(Float, default=1.0)
    required_selection_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    change_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_document_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("documents.id"), nullable=True)
    source_document_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("document_versions.id"), nullable=True
    )
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_section_title: Mapped[str | None] = mapped_column(String(500), nullable=True)


class QuestionReview(TimestampMixin, TenantMixin, Base):
    """题目审核记录"""

    __tablename__ = "question_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), nullable=False)
    question_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("question_versions.id"), nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    # approved / rejected / changes_requested
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality_checks: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 门禁结果
    duplicate_score: Mapped[float | None] = mapped_column(Float, nullable=True)


class QuestionGenerationTask(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """AI 出题任务"""

    __tablename__ = "question_generation_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    course_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("courses.id"), nullable=True)
    workshop_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workshops.id"), index=True, nullable=True)
    document_ids: Mapped[str] = mapped_column(Text, default="[]")
    paper_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("papers.id"), nullable=True)
    paper_version_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("paper_versions.id"), nullable=True)
    generation_scope: Mapped[str] = mapped_column(String(30), default="BATCH")
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    # PENDING / PROCESSING / VALIDATING / PENDING_REVIEW / COMPLETED / FAILED
    progress: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[str] = mapped_column(String(50), default="preparing")
    config: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 生成配置
    knowledge_point_ids: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    count: Mapped[int] = mapped_column(Integer, default=5)
    difficulty_min: Mapped[float] = mapped_column(Float, default=0.3)
    difficulty_max: Mapped[float] = mapped_column(Float, default=0.7)
    style_profile_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    generated_count: Mapped[int] = mapped_column(Integer, default=0)
    accepted_count: Mapped[int] = mapped_column(Integer, default=0)
    total_candidate_count: Mapped[int] = mapped_column(Integer, default=0)
    passed_candidate_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_candidate_count: Mapped[int] = mapped_column(Integer, default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    metadata_json: Mapped[str] = mapped_column("metadata", Text, default="{}")


class GeneratedQuestionCandidate(TimestampMixin, TenantMixin, AuditMixin, SoftDeleteMixin, Base):
    """AI 生成候选题，独立于正式题库。"""

    __tablename__ = "generated_question_candidates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    generation_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_generation_tasks.id"), index=True, nullable=False
    )
    source_document_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("documents.id"), nullable=True)
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[str] = mapped_column(Text, default="[]")
    correct_answers: Mapped[str] = mapped_column(Text, default="[]")
    generation_mode: Mapped[str | None] = mapped_column(String(50), nullable=True)
    required_selection_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="DRAFT")
    # DRAFT / VALIDATING / PENDING_REVIEW / APPROVED / REJECTED / FAILED / PUBLISHED
    validation_status: Mapped[str] = mapped_column(String(30), default="PENDING")
    validation_result: Mapped[str] = mapped_column(Text, default="{}")
    generation_attempts: Mapped[int] = mapped_column(Integer, default=0)
    knowledge_point_ids: Mapped[str] = mapped_column(Text, default="[]")
    source_evidence: Mapped[str] = mapped_column(Text, default="[]")
    generation_prompt_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    review_prompt_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    model_metadata: Mapped[str] = mapped_column(Text, default="{}")
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    content_version: Mapped[int] = mapped_column(Integer, default=1)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    validated_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejected_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_candidate_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("generated_question_candidates.id"), nullable=True
    )
    regeneration_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_question_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("questions.id"), nullable=True)
    published_question_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("question_versions.id"), nullable=True
    )
    published_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duplicate_check_result: Mapped[str] = mapped_column(Text, default="{}")


class QuestionDocumentAiSource(TimestampMixin, TenantMixin, Base):
    """Immutable source trace from a published document-AI candidate to formal question."""

    __tablename__ = "question_document_ai_sources"
    __table_args__ = (
        UniqueConstraint("candidate_id", "knowledge_point_id", name="uq_question_document_ai_sources_candidate_kp"),
        UniqueConstraint("question_id", "knowledge_point_id", name="uq_question_document_ai_sources_question_kp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), index=True, nullable=False)
    question_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_versions.id"), index=True, nullable=False
    )
    candidate_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("generated_question_candidates.id"), index=True, nullable=False
    )
    generation_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_generation_tasks.id"), index=True, nullable=False
    )
    knowledge_point_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("document_knowledge_points.id"), index=True, nullable=False
    )
    document_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=True)
    page_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("document_pages.id"), nullable=True)
    region_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("document_regions.id"), nullable=True)
    source_text_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    source_locator_snapshot: Mapped[str] = mapped_column(Text, default="{}")
    knowledge_point_snapshot: Mapped[str] = mapped_column(Text, default="{}")
    candidate_snapshot: Mapped[str] = mapped_column(Text, default="{}")
    published_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)


class QuestionSourceTrace(TimestampMixin, TenantMixin, Base):
    """Immutable evidence trace from a published candidate to its source material."""

    __tablename__ = "question_source_traces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id"), index=True, nullable=False)
    question_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("question_versions.id"), index=True, nullable=False)
    candidate_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("generated_question_candidates.id"), index=True, nullable=True
    )
    source_kind: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    source_document_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("source_documents.id"), index=True, nullable=True)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    knowledge_block_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("document_knowledge_blocks.id"), index=True, nullable=True
    )
    visual_block_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    source_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_locator_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    evidence_snapshot_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)


class StyleProfile(TimestampMixin, TenantMixin, Base):
    """机构命题风格"""

    __tablename__ = "style_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    course_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("courses.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft/active/archived
    active_version: Mapped[int] = mapped_column(Integer, default=1)
    features: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 风格特征
    sample_count: Mapped[int] = mapped_column(Integer, default=0)


class StyleProfileVersion(TimestampMixin, TenantMixin, Base):
    """风格版本"""

    __tablename__ = "style_profile_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    style_profile_id: Mapped[str] = mapped_column(String(36), ForeignKey("style_profiles.id"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    features: Mapped[str] = mapped_column(Text, default="{}")  # JSON: 提取的特征
    prompt_text: Mapped[str | None] = mapped_column(Text, nullable=True)  # 风格 Prompt
    sample_ids: Mapped[str] = mapped_column(Text, default="[]")  # JSON: 样本题目 ID
    evaluation_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    evaluation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=False)
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
