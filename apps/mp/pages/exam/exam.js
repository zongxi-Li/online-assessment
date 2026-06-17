const api = require('../../utils/api')

Page({
  data: {
    examId: '',
    attemptId: '',
    exam: null,
    questions: [],
    currentIndex: 0,
    answers: {},
    remainingSeconds: 0,
    loading: false,
    submitted: false,
  },

  onLoad(options) {
    if (!api.checkLogin()) return
    this.setData({ examId: options.id })
    this.startExam()
  },

  async startExam() {
    this.setData({ loading: true })
    try {
      // 创建考试尝试
      const res = await api.post(`/exams/${this.data.examId}/attempts`)
      const attemptId = res.data.id
      this.setData({ attemptId })

      // 获取尝试详情
      const detailRes = await api.get(`/attempts/${attemptId}`)
      const detail = detailRes.data
      this.setData({
        exam: detail.exam,
        questions: detail.questions,
        remainingSeconds: detail.remaining_seconds || 7200,
      })

      // 开始倒计时
      this.startTimer()
    } catch (e) {
      wx.showToast({ title: '加载失败', icon: 'none' })
    } finally {
      this.setData({ loading: false })
    }
  },

  startTimer() {
    this.timer = setInterval(() => {
      if (this.data.remainingSeconds > 0) {
        this.setData({ remainingSeconds: this.data.remainingSeconds - 1 })
      } else {
        clearInterval(this.timer)
        this.handleSubmit()
      }
    }, 1000)
  },

  onAnswerInput(e) {
    const { index } = e.currentTarget.dataset
    const value = e.detail.value
    this.setData({ [`answers.${index}`]: value })
  },

  onSelectOption(e) {
    const { questionIndex, optionKey } = e.currentTarget.dataset
    const question = this.data.questions[questionIndex]
    if (question.question.question_type === 'single_choice') {
      this.setData({ [`answers.${questionIndex}`]: { selected_keys: [optionKey] } })
    } else if (question.question.question_type === 'multiple_choice') {
      const current = this.data.answers[questionIndex] || { selected_keys: [] }
      let keys = current.selected_keys || []
      if (keys.includes(optionKey)) {
        keys = keys.filter(k => k !== optionKey)
      } else {
        keys.push(optionKey)
      }
      this.setData({ [`answers.${questionIndex}`]: { selected_keys: keys } })
    }
  },

  async saveAnswer(index) {
    const answer = this.data.answers[index]
    if (!answer) return
    const question = this.data.questions[index]
    try {
      await api.put(`/attempts/${this.data.attemptId}/answers/${question.item_id}`, { answer })
    } catch (e) {
      // 静默失败
    }
  },

  prevQuestion() {
    if (this.data.currentIndex > 0) {
      this.saveAnswer(this.data.currentIndex)
      this.setData({ currentIndex: this.data.currentIndex - 1 })
    }
  },

  nextQuestion() {
    if (this.data.currentIndex < this.data.questions.length - 1) {
      this.saveAnswer(this.data.currentIndex)
      this.setData({ currentIndex: this.data.currentIndex + 1 })
    }
  },

  async handleSubmit() {
    if (this.data.submitted) return
    if (this.timer) clearInterval(this.timer)

    wx.showModal({
      title: '确认交卷',
      content: '确定要提交考试吗？',
      success: async (res) => {
        if (res.confirm) {
          await this.doSubmit()
        } else {
          this.startTimer()
        }
      },
    })
  },

  async doSubmit() {
    this.setData({ loading: true, submitted: true })
    try {
      // 保存最后一题
      await this.saveAnswer(this.data.currentIndex)
      // 提交
      const res = await api.post(`/attempts/${this.data.attemptId}/submit`, {})
      wx.showToast({ title: '提交成功', icon: 'success' })
      setTimeout(() => {
        wx.redirectTo({ url: '/pages/report/report' })
      }, 1500)
    } catch (e) {
      this.setData({ submitted: false })
    } finally {
      this.setData({ loading: false })
    }
  },

  onUnload() {
    if (this.timer) clearInterval(this.timer)
  },
})
