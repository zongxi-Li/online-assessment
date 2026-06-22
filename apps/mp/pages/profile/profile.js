const app = getApp()
const api = require('../../utils/api')

Page({
  data: {
    userInfo: null,
    roleLabel: '工人',
    passwordVisible: false,
    currentPassword: '',
    newPassword: '',
    confirmPassword: '',
    changingPassword: false,
    menuItems: [
      { text: '我的考试', url: '/pages/home/home' },
    ],
  },

  onShow() {
    if (!api.checkLogin()) return
    const userInfo = app.globalData.userInfo
    const roleLabel = userInfo?.role_code === 'SYSTEM_ADMIN' ? '系统管理员' : userInfo?.role_code === 'WORKSHOP_ADMIN' ? '车间管理员' : '工人'
    const menuItems = userInfo?.role_code === 'WORKER' ? [{ text: '我的考试', url: '/pages/home/home' }] : [{ text: '移动管理', url: '/pages/manager/manager' }]
    menuItems.push({ text: '修改密码', action: 'password' })
    this.setData({ userInfo, roleLabel, menuItems, passwordVisible: !!userInfo?.must_change_password })
  },

  handleMenu(e) {
    const url = e.currentTarget.dataset.url
    const action = e.currentTarget.dataset.action
    if (action === 'password') {
      this.setData({ passwordVisible: true })
      return
    }
    if (url) {
      if (url.includes('home')) {
        wx.switchTab({ url })
      } else {
        wx.navigateTo({ url })
      }
    }
  },

  onPasswordInput(e) {
    this.setData({ [e.currentTarget.dataset.field]: e.detail.value })
  },

  async changePassword() {
    const { currentPassword, newPassword, confirmPassword } = this.data
    if (!currentPassword || !newPassword || !confirmPassword) return wx.showToast({ title: '请填写完整密码信息', icon: 'none' })
    if (!/^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{12,128}$/.test(newPassword)) return wx.showToast({ title: '新密码强度不符合要求', icon: 'none' })
    if (newPassword !== confirmPassword) return wx.showToast({ title: '两次新密码不一致', icon: 'none' })
    this.setData({ changingPassword: true })
    try {
      await api.post('/auth/change-password', { currentPassword, newPassword, confirmPassword })
      const response = await api.get('/auth/me')
      app.globalData.userInfo = response.data
      wx.setStorageSync('userInfo', response.data)
      this.setData({ userInfo: response.data, passwordVisible: false, currentPassword: '', newPassword: '', confirmPassword: '' })
      wx.showToast({ title: '密码已修改', icon: 'success' })
    } finally {
      this.setData({ changingPassword: false })
    }
  },

  handleLogout() {
    wx.showModal({
      title: '确认退出',
      content: '确定要退出登录吗？',
      success: (res) => {
        if (res.confirm) {
          app.globalData.token = ''
          app.globalData.userInfo = null
          wx.removeStorageSync('token')
          wx.removeStorageSync('userInfo')
          wx.redirectTo({ url: '/pages/login/login' })
        }
      },
    })
  },
})
