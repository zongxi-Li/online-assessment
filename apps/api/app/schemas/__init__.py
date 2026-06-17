"""Schema 包"""

from app.schemas.business import (
    AnswerSave,
    AppealCreate,
    ExamAttemptOut,
    ExamCreate,
    ExamEventCreate,
    ExamOut,
    GradingTaskOut,
    LearningReportOut,
    PaperBlueprintCreate,
    PaperBlueprintOut,
    PaperGenerateRequest,
    PaperItemOut,
    PaperOut,
    QuestionCreate,
    QuestionGenerationTaskCreate,
    QuestionGenerationTaskOut,
    QuestionOut,
    QuestionUpdate,
    RecommendationOut,
    ReviewGrade,
    ReviewRequest,
    SubmitExam,
    WrongQuestionOut,
)
from app.schemas.common import (
    ApiResponse,
    PageRequest,
    PageResponse,
    error,
    paginate,
    success,
)
from app.schemas.content import (
    ChapterOut,
    CourseCreate,
    CourseOut,
    DocumentCreate,
    DocumentOut,
    KnowledgePointCreate,
    KnowledgePointMerge,
    KnowledgePointOut,
    KnowledgePointUpdate,
    ParseJobOut,
)
from app.schemas.identity import (
    ClassOut,
    LoginRequest,
    OrganizationOut,
    RefreshTokenRequest,
    RoleOut,
    TenantOut,
    UserCreate,
    UserOut,
    UserUpdate,
    WechatLoginRequest,
)

__all__ = [
    # common
    "ApiResponse", "PageRequest", "PageResponse", "success", "error", "paginate",
    # identity
    "LoginRequest", "WechatLoginRequest", "RefreshTokenRequest",
    "UserCreate", "UserUpdate", "UserOut", "TenantOut", "OrganizationOut", "ClassOut", "RoleOut",
    # content
    "CourseCreate", "CourseOut", "DocumentCreate", "DocumentOut", "ParseJobOut",
    "KnowledgePointCreate", "KnowledgePointUpdate", "KnowledgePointOut", "ChapterOut", "KnowledgePointMerge",
    # business
    "QuestionCreate", "QuestionUpdate", "QuestionOut",
    "QuestionGenerationTaskCreate", "QuestionGenerationTaskOut", "ReviewRequest",
    "PaperBlueprintCreate", "PaperBlueprintOut", "PaperGenerateRequest", "PaperOut", "PaperItemOut",
    "ExamCreate", "ExamOut", "ExamAttemptOut", "AnswerSave", "ExamEventCreate", "SubmitExam",
    "GradingTaskOut", "ReviewGrade", "AppealCreate",
    "WrongQuestionOut", "LearningReportOut", "RecommendationOut",
]
