const app = getApp()
const api = require('../../utils/api')

Page({
  data: {
    username: '',
    password: '',
    loading: false,
  },

  onLoad() {
    this.setData({ username: '', password: '' })
  },

  onUsernameInput(e) {
    this.setData({ username: e.detail.value })
  },

  onPasswordInput(e) {
    this.setData({ password: e.detail.value })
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
      if (meRes.data.role_code !== 'WORKER') {
        app.globalData.token = ''
        wx.removeStorageSync('token')
        wx.showModal({ title: '账号入口不匹配', content: '管理员和车间负责人请使用 Web 管理端。', showCancel: false })
        return
      }
      app.globalData.userInfo = meRes.data
      wx.setStorageSync('userInfo', meRes.data)

      wx.showToast({ title: '登录成功', icon: 'success' })
      setTimeout(() => {
        wx.switchTab({ url: '/pages/home/home' })
      }, 1000)
    } catch (e) {
      // 错误已处理
    } finally {
      this.setData({ loading: false })
    }
  },
})
