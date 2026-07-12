<template>
  <div :class="['organization-workbench', { 'page-container': !embedded, 'is-embedded': embedded }]">
    <div class="page-toolbar">
      <div>
        <h2>{{ title }}</h2>
        <p>{{ description }}</p>
      </div>
      <div class="toolbar-actions">
        <el-button v-if="active === 'workers'" :icon="Upload" @click="importVisible = true">批量导入</el-button>
        <el-button v-if="active === 'workers'" :disabled="!selectedWorkers.length" :icon="Key" @click="batchInvite">批量邀请码</el-button>
        <el-button v-if="active === 'managers' && isSystemAdmin" type="primary" :icon="Plus" @click="openManagerCreate">新增车间管理员</el-button>
        <el-button v-if="canCreate" type="primary" :icon="Plus" @click="openCreate">新增{{ activeLabel }}</el-button>
      </div>
    </div>

    <el-tabs v-model="active" @tab-change="loadData">
      <el-tab-pane label="车间" name="workshops" />
      <el-tab-pane v-if="isSystemAdmin" label="车间管理员" name="managers" />
      <el-tab-pane label="班组" name="teams" />
      <el-tab-pane label="岗位" name="positions" />
      <el-tab-pane label="工人档案" name="workers" />
    </el-tabs>

    <el-table v-loading="loading" :data="rows" stripe empty-text="暂无数据" @selection-change="selectedWorkers = $event">
      <el-table-column v-if="active === 'workers'" type="selection" width="44" :selectable="row => row.activation_status === 'PENDING_ACTIVATION' && row.employment_status === 'ACTIVE'" />
      <el-table-column v-if="active === 'workers'" prop="employee_no" label="工号" width="130" />
      <el-table-column :prop="active === 'workers' ? 'real_name' : active === 'managers' ? 'display_name' : 'name'" label="名称" min-width="130" />
      <el-table-column v-if="active === 'workers'" label="手机号" min-width="120">
        <template #default="{ row }">{{ phoneLabel(row.phone) }}</template>
      </el-table-column>
      <el-table-column v-if="!['workers', 'managers'].includes(active)" prop="code" label="编码" width="140" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column v-if="['teams', 'workers', 'managers'].includes(active)" label="所属车间" min-width="140">
        <template #default="{ row }">{{ workshopName(row.workshop_id) }}</template>
      </el-table-column>
      <el-table-column v-if="active === 'workers'" label="班组" min-width="110" class-name="mobile-hidden" label-class-name="mobile-hidden">
        <template #default="{ row }">{{ teamName(row.team_id) }}</template>
      </el-table-column>
      <el-table-column v-if="active === 'workers'" label="岗位" min-width="110" class-name="mobile-hidden" label-class-name="mobile-hidden">
        <template #default="{ row }">{{ positionName(row.position_id) }}</template>
      </el-table-column>
      <el-table-column v-if="active === 'workers'" label="激活" width="90">
        <template #default="{ row }"><el-tag :type="row.activation_status === 'ACTIVE' ? 'success' : 'warning'">{{ row.activation_status === 'ACTIVE' ? '已激活' : '待激活' }}</el-tag></template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }"><el-tag :type="statusType(row)">{{ statusLabel(row) }}</el-tag></template>
      </el-table-column>
      <el-table-column label="操作" width="230" fixed="right">
        <template #default="{ row }">
          <template v-if="active === 'workers'">
            <el-button v-if="row.activation_status === 'PENDING_ACTIVATION' && row.employment_status === 'ACTIVE'" link type="primary" @click="inviteWorker(row)">生成邀请码</el-button>
            <el-dropdown v-if="row.employment_status === 'ACTIVE'" @command="value => changeStatus(row, value)">
              <el-button link type="danger">人员状态<el-icon><ArrowDown /></el-icon></el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="DISABLED">停用</el-dropdown-item>
                  <el-dropdown-item command="RESIGNED">标记离职</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button v-else link type="primary" @click="changeStatus(row, 'ACTIVE')">恢复在职</el-button>
          </template>
          <el-button v-if="canDeleteRow(row)" link type="danger" :icon="Delete" @click="deleteRow(row)">删除</el-button>
          <span v-if="active === 'managers'" class="subtext">通过邀请和范围管理维护</span>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" :title="`新增${activeLabel}`" width="520px">
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
        <el-form-item :label="active === 'workers' ? '姓名' : '名称'" prop="name"><el-input v-model.trim="form.name" /></el-form-item>
        <el-form-item v-if="!['workers', 'managers'].includes(active)" label="编码" prop="code"><el-input v-model.trim="form.code" /></el-form-item>
        <template v-if="active === 'workers'">
          <div class="form-grid">
            <el-form-item label="工号" prop="employee_no"><el-input v-model.trim="form.employee_no" placeholder="英文、数字、下划线等，保存后转为大写" /></el-form-item>
            <el-form-item label="手机号" prop="phone"><el-input v-model.trim="form.phone" maxlength="11" /></el-form-item>
          </div>
        </template>
        <el-form-item v-if="['teams', 'workers'].includes(active)" label="车间" prop="workshop_id">
          <el-select v-model="form.workshop_id" style="width: 100%"><el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" /></el-select>
        </el-form-item>
        <div v-if="active === 'workers'" class="form-grid">
          <el-form-item label="班组"><el-select v-model="form.team_id" clearable style="width: 100%"><el-option v-for="item in filteredTeams" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
          <el-form-item label="岗位"><el-select v-model="form.position_id" clearable style="width: 100%"><el-option v-for="item in positions" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
        </div>
        <el-checkbox v-if="active === 'workers'" v-model="form.generateInvitation">保存后立即生成邀请码</el-checkbox>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="managerDialogVisible" title="新增车间管理员" width="520px">
      <el-alert title="系统将生成一次性邀请码；对方完成注册后才会显示在管理员列表中。" type="info" :closable="false" show-icon />
      <el-form ref="managerFormRef" :model="managerForm" :rules="managerRules" label-position="top" class="manager-form">
        <el-form-item label="注册手机号" prop="phone">
          <el-input v-model.trim="managerForm.phone" maxlength="11" inputmode="tel" placeholder="请输入管理员手机号" />
        </el-form-item>
        <el-form-item label="管理车间" prop="workshopIds">
          <el-select v-model="managerForm.workshopIds" multiple filterable placeholder="请选择授权车间" style="width: 100%">
            <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="有效时间">
          <el-input-number v-model="managerForm.expiresInHours" :min="1" :max="24" />
          <span class="unit">小时</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="managerDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="createManagerInvitation">生成邀请码</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importVisible" title="批量导入工人档案" width="620px">
      <el-form label-position="top" class="import-form">
        <el-form-item label="导入方式">
          <el-radio-group v-model="importForm.mode"><el-radio-button value="excel">Excel 文件</el-radio-button><el-radio-button value="text">手工粘贴</el-radio-button></el-radio-group>
        </el-form-item>
        <template v-if="importForm.mode === 'excel'">
          <div class="template-row"><span>按模板填写账号、姓名、手机号及组织编码</span><el-button link type="primary" @click="downloadTemplate">下载模板</el-button></div>
          <el-upload drag accept=".xlsx" :auto-upload="false" :limit="1" :on-change="selectImportFile" :on-remove="() => importFile = null">
            <el-icon class="el-icon--upload"><Upload /></el-icon><div class="el-upload__text">拖入或选择 .xlsx 文件</div>
          </el-upload>
        </template>
        <template v-else>
          <el-alert title="每行填写：账号, 姓名, 手机号。所有人员导入到同一车间。" type="info" :closable="false" show-icon />
          <el-form-item label="所属车间"><el-select v-model="importForm.workshopId" style="width: 100%"><el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
          <el-form-item label="人员数据"><el-input v-model="importForm.text" type="textarea" :rows="8" placeholder="EMP001, 张三, 13800000000&#10;EMP002, 李四, 13800000001" /></el-form-item>
        </template>
        <el-checkbox v-model="importForm.generateInvitations">导入成功后立即生成邀请码</el-checkbox>
      </el-form>
      <template #footer>
        <el-button @click="importVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="importWorkers">开始导入</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="codeVisible" :title="codeDialogTitle" width="560px" :close-on-click-modal="false">
      <el-alert :title="codeAlertTitle" type="warning" :closable="false" show-icon />
      <div class="code-box"><code>{{ generatedCode }}</code><el-button :icon="CopyDocument" @click="copyCode">复制</el-button></div>
      <template #footer><el-button type="primary" @click="codeVisible = false">我已妥善保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ArrowDown, CopyDocument, Delete, Key, Plus, Upload } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  batchCreateWorkerInvitations,
  createPosition,
  createTeam,
  createWorker,
  createWorkerInvitation,
  createWorkshop,
  createWorkshopAdminInvitation,
  deletePosition,
  deleteTeam,
  deleteWorkerProfile,
  deleteWorkshop,
  downloadWorkerImportTemplate,
  importWorkerProfiles,
  importWorkerProfilesFile,
  listPositions,
  listTeams,
  listWorkers,
  listWorkshopManagers,
  listWorkshops,
  updateWorkerProfileStatus,
} from '@/api'
import { useUserStore } from '@/stores/user'
import { displayLabel } from '@/utils/display'

