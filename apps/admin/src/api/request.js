import axios from 'axios'
import { ElMessage } from 'element-plus'

const request = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

request.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

function normalizeErrorMessage(status, data = {}) {
  if (status === 422) {
    if (Array.isArray(data.detail)) {
      return data.detail.map(formatValidationError).join(', ')
    }
    if (typeof data.detail === 'string') return data.detail
    if (data.detail && typeof data.detail === 'object') return data.detail.message || JSON.stringify(data.detail)
    return data.message || '参数错误'
  }
  if (typeof data.detail === 'string') return data.detail
  if (data.detail && typeof data.detail === 'object') return data.detail.message || JSON.stringify(data.detail)
  return data.message || `请求失败 (${status})`
}

function formatValidationError(item) {
  const fieldLabels = {
    invitationCode: '邀请码',
    invitation_code: '邀请码',
    username: '登录账号',
    phone: '手机号',
    password: '密码',
    confirmPassword: '确认密码',
    confirm_password: '确认密码',
    employeeNo: '工号',
    employee_no: '工号',
  }
  const loc = Array.isArray(item.loc) ? item.loc : []
  const field = loc[loc.length - 1]
  const label = fieldLabels[field] || field
  const message = item.msg || item.message || String(item)
  if (field === 'username' && message.includes('pattern')) {
    return '登录账号只能包含英文、数字、下划线、点和短横线'
  }
  if (field === 'phone' && message.includes('pattern')) return '手机号格式不正确'
  if (label && typeof label === 'string') return `${label}: ${message}`
  return message
}

request.interceptors.response.use(
  (response) => {
    const res = response.data
    if (res.code !== undefined && res.code !== 0 && res.code !== 200) {
      ElMessage.error(res.message || '请求失败')
      return Promise.reject(new Error(res.message || 'Error'))
    }
    return res
  },
  (error) => {
    if (error.response) {
      const { status, data } = error.response
      if (status === 401) {
        localStorage.removeItem('token')
        window.location.href = '/login'
      } else {
        ElMessage.error(normalizeErrorMessage(status, data))
      }
    } else {
      ElMessage.error('网络错误')
    }
    return Promise.reject(error)
  }
)

export default request
