const app = getApp()
const api = require('../../utils/api')

Page({
  data: {
    mode: 'login',
    invitationCode: '',
    username: '',
    phone: '',
    password: '',
    confirmPassword: '',
    invitationPreview: null,
    loading: false,
  },

  onLoad(options) {
    this.setData({ username: '', password: '' })
    const token = options && (options.token || options.invitationCode)
    if (token) {
      this.setData({ mode: 'register', invitationCode: token })
      this.previewInvitation()
    }
  },

  onUsernameInput(e) {
    this.setData({ username: e.detail.value })
  },

  onPasswordInput(e) {
    this.setData({ password: e.detail.value })
  },

  setMode(e) {
    this.setData({ mode: e.currentTarget.dataset.mode, invitationPreview: null })
  },

  onFieldInput(e) {
    const field = e.currentTarget.dataset.field
    const update = { [field]: e.detail.value }
    if (field === 'invitationCode') update.invitationPreview = null
    this.setData(update)
  },

  async previewInvitation() {
    if (!this.data.invitationCode) return wx.showToast({ title: '请输入邀请码', icon: 'none' })
    this.setData({ loading: true })
    try {
      const response = await api.previewInvitation(this.data.invitationCode)
      this.setData({ invitationPreview: response.data })
      if (!response.data.valid) wx.showToast({ title: `邀请码${response.data.status}`, icon: 'none' })
    } finally { this.setData({ loading: false }) }
  },

  async handleLogin() {
    if (!this.data.username || !this.data.password) {
      wx.showToast({ title: '请输入用户名和密码', icon: 'none' })
      return
    }
    this.setData({ loading: true })
    try {
      const res = await api.login(this.data.username, this.data.password)
      const token = res.data.access_token
      app.globalData.token = token
      wx.setStorageSync('token', token)

      // 获取用户信息
      const meRes = await api.get('/auth/me')
      app.globalData.userInfo = meRes.data
      wx.setStorageSync('userInfo', meRes.data)

      wx.showToast({ title: '登录成功', icon: 'success' })
      setTimeout(() => {
        wx.switchTab({ url: meRes.data.must_change_password ? '/pages/profile/profile' : '/pages/home/home' })
      }, 1000)
    } catch (e) {
      // 错误已处理
    } finally {
      this.setData({ loading: false })
    }
  },

  async handleRegister() {
    const { invitationCode, username, phone, password, confirmPassword, invitationPreview } = this.data
    if (!invitationPreview || !invitationPreview.valid) return wx.showToast({ title: '请先查看邀请信息', icon: 'none' })
    const isWorker = invitationPreview.targetRole === 'WORKER'
    if (!invitationCode || !password || !confirmPassword || (!isWorker && (!username || !phone))) return wx.showToast({ title: '请填写完整注册信息', icon: 'none' })
    if (!isWorker && !/^1[3-9]\d{9}$/.test(phone)) return wx.showToast({ title: '手机号格式不正确', icon: 'none' })
    if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) return wx.showToast({ title: '密码至少8位且含字母和数字', icon: 'none' })
    if (password !== confirmPassword) return wx.showToast({ title: '两次密码不一致', icon: 'none' })
    this.setData({ loading: true })
    try {
      const payload = { invitationCode, password, confirmPassword }
      if (!isWorker) Object.assign(payload, { username, phone })
      await api.invitationRegister(payload)
      wx.showToast({ title: '注册成功', icon: 'success' })
      this.setData({ mode: 'login', username: isWorker ? invitationPreview.worker.employeeNo : username, password: '', confirmPassword: '', invitationPreview: null })
    } finally { this.setData({ loading: false }) }
  },
})
