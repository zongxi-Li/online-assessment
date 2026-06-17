import request from './request'

// 认证
export const login = (data) => request.post('/auth/login', data)
export const getMe = () => request.get('/auth/me')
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
export const aiGenerateQuestions = (data) => request.post('/questions/ai-generate', data)

// 试卷
export const listPaperBlueprints = (params) => request.get('/paper-blueprints', { params })
export const createPaperBlueprint = (data) => request.post('/paper-blueprints', data)
export const generatePaper = (blueprintId) => request.post(`/paper-blueprints/${blueprintId}/generate`)
export const listPapers = (params) => request.get('/papers', { params })

// 考试
export const listExams = (params) => request.get('/exams', { params })
export const createExam = (data) => request.post('/exams', data)
export const getExam = (id) => request.get(`/exams/${id}`)
export const publishExam = (id) => request.post(`/exams/${id}/publish`)

// 阅卷
export const listGradingTasks = (params) => request.get('/grading/tasks', { params })
export const aiGrade = (taskId) => request.post(`/grading/tasks/${taskId}/ai-grade`)
export const reviewGrade = (taskId, data) => request.post(`/grading/tasks/${taskId}/review`, data)

// 学习
export const listWrongQuestions = (params) => request.get('/me/wrong-questions', { params })
export const listLearningReports = (params) => request.get('/me/learning-reports', { params })
export const listRecommendations = (params) => request.get('/me/recommendations', { params })

// 内容
export const listDocuments = (params) => request.get('/documents', { params })
export const uploadDocument = (data) => request.post('/documents', data)
export const listKnowledgePoints = (params) => request.get('/knowledge-points', { params })

// 系统
export const getSystemHealth = () => request.get('/system/health')
export const listAuditLogs = (params) => request.get('/system/audit-logs', { params })
export const listAiTasks = (params) => request.get('/system/ai-tasks', { params })
