const api = require('../../utils/api')

Page({
  data: {
    wrongQuestions: [],
    loading: false,
    page: 1,
    hasMore: true,
  },

  onLoad() {
    if (!api.checkLogin()) return
    this.loadData()
  },

  async loadData() {
    if (this.data.loading || !this.data.hasMore) return
    this.setData({ loading: true })
    try {
      const res = await api.get('/me/wrong-questions', { page: this.data.page, page_size: 20 })
      const items = res.data.items || res.data || []
      this.setData({
        wrongQuestions: this.data.page === 1 ? items : [...this.data.wrongQuestions, ...items],
        hasMore: items.length === 20,
      })
    } catch (e) {
      // 演示数据
      this.setData({
        wrongQuestions: [
          {
            id: 'w1',
            question: {
              question_type: 'single_choice',
              stem: '以下哪个不是 Python 的基本数据类型？',
              options: [
                { key: 'A', text: 'int' },
                { key: 'B', text: 'str' },
                { key: 'C', text: 'array' },
                { key: 'D', text: 'bool' },
              ],
            },
            wrong_answer: '{"selected_keys": ["A"]}',
            correct_answer: '{"selected_keys": ["C"]}',
            wrong_count: 2,
            created_at: '2024-01-15',
          },
        ],
      })
    } finally {
      this.setData({ loading: false })
    }
  },

  onReachBottom() {
    if (this.data.hasMore) {
      this.setData({ page: this.data.page + 1 })
      this.loadData()
    }
  },

  onPullDownRefresh() {
    this.setData({ page: 1, hasMore: true, wrongQuestions: [] })
    this.loadData().then(() => wx.stopPullDownRefresh())
  },

  markMastered(e) {
    const id = e.currentTarget.dataset.id
    wx.showModal({
      title: '确认',
      content: '标记为已掌握？',
      success: async (res) => {
        if (res.confirm) {
          try {
            await api.post(`/me/wrong-questions/${id}/mastered`)
            wx.showToast({ title: '已标记', icon: 'success' })
            this.setData({ page: 1, hasMore: true, wrongQuestions: [] })
            this.loadData()
          } catch (e) {}
        }
      },
    })
  },
})
