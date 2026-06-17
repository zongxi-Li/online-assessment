const app = getApp()
const api = require('../../utils/api')

Page({
  data: {
    userInfo: null,
    menuItems: [
      { icon: '📋', text: '我的考试', url: '/pages/home/home' },
      { icon: '📝', text: '练习记录', url: '/pages/practice/practice' },
      { icon: '❌', text: '错题本', url: '/pages/wrong/wrong' },
      { icon: '📊', text: '学习报告', url: '/pages/report/report' },
      { icon: '⚙️', text: '设置', url: '' },
      { icon: '❓', text: '关于', url: '' },
    ],
  },

  onShow() {
    if (!api.checkLogin()) return
    this.setData({ userInfo: app.globalData.userInfo })
  },

  handleMenu(e) {
    const url = e.currentTarget.dataset.url
    if (url) {
      if (url.includes('home') || url.includes('practice') || url.includes('wrong')) {
        wx.switchTab({ url })
      } else {
        wx.navigateTo({ url })
      }
    } else {
      wx.showToast({ title: '功能开发中', icon: 'none' })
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
