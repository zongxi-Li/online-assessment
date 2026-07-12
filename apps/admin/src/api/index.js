import request from './request'

// 认证
export const login = (data) => request.post('/auth/login', data)
export const invitationRegister = (data) => request.post('/auth/invitation-register', data)
export const previewInvitation = (token) => request.get('/auth/invitations/preview', { params: { token } })
export const getMe = () => request.get('/auth/me')
export const getMyProfile = () => request.get('/auth/me/profile')
export const changePassword = (data) => request.post('/auth/change-password', data)
export const getDashboard = () => request.get('/dashboard')

// 题库
export const listQuestions = (params) => request.get('/questions', { params })
export const createQuestion = (data) => request.post('/questions', data)
export const getQuestion = (id) => request.get(`/questions/${id}`)
export const updateQuestion = (id, data) => request.patch(`/questions/${id}`, data)
export const submitReview = (id) => request.post(`/questions/${id}/submit-review`)
export const approveQuestion = (id, data) => request.post(`/questions/${id}/approve`, data)
export const rejectQuestion = (id, data) => request.post(`/questions/${id}/reject`, data)
export const publishQuestion = (id) => request.post(`/questions/${id}/publish`)
export const disableQuestion = (id) => request.post(`/questions/${id}/disable`)
export const deleteQuestion = (id) => request.delete(`/questions/${id}`)
export const aiGenerateQuestions = (data) => request.post('/question-generation-tasks', data)
export const createQuestionGenerationTask = (data = {}) => request.post('/question-generation-tasks', data)
export const deleteQuestionGenerationTask = (id) => request.delete(`/question-generation-tasks/${id}`)
export const listQuestionGenerationTasks = (params) => request.get('/question-generation-tasks', { params })
export const getQuestionGenerationTask = (id) => request.get(`/question-generation-tasks/${id}`)
export const normalizeQuestionGenerationTaskStems = (id) => request.post(`/question-generation-tasks/${id}/normalize-question-stems`)
export const listQuestionGenerationTaskCandidates = (id, params) => request.get(`/question-generation-tasks/${id}/candidates`, { params })
export const generateQuestionGenerationTaskCandidates = (id, data) => request.post(`/question-generation-tasks/${id}/generate-candidates`, data, { timeout: 180000 })
export const generateImageCandidatesFromAssets = (id, data) => request.post(`/question-generation-tasks/${id}/generate-image-candidates-from-assets`, data, { timeout: 180000 })
export const validateQuestionGenerationTaskCandidate = (taskId, candidateId) => request.post(`/question-generation-tasks/${taskId}/candidates/${candidateId}/validate`, {}, { timeout: 120000 })
export const repairQuestionGenerationTaskCandidate = (taskId, candidateId) => request.post(`/question-generation-tasks/${taskId}/candidates/${candidateId}/repair`, {}, { timeout: 120000 })
export const getQuestionGenerationTaskCoverage = (id) => request.get(`/question-generation-tasks/${id}/coverage`)
export const listQuestionGenerationTaskCoveragePoints = (id, params) => request.get(`/question-generation-tasks/${id}/coverage/knowledge-points`, { params })
export const generateMissingQuestionGenerationTaskCandidates = (id, data) => request.post(`/question-generation-tasks/${id}/coverage/generate-missing`, data, { timeout: 180000 })
export const editQuestionGenerationTaskCandidate = (taskId, candidateId, data) => request.patch(`/question-generation-tasks/${taskId}/candidates/${candidateId}`, data)
export const approveQuestionGenerationTaskCandidate = (taskId, candidateId, data = {}) => request.post(`/question-generation-tasks/${taskId}/candidates/${candidateId}/approve`, data)
export const rejectQuestionGenerationTaskCandidateReview = (taskId, candidateId, data) => request.post(`/question-generation-tasks/${taskId}/candidates/${candidateId}/reject`, data)
export const regenerateQuestionGenerationTaskCandidate = (taskId, candidateId, data = {}) => request.post(`/question-generation-tasks/${taskId}/candidates/${candidateId}/regenerate`, data, { timeout: 180000 })
export const publishQuestionGenerationTaskCandidate = (taskId, candidateId) => request.post(`/question-generation-tasks/${taskId}/candidates/${candidateId}/publish`, {})
export const batchApproveQuestionGenerationTaskCandidates = (taskId, data) => request.post(`/question-generation-tasks/${taskId}/candidates/batch-approve`, data)
export const batchRejectQuestionGenerationTaskCandidates = (taskId, data) => request.post(`/question-generation-tasks/${taskId}/candidates/batch-reject`, data)
export const batchPublishQuestionGenerationTaskCandidates = (taskId, data) => request.post(`/question-generation-tasks/${taskId}/candidates/batch-publish`, data)
export const getQuestionDocumentAiSource = (id) => request.get(`/questions/${id}/document-ai-source`)
export const getQuestionSourceTraces = (id) => request.get(`/questions/${id}/source-traces`)
export const uploadQuestionGenerationTaskDocument = (id, data) => request.post(`/question-generation-tasks/${id}/documents`, data, {
  headers: { 'Content-Type': 'multipart/form-data' },
  timeout: 120000,
})
export const attachExistingQuestionGenerationTaskDocument = (id, data) => request.post(`/question-generation-tasks/${id}/documents/attach-existing`, data)
export const listQuestionGenerationTaskDocuments = (id) => request.get(`/question-generation-tasks/${id}/documents`)
export const parseQuestionGenerationTaskDocument = (taskId, documentId) => request.post(`/question-generation-tasks/${taskId}/documents/${documentId}/parse`, {}, { timeout: 180000 })
export const listQuestionGenerationTaskDocumentPages = (taskId, documentId) => request.get(`/question-generation-tasks/${taskId}/documents/${documentId}/pages`)
export const getQuestionGenerationTaskDocumentPage = (taskId, documentId, pageId) => request.get(`/question-generation-tasks/${taskId}/documents/${documentId}/pages/${pageId}`)
export const parseSourceDocumentV2 = (documentId, data = {}) => request.post(`/source-documents/${documentId}/parse-v2`, data)
export const getSourceDocumentParseTask = (taskId) => request.get(`/source-documents/parse-tasks/${taskId}`)
export const cancelSourceDocumentParseTask = (taskId) => request.post(`/source-documents/parse-tasks/${taskId}/cancel`)
export const extractSourceDocumentImageAssets = (documentId, data = {}) => request.post(`/source-documents/${documentId}/image-assets/extract`, data, { timeout: 120000 })
export const listSourceDocumentImageAssets = (documentId, params) => request.get(`/source-documents/${documentId}/image-assets`, { params })
export const runSourceDocumentImageKnowledgeBinding = (documentId, data = {}) => request.post(`/source-documents/${documentId}/image-knowledge-bindings/run`, data, { timeout: 180000 })
export const listSourceDocumentImageKnowledgeBindings = (documentId, params) => request.get(`/source-documents/${documentId}/image-knowledge-bindings`, { params })
export const confirmSourceDocumentImageKnowledgeBinding = (documentId, referenceId) => request.post(`/source-documents/${documentId}/image-knowledge-bindings/${referenceId}/confirm`)
export const rejectSourceDocumentImageKnowledgeBinding = (documentId, referenceId) => request.post(`/source-documents/${documentId}/image-knowledge-bindings/${referenceId}/reject`)
export const createKnowledgeBlockImageReference = (documentId, knowledgeBlockId, data) => request.post(`/source-documents/${documentId}/knowledge-blocks/${knowledgeBlockId}/image-references`, data)
export const listSourceDocumentVisualBlocks = (documentId, params) => request.get(`/source-documents/${documentId}/visual-blocks`, { params })
export const listSourceDocumentKnowledgeBlocks = (documentId, params) => request.get(`/source-documents/${documentId}/knowledge-blocks`, { params })
export const updateKnowledgeBlock = (blockId, data) => request.patch(`/knowledge-blocks/${blockId}`, data)
export const batchConfirmKnowledgeBlocks = (documentId, data) => request.post(`/source-documents/${documentId}/knowledge-blocks/batch-confirm`, data)
export const cleanKnowledgeBlocks = (documentId, data = {}) => request.post(`/source-documents/${documentId}/knowledge-blocks/clean`, data, { timeout: 120000 })
export const batchDisableKnowledgeBlocks = (documentId, data) => request.post(`/source-documents/${documentId}/knowledge-blocks/batch-disable`, data)
export const generateFromKnowledgeBlocks = (taskId, data) => request.post(`/question-generation-tasks/${taskId}/generate-from-knowledge-blocks`, data, { timeout: 180000 })
export const extractQuestionGenerationTaskKnowledgePoints = (id) => request.post(`/question-generation-tasks/${id}/extract-knowledge-points`, {}, { timeout: 180000 })
export const listQuestionGenerationTaskKnowledgePoints = (id, params) => request.get(`/question-generation-tasks/${id}/knowledge-points`, { params })
export const updateQuestionGenerationTaskKnowledgePoint = (taskId, pointId, data) => request.patch(`/question-generation-tasks/${taskId}/knowledge-points/${pointId}`, data)
export const confirmQuestionGenerationTaskKnowledgePoint = (taskId, pointId) => request.post(`/question-generation-tasks/${taskId}/knowledge-points/${pointId}/confirm`)
export const disableQuestionGenerationTaskKnowledgePoint = (taskId, pointId) => request.post(`/question-generation-tasks/${taskId}/knowledge-points/${pointId}/disable`)
export const deleteQuestionGenerationTaskKnowledgePoint = (taskId, pointId) => request.delete(`/question-generation-tasks/${taskId}/knowledge-points/${pointId}`)
export const splitQuestionGenerationTaskKnowledgePoint = (taskId, pointId, data) => request.post(`/question-generation-tasks/${taskId}/knowledge-points/${pointId}/split`, data)
export const mergeQuestionGenerationTaskKnowledgePoints = (taskId, data) => request.post(`/question-generation-tasks/${taskId}/knowledge-points/merge`, data)

