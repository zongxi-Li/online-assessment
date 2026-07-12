const app = getApp()

function request(options) {
  return new Promise((resolve, reject) => {
    const { url, method = 'GET', data = {} } = options
    wx.request({
      url: app.globalData.baseUrl + url,
      method,
      data,
      header: {
        'Content-Type': 'application/json',
        'Authorization': app.globalData.token ? `Bearer ${app.globalData.token}` : '',
      },
      success(res) {
        if (res.statusCode === 401) {
          // 登录过期
          app.globalData.token = ''
          app.globalData.userInfo = null
          wx.removeStorageSync('token')
          wx.removeStorageSync('userInfo')
          wx.redirectTo({ url: '/pages/login/login' })
          reject(new Error('未登录'))
          return
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data)
        } else {
          const detail = res.data.detail
          const msg = (typeof detail === 'object' ? detail.message : detail) || res.data.message || '请求失败'
          wx.showToast({ title: msg, icon: 'none' })
          reject(new Error(msg))
        }
      },
      fail(err) {
        wx.showToast({ title: '网络错误', icon: 'none' })
        reject(err)
      },
    })
  })
}

function get(url, data) {
  return request({ url, method: 'GET', data })
}

function post(url, data) {
  return request({ url, method: 'POST', data })
}

function put(url, data) {
  return request({ url, method: 'PUT', data })
}

function del(url, data) {
  return request({ url, method: 'DELETE', data })
}

function upload(url, filePath, formData = {}) {
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: app.globalData.baseUrl + url,
      filePath,
      name: 'file',
      formData,
      header: { 'Authorization': app.globalData.token ? `Bearer ${app.globalData.token}` : '' },
      success(res) {
        const body = JSON.parse(res.data || '{}')
        if (res.statusCode >= 200 && res.statusCode < 300) resolve(body)
        else { const msg = body.detail || body.message || '上传失败'; wx.showToast({ title: msg, icon: 'none' }); reject(new Error(msg)) }
      },
      fail(err) { wx.showToast({ title: '上传失败', icon: 'none' }); reject(err) },
    })
  })
}

function login(username, password) {
  return post('/auth/login', { username, password })
}

function invitationRegister(data) {
  return post('/auth/invitation-register', data)
}

function previewInvitation(token) {
  return get('/auth/invitations/preview', { token })
}

function checkLogin() {
  if (!app.globalData.token) {
    wx.redirectTo({ url: '/pages/login/login' })
    return false
  }
  return true
}

module.exports = {
  request,
  get,
  post,
  put,
  del,
  upload,
  login,
  invitationRegister,
  previewInvitation,
  checkLogin,
}