const userStore = useUserStore()
const props = defineProps({
  embedded: {
    type: Boolean,
    default: false,
  },
  title: {
    type: String,
    default: '组织与人员',
  },
  description: {
    type: String,
    default: '维护车间、班组、岗位和待激活工人档案',
  },
  initialTab: {
    type: String,
    default: 'workshops',
  },
})
const emit = defineEmits(['invitation-created'])
const isSystemAdmin = computed(() => userStore.normalizedRole === 'ADMIN')
const active = ref(props.initialTab)
const rows = ref([])
const workshops = ref([])
const teams = ref([])
const positions = ref([])
const selectedWorkers = ref([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const managerDialogVisible = ref(false)
const importVisible = ref(false)
const codeVisible = ref(false)
const generatedCode = ref('')
const generatedCodeTarget = ref('worker')
const formRef = ref()
const managerFormRef = ref()
const importFile = ref(null)
const labels = { workshops: '车间', managers: '车间管理员', teams: '班组', positions: '岗位', workers: '工人档案' }
const activeLabel = computed(() => labels[active.value])
const canCreate = computed(() => active.value !== 'managers' && (isSystemAdmin.value || ['teams', 'workers'].includes(active.value)))
const codeDialogTitle = computed(() => generatedCodeTarget.value === 'manager' ? '车间管理员邀请码已生成' : '工人邀请码已生成')
const codeAlertTitle = computed(() => generatedCodeTarget.value === 'manager' ? '邀请码仅显示本次，请立即交给车间管理员。' : '邀请码仅显示本次，请立即交给工人。')
const form = reactive({ name: '', code: '', employee_no: '', phone: '', workshop_id: '', team_id: '', position_id: '', generateInvitation: true })
const managerForm = reactive({ phone: '', workshopIds: [], expiresInHours: 12 })
const importForm = reactive({ mode: 'excel', workshopId: '', text: '', generateInvitations: true })
const accountPattern = /^[A-Za-z0-9_.-]+$/
const rules = {
  name: [{ required: true, message: '请输入名称', trigger: 'blur' }],
  code: [{ required: true, message: '请输入编码', trigger: 'blur' }],
  employee_no: [
    { required: true, message: '请输入工号', trigger: 'blur' },
    { min: 3, message: '工号至少 3 个字符', trigger: 'blur' },
    { pattern: accountPattern, message: '工号只能包含英文、数字、下划线、点和短横线', trigger: 'blur' },
  ],
  phone: [{ required: true, message: '请输入手机号', trigger: 'blur' }, { pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' }],
  workshop_id: [{ required: true, message: '请选择车间', trigger: 'change' }],
}
const managerRules = {
  phone: [
    { required: true, message: '请输入手机号', trigger: 'blur' },
    { pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' },
  ],
  workshopIds: [{ type: 'array', required: true, min: 1, message: '至少选择一个车间', trigger: 'change' }],
}
const filteredTeams = computed(() => teams.value.filter(item => !form.workshop_id || item.workshop_id === form.workshop_id))
const workshopName = id => workshops.value.find(item => item.id === id)?.name || '-'
const teamName = id => teams.value.find(item => item.id === id)?.name || '-'
const positionName = id => positions.value.find(item => item.id === id)?.name || '-'
const phoneLabel = value => /^1[3-9]\d{9}$/.test(value || '') ? value : '未登记'
const statusType = row => (active.value === 'workers' ? row.employment_status : row.status)?.toUpperCase() === 'ACTIVE' ? 'success' : 'info'
const statusLabel = row => active.value === 'workers' ? ({ ACTIVE: '在职', DISABLED: '停用', RESIGNED: '已离职' }[row.employment_status] || displayLabel(row.employment_status)) : displayLabel(row.status)

async function loadReferences() {
  const [workshopRes, teamRes, positionRes] = await Promise.all([listWorkshops(), listTeams(), listPositions()])
  workshops.value = workshopRes.data || []
  teams.value = teamRes.data || []
  positions.value = positionRes.data || []
}

async function loadData() {
  loading.value = true
  try {
    await loadReferences()
    const calls = {
      workshops: listWorkshops,
      managers: listWorkshopManagers,
      teams: listTeams,
      positions: listPositions,
      workers: () => listWorkers({ page_size: 200 }),
    }
    const res = await calls[active.value]()
    rows.value = active.value === 'workers' ? (res.data?.items || []) : (res.data || [])
  } finally {
    loading.value = false
  }
}

function openCreate() {
  Object.assign(form, { name: '', code: '', employee_no: '', phone: '', workshop_id: workshops.value[0]?.id || '', team_id: '', position_id: '', generateInvitation: true })
  dialogVisible.value = true
}

function openManagerCreate() {
  Object.assign(managerForm, { phone: '', workshopIds: [], expiresInHours: 12 })
  managerFormRef.value?.clearValidate()
  managerDialogVisible.value = true
}

async function createManagerInvitation() {
  if (!await managerFormRef.value?.validate().catch(() => false)) return
  saving.value = true
  try {
    const res = await createWorkshopAdminInvitation({
      phone: managerForm.phone,
      workshopIds: managerForm.workshopIds,
      expiresInHours: managerForm.expiresInHours,
    })
    managerDialogVisible.value = false
    showCode(res.data.invitation_code, 'manager')
    ElMessage.success('邀请已创建，注册完成后将显示在管理员列表中')
    emit('invitation-created')
  } finally {
    saving.value = false
  }
}

async function save() {
  if (!await formRef.value?.validate().catch(() => false)) return
  saving.value = true
  try {
    let profile
    if (active.value === 'workshops') await createWorkshop({ name: form.name, code: form.code })
    if (active.value === 'teams') await createTeam({ name: form.name, code: form.code, workshop_id: form.workshop_id })
    if (active.value === 'positions') await createPosition({ name: form.name, code: form.code })
    if (active.value === 'workers') {
      const res = await createWorker({ employeeNo: form.employee_no, realName: form.name, phone: form.phone, workshopId: form.workshop_id, teamId: form.team_id || null, positionId: form.position_id || null })
      profile = res.data
      if (form.generateInvitation) {
        const invite = await createWorkerInvitation(profile.id, { expiresInHours: 72 })
        showCode(invite.data.invitation_code)
        emit('invitation-created')
      }
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await loadData()
  } finally {
    saving.value = false
  }
}

async function inviteWorker(row) {
  const res = await createWorkerInvitation(row.id, { expiresInHours: 72 })
  showCode(res.data.invitation_code)
  emit('invitation-created')
  await loadData()
}

async function batchInvite() {
  const res = await batchCreateWorkerInvitations({ workerProfileIds: selectedWorkers.value.map(item => item.id), expiresInHours: 72 })
  const codes = (res.data.items || []).filter(item => item.success).map(item => `${rows.value.find(row => row.id === item.worker_profile_id)?.real_name || item.worker_profile_id}: ${item.invitation_code}`)
  showCode(codes.join('\n'))
  ElMessage.success(`成功生成 ${res.data.success_count} 个邀请码`)
  emit('invitation-created')
  loadData()
}

function selectImportFile(file) {
  importFile.value = file.raw
}

async function downloadTemplate() {
  const blob = await downloadWorkerImportTemplate()
  const url = URL.createObjectURL(blob instanceof Blob ? blob : new Blob([blob]))
  const link = document.createElement('a')
  link.href = url
  link.download = '工人导入模板.xlsx'
  link.click()
  URL.revokeObjectURL(url)
}

async function importWorkers() {
  let request
  if (importForm.mode === 'excel') {
    if (!importFile.value) return ElMessage.warning('请选择 Excel 文件')
    const data = new FormData()
    data.append('file', importFile.value)
    data.append('generate_invitations', String(importForm.generateInvitations))
    data.append('expires_in_hours', '72')
    request = () => importWorkerProfilesFile(data)
  } else {
    if (!importForm.workshopId) return ElMessage.warning('请选择车间')
    const workers = importForm.text.split(/\r?\n/).filter(Boolean).map(line => line.split(/[,，]/).map(item => item.trim())).map(([employeeNo, realName, phone]) => ({ employeeNo, realName, phone, workshopId: importForm.workshopId, teamId: null, positionId: null }))
    if (!workers.length || workers.some(item => !item.employeeNo || !accountPattern.test(item.employeeNo) || !item.realName || !/^1[3-9]\d{9}$/.test(item.phone))) return ElMessage.warning('请检查每行的账号、姓名和手机号')
    request = () => importWorkerProfiles({ workers, generateInvitations: importForm.generateInvitations, expiresInHours: 72 })
  }
  saving.value = true
  try {
    const res = await request()
    const codes = (res.data.items || []).filter(item => item.success && item.invitation_code).map(item => `${item.worker_profile.real_name}: ${item.invitation_code}`)
    importVisible.value = false
    importForm.text = ''
    importFile.value = null
    ElMessage.success(`导入成功 ${res.data.success_count} 条，失败 ${res.data.failed_count} 条`)
    if (codes.length) {
      showCode(codes.join('\n'))
      emit('invitation-created')
    }
    loadData()
  } finally {
    saving.value = false
  }
}

async function changeStatus(row, status) {
  const text = status === 'ACTIVE' ? '恢复该工人为在职状态？' : status === 'RESIGNED' ? '确认将该工人标记为离职？' : '停用后该工人将不能登录，确定继续？'
  await ElMessageBox.confirm(text, '变更人员状态', { type: 'warning' })
  await updateWorkerProfileStatus(row.id, { employmentStatus: status })
  ElMessage.success('状态已更新')
  loadData()
}

function canDeleteRow(row) {
  if (active.value === 'managers') return false
  if (active.value === 'workers') return row.activation_status === 'PENDING_ACTIVATION'
  return isSystemAdmin.value || active.value === 'teams'
}

async function deleteRow(row) {
  const text = active.value === 'workers' ? '只能删除未激活的工人档案，相关未使用邀请码会一并撤销。确定删除？' : `确定删除该${activeLabel.value}？如存在关联数据，系统会拒绝删除。`
  await ElMessageBox.confirm(text, '删除确认', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  const calls = { workshops: deleteWorkshop, teams: deleteTeam, positions: deletePosition, workers: deleteWorkerProfile }
  await calls[active.value](row.id)
  ElMessage.success('已删除')
  loadData()
}

function showCode(code, target = 'worker') {
  generatedCode.value = code
  generatedCodeTarget.value = target
  codeVisible.value = true
}

async function copyCode() {
  await navigator.clipboard.writeText(generatedCode.value)
  ElMessage.success('邀请码已复制')
}

onMounted(loadData)
</script>

<style scoped>
.organization-workbench.is-embedded{padding:4px 0 0}.page-toolbar{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}.toolbar-actions{display:flex;gap:10px}h2{margin:0;font-size:22px}p{margin:6px 0 0;color:#606266}.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}.manager-form{margin-top:18px}.unit{margin-left:10px;color:#606266}.import-form{margin-top:4px}.template-row{display:flex;align-items:center;justify-content:space-between;margin:4px 0 12px;color:#606266;font-size:14px}.code-box{display:flex;align-items:center;gap:12px;margin-top:18px;padding:16px;background:#f4f6f8;border:1px solid #dfe4ea}.code-box code{flex:1;overflow-wrap:anywhere;white-space:pre-wrap}.organization-workbench :deep(.el-dialog){max-width:calc(100vw - 24px)}.subtext{color:#909399;font-size:12px}
@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column;gap:12px}.toolbar-actions{display:grid;grid-template-columns:1fr 1fr}.toolbar-actions .el-button:last-child{grid-column:1/-1}.form-grid{grid-template-columns:1fr}.organization-workbench :deep(.el-table__header-wrapper .mobile-hidden),.organization-workbench :deep(.el-table__body-wrapper .mobile-hidden){display:none}.code-box{align-items:stretch;flex-direction:column}}
</style>
