App({
  globalData: {
    baseUrl: wx.getStorageSync('apiBaseUrl') || 'http://localhost:8000/api',
    token: '',
    userInfo: null,
  },
  onLaunch() {
    // 从本地存储恢复登录状态
    const token = wx.getStorageSync('token')
    const userInfo = wx.getStorageSync('userInfo')
    if (token) {
      this.globalData.token = token
      this.globalData.userInfo = userInfo
    }
  },
})
