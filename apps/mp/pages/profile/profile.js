const app = getApp()
const api = require('../../utils/api')

Page({
  data: {
    userInfo: null,
    roleLabel: '工人',
    menuItems: [
      { text: '我的考试', url: '/pages/home/home' },
    ],
  },

  onShow() {
    if (!api.checkLogin()) return
    const userInfo = app.globalData.userInfo
    if (userInfo?.role_code !== 'WORKER') {
      wx.redirectTo({ url: '/pages/login/login' })
      return
    }
    this.setData({ userInfo, roleLabel: '工人' })
  },

  handleMenu(e) {
    const url = e.currentTarget.dataset.url
    if (url) {
      if (url.includes('home')) {
        wx.switchTab({ url })
      } else {
        wx.navigateTo({ url })
      }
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
