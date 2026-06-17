"""Content Schema - 文档、知识点"""

from datetime import datetime

from pydantic import BaseModel


class CourseCreate(BaseModel):
    name: str
    code: str
    description: str | None = None


class CourseOut(BaseModel):
    id: str
    name: str
    code: str
    description: str | None
    status: str
    model_config = {"from_attributes": True}


class DocumentCreate(BaseModel):
    course_id: str | None = None
    title: str
    file_type: str
    file_size: int = 0
    file_hash: str | None = None
    original_filename: str
    storage_key: str


class DocumentOut(BaseModel):
    id: str
    course_id: str | None
    title: str
    file_type: str
    file_size: int
    file_hash: str | None
    original_filename: str
    status: str
    page_count: int
    current_version: int
    created_at: datetime | None = None
    model_config = {"from_attributes": True}


class ParseJobOut(BaseModel):
    id: str
    document_id: str
    status: str
    progress: int
    stage: str
    message: str | None
    error_message: str | None
    retry_count: int
    started_at: datetime | None = None
    finished_at: datetime | None = None
    model_config = {"from_attributes": True}


class KnowledgePointCreate(BaseModel):
    course_id: str
    chapter_id: str | None = None
    name: str
    canonical_name: str | None = None
    description: str | None = None
    importance: int = 3
    cognitive_levels: list[str] = ["remember", "understand"]
    prerequisites: list[str] = []
    tags: list[str] = []


class KnowledgePointUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    importance: int | None = None
    cognitive_levels: list[str] | None = None
    status: str | None = None
    tags: list[str] | None = None


class KnowledgePointOut(BaseModel):
    id: str
    course_id: str
    chapter_id: str | None
    name: str
    canonical_name: str | None
    description: str | None
    importance: int
    cognitive_levels: list[str] = []
    prerequisites: list[str] = []
    status: str
    version: int
    tags: list[str] = []
    model_config = {"from_attributes": True}


class ChapterOut(BaseModel):
    id: str
    course_id: str
    parent_id: str | None
    title: str
    level: int
    sort_order: int
    content_summary: str | None
    model_config = {"from_attributes": True}


class KnowledgePointMerge(BaseModel):
    source_ids: list[str]
    target_id: str
