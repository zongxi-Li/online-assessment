const api = require('../../utils/api')

const typeLabels = {
  single_choice: '单项选择题',
  multiple_choice: '多项选择题',
  true_false: '判断题',
  fill_blank: '填空题',
  ordering: '排序题',
  scenario_choice: '情境选择题',
}
const formatRemaining = seconds => `${Math.floor(seconds / 60)} 分 ${String(seconds % 60).padStart(2, '0')} 秒`

Page({
  data: {
    examId: '',
    attemptId: '',
    questions: [],
    currentIndex: 0,
    answers: {},
    remainingSeconds: 0,
    remainingText: '0 分 00 秒',
    loading: false,
    submitted: false,
    clientSeq: 0,
  },

  onLoad(options) {
    if (!api.checkLogin()) return
    this.setData({ examId: options.id })
    this.startExam()
    this.networkListener = status => {
      if (status.isConnected) this.flushAnswers()
    }
    wx.onNetworkStatusChange(this.networkListener)
  },

  async startExam() {
    this.setData({ loading: true })
    try {
      const res = await api.post(`/worker/exams/${this.data.examId}/start`)
      const detail = res.data
      const answers = {}
      detail.questions.forEach((item, index) => {
        item.question.question_type_label = typeLabels[item.question.question_type] || '客观题'
        item.question.display_image_url = item.question.source_image_url || item.question.source_context_image_url || item.question.image_preview?.image_url || item.question.imagePreview?.imageUrl || ''
        const saved = detail.saved_answers[item.paper_question_id]
        if (saved && Object.keys(saved).length) answers[index] = saved
      })
      const deadline = new Date(detail.deadline).getTime()
      const remaining = Math.max(0, Math.floor((deadline - Date.now()) / 1000))
      this.setData({
        attemptId: detail.attempt_id,
        questions: detail.questions,
        answers,
        remainingSeconds: remaining,
        remainingText: formatRemaining(remaining),
      })
      this.startTimer()
    } catch (e) {
      wx.showToast({ title: '考试暂不可用', icon: 'none' })
    } finally {
      this.setData({ loading: false })
    }
  },

  startTimer() {
    if (this.timer) clearInterval(this.timer)
    this.timer = setInterval(() => {
      const left = this.data.remainingSeconds - 1
      if (left <= 0) {
        clearInterval(this.timer)
        this.setData({ remainingSeconds: 0, remainingText: '0 分 00 秒' })
        this.doSubmit(true)
      } else {
        this.setData({ remainingSeconds: left, remainingText: formatRemaining(left) })
      }
    }, 1000)
  },

  queueSave(index, answer) {
    const seq = this.data.clientSeq + 1
    this.setData({ [`answers.${index}`]: answer, clientSeq: seq })
    clearTimeout(this.saveTimer)
    this.saveTimer = setTimeout(() => this.saveAnswer(index, seq), 600)
  },

  onSelectOption(e) {
    const index = e.currentTarget.dataset.index
    const key = e.currentTarget.dataset.key
    const question = this.data.questions[index].question
    const current = this.data.answers[index] || { selected_keys: [] }
    let keys = current.selected_keys || []
    if (question.question_type === 'single_choice' || question.question_type === 'scenario_choice') {
      keys = [key]
    } else {
      keys = keys.includes(key) ? keys.filter(item => item !== key) : keys.concat(key)
    }
    this.queueSave(index, { selected_keys: keys })
  },

  onTrueFalse(e) {
    this.queueSave(e.currentTarget.dataset.index, { value: e.currentTarget.dataset.value === 'true' })
  },

  onFillInput(e) {
    this.queueSave(e.currentTarget.dataset.index, { blanks: [e.detail.value] })
  },

  onOrderStep(e) {
    const index = e.currentTarget.dataset.index
    const key = e.currentTarget.dataset.key
    const current = this.data.answers[index]?.order || []
    const order = current.includes(key) ? current.filter(item => item !== key) : current.concat(key)
    this.queueSave(index, { order })
  },

  previewQuestionImage(e) {
    const url = e.currentTarget.dataset.url
    if (url) wx.previewImage({ current: url, urls: [url] })
  },

  async saveAnswer(index, seq) {
    const item = this.data.questions[index]
    const answer = this.data.answers[index]
    if (!answer || !item) return
    try {
      await api.put(`/worker/attempts/${this.data.attemptId}/answers`, {
        answers: [{ paper_question_id: item.paper_question_id, answer, client_seq: seq || this.data.clientSeq }],
      })
    } catch (e) {}
  },

  async flushAnswers() {
    const payload = this.data.questions.map((item, index) => ({
      paper_question_id: item.paper_question_id,
      answer: this.data.answers[index] || {},
      client_seq: this.data.clientSeq,
    }))
    if (!payload.length || !this.data.attemptId) return
    try {
      await api.put(`/worker/attempts/${this.data.attemptId}/answers`, { answers: payload })
    } catch (e) {}
  },

  prevQuestion() {
    if (this.data.currentIndex > 0) this.setData({ currentIndex: this.data.currentIndex - 1 })
  },

  nextQuestion() {
    if (this.data.currentIndex < this.data.questions.length - 1) this.setData({ currentIndex: this.data.currentIndex + 1 })
  },

  handleSubmit() {
    if (this.data.submitted) return
    wx.showModal({
      title: '确认交卷',
      content: '提交后不能修改答案，确定交卷吗？',
      success: res => { if (res.confirm) this.doSubmit(false) },
    })
  },

  async doSubmit(timeout) {
    if (this.data.submitted) return
    this.setData({ loading: true, submitted: true })
    if (this.timer) clearInterval(this.timer)
    try {
      await this.flushAnswers()
      await api.post(`/worker/attempts/${this.data.attemptId}/submit`, { idempotency_key: `mp-${this.data.attemptId}` })
      wx.redirectTo({ url: `/pages/report/report?attemptId=${this.data.attemptId}` })
    } catch (e) {
      if (!timeout) {
        this.setData({ submitted: false })
        this.startTimer()
      }
    } finally {
      this.setData({ loading: false })
    }
  },

  onUnload() {
    if (this.timer) clearInterval(this.timer)
    if (this.saveTimer) clearTimeout(this.saveTimer)
    if (this.networkListener) wx.offNetworkStatusChange(this.networkListener)
  },
})
