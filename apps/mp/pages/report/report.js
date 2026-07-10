const api = require('../../utils/api')

function displayAnswer(answer) {
  if (answer === null || answer === undefined) return '未作答'
  if (typeof answer !== 'object') return String(answer) || '未作答'
  if (Array.isArray(answer.selected_keys)) return answer.selected_keys.join('、') || '未作答'
  if (typeof answer.value === 'boolean') return answer.value ? '正确' : '错误'
  if (Array.isArray(answer.blanks)) return answer.blanks.join('；') || '未作答'
  if (Array.isArray(answer.order)) return answer.order.join(' -> ') || '未作答'
  if (answer.reference) return answer.reference
  return '未作答'
}

Page({
  data: { attemptId: '', result: null, loading: false },

  onLoad(options) {
    if (!api.checkLogin()) return
    this.setData({ attemptId: options.attemptId || '' })
    this.loadResult()
  },

  async loadResult() {
    if (!this.data.attemptId) return
    this.setData({ loading: true })
    try {
      const res = await api.get(`/worker/attempts/${this.data.attemptId}/result`)
      const result = res.data
      if (result.questions) {
        result.questions = result.questions.map(item => ({
          ...item,
          student_answer_text: displayAnswer(item.student_answer),
          correct_answer_text: displayAnswer(item.correct_answer),
          display_image_url: item.question?.source_image_url || item.question?.source_context_image_url || item.question?.image_preview?.image_url || item.question?.imagePreview?.imageUrl || '',
        }))
      }
      this.setData({ result })
    } catch (e) {
      wx.showToast({ title: '成绩暂不可查看', icon: 'none' })
    } finally {
      this.setData({ loading: false })
    }
  },

  previewQuestionImage(e) {
    const url = e.currentTarget.dataset.url
    if (url) wx.previewImage({ current: url, urls: [url] })
  },

  backHome() {
    wx.switchTab({ url: '/pages/home/home' })
  },
})
