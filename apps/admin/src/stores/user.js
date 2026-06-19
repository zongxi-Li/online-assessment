import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { login as loginApi, getMe } from '@/api'

export const useUserStore = defineStore('user', () => {
  const token = ref(localStorage.getItem('token') || '')
  const userInfo = ref(JSON.parse(localStorage.getItem('userInfo') || 'null'))

  const isLoggedIn = computed(() => !!token.value)
  const permissions = computed(() => userInfo.value?.permissions || [])
  const isSuperAdmin = computed(() => userInfo.value?.is_super_admin || false)
  const normalizedRole = computed(() => {
    if (isSuperAdmin.value) return 'ADMIN'
    const role = (userInfo.value?.role_code || userInfo.value?.user_type || '').toUpperCase()
    return { TEACHER: 'WORKSHOP_MANAGER', STUDENT: 'WORKER' }[role] || role
  })
  const isManagementRole = computed(() => ['ADMIN', 'WORKSHOP_MANAGER'].includes(normalizedRole.value))

  async function login(loginForm) {
    const res = await loginApi(loginForm)
    token.value = res.data.access_token
    localStorage.setItem('token', token.value)
    await fetchUserInfo()
    return res
  }

  async function fetchUserInfo() {
    const res = await getMe()
    userInfo.value = res.data
    localStorage.setItem('userInfo', JSON.stringify(res.data))
    return res.data
  }

  function logout() {
    token.value = ''
    userInfo.value = null
    localStorage.removeItem('token')
    localStorage.removeItem('userInfo')
  }

  function hasPermission(perm) {
    if (isSuperAdmin.value) return true
    if (permissions.value.includes('*')) return true
    return permissions.value.includes(perm)
  }

  return {
    token,
    userInfo,
    isLoggedIn,
    permissions,
    isSuperAdmin,
    normalizedRole,
    isManagementRole,
    login,
    fetchUserInfo,
    logout,
    hasPermission,
  }
})
