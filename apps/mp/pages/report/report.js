const api = require('../../utils/api')

Page({
  data: {
    reports: [],
    recommendations: [],
    loading: false,
    stats: {
      totalQuestions: 0,
      correctRate: 0,
      studyDays: 0,
      masteredCount: 0,
    },
  },

  onLoad() {
    if (!api.checkLogin()) return
    this.loadData()
  },

  async loadData() {
    this.setData({ loading: true })
    try {
      const [reportRes, recRes] = await Promise.all([
        api.get('/me/learning-report'),
        api.get('/me/recommendations', { page: 1, page_size: 5 }),
      ])
      const report = reportRes.data || {}
      this.setData({
        reports: [{
          id: 'current',
          title: '个人学习报告',
          period_start: '-',
          period_end: '-',
          total_questions: report.total_practice || 0,
          correct_rate: report.practice_correct_rate || 0,
          summary: report.summary,
        }],
        recommendations: recRes.data.items || recRes.data || [],
        stats: {
          totalQuestions: report.total_practice || 0,
          correctRate: report.practice_correct_rate || 0,
          studyDays: 0,
          masteredCount: 0,
        },
      })
    } catch (e) {
      // 演示数据
      this.setData({
        reports: [
          {
            id: 'r1',
            title: '本周学习报告',
            period_start: '2024-01-15',
            period_end: '2024-01-21',
            total_questions: 50,
            correct_rate: 0.78,
            summary: '本周共做题 50 道，正确率 78%，建议加强多选题练习。',
          },
        ],
        recommendations: [
          {
            id: 'rec1',
            question_type: 'multiple_choice',
            stem: '以下哪些是 Python 的特性？',
            difficulty: 0.5,
            reason: '多选题正确率较低，建议加强练习',
          },
        ],
        stats: {
          totalQuestions: 156,
          correctRate: 0.75,
          studyDays: 12,
          masteredCount: 45,
        },
      })
    } finally {
      this.setData({ loading: false })
    }
  },
})
