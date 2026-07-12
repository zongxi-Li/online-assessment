<template>
  <div class="worker-shell">
    <header class="worker-header">
      <button class="brand" type="button" @click="router.push('/worker/exams')">生产培训考试</button>
      <div class="account">
        <span class="name">{{ userStore.userInfo?.display_name || '工人' }}</span>
        <el-tag size="small" effect="plain">工人</el-tag>
        <el-button :icon="User" circle title="个人信息" @click="router.push('/worker/profile')" />
        <el-button :icon="SwitchButton" circle title="退出登录" @click="logout" />
      </div>
    </header>
    <main><router-view /></main>
  </div>
</template>

<script setup>
import { SwitchButton, User } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()

function logout() {
  userStore.logout()
  router.replace('/login')
}
</script>

<style scoped>
.worker-shell {
  min-height: 100%;
  overflow: auto;
  background: var(--app-bg);
  color: #252a30;
}

.worker-header {
  position: sticky;
  top: 0;
  z-index: 20;
  height: 64px;
  padding: 0 max(20px, calc((100vw - 1180px) / 2));
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--line);
  background: #fff;
}

.brand {
  border: 0;
  background: none;
  font-size: 19px;
  font-weight: 700;
  color: #1d3557;
  cursor: pointer;
}

.account {
  display: flex;
  align-items: center;
  gap: 10px;
}

.name {
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.worker-shell main {
  width: min(1180px, 100%);
  min-height: calc(100vh - 64px);
  margin: auto;
  padding: 24px 20px 32px;
}

@media (max-width: 700px) {
  .worker-header {
    height: 56px;
    padding: 0 12px;
  }

  .brand {
    font-size: 17px;
  }

  .account {
    gap: 6px;
  }

  .name {
    display: none;
  }

  .worker-shell main {
    padding: 12px;
  }
}
</style>
