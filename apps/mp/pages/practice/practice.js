const api = require('../../utils/api')

Page({
  data: {
    questions: [],
    currentIndex: 0,
    answers: {},
    correctKeys: [],
    showAnswer: false,
    loading: false,
    mode: 'random',
  },

  onLoad() {
    if (!api.checkLogin()) return
  },

  onShow() {
    if (!api.checkLogin()) return
    this.loadQuestions()
  },

  async loadQuestions() {
    this.setData({ loading: true })
    try {
      const res = await api.get('/me/practice/questions', { count: 10, mode: this.data.mode })
      const questions = res.data || []
      if (questions.length === 0) {
        wx.showToast({ title: '暂无练习题', icon: 'none' })
      }
      this.setData({ questions, currentIndex: 0, answers: {}, correctKeys: [], showAnswer: false })
    } catch (e) {
      // 演示数据
      this.setData({
        questions: [
          {
            id: 'demo1',
            question_type: 'single_choice',
            stem: '以下哪个是面向对象编程的特性？',
            options: [
              { key: 'A', text: '封装' },
              { key: 'B', text: '递归' },
              { key: 'C', text: '循环' },
              { key: 'D', text: '指针' },
            ],
            answer: '{"selected_keys": ["A"]}',
            analysis: '封装是面向对象编程的四大特性之一。',
            difficulty: 0.3,
          },
        ],
      })
    } finally {
      this.setData({ loading: false })
    }
  },

  onSelectOption(e) {
    if (this.data.showAnswer) return
    const { questionIndex, optionKey } = e.currentTarget.dataset
    const question = this.data.questions[questionIndex]
    if (question.question_type === 'single_choice') {
      this.setData({ [`answers.${questionIndex}`]: { selected_keys: [optionKey] } })
      this.submitCurrentAnswer()
    } else if (question.question_type === 'multiple_choice') {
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

  async submitCurrentAnswer() {
    const question = this.data.questions[this.data.currentIndex]
    const answer = this.data.answers[this.data.currentIndex]
    if (!question || !answer) return
    try {
      const res = await api.post('/me/practice/submit', {
        question_id: question.id,
        answer,
        request_explanation: false,
      })
      let correctKeys = []
      try {
        const correct = JSON.parse(res.data.correct_answer || '{}')
        correctKeys = correct.selected_keys || []
      } catch (e) {}
      this.setData({ correctKeys, showAnswer: true })
    } catch (e) {
      this.setData({ showAnswer: true })
    }
  },

  checkAnswer() {
    this.submitCurrentAnswer()
  },

  nextQuestion() {
    if (this.data.currentIndex < this.data.questions.length - 1) {
      this.setData({ currentIndex: this.data.currentIndex + 1, correctKeys: [], showAnswer: false })
    } else {
      wx.showToast({ title: '已完成所有题目', icon: 'success' })
      this.loadQuestions()
    }
  },

  changeMode(e) {
    const mode = e.currentTarget.dataset.mode
    this.setData({ mode })
    this.loadQuestions()
  },
})
