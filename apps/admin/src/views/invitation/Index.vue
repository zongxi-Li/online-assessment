<template>
  <div class="page-container invitation-page">
    <div class="page-toolbar">
      <div>
        <h2>邀请管理</h2>
        <p>跟踪账号激活状态，并维护工人档案、班组、岗位与车间关系</p>
      </div>
      <div class="toolbar-actions">
        <el-button :icon="User" @click="activePanel = 'organization'">组织与人员</el-button>
        <template v-if="activePanel === 'records' && isSystemAdmin">
          <el-button :icon="UserFilled" @click="openCreate('SYSTEM_ADMIN')">邀请系统管理员</el-button>
          <el-button type="primary" :icon="OfficeBuilding" @click="openCreate('WORKSHOP_ADMIN')">
            邀请车间管理员
          </el-button>
        </template>
      </div>
    </div>

    <el-tabs v-model="activePanel" class="invitation-tabs" @tab-change="handlePanelChange">
      <el-tab-pane label="邀请记录" name="records">
        <el-form class="filters" :inline="true" :model="filters" @submit.prevent="load">
          <el-form-item label="角色">
            <el-select v-model="filters.target_role" clearable placeholder="全部角色">
              <el-option v-for="item in visibleRoles" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="filters.status" clearable placeholder="全部状态">
              <el-option v-for="item in statuses" :key="item" :label="displayLabel(item)" :value="item" />
            </el-select>
          </el-form-item>
          <el-form-item label="手机号">
            <el-input v-model.trim="filters.phone" clearable placeholder="精确查询" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :icon="Search" @click="load">查询</el-button>
            <el-button :icon="Refresh" @click="reset">重置</el-button>
          </el-form-item>
        </el-form>

        <el-table v-loading="loading" :data="rows" stripe empty-text="暂无邀请记录">
          <el-table-column label="邀请对象" min-width="150">
            <template #default="{ row }">
              <strong>{{ displayLabel(row.target_role) }}</strong>
              <div class="subtext">{{ row.target_phone }}</div>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <el-tag :type="statusType(row.status)">{{ displayLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="失败次数" width="100">
            <template #default="{ row }">{{ row.failed_attempts }}/{{ row.max_attempts }}</template>
          </el-table-column>
          <el-table-column
            label="创建时间"
            min-width="160"
            class-name="mobile-hidden"
            label-class-name="mobile-hidden"
          >
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="过期时间" min-width="160">
            <template #default="{ row }">{{ formatDateTime(row.expires_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="220" fixed="right">
            <template #default="{ row }">
              <el-button v-if="row.status === 'UNUSED'" link type="danger" @click="revoke(row)">撤销</el-button>
              <el-button
                v-if="['UNUSED', 'EXPIRED', 'REVOKED', 'LOCKED'].includes(row.status)"
                link
                type="primary"
                @click="regenerate(row)"
              >
                重新生成
              </el-button>
              <el-button v-if="row.status !== 'USED'" link type="danger" @click="remove(row)">删除</el-button>
              <span v-else class="subtext">已完成注册</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
      <el-tab-pane label="组织与人员" name="organization">
        <OrganizationWorkbench
          embedded
          initial-tab="workers"
          title="组织与人员"
          description="在这里创建工人档案、维护班组岗位，并直接生成工人邀请码"
          @invitation-created="load"
        />
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="createVisible" :title="adminDialogTitle" width="520px">
      <el-form ref="createRef" :model="form" :rules="createRules" label-position="top">
        <el-form-item label="注册手机号" prop="phone">
          <el-input v-model.trim="form.phone" maxlength="11" inputmode="tel" />
        </el-form-item>
        <el-form-item v-if="form.targetRole === 'WORKSHOP_ADMIN'" label="管理车间" prop="workshopIds">
          <el-select v-model="form.workshopIds" multiple filterable style="width: 100%">
            <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="有效时间">
          <el-input-number v-model="form.expiresInHours" :min="1" :max="24" />
          <span class="unit">小时</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="create">生成邀请码</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="codeVisible" title="邀请码已生成" width="560px" :close-on-click-modal="false">
      <el-alert title="该邀请码仅显示本次，请立即交给被邀请人。" type="warning" :closable="false" show-icon />
      <div class="code-box">
        <code>{{ generatedCode }}</code>
        <el-button :icon="CopyDocument" @click="copyCode">复制</el-button>
      </div>
      <template #footer>
        <el-button type="primary" @click="codeVisible = false">我已妥善保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { CopyDocument, OfficeBuilding, Refresh, Search, User, UserFilled } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createSystemAdminInvitation,
  createWorkshopAdminInvitation,
  deleteInvitation,
  listInvitations,
  listWorkshops,
  regenerateInvitation,
  revokeInvitation,
} from '@/api'
import { displayLabel, formatDateTime } from '@/utils/display'
import { useUserStore } from '@/stores/user'
import OrganizationWorkbench from '@/views/organization/OrganizationWorkbench.vue'

const userStore = useUserStore()
const isSystemAdmin = computed(() => userStore.normalizedRole === 'ADMIN')
const activePanel = ref('records')
const rows = ref([])
const workshops = ref([])
const loading = ref(false)
const saving = ref(false)
const createVisible = ref(false)
const codeVisible = ref(false)
const generatedCode = ref('')
const createRef = ref()
const filters = reactive({ target_role: '', status: '', phone: '' })
const form = reactive({ targetRole: 'WORKSHOP_ADMIN', phone: '', workshopIds: [], expiresInHours: 12 })
const statuses = ['UNUSED', 'USED', 'EXPIRED', 'REVOKED', 'LOCKED']
const visibleRoles = computed(() =>
  isSystemAdmin.value
    ? [
        { label: '系统管理员', value: 'SYSTEM_ADMIN' },
        { label: '车间管理员', value: 'WORKSHOP_ADMIN' },
        { label: '工人', value: 'WORKER' },
      ]
    : [{ label: '工人', value: 'WORKER' }],
)
const adminDialogTitle = computed(() => form.targetRole === 'SYSTEM_ADMIN' ? '邀请系统管理员' : '邀请车间管理员')
const createRules = {
  phone: [
    { required: true, message: '请输入手机号', trigger: 'blur' },
    { pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' },
  ],
  workshopIds: [{ type: 'array', required: true, min: 1, message: '至少选择一个车间', trigger: 'change' }],
}
const statusType = status => ({ UNUSED: 'warning', USED: 'success', EXPIRED: 'info', REVOKED: 'danger', LOCKED: 'danger' }[status] || 'info')

async function load() {
  loading.value = true
  try {
    const r = await listInvitations(Object.fromEntries(Object.entries(filters).filter(([, value]) => value)))
    rows.value = r.data || []
  } finally {
    loading.value = false
  }
}

function reset() {
  Object.assign(filters, { target_role: '', status: '', phone: '' })
  load()
}

function handlePanelChange(name) {
  if (name === 'records') load()
}

function openCreate(role) {
  Object.assign(form, { targetRole: role, phone: '', workshopIds: [], expiresInHours: 12 })
  createVisible.value = true
}

async function create() {
  if (!await createRef.value?.validate().catch(() => false)) return
  saving.value = true
  try {
    const payload = { phone: form.phone, expiresInHours: form.expiresInHours }
    const r = form.targetRole === 'SYSTEM_ADMIN'
      ? await createSystemAdminInvitation(payload)
      : await createWorkshopAdminInvitation({ ...payload, workshopIds: form.workshopIds })
    createVisible.value = false
    showCode(r.data.invitation_code)
    await load()
  } finally {
    saving.value = false
  }
}

async function revoke(row) {
  await ElMessageBox.confirm('撤销后该邀请码立即失效，确定继续？', '撤销邀请', { type: 'warning' })
  await revokeInvitation(row.id)
  ElMessage.success('邀请已撤销')
  load()
}

async function regenerate(row) {
  await ElMessageBox.confirm('旧邀请码将立即失效，并生成新的邀请码。', '重新生成', { type: 'warning' })
  const r = await regenerateInvitation(row.id)
  showCode(r.data.invitation_code)
  load()
}

async function remove(row) {
  await ElMessageBox.confirm('删除后该邀请记录将不再显示，未使用的邀请码会立即失效。确定删除？', '删除邀请记录', { type: 'warning' })
  await deleteInvitation(row.id)
  ElMessage.success('邀请记录已删除')
  load()
}

function showCode(code) {
  generatedCode.value = code
  codeVisible.value = true
}

async function copyCode() {
  await navigator.clipboard.writeText(generatedCode.value)
  ElMessage.success('邀请码已复制')
}

onMounted(async () => {
  const [w] = await Promise.all([listWorkshops(), load()])
  workshops.value = w.data || []
})
</script>

<style scoped>
.toolbar-actions{display:flex;flex-wrap:wrap;gap:10px}.invitation-tabs{margin-top:6px}.filters{padding:16px 16px 0;margin-bottom:16px;background:#f7f9fb;border:1px solid #e2e7ed}.filters .el-select{width:150px}.subtext{margin-top:5px;color:#7a8491;font-size:12px}.unit{margin-left:10px;color:#606266}.code-box{display:flex;align-items:center;gap:12px;margin-top:18px;padding:16px;background:#f4f6f8;border:1px solid #dfe4ea}.code-box code{flex:1;overflow-wrap:anywhere;white-space:pre-wrap;font-size:15px}.invitation-page :deep(.el-dialog){max-width:calc(100vw - 24px)}
@media(max-width:768px){.toolbar-actions{width:100%;display:grid;grid-template-columns:1fr}.filters{padding:12px}.filters :deep(.el-form-item){display:flex;margin-right:0}.filters :deep(.el-form-item__content){flex:1}.filters .el-select{width:100%}.invitation-page :deep(.el-table__header-wrapper .mobile-hidden),.invitation-page :deep(.el-table__body-wrapper .mobile-hidden){display:none}.code-box{align-items:stretch;flex-direction:column}}
</style>
