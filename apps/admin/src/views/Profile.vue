<template>
  <section class="profile-page">
    <div class="page-head">
      <div>
        <h1>个人信息</h1>
        <p>查看当前账号、角色权限范围和已绑定的组织档案。</p>
      </div>
      <div class="head-actions">
        <el-button :icon="Refresh" :loading="loading" @click="loadProfile">刷新</el-button>
        <el-button type="primary" :icon="Lock" @click="goChangePassword">修改密码</el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !profile" :rows="8" animated />
    <template v-else-if="profile">
      <div class="summary">
        <div class="avatar">{{ avatarText }}</div>
        <div class="summary-main">
          <h2>{{ account.display_name || account.username || '用户' }}</h2>
          <div class="summary-tags">
            <el-tag type="primary" effect="plain">{{ roleLabel(profile.role_code) }}</el-tag>
            <el-tag :type="statusType(account.status)" effect="light">{{ statusLabel(account.status) }}</el-tag>
            <el-tag v-if="account.must_change_password" type="warning" effect="light">需修改密码</el-tag>
          </div>
        </div>
      </div>

      <div class="profile-grid">
        <el-card shadow="never">
          <template #header>账号信息</template>
          <el-descriptions :column="descriptionColumns" border>
            <el-descriptions-item label="账号">{{ account.username || '-' }}</el-descriptions-item>
            <el-descriptions-item label="显示名称">{{ account.display_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="手机号">{{ account.phone || '-' }}</el-descriptions-item>
            <el-descriptions-item label="邮箱">{{ account.email || '-' }}</el-descriptions-item>
            <el-descriptions-item label="角色">{{ roleLabel(profile.role_code) }}</el-descriptions-item>
            <el-descriptions-item label="账号状态">{{ statusLabel(account.status) }}</el-descriptions-item>
            <el-descriptions-item label="最近登录">{{ formatDate(account.last_login_at) }}</el-descriptions-item>
            <el-descriptions-item label="创建时间">{{ formatDate(account.created_at) }}</el-descriptions-item>
          </el-descriptions>
        </el-card>

        <el-card shadow="never">
          <template #header>权限范围</template>
          <el-empty v-if="!scopeWorkshops.length && profile.role_code !== 'SYSTEM_ADMIN'" description="暂无授权范围" />
          <div v-else class="scope-list">
            <div class="scope-label">{{ profile.scope?.label || '-' }}</div>
            <template v-if="profile.role_code === 'SYSTEM_ADMIN'">
              <el-tag size="large" type="success">全公司数据</el-tag>
            </template>
            <template v-else>
              <el-tag
                v-for="workshop in scopeWorkshops"
                :key="workshop.id"
                size="large"
                effect="plain"
              >
                {{ workshop.name }}（{{ workshop.code }}）
              </el-tag>
            </template>
          </div>
        </el-card>

        <el-card v-if="workerProfile" shadow="never" class="wide-card">
          <template #header>工人档案</template>
          <el-descriptions :column="descriptionColumns" border>
            <el-descriptions-item label="姓名">{{ workerProfile.real_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="工号">{{ workerProfile.employee_no || '-' }}</el-descriptions-item>
            <el-descriptions-item label="档案手机号">{{ workerProfile.phone || '-' }}</el-descriptions-item>
            <el-descriptions-item label="车间">{{ displayOrg(workerProfile.workshop) }}</el-descriptions-item>
            <el-descriptions-item label="班组">{{ displayOrg(workerProfile.team) }}</el-descriptions-item>
            <el-descriptions-item label="岗位">{{ displayOrg(workerProfile.position) }}</el-descriptions-item>
            <el-descriptions-item label="在职状态">{{ workerStatusLabel(workerProfile.employment_status) }}</el-descriptions-item>
            <el-descriptions-item label="激活状态">{{ activationLabel(workerProfile.activation_status) }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </div>
    </template>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, Refresh } from '@element-plus/icons-vue'
import { getMyProfile } from '@/api'

const router = useRouter()
const loading = ref(false)
const profile = ref(null)
const account = computed(() => profile.value?.account || {})
const workerProfile = computed(() => profile.value?.worker_profile || null)
const scopeWorkshops = computed(() => profile.value?.scope?.workshops || [])
const descriptionColumns = computed(() => window.innerWidth <= 720 ? 1 : 2)
const avatarText = computed(() => (account.value.display_name || account.value.username || '用').slice(0, 1))

const roleMap = {
  SYSTEM_ADMIN: '系统管理员',
  WORKSHOP_ADMIN: '车间负责人',
  WORKER: '工人',
}

const statusMap = {
  ACTIVE: '启用',
  DISABLED: '停用',
  LOCKED: '锁定',
}

const workerStatusMap = {
  ACTIVE: '在职',
  DISABLED: '停用',
  RESIGNED: '离职',
}

const activationMap = {
  PENDING_ACTIVATION: '待激活',
  ACTIVE: '已激活',
  DISABLED: '停用',
  RESIGNED: '离职',
}

function roleLabel(role) {
  return roleMap[role] || role || '-'
}

function statusLabel(status) {
  return statusMap[(status || '').toUpperCase()] || status || '-'
}

function statusType(status) {
  const value = (status || '').toUpperCase()
  if (value === 'ACTIVE') return 'success'
  if (value === 'LOCKED') return 'warning'
  return 'danger'
}

function workerStatusLabel(status) {
  return workerStatusMap[(status || '').toUpperCase()] || status || '-'
}

function activationLabel(status) {
  return activationMap[(status || '').toUpperCase()] || status || '-'
}

function displayOrg(item) {
  if (!item) return '-'
  return item.code ? `${item.name}（${item.code}）` : item.name
}

function formatDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

async function loadProfile() {
  loading.value = true
  try {
    const response = await getMyProfile()
    profile.value = response.data
  } catch (error) {
    ElMessage.error(error?.message || '个人信息加载失败')
  } finally {
    loading.value = false
  }
}

function goChangePassword() {
  router.push('/change-password')
}

onMounted(loadProfile)
</script>

<style scoped>
.profile-page {
  width: 100%;
  min-height: 100%;
  max-width: 1180px;
  margin: 0 auto;
  padding: 24px;
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

.page-head h1 {
  margin: 0 0 8px;
  color: #1f2d3d;
  font-size: 28px;
}

.page-head p {
  margin: 0;
  color: #667786;
  line-height: 1.6;
}

.head-actions {
  display: flex;
  gap: 10px;
  flex-shrink: 0;
}

.summary {
  display: flex;
  align-items: center;
  gap: 18px;
  margin-bottom: 20px;
  padding: 22px;
  border: 1px solid #dfe5ec;
  border-radius: 8px;
  background: #fff;
}

.avatar {
  width: 64px;
  height: 64px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: #2f80ed;
  color: #fff;
  font-size: 28px;
  font-weight: 700;
}

.summary-main h2 {
  margin: 0 0 10px;
  color: #1f2d3d;
  font-size: 22px;
}

.summary-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.profile-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}

.wide-card {
  grid-column: 1 / -1;
}

.scope-list {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.scope-label {
  width: 100%;
  color: #667786;
}

@media (max-width: 760px) {
  .profile-page {
    padding: 14px 12px 18px;
  }

  .page-head {
    flex-direction: column;
  }

  .head-actions,
  .head-actions .el-button {
    width: 100%;
  }

  .head-actions {
    flex-direction: column;
  }

  .profile-grid {
    grid-template-columns: 1fr;
  }
}
</style>
