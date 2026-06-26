const app = getApp()
const api = require('../../utils/api')

const roleLabels = {
  SYSTEM_ADMIN: '系统管理员',
  WORKSHOP_ADMIN: '车间负责人',
  WORKER: '工人',
}

const accountStatusLabels = {
  ACTIVE: '启用',
  DISABLED: '停用',
  LOCKED: '锁定',
}

const workerStatusLabels = {
  ACTIVE: '在职',
  DISABLED: '停用',
  RESIGNED: '离职',
}

const activationLabels = {
  PENDING_ACTIVATION: '待激活',
  ACTIVE: '已激活',
  DISABLED: '停用',
  RESIGNED: '离职',
}

function label(map, value) {
  const key = (value || '').toUpperCase()
  return map[key] || value || '-'
}

function orgName(item) {
  if (!item) return '-'
  return item.code ? `${item.name}（${item.code}）` : item.name
}

Page({
  data: {
    profile: null,
    account: {},
    workerProfile: null,
    scopeWorkshops: [],
    displayName: '用户',
    roleLabel: '用户',
    avatarText: '用',
    isSystemAdmin: false,
    passwordVisible: false,
    currentPassword: '',
    newPassword: '',
    confirmPassword: '',
    changingPassword: false,
    menuItems: [],
    accountRows: [],
    workerRows: [],
  },

  onShow() {
    if (!api.checkLogin()) return
    this.loadProfile()
  },

  async loadProfile() {
    try {
      const response = await api.get('/auth/me/profile')
      const profile = response.data
      const account = profile.account || {}
      const workerProfile = profile.worker_profile || null
      const roleLabel = roleLabels[profile.role_code] || profile.role_code || '用户'
      const displayName = account.display_name || account.username || '用户'
      const menuItems = profile.role_code === 'WORKER'
        ? [{ text: '我的考试', url: '/pages/home/home' }]
        : [{ text: '移动管理', url: '/pages/manager/manager' }]
      menuItems.push({ text: '修改密码', action: 'password' })
      app.globalData.userInfo = { ...(app.globalData.userInfo || {}), ...account, role_code: profile.role_code }
      wx.setStorageSync('userInfo', app.globalData.userInfo)
      this.setData({
        profile,
        account,
        workerProfile,
        scopeWorkshops: profile.scope?.workshops || [],
        displayName,
        roleLabel,
        avatarText: displayName.slice(0, 1),
        isSystemAdmin: profile.role_code === 'SYSTEM_ADMIN',
        menuItems,
        passwordVisible: !!account.must_change_password,
        accountRows: [
          { label: '账号', value: account.username || '-' },
          { label: '手机号', value: account.phone || '-' },
          { label: '角色', value: roleLabel },
          { label: '账号状态', value: label(accountStatusLabels, account.status) },
        ],
        workerRows: workerProfile ? [
          { label: '姓名', value: workerProfile.real_name || '-' },
          { label: '工号', value: workerProfile.employee_no || '-' },
          { label: '车间', value: orgName(workerProfile.workshop) },
          { label: '班组', value: orgName(workerProfile.team) },
          { label: '岗位', value: orgName(workerProfile.position) },
          { label: '在职状态', value: label(workerStatusLabels, workerProfile.employment_status) },
          { label: '激活状态', value: label(activationLabels, workerProfile.activation_status) },
        ] : [],
      })
    } catch (error) {
      wx.showToast({ title: error.message || '个人信息加载失败', icon: 'none' })
    }
  },

  handleMenu(e) {
    const url = e.currentTarget.dataset.url
    const action = e.currentTarget.dataset.action
    if (action === 'password') {
      this.setData({ passwordVisible: true })
      return
    }
    if (url) {
      if (url.includes('home')) wx.switchTab({ url })
      else wx.navigateTo({ url })
    }
  },

  onPasswordInput(e) {
    this.setData({ [e.currentTarget.dataset.field]: e.detail.value })
  },

  async changePassword() {
    const { currentPassword, newPassword, confirmPassword } = this.data
    if (!currentPassword || !newPassword || !confirmPassword) {
      return wx.showToast({ title: '请填写完整密码信息', icon: 'none' })
    }
    if (!/^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{12,128}$/.test(newPassword)) {
      return wx.showToast({ title: '新密码强度不符合要求', icon: 'none' })
    }
    if (newPassword !== confirmPassword) {
      return wx.showToast({ title: '两次新密码不一致', icon: 'none' })
    }
    this.setData({ changingPassword: true })
    try {
      await api.post('/auth/change-password', { currentPassword, newPassword, confirmPassword })
      await this.loadProfile()
      this.setData({ passwordVisible: false, currentPassword: '', newPassword: '', confirmPassword: '' })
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
