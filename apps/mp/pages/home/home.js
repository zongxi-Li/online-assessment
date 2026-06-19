const api = require('../../utils/api')

Page({
  data: { userInfo: null, activeTab: 'pending', tabs: [{key:'pending',label:'待考试'},{key:'answering',label:'进行中'},{key:'completed',label:'已完成'}], exams: [], filteredExams: [], loading: false },
  onLoad() { if (!api.checkLogin()) return },
  onShow() { if (!api.checkLogin()) return; this.setData({ userInfo: getApp().globalData.userInfo }); this.loadData() },
  async loadData() {
    this.setData({ loading: true })
    try { const res = await api.get('/worker/exams'); this.setData({ exams: res.data || [] }); this.applyFilter() }
    catch (e) { this.setData({ exams: [], filteredExams: [] }) }
    finally { this.setData({ loading: false }); wx.stopPullDownRefresh() }
  },
  selectTab(e) { this.setData({ activeTab: e.currentTarget.dataset.key }); this.applyFilter() },
  applyFilter() {
    const key = this.data.activeTab
    const filtered = this.data.exams.filter(item => key === 'completed'
      ? ['PASSED','FAILED','GRADED','SUBMITTED'].includes(item.participant_status)
      : key === 'answering' ? item.participant_status === 'ANSWERING' : item.participant_status === 'NOT_STARTED')
    this.setData({ filteredExams: filtered })
  },
  openExam(e) {
    const item = this.data.filteredExams[e.currentTarget.dataset.index]
    if (item.result?.attempt_id) wx.navigateTo({ url: `/pages/report/report?attemptId=${item.result.attempt_id}` })
    else wx.navigateTo({ url: `/pages/exam/exam?id=${item.id}` })
  },
  onPullDownRefresh() { this.loadData() },
})
