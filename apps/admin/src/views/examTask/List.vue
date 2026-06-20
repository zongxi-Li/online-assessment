<template>
  <div class="page-container">
    <div class="page-toolbar">
      <div><h2>考试下发</h2><p>选择已发布试卷并定向下发到车间、班组或工人</p></div>
      <el-button v-if="userStore.hasPermission('exam.create')" type="primary" :icon="Plus" @click="openCreate">创建考试任务</el-button>
    </div>

    <el-table v-loading="loading" :data="tasks" stripe>
      <el-table-column prop="name" label="考试名称" min-width="180" />
      <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag>{{ displayLabel(row.status) }}</el-tag></template></el-table-column>
      <el-table-column prop="duration_minutes" label="时长" width="90" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column prop="max_attempts" label="次数" width="80" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column label="开始时间" min-width="160" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ formatDateTime(row.start_time) }}</template></el-table-column>
      <el-table-column label="截止时间" min-width="160" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ formatDateTime(row.end_time) }}</template></el-table-column>
      <el-table-column label="操作" width="130" fixed="right">
        <template #default="{ row }">
          <el-button v-if="userStore.hasPermission('result.read')" link type="primary" @click="$router.push(`/statistics?exam=${row.id}`)">成绩</el-button>
          <el-button v-if="userStore.hasPermission('exam.publish') && !['CLOSED', 'FINISHED'].includes(row.status)" link type="danger" @click="close(row)">关闭</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" title="创建考试任务" width="640px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="考试名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="试卷版本"><el-select v-model="form.paper_version_id"><el-option v-for="item in publishedPapers" :key="item.id" :label="`${item.name} V${item.version_number}`" :value="item.id" /></el-select></el-form-item>
        <el-form-item label="下发车间"><el-select v-model="form.workshop_id" @change="changeWorkshop"><el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
        <el-form-item label="目标类型"><el-select v-model="form.target_type" @change="changeTargetType"><el-option v-for="item in targetOptions" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item>
        <el-form-item label="下发目标"><el-select v-model="form.target_id" filterable><el-option v-for="item in targetItems" :key="item.id" :label="item.name || item.display_name" :value="item.id" /></el-select></el-form-item>
        <el-form-item label="开始时间"><el-date-picker v-model="form.start_time" type="datetime" placeholder="选择开始时间" /></el-form-item>
        <el-form-item label="截止时间"><el-date-picker v-model="form.end_time" type="datetime" placeholder="选择截止时间" /></el-form-item>
        <el-form-item label="时长(分钟)"><el-input-number v-model="form.duration_minutes" :min="1" /></el-form-item>
        <el-form-item label="合格分"><el-input-number v-model="form.passing_score" :min="0" /></el-form-item>
        <el-form-item label="考试次数"><el-input-number v-model="form.max_attempts" :min="1" :max="10" /></el-form-item>
        <el-form-item label="结果设置"><div class="result-options"><el-checkbox v-model="form.show_result_immediately">立即显示分数</el-checkbox><el-checkbox v-model="form.show_answers">显示答案解析</el-checkbox></div></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialogVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="save">下发</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { closeExamTask, createExamTask, listExamTasks, listPaperVersions, listTeams, listWorkers, listWorkshops } from '@/api'
import { displayLabel, formatDateTime } from '@/utils/display'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const tasks = ref([]), papers = ref([]), workshops = ref([]), teams = ref([]), workers = ref([])
const loading = ref(false), saving = ref(false), dialogVisible = ref(false)
const targetOptions = [{ label: '整个车间', value: 'WORKSHOP' }, { label: '班组', value: 'TEAM' }, { label: '指定工人', value: 'WORKER' }]
const form = reactive({ name: '', paper_version_id: '', workshop_id: '', target_type: 'WORKSHOP', target_id: '', start_time: null, end_time: null, duration_minutes: 60, passing_score: 60, max_attempts: 1, show_result_immediately: true, show_answers: false })
const publishedPapers = computed(() => papers.value.filter(item => item.status === 'PUBLISHED' && (!form.workshop_id || item.workshop_id === form.workshop_id)))
const targetItems = computed(() => form.target_type === 'WORKSHOP' ? workshops.value.filter(item => item.id === form.workshop_id) : form.target_type === 'TEAM' ? teams.value.filter(item => item.workshop_id === form.workshop_id) : workers.value.filter(item => item.workshop_id === form.workshop_id))

async function load() {
  loading.value = true
  try {
    const [a, b, c, d, e] = await Promise.all([listExamTasks(), listPaperVersions(), listWorkshops(), listTeams(), listWorkers({ page_size: 200 })])
    tasks.value = a.data || []; papers.value = b.data || []; workshops.value = c.data || []; teams.value = d.data || []; workers.value = e.data?.items || []
  } finally { loading.value = false }
}
function changeWorkshop() { form.target_id = form.target_type === 'WORKSHOP' ? form.workshop_id : '' }
function changeTargetType() { form.target_id = form.target_type === 'WORKSHOP' ? form.workshop_id : '' }
function openCreate() {
  Object.assign(form, { name: '', paper_version_id: '', workshop_id: workshops.value[0]?.id || '', target_type: 'WORKSHOP', target_id: workshops.value[0]?.id || '', start_time: null, end_time: null })
  dialogVisible.value = true
}
async function save() {
  if (!form.name || !form.paper_version_id || !form.target_id) return ElMessage.warning('请填写考试名称、试卷版本和下发目标')
  if (form.start_time && form.end_time && form.end_time <= form.start_time) return ElMessage.warning('截止时间必须晚于开始时间')
  saving.value = true
  try {
    await createExamTask({ paper_version_id: form.paper_version_id, workshop_id: form.workshop_id, name: form.name, targets: [{ target_type: form.target_type, target_id: form.target_id }], start_time: form.start_time || null, end_time: form.end_time || null, duration_minutes: form.duration_minutes, passing_score: form.passing_score, max_attempts: form.max_attempts, allow_retake: form.max_attempts > 1, show_result_immediately: form.show_result_immediately, show_answers: form.show_answers })
    ElMessage.success('考试已下发'); dialogVisible.value = false; await load()
  } finally { saving.value = false }
}
async function close(row) { await closeExamTask(row.id); ElMessage.success('考试已关闭'); await load() }
onMounted(load)
</script>

<style scoped>
.page-toolbar{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}h2{margin:0;font-size:22px}p{margin:6px 0 0;color:#606266}.result-options{display:flex;gap:14px;flex-wrap:wrap}@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column;gap:12px}.result-options{display:block}.result-options .el-checkbox{display:flex;margin-right:0}}
</style>
