const api = require('../../utils/api')

Page({
  data: { userInfo: null, isManager:false, activeTab: 'pending', tabs: [{key:'pending',label:'待考试'},{key:'answering',label:'进行中'},{key:'completed',label:'已完成'}], exams: [], filteredExams: [], loading: false, metrics:[] },
  onLoad() { if (!api.checkLogin()) return },
  onShow() { if (!api.checkLogin()) return; const userInfo=getApp().globalData.userInfo,isManager=['SYSTEM_ADMIN','WORKSHOP_ADMIN'].includes(userInfo?.role_code); this.setData({ userInfo,isManager }); this.loadData() },
  async loadData() {
    this.setData({ loading: true })
    try {
      if(this.data.isManager){
        const [documents,papers,tasks,workers]=await Promise.all([api.get('/training-documents'),api.get('/paper-versions'),api.get('/exam-tasks'),api.get('/admin/workers',{page_size:200})])
        this.setData({metrics:[{label:'培训资料',value:(documents.data||[]).length},{label:'试卷版本',value:(papers.data||[]).length},{label:'考试任务',value:(tasks.data||[]).length},{label:'在册工人',value:(workers.data?.items||[]).length}]})
      }else{const res = await api.get('/worker/exams'); this.setData({ exams: res.data || [] }); this.applyFilter()}
    }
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
  openManager(){wx.navigateTo({url:'/pages/manager/manager'})},
  onPullDownRefresh() { this.loadData() },
})
