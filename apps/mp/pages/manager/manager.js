const api = require('../../utils/api')
const app = getApp()
const has = permission => { const list = app.globalData.userInfo?.permissions || []; return list.includes('*') || list.includes(permission) }

Page({
  data: {
    tabs: [], active: 'people', loading: false, documents: [], papers: [], tasks: [], workshops: [], workers: [], invitations: [],
    stats: null, selectedTaskId: '', canUpload: false, canParse: false, canPaperCreate: false, canPaperPublish: false, canExamPublish: false,
    isSystemAdmin: false, showWorkerForm: false, showAdminInviteForm: false, adminRoleOptions: ['系统管理员', '车间管理员'],
    workerForm: { realName: '', employeeNo: '', phone: '', workshopIndex: 0 },
    adminInviteForm: { phone: '', roleIndex: 0, workshopIndex: 0 },
  },
  onLoad() {
    if (!api.checkLogin()) return
    const role = app.globalData.userInfo?.role_code
    if (!['SYSTEM_ADMIN', 'WORKSHOP_ADMIN'].includes(role)) { wx.switchTab({ url: '/pages/home/home' }); return }
    const isSystemAdmin = role === 'SYSTEM_ADMIN'
    const tabs = [
      { key: 'people', label: '人员' }, isSystemAdmin ? { key: 'invites', label: '邀请' } : null,
      has('content.create') || has('content.parse') ? { key: 'documents', label: '资料' } : null,
      has('paper.create') || has('paper.publish') ? { key: 'papers', label: '试卷' } : null,
      has('exam.create') || has('exam.publish') ? { key: 'tasks', label: '考试' } : null,
      has('result.read') ? { key: 'stats', label: '成绩' } : null,
    ].filter(Boolean)
    this.setData({ tabs, isSystemAdmin, canUpload: has('content.create'), canParse: has('content.parse'), canPaperCreate: has('paper.create'), canPaperPublish: has('paper.publish'), canExamPublish: has('exam.publish') })
    this.load()
  },
  async load() {
    this.setData({ loading: true })
    try {
      const [w, d, p, t, workers, invites] = await Promise.all([
        api.get('/workshops'),
        this.data.tabs.some(x => x.key === 'documents') ? api.get('/training-documents') : Promise.resolve({ data: [] }),
        this.data.tabs.some(x => x.key === 'papers') ? api.get('/paper-versions') : Promise.resolve({ data: [] }),
        this.data.tabs.some(x => ['tasks', 'stats'].includes(x.key)) ? api.get('/exam-tasks') : Promise.resolve({ data: [] }),
        api.get('/admin/workers', { page_size: 200 }),
        this.data.isSystemAdmin ? api.get('/admin/invitations') : Promise.resolve({ data: [] }),
      ])
      this.setData({ workshops: w.data || [], documents: d.data || [], papers: p.data || [], tasks: t.data || [], workers: workers.data?.items || [], invitations: invites.data || [] })
      if (!this.data.selectedTaskId && t.data?.length) this.setData({ selectedTaskId: t.data[0].id })
      if (this.data.active === 'stats') await this.loadStats()
    } finally { this.setData({ loading: false }); wx.stopPullDownRefresh() }
  },
  selectTab(e) { const active = e.currentTarget.dataset.key; this.setData({ active }); if (active === 'stats') this.loadStats() },
  toggleWorkerForm() { this.setData({ showWorkerForm: !this.data.showWorkerForm }) },
  toggleAdminInviteForm() { this.setData({ showAdminInviteForm: !this.data.showAdminInviteForm }) },
  formInput(e) { this.setData({ [e.currentTarget.dataset.path]: e.detail.value }) },
  pickWorkerWorkshop(e) { this.setData({ 'workerForm.workshopIndex': Number(e.detail.value) }) },
  pickAdminRole(e) { this.setData({ 'adminInviteForm.roleIndex': Number(e.detail.value) }) },
  pickAdminWorkshop(e) { this.setData({ 'adminInviteForm.workshopIndex': Number(e.detail.value) }) },
  async createWorker() {
    const f = this.data.workerForm, workshop = this.data.workshops[f.workshopIndex]
    if (!f.realName || !f.employeeNo || !/^1[3-9]\d{9}$/.test(f.phone) || !workshop) return wx.showToast({ title: '请完整填写有效信息', icon: 'none' })
    const result = await api.post('/admin/workers', { realName: f.realName, employeeNo: f.employeeNo, phone: f.phone, workshopId: workshop.id, teamId: null, positionId: null })
    this.setData({ showWorkerForm: false, workerForm: { realName: '', employeeNo: '', phone: '', workshopIndex: 0 } })
    const confirm = await new Promise(resolve => wx.showModal({ title: '档案创建成功', content: '是否立即生成工人邀请码？', success: resolve }))
    if (confirm.confirm) await this.inviteWorkerById(result.data.id)
    this.load()
  },
  async inviteWorker(e) { await this.inviteWorkerById(e.currentTarget.dataset.id) },
  async inviteWorkerById(id) { const result = await api.post(`/admin/workers/${id}/invitation`, { expiresInHours: 72 }); this.showCode(result.data.invitation_code) },
  showCode(code) { wx.showModal({ title: '一次性邀请码', content: code, confirmText: '复制', cancelText: '关闭', success: result => { if (result.confirm) wx.setClipboardData({ data: code }) } }) },
  async createAdminInvite() {
    const f = this.data.adminInviteForm
    if (!/^1[3-9]\d{9}$/.test(f.phone)) return wx.showToast({ title: '手机号格式不正确', icon: 'none' })
    let url = '/admin/invitations/system-admin', payload = { phone: f.phone, expiresInHours: 12 }
    if (f.roleIndex === 1) { const workshop = this.data.workshops[f.workshopIndex]; if (!workshop) return wx.showToast({ title: '请选择管理车间', icon: 'none' }); url = '/admin/invitations/workshop-admin'; payload.workshopIds = [workshop.id] }
    const result = await api.post(url, payload)
    this.setData({ showAdminInviteForm: false, adminInviteForm: { phone: '', roleIndex: 0, workshopIndex: 0 } })
    this.showCode(result.data.invitation_code); this.load()
  },
  async invitationAction(e) {
    const { id, status } = e.currentTarget.dataset
    if (status === 'UNUSED') {
      const result = await new Promise(resolve => wx.showActionSheet({ itemList: ['撤销邀请', '重新生成'], success: resolve, fail: () => resolve(null) }))
      if (!result) return
      if (result.tapIndex === 0) { await api.post(`/admin/invitations/${id}/revoke`); wx.showToast({ title: '已撤销' }) }
      else { const regenerated = await api.post(`/admin/invitations/${id}/regenerate`); this.showCode(regenerated.data.invitation_code) }
    } else { const regenerated = await api.post(`/admin/invitations/${id}/regenerate`); this.showCode(regenerated.data.invitation_code) }
    this.load()
  },
  async uploadDocument() { const workshop = this.data.workshops[0]; if (!workshop) return wx.showToast({ title: '未找到所属车间', icon: 'none' }); const picked = await new Promise(resolve => wx.chooseMessageFile({ count: 1, type: 'file', success: resolve, fail: () => resolve(null) })); const file = picked?.tempFiles?.[0]; if (!file) return; this.setData({ loading: true }); try { await api.upload('/training-documents/upload', file.path, { title: file.name.replace(/\.[^.]+$/, ''), workshop_id: workshop.id, file_version: '1.0', position_ids: '[]', product_models: '[]', parse_immediately: 'true' }); wx.showToast({ title: '上传成功' }); await this.load() } finally { this.setData({ loading: false }) } },
  async parseDocument(e) { await api.post(`/training-documents/${e.currentTarget.dataset.id}/parse`); wx.showToast({ title: '解析完成' }); this.load() },
  async paperAction(e) { const { id, action } = e.currentTarget.dataset; if (action === 'review') await api.post(`/paper-versions/${id}/submit-review`); if (action === 'publish') await api.post(`/paper-versions/${id}/publish`); wx.showToast({ title: action === 'review' ? '已提交审核' : '发布成功' }); this.load() },
  async closeTask(e) { const result = await new Promise(resolve => wx.showModal({ title: '关闭考试', content: '关闭后工人不能继续进入考试，确定吗？', success: resolve })); if (!result.confirm) return; await api.post(`/exam-tasks/${e.currentTarget.dataset.id}/close`); wx.showToast({ title: '已关闭' }); this.load() },
  chooseTask(e) { this.setData({ selectedTaskId: this.data.tasks[e.detail.value]?.id || '' }); this.loadStats() },
  async loadStats() { if (!this.data.selectedTaskId) return; const result = await api.get(`/exam-statistics/${this.data.selectedTaskId}`); this.setData({ stats: result.data }) },
  onPullDownRefresh() { this.load() },
})