// 试卷
export const listPaperBlueprints = (params) => request.get('/paper-blueprints', { params })
export const createPaperBlueprint = (data) => request.post('/paper-blueprints', data)
export const generatePaper = (data) => request.post('/papers/generate', data)
export const listPapers = (params) => request.get('/papers', { params })
export const previewPaper = (id) => request.get(`/papers/${id}/preview`)

// 考试
export const listExams = (params) => request.get('/exams', { params })
export const createExam = (data) => request.post('/exams', data)
export const getExam = (id) => request.get(`/exams/${id}`)
export const publishExam = (id) => request.post(`/exams/${id}/publish`)

// 阅卷
export const listGradingTasks = (params) => request.get('/grading-tasks', { params })
export const aiGrade = (taskId) => request.post(`/grading-tasks/${taskId}/run-ai`)
export const reviewGrade = (taskId, data) => request.post(`/grading-results/${taskId}/review`, data)

// 学习
export const listWrongQuestions = (params) => request.get('/me/wrong-questions', { params })
export const getLearningReport = () => request.get('/me/learning-report')
export const listRecommendations = (params) => request.get('/me/recommendations', { params })

// 内容
export const listDocuments = (params) => request.get('/documents', { params })
export const uploadDocument = (data) => request.post('/documents', data)
export const listKnowledgePoints = (params) => request.get('/knowledge-points', { params })

