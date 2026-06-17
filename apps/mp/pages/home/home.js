const api = require('../../utils/api')

Page({
  data: {
    userInfo: null,
    exams: [],
    stats: {
      totalExams: 0,
      completedExams: 0,
      wrongCount: 0,
      avgScore: 0,
    },
    loading: false,
  },

  onLoad() {
    if (!api.checkLogin()) return
  },

  onShow() {
    if (!api.checkLogin()) return
    const app = getApp()
    this.setData({ userInfo: app.globalData.userInfo })
    this.loadData()
  },

  async loadData() {
    this.setData({ loading: true })
    try {
      // 获取我的考试列表
      const res = await api.get('/me/exams')
      const exams = res.data || []
      this.setData({
        exams: exams.slice(0, 5),
        'stats.totalExams': exams.length,
      })
    } catch (e) {
      // 使用演示数据
      this.setData({
        exams: [
          { id: '1', name: '2024期末模拟考试', exam_type: 'formal', status: 'published', duration_minutes: 120 },
          { id: '2', name: '单元练习 - 第一章', exam_type: 'practice', status: 'published', duration_minutes: 30 },
        ],
        'stats.totalExams': 2,
      })
    } finally {
      this.setData({ loading: false })
    }
  },

  goExam(e) {
    const id = e.currentTarget.dataset.id
    wx.navigateTo({ url: `/pages/exam/exam?id=${id}` })
  },

  goPractice() {
    wx.switchTab({ url: '/pages/practice/practice' })
  },

  goWrong() {
    wx.switchTab({ url: '/pages/wrong/wrong' })
  },

  goReport() {
    wx.navigateTo({ url: '/pages/report/report' })
  },

  onPullDownRefresh() {
    this.loadData().then(() => {
      wx.stopPullDownRefresh()
    })
  },
})
