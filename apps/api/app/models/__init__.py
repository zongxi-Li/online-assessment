"""模型包 - 导入所有模型供 Alembic 和应用使用"""

from app.models.access import Invitation, InvitationWorkshopScope, WorkerProfile, WorkshopAdminScope
from app.models.aiops import AICall, AITask, ModelRoute, PromptTemplate
from app.models.content import (
    Chapter,
    Course,
    Document,
    DocumentVersion,
    KnowledgeChunk,
    KnowledgePoint,
    ParseJob,
)
from app.models.document_image import (
    DocumentImageAsset,
    DocumentImageRegion,
    DocumentPageExtraction,
    QuestionCandidateMediaLink,
)
from app.models.document_knowledge import (
    DocumentKnowledgeBlock,
    DocumentKnowledgePoint,
    DocumentPage,
    DocumentParseTask,
    DocumentRegion,
    DocumentVisualBlock,
    SourceDocument,
)
from app.models.exam import Exam, ExamAnswer, ExamAttempt, ExamEvent
from app.models.identity import Class, ClassMember, Organization, Role, Tenant, User
from app.models.operations import (
    ExamParticipant,
    ExamResult,
    ExamTarget,
    ExportRecord,
    PaperQuestion,
    PaperVersion,
    QuestionResult,
)
from app.models.paper import Paper
from app.models.platform import AuditLog, FileRecord, Notification, SystemConfig
from app.models.question import (
    GeneratedQuestionCandidate,
    Question,
    QuestionDocumentAiSource,
    QuestionGenerationTask,
    QuestionReview,
    QuestionSourceTrace,
    QuestionVersion,
    StyleProfile,
    StyleProfileVersion,
)
from app.models.question_detail import QuestionAcceptedAnswer, QuestionOption
from app.models.source_document_image import (
    SourceDocumentImageAsset,
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)
from app.models.training import DocumentChunk
from app.models.workforce import Position, Team, Workshop

__all__ = [
    # identity
    "Tenant",
    "Organization",
    "Class",
    "ClassMember",
    "Role",
    "User",
    "Workshop",
    "Team",
    "Position",
    "WorkerProfile",
    "WorkshopAdminScope",
    "Invitation",
    "InvitationWorkshopScope",
    # content
    "Course",
    "Document",
    "DocumentVersion",
    "ParseJob",
    "Chapter",
    "KnowledgePoint",
    "KnowledgeChunk",
    "DocumentChunk",
    "SourceDocument",
    "DocumentPage",
    "DocumentRegion",
    "DocumentKnowledgePoint",
    "DocumentVisualBlock",
    "DocumentKnowledgeBlock",
    "DocumentParseTask",
    "SourceDocumentImageAsset",
    "SourceDocumentImageOccurrence",
    "SourceDocumentImageReference",
    "DocumentImageAsset",
    "DocumentImageRegion",
    "DocumentPageExtraction",
    "QuestionCandidateMediaLink",
    # question
    "Question",
    "QuestionVersion",
    "QuestionOption",
    "QuestionAcceptedAnswer",
    "QuestionReview",
    "QuestionGenerationTask",
    "GeneratedQuestionCandidate",
    "QuestionDocumentAiSource",
    "QuestionSourceTrace",
    "StyleProfile",
    "StyleProfileVersion",
    # paper
    "Paper",
    "PaperVersion",
    "PaperQuestion",
    # exam
    "Exam",
    "ExamAttempt",
    "ExamAnswer",
    "ExamEvent",
    "ExamTarget",
    "ExamParticipant",
    "ExamResult",
    "QuestionResult",
    "ExportRecord",
    # aiops
    "AITask",
    "AICall",
    "PromptTemplate",
    "ModelRoute",
    # platform
    "Notification",
    "AuditLog",
    "FileRecord",
    "SystemConfig",
]