// 系统
export const getSystemHealth = () => request.get('/system/health')
export const listAuditLogs = (params) => request.get('/audit-logs', { params })
export const listAiTasks = (params) => request.get('/ai/tasks', { params })
export const getAiConfig = () => request.get('/system/ai-config')
export const updateAiConfig = (data) => request.put('/system/ai-config', data)
export const testAiConfig = (data) => request.post('/system/ai-config/test', data, { timeout: 320000 })

// 生产组织与人员
export const listWorkshops = () => request.get('/workshops')
export const createWorkshop = (data) => request.post('/workshops', data)
export const deleteWorkshop = (id) => request.delete(`/workshops/${id}`)
export const listTeams = (params) => request.get('/teams', { params })
export const createTeam = (data) => request.post('/teams', data)
export const deleteTeam = (id) => request.delete(`/teams/${id}`)
export const listPositions = () => request.get('/positions')
export const createPosition = (data) => request.post('/positions', data)
export const deletePosition = (id) => request.delete(`/positions/${id}`)
export const listWorkers = (params) => request.get('/admin/workers', { params })
export const createWorker = (data) => request.post('/admin/workers', data)
export const deleteWorkerProfile = (id) => request.delete(`/admin/workers/${id}`)
export const listWorkshopManagers = () => request.get('/workshop-managers')
export const createWorkshopManager = (data) => request.post('/workshop-managers', data)
export const updateWorker = (id, data) => request.patch(`/workers/${id}`, data)
export const batchImportWorkers = (data) => request.post('/workers/batch-import', data)

