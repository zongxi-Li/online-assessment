<template>
  <div class="page-container organization-page">
    <div class="page-toolbar">
      <div>
        <h2>组织与人员</h2>
        <p>维护车间、班组、岗位及工人归属</p>
      </div>
      <el-button v-if="canCreate" type="primary" :icon="Plus" @click="openCreate">新增{{ activeLabel }}</el-button>
    </div>

    <el-tabs v-model="active" @tab-change="loadData">
      <el-tab-pane label="车间" name="workshops" />
      <el-tab-pane v-if="userStore.normalizedRole === 'ADMIN'" label="车间负责人" name="managers" />
      <el-tab-pane label="班组" name="teams" />
      <el-tab-pane label="岗位" name="positions" />
      <el-tab-pane label="工人" name="workers" />
    </el-tabs>

    <el-table v-loading="loading" :data="rows" stripe>
      <el-table-column v-if="active === 'workers'" prop="employee_no" label="工号" width="130" />
      <el-table-column :prop="['workers','managers'].includes(active) ? 'display_name' : 'name'" label="名称" min-width="160" />
      <el-table-column v-if="!['workers','managers'].includes(active)" prop="code" label="编码" width="140" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column v-if="['teams','workers','managers'].includes(active)" label="所属车间" min-width="150">
        <template #default="{ row }">{{ workshopName(row.workshop_id) }}</template>
      </el-table-column>
      <el-table-column v-if="active === 'workers'" label="班组" min-width="130">
        <template #default="{ row }">{{ teamName(row.team_id) }}</template>
      </el-table-column>
      <el-table-column v-if="active === 'workers'" label="岗位" min-width="130">
        <template #default="{ row }">{{ positionName(row.position_id) }}</template>
      </el-table-column>
      <el-table-column prop="status" label="状态" width="100">
        <template #default="{ row }"><el-tag :type="row.status?.toLowerCase() === 'active' ? 'success' : 'info'">{{ displayLabel(row.status) }}</el-tag></template>
      </el-table-column>
      <el-table-column v-if="active === 'workers' && userStore.hasPermission('workshop.manage')" label="操作" width="110" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="toggleWorker(row)">{{ row.status === 'active' ? '停用' : '启用' }}</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" :title="`新增${activeLabel}`" width="520px">
      <el-form :model="form" label-width="88px">
        <el-form-item v-if="['workers','managers'].includes(active)" label="用户名"><el-input v-model="form.username" /></el-form-item>
        <el-form-item :label="['workers','managers'].includes(active) ? '姓名' : '名称'"><el-input v-model="form.name" /></el-form-item>
        <el-form-item v-if="!['workers','managers'].includes(active)" label="编码"><el-input v-model="form.code" /></el-form-item>
        <el-form-item v-if="active === 'workers'" label="工号"><el-input v-model="form.employee_no" /></el-form-item>
        <el-form-item v-if="['workers','managers'].includes(active)" label="初始密码"><el-input v-model="form.password" type="password" show-password /></el-form-item>
        <el-form-item v-if="['teams','workers','managers'].includes(active)" label="车间">
          <el-select v-model="form.workshop_id"><el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" /></el-select>
        </el-form-item>
        <el-form-item v-if="active === 'workers'" label="班组">
          <el-select v-model="form.team_id" clearable><el-option v-for="item in filteredTeams" :key="item.id" :label="item.name" :value="item.id" /></el-select>
        </el-form-item>
        <el-form-item v-if="active === 'workers'" label="岗位">
          <el-select v-model="form.position_id" clearable><el-option v-for="item in positions" :key="item.id" :label="item.name" :value="item.id" /></el-select>
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="dialogVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { createPosition, createTeam, createWorker, createWorkshop, createWorkshopManager, listPositions, listTeams, listWorkers, listWorkshops, listWorkshopManagers, updateWorker } from '@/api'
import { useUserStore } from '@/stores/user'
import { displayLabel } from '@/utils/display'

const userStore = useUserStore()
const active = ref('workshops')
const rows = ref([])
const workshops = ref([])
const teams = ref([])
const positions = ref([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const labels = { workshops: '车间', managers: '车间负责人', teams: '班组', positions: '岗位', workers: '工人' }
const activeLabel = computed(() => labels[active.value])
const canCreate = computed(() => userStore.hasPermission('workshop.manage') && (userStore.normalizedRole === 'ADMIN' || ['teams', 'workers'].includes(active.value)))
const form = reactive({ name: '', code: '', username: '', password: '123456', employee_no: '', workshop_id: '', team_id: '', position_id: '' })
const filteredTeams = computed(() => teams.value.filter(item => !form.workshop_id || item.workshop_id === form.workshop_id))
const workshopName = id => workshops.value.find(item => item.id === id)?.name || '-'
const teamName = id => teams.value.find(item => item.id === id)?.name || '-'
const positionName = id => positions.value.find(item => item.id === id)?.name || '-'

async function loadReferences() {
  const [w, t, p] = await Promise.all([listWorkshops(), listTeams(), listPositions()])
  workshops.value = w.data || []
  teams.value = t.data || []
  positions.value = p.data || []
}
async function loadData() {
  loading.value = true
  try {
    await loadReferences()
    const calls = { workshops: listWorkshops, managers: listWorkshopManagers, teams: listTeams, positions: listPositions, workers: listWorkers }
    const res = await calls[active.value]()
    rows.value = active.value === 'workers' ? (res.data?.items || []) : (res.data || [])
  } finally { loading.value = false }
}
function openCreate() {
  Object.assign(form, { name: '', code: '', username: '', password: '123456', employee_no: '', workshop_id: workshops.value[0]?.id || '', team_id: '', position_id: '' })
  dialogVisible.value = true
}
async function save() {
  saving.value = true
  try {
    if (active.value === 'workshops') await createWorkshop({ name: form.name, code: form.code })
    if (active.value === 'teams') await createTeam({ name: form.name, code: form.code, workshop_id: form.workshop_id })
    if (active.value === 'positions') await createPosition({ name: form.name, code: form.code })
    if (active.value === 'workers') await createWorker({ username: form.username, display_name: form.name, password: form.password, employee_no: form.employee_no, workshop_id: form.workshop_id, team_id: form.team_id || null, position_id: form.position_id || null })
    if (active.value === 'managers') await createWorkshopManager({ username: form.username, display_name: form.name, password: form.password, workshop_id: form.workshop_id })
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await loadData()
  } finally { saving.value = false }
}
async function toggleWorker(row) {
  await updateWorker(row.id, { status: row.status === 'active' ? 'disabled' : 'active' })
  await loadData()
}
onMounted(loadData)
</script>

<style scoped>
.page-toolbar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; }
h2 { margin: 0; font-size: 22px; } p { margin: 6px 0 0; color: #606266; }
@media (max-width: 768px) { .page-toolbar { align-items: stretch; flex-direction: column; gap: 12px; } }
</style>
