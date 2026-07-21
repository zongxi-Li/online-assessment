const labels = {
  active: '启用',
  disabled: '停用',
  draft: '草稿',
  pending_review: '待审核',
  published: '已发布',
  changes_requested: '需修改',
  archived: '已归档',
  DRAFT: '草稿',
  REVIEWING: '审核中',
  PUBLISHED: '已发布',
  DISABLED: '已停用',
  ACTIVE: '启用',
  RESIGNED: '已离职',
  PENDING_ACTIVATION: '待激活',
  UNUSED: '未使用',
  USED: '已使用',
  EXPIRED: '已过期',
  REVOKED: '已撤销',
  LOCKED: '已锁定',
  SYSTEM_ADMIN: '系统管理员',
  WORKSHOP_ADMIN: '车间负责人',
  WORKER: '工人',
  UPLOADED: '已上传',
  PARSING: '解析中',
  PARSED: '解析完成',
  PARSE_FAILED: '解析失败',
  NOT_STARTED: '未开始',
  IN_PROGRESS: '进行中',
  FINISHED: '已结束',
  CLOSED: '已关闭',
  CANCELLED: '已取消',
  ANSWERING: '答题中',
  SUBMITTED: '已交卷',
  GRADED: '已判分',
  PASSED: '已合格',
  FAILED: '未合格',
  ABSENT: '缺考',
  pending: '等待处理',
  queued: '排队中',
  running: '执行中',
  success: '成功',
  succeeded: '成功',
  completed: '已完成',
  failed: '失败',
  single_choice: '单项选择题',
  multiple_choice: '多项选择题',
  true_false: '判断题',
  fill_blank: '填空题',
  ordering: '排序题',
  scenario_choice: '情境选择题',
  short_answer: '简答题',
  essay: '论述题',
  question_generate: 'AI 出题',
  document_parse: '资料解析',
  style_calibrate: '风格校准',
  subjective_grade: '主观题判分',
  report_generate: '报告生成',
  explain: '答案解析',
  regenerate_question: '重新生成单题',
  regenerate_type: '重新生成题型',
  regenerate_paper: '重新生成试卷',
}

const fileTypeLabels = {
  pdf: 'PDF 文档',
  doc: 'Word 文档',
  docx: 'Word 文档',
  xls: 'Excel 表格',
  xlsx: 'Excel 表格',
  image: '图片',
  jpg: '图片',
  jpeg: '图片',
  png: '图片',
  txt: '文本文件',
}

const actionLabels = {
  ai_generate: '智能生成',
  generate: '生成',
  regenerate: '重新生成',
  create: '创建',
  update: '修改',
  delete: '删除',
  upload: '上传',
  parse: '解析',
  publish: '发布',
  submit: '提交',
  export: '导出',
  login: '登录',
  logout: '退出登录',
  assign: '下发',
  close: '关闭',
}

const resourceLabels = {
  user: '用户',
  workshop: '车间',
  team: '班组',
  position: '岗位',
  worker: '工人',
  training_document: '培训资料',
  question: '题目',
  paper: '试卷',
  paper_version: '试卷版本',
  exam_task: '考试任务',
  exam_attempt: '答题记录',
  export_record: '导出记录',
  ai_config: 'AI 接口配置',
}

export function displayLabel(value, fallback = '-') {
  if (value === null || value === undefined || value === '') return fallback
  return labels[value] || labels[String(value).toLowerCase()] || value
}

export function questionTypeLabel(value) {
  return displayLabel(value)
}

export const textGenerationModeSpecs = {
  TEXT_BINARY_SINGLE: {
    value: 'TEXT_BINARY_SINGLE',
    label: '文本二选一',
    questionType: 'single_choice',
    optionCount: 2,
    correctAnswerCount: 1,
    requiredSelectionCount: 1,
    description: '2 个选项，选择 1 项',
  },
  TEXT_FOUR_CHOOSE_TWO: {
    value: 'TEXT_FOUR_CHOOSE_TWO',
    label: '文本四选二',
    questionType: 'multiple_choice',
    optionCount: 4,
    correctAnswerCount: 2,
    requiredSelectionCount: 2,
    description: '4 个选项，必须选择 2 项',
  },
}

export const questionGenerationDifficultySpecs = {
  STANDARD: { value: 'STANDARD', label: '标准' },
  EASY: { value: 'EASY', label: '简单' },
}

export function questionGenerationDifficultyLabel(difficulty) {
  const value = String(difficulty || 'STANDARD').trim().toUpperCase()
  return questionGenerationDifficultySpecs[value]?.label || '标准'
}

