"""模型包 - 导入所有模型供 Alembic 和应用使用"""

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
from app.models.exam import Exam, ExamAnswer, ExamAttempt, ExamEvent
from app.models.grading import Appeal, GradingTask, Submission
from app.models.identity import Class, ClassMember, Organization, Role, Tenant, User
from app.models.learning import (
    FavoriteQuestion,
    KnowledgeMastery,
    LearningEvent,
    LearningReport,
    Recommendation,
    WrongQuestion,
)
from app.models.paper import Paper, PaperBlueprint, PaperItem
from app.models.platform import AuditLog, FileRecord, Notification, SystemConfig
from app.models.question import (
    Question,
    QuestionGenerationTask,
    QuestionReview,
    QuestionVersion,
    StyleProfile,
    StyleProfileVersion,
)

__all__ = [
    # identity
    "Tenant",
    "Organization",
    "Class",
    "ClassMember",
    "Role",
    "User",
    # content
    "Course",
    "Document",
    "DocumentVersion",
    "ParseJob",
    "Chapter",
    "KnowledgePoint",
    "KnowledgeChunk",
    # question
    "Question",
    "QuestionVersion",
    "QuestionReview",
    "QuestionGenerationTask",
    "StyleProfile",
    "StyleProfileVersion",
    # paper
    "Paper",
    "PaperBlueprint",
    "PaperItem",
    # exam
    "Exam",
    "ExamAttempt",
    "ExamAnswer",
    "ExamEvent",
    # grading
    "GradingTask",
    "Submission",
    "Appeal",
    # learning
    "WrongQuestion",
    "FavoriteQuestion",
    "LearningEvent",
    "KnowledgeMastery",
    "LearningReport",
    "Recommendation",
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
