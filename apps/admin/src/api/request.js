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
      return data.detail.map(item => item.msg || item.message || String(item)).join(', ')
    }
    if (typeof data.detail === 'string') return data.detail
    if (data.detail && typeof data.detail === 'object') return data.detail.message || JSON.stringify(data.detail)
    return data.message || '参数错误'
  }
  if (typeof data.detail === 'string') return data.detail
  if (data.detail && typeof data.detail === 'object') return data.detail.message || JSON.stringify(data.detail)
  return data.message || `请求失败 (${status})`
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