export const imageGenerationModeSpecs = {
  IMAGE_BINARY_SINGLE: {
    value: 'IMAGE_BINARY_SINGLE',
    label: '图片二选一',
    questionType: 'single_choice',
    optionCount: 2,
    correctAnswerCount: 1,
    requiredSelectionCount: 1,
    description: '2 个选项，选择 1 项',
  },
  IMAGE_FOUR_CHOOSE_TWO: {
    value: 'IMAGE_FOUR_CHOOSE_TWO',
    label: '图片四选二',
    questionType: 'multiple_choice',
    optionCount: 4,
    correctAnswerCount: 2,
    requiredSelectionCount: 2,
    description: '4 个选项，必须选择 2 项',
  },
}

export const candidateGenerationModeSpecs = {
  ...textGenerationModeSpecs,
  ...imageGenerationModeSpecs,
}

const skipReasonLabels = {
  duplicate: '重复题目',
  duplicate_candidate: '候选题重复',
  duplicate_question: '题库重复',
  no_source: '缺少来源',
  no_generation: '模型未生成',
  insufficient_options: '选项不足',
  insufficient_distractors: '干扰项不足',
  validation_failed: '校验失败',
  hard_validation_failed: '硬校验失败',
  semantic_review_failed: '语义审核失败',
  repair_failed: '修复失败',
  source_not_confirmed: '知识块未确认',
  provider_error: '模型服务失败',
}

export function textGenerationModeLabel(mode) {
  const value = String(mode || '').trim().toUpperCase()
  return textGenerationModeSpecs[value]?.label || mode || '-'
}

export function imageGenerationModeLabel(mode) {
  const value = String(mode || '').trim().toUpperCase()
  return imageGenerationModeSpecs[value]?.label || mode || '-'
}

export function candidateGenerationModeLabel(mode) {
  const value = String(mode || '').trim().toUpperCase()
  return candidateGenerationModeSpecs[value]?.label || mode || '-'
}

export function skipReasonLabel(reason) {
  if (!reason) return '-'
  const normalized = String(reason).trim().toLowerCase()
  return skipReasonLabels[normalized] || skipReasonLabels[normalized.replaceAll('-', '_')] || reason
}

export function questionRequiredSelectionText(question) {
  if (!question || typeof question !== 'object') return ''
  const count = question.required_selection_count ?? question.requiredSelectionCount
  if (!count) return ''
  return `选 ${count} 项`
}

export function isImageToTextQuestion(question) {
  if (!question || typeof question !== 'object') return false
  const preview = question.image_preview || question.imagePreview || {}
  const image = question.question_image || question.questionImage || {}
  const stem = String(question.stem || '').trim()
  const mode = question.image_question_mode
    || question.imageQuestionMode
    || preview.image_question_mode
    || preview.imageQuestionMode
    || image.image_question_mode
    || image.imageQuestionMode
  return mode === 'IMAGE_TO_TEXT'
    || Boolean(
      question.source_image_url
      || question.sourceImageUrl
      || preview.image_url
      || preview.imageUrl
      || image.storage_key
      || image.storageKey,
    )
    || (
      (question.question_type === 'single_choice' || question.questionType === 'single_choice')
      && /^(根据图片|根据图示|看图|图片所示|图中|根据所示)/.test(stem)
    )
}

export function questionDisplayTypeLabel(question) {
  if (!question || typeof question !== 'object') return questionTypeLabel(question)
  const generationMode = question.generation_mode || question.generationMode
  if (generationMode && candidateGenerationModeSpecs[String(generationMode).toUpperCase()]) {
    return candidateGenerationModeLabel(generationMode)
  }
  if (isImageToTextQuestion(question)) return '图片单选题'
  const type = question.question_type || question.questionType || question
  const requiredText = questionRequiredSelectionText(question)
  if (requiredText && String(type).toLowerCase() === 'multiple_choice') {
    return `${questionTypeLabel(type)} · ${requiredText}`
  }
  return questionTypeLabel(type)
}

export function fileTypeLabel(value) {
  if (!value) return '-'
  const normalized = String(value).toLowerCase().replace(/^\./, '')
  return fileTypeLabels[normalized] || String(value).toUpperCase()
}

export function actionLabel(value) {
  if (!value) return '-'
  return actionLabels[String(value).toLowerCase()] || displayLabel(value)
}

export function resourceLabel(value) {
  if (!value) return '-'
  return resourceLabels[String(value).toLowerCase()] || displayLabel(value)
}

export function formatDateTime(value) {
  if (!value) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date).replaceAll('/', '-')
}

export function shortIdentifier(value) {
  if (!value) return '-'
  const text = String(value)
  return text.length > 12 ? `${text.slice(0, 8)}...` : text
}