// 封闭邀请与账号激活
export const listInvitations = (params) => request.get('/admin/invitations', { params })
export const createSystemAdminInvitation = (data) => request.post('/admin/invitations/system-admin', data)
export const createWorkshopAdminInvitation = (data) => request.post('/admin/invitations/workshop-admin', data)
export const createWorkerInvitation = (id, data) => request.post(`/admin/workers/${id}/invitation`, data)
export const batchCreateWorkerInvitations = (data) => request.post('/admin/workers/invitations/batch', data)
export const revokeInvitation = (id) => request.post(`/admin/invitations/${id}/revoke`)
export const regenerateInvitation = (id) => request.post(`/admin/invitations/${id}/regenerate`)
export const deleteInvitation = (id) => request.delete(`/admin/invitations/${id}`)
export const updateWorkerProfileStatus = (id, data) => request.patch(`/admin/workers/${id}/status`, data)
export const importWorkerProfiles = (data) => request.post('/admin/workers/import', data)
export const downloadWorkerImportTemplate = () => request.get('/admin/workers/import-template', { responseType: 'blob' })
export const importWorkerProfilesFile = (data) => request.post('/admin/workers/import-file', data, {
  headers: { 'Content-Type': 'multipart/form-data' },
  timeout: 120000,
})

// 培训资料与资料出题
export const listTrainingDocuments = () => request.get('/training-documents')
export const deleteTrainingDocument = (id) => request.delete(`/training-documents/${id}`)
export const uploadTrainingDocument = (data) => request.post('/training-documents/upload', data, {
  headers: { 'Content-Type': 'multipart/form-data' },
  timeout: 120000,
})
export const parseTrainingDocument = (id) => request.post(`/training-documents/${id}/parse`)
export const generateFromDocuments = (data) => request.post('/ai/questions/generate-from-documents', data, { timeout: 180000 })
export const getDocumentPagePreview = (id, pageNumber) => request.get(`/admin/documents/${id}/pages/${pageNumber}/preview`)

// 试卷版本
export const listPaperVersions = () => request.get('/paper-versions')
export const getPaperVersion = (id) => request.get(`/paper-versions/${id}`)
export const createPaperVersion = (data) => request.post('/paper-versions', data)
export const updatePaperVersion = (id, data) => request.patch(`/paper-versions/${id}`, data)
export const deletePaperVersion = (id) => request.delete(`/paper-versions/${id}`)
export const exportPaperVersion = (id) => request.get(`/paper-versions/${id}/export`, { responseType: 'blob' })
export const addPaperQuestions = (versionId, data) => request.post(`/paper-versions/${versionId}/questions`, data)
export const updatePaperQuestion = (versionId, itemId, data) => request.patch(`/paper-versions/${versionId}/questions/${itemId}`, data)
export const deletePaperQuestion = (versionId, itemId) => request.delete(`/paper-versions/${versionId}/questions/${itemId}`)
export const submitPaperReview = (id) => request.post(`/paper-versions/${id}/submit-review`)
export const publishPaperVersion = (id) => request.post(`/paper-versions/${id}/publish`)
export const copyPaperVersion = (id, data = {}) => request.post(`/paper-versions/${id}/copy`, data)
export const regeneratePaperQuestion = (versionId, itemId, data) => request.post(`/paper-versions/${versionId}/questions/${itemId}/regenerate`, data, { timeout: 120000 })
export const regeneratePaperType = (versionId, type, data) => request.post(`/paper-versions/${versionId}/question-types/${type}/regenerate`, data, { timeout: 180000 })
export const regeneratePaper = (versionId, data) => request.post(`/paper-versions/${versionId}/regenerate`, data, { timeout: 180000 })

// 考试任务与统计
export const listExamTasks = () => request.get('/exam-tasks')
export const createExamTask = (data) => request.post('/exam-tasks', data)
export const closeExamTask = (id) => request.post(`/exam-tasks/${id}/close`)
export const deleteExamTask = (id) => request.delete(`/exam-tasks/${id}`)
export const getExamStatistics = (id) => request.get(`/exam-statistics/${id}`)
export const exportExamStatistics = (id) => request.get(`/exam-statistics/${id}/export`, { responseType: 'blob' })

// 工人考试端
export const listWorkerExams = () => request.get('/worker/exams')
export const startWorkerExam = (id) => request.post(`/worker/exams/${id}/start`)
export const saveWorkerAnswers = (attemptId, data) => request.put(`/worker/attempts/${attemptId}/answers`, data)
export const submitWorkerExam = (attemptId, data) => request.post(`/worker/attempts/${attemptId}/submit`, data)
export const getWorkerExamResult = (attemptId) => request.get(`/worker/attempts/${attemptId}/result`)
