import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { login as loginApi, getMe } from '@/api'

export const useUserStore = defineStore('user', () => {
  const token = ref(localStorage.getItem('token') || '')
  const userInfo = ref(JSON.parse(localStorage.getItem('userInfo') || 'null'))
  const profileLoaded = ref(false)

  const isLoggedIn = computed(() => !!token.value)
  const mustChangePassword = computed(() => !!userInfo.value?.must_change_password)
  const permissions = computed(() => userInfo.value?.permissions || [])
  const isSuperAdmin = computed(() => userInfo.value?.is_super_admin || false)
  const normalizedRole = computed(() => {
    if (isSuperAdmin.value) return 'ADMIN'
    const role = (userInfo.value?.role_code || userInfo.value?.user_type || '').toUpperCase()
    return { SYSTEM_ADMIN: 'ADMIN', WORKSHOP_ADMIN: 'WORKSHOP_MANAGER' }[role] || role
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
    profileLoaded.value = true
    localStorage.setItem('userInfo', JSON.stringify(res.data))
    return res.data
  }

  function logout() {
    token.value = ''
    userInfo.value = null
    profileLoaded.value = false
    localStorage.removeItem('token')
    localStorage.removeItem('userInfo')
  }

  function hasPermission(perm) {
    if (isSuperAdmin.value) return true
    if (permissions.value.includes('*')) return true
    return permissions.value.includes(perm)
  }

  function hasAnyPermission(required = []) {
    if (!required?.length) return true
    return required.some(hasPermission)
  }

  function canAccess(meta = {}) {
    if (meta.roles?.length && !meta.roles.includes(normalizedRole.value)) return false
    if (meta.permission && !hasPermission(meta.permission)) return false
    if (meta.permissions?.length && !hasAnyPermission(meta.permissions)) return false
    return true
  }

  return {
    token,
    userInfo,
    profileLoaded,
    isLoggedIn,
    mustChangePassword,
    permissions,
    isSuperAdmin,
    normalizedRole,
    isManagementRole,
    login,
    fetchUserInfo,
    logout,
    hasPermission,
    hasAnyPermission,
    canAccess,
  }
})
