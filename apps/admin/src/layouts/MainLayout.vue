<template>
  <el-container class="main-layout" :class="{ 'is-mobile': isMobile }">
    <el-aside v-if="!isMobile" :width="isCollapse ? '64px' : '220px'" class="sidebar">
      <div class="logo">
        <span v-if="!isCollapse">生产培训考试</span>
        <span v-else>培</span>
      </div>
      <el-menu
        :default-active="route.path"
        :collapse="isCollapse"
        background-color="#304156"
        text-color="#bfcbd9"
        active-text-color="#409EFF"
        @select="handleMenuSelect"
      >
        <template v-for="item in menuItems" :key="item.path">
          <el-menu-item :index="item.path">
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.title }}</span>
          </el-menu-item>
        </template>
      </el-menu>
    </el-aside>

    <el-drawer
      v-model="mobileMenuVisible"
      direction="ltr"
      size="260px"
      :with-header="false"
      class="mobile-nav-drawer"
    >
      <div class="logo">生产培训考试</div>
      <el-menu
        :default-active="route.path"
        background-color="#304156"
        text-color="#bfcbd9"
        active-text-color="#409EFF"
        @select="handleMenuSelect"
      >
        <template v-for="item in menuItems" :key="item.path">
          <el-menu-item :index="item.path">
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.title }}</span>
          </el-menu-item>
        </template>
      </el-menu>
    </el-drawer>

    <el-container>
      <el-header class="header">
        <div class="header-left">
          <el-icon class="collapse-btn" @click="toggleNavigation">
            <Expand v-if="isMobile || isCollapse" />
            <Fold v-else />
          </el-icon>
          <el-breadcrumb v-if="!isMobile" separator="/">
            <el-breadcrumb-item :to="{ path: '/dashboard' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item>{{ route.meta.title }}</el-breadcrumb-item>
          </el-breadcrumb>
          <div v-else class="mobile-title">{{ route.meta.title }}</div>
        </div>
        <div class="header-right">
          <el-dropdown @command="handleCommand">
            <span class="user-info">
              <el-avatar :size="32" icon="UserFilled" />
              <span class="username">{{ userStore.userInfo?.display_name || '用户' }}</span>
              <el-tag class="role-tag" size="small" effect="plain">{{ roleLabel }}</el-tag>
              <el-icon><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人信息</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="main-content">
        <router-view v-slot="{ Component, route: viewRoute }">
          <transition name="fade" mode="out-in">
            <div :key="`${viewRoute.fullPath}:${routeReloadKey}`" class="route-view-shell">
              <div v-if="routeRenderError" class="route-state">
                <el-empty description="页面加载失败">
                  <el-button type="primary" @click="retryCurrentRoute">重新加载</el-button>
                </el-empty>
              </div>
              <Suspense v-else-if="Component" :timeout="0">
                <component :is="Component" :key="viewRoute.fullPath" />
                <template #fallback>
                  <div class="route-state">
                    <el-skeleton :rows="8" animated />
                  </div>
                </template>
              </Suspense>
              <div v-else class="route-state">
                <el-skeleton :rows="8" animated />
              </div>
            </div>
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch, onErrorCaptured } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { ElMessageBox, ElMessage } from 'element-plus'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const isCollapse = ref(false)
const isMobile = ref(false)
const mobileMenuVisible = ref(false)
const routeRenderError = ref(null)
const routeReloadKey = ref(0)
const roleLabel = computed(() => userStore.normalizedRole === 'ADMIN' ? '系统管理员' : '车间负责人')

const menuItems = computed(() => {
  const mainRoute = router.options.routes.find(r => r.path === '/')
  return (mainRoute?.children || [])
    .filter(c => !c.meta?.hidden && userStore.canAccess(c.meta))
    .map(c => ({
      path: c.path.startsWith('/') ? c.path : `/${c.path}`,
      title: c.meta?.title || c.name,
      icon: c.meta?.icon,
    }))
})

function syncViewportState() {
  isMobile.value = window.innerWidth <= 768
  if (!isMobile.value) {
    mobileMenuVisible.value = false
  }
}

function toggleNavigation() {
  if (isMobile.value) {
    mobileMenuVisible.value = true
    return
  }
  isCollapse.value = !isCollapse.value
}

function handleMenuSelect(index) {
  if (index && route.path !== index) {
    router.push(index)
  }
  if (isMobile.value) {
    mobileMenuVisible.value = false
  }
}

function retryCurrentRoute() {
  routeRenderError.value = null
  routeReloadKey.value += 1
}

async function handleCommand(command) {
  if (command === 'profile') {
    router.push('/profile')
    return
  }
  if (command === 'logout') {
    await ElMessageBox.confirm('确定要退出登录吗？', '提示', {
      type: 'warning',
    })
    userStore.logout()
    ElMessage.success('已退出登录')
    router.push('/login')
  }
}

watch(
  () => route.fullPath,
  () => {
    routeRenderError.value = null
    if (isMobile.value) {
      mobileMenuVisible.value = false
    }
  },
)

onErrorCaptured((error) => {
  routeRenderError.value = error
  return false
})

onMounted(() => {
  syncViewportState()
  window.addEventListener('resize', syncViewportState)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', syncViewportState)
})
</script>

<style scoped>
.main-layout {
  height: 100vh;
  min-height: 0;
  background: var(--app-bg);
}

.main-layout > .el-container {
  min-width: 0;
  min-height: 0;
}

.main-layout.is-mobile {
  min-width: 0;
}

.sidebar {
  background-color: #263b53;
  transition: width 0.3s;
  overflow: hidden;
  box-shadow: 2px 0 14px rgba(21, 39, 59, .08);
}

.logo {
  height: 60px;
  line-height: 60px;
  text-align: center;
  color: #fff;
  font-size: 18px;
  font-weight: bold;
  background-color: #20344b;
  letter-spacing: 0;
}

.header {
  background-color: #fff;
  height: 64px;
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
  flex-shrink: 0;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.collapse-btn {
  flex-shrink: 0;
  font-size: 20px;
  cursor: pointer;
}

.mobile-title {
  min-width: 0;
  overflow: hidden;
  color: #303133;
  font-size: 16px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.header-right {
  display: flex;
  align-items: center;
  flex-shrink: 0;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.username {
  font-size: 14px;
}

.main-content {
  min-width: 0;
  min-height: 0;
  background-color: var(--app-bg);
  padding: 0;
  overflow-y: auto;
  overflow-x: hidden;
}

.route-state {
  padding: 24px;
}

.route-view-shell {
  min-height: 100%;
}

:global(.mobile-nav-drawer) {
  background-color: #304156;
}

:global(.mobile-nav-drawer .el-drawer__body) {
  padding: 0;
  background-color: #304156;
}

:global(.mobile-nav-drawer .el-menu) {
  border-right: none;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

@media (max-width: 768px) {
  .header {
    height: 56px;
    padding: 0 12px;
  }

  .header-left {
    gap: 10px;
  }

  .username {
    display: none;
  }

  .role-tag {
    display: none;
  }

  .main-content {
    padding: 0;
  }
}
</style>
