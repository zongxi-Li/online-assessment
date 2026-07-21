<template>
  <div class="page-container">
    <div class="page-toolbar">
      <div>
        <h2>考试下发</h2>
        <p>选择已发布试卷，并按车间、班组、岗位或工人定向下发</p>
      </div>
      <el-button v-if="userStore.hasPermission('exam.create')" type="primary" :icon="Plus" @click="openCreate">创建考试任务</el-button>
    </div>

    <el-table v-loading="loading" :data="tasks" stripe>
      <el-table-column prop="name" label="考试名称" min-width="180" />
      <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag>{{ displayLabel(row.status) }}</el-tag></template></el-table-column>
      <el-table-column prop="duration_minutes" label="时长" width="90" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column prop="max_attempts" label="次数" width="80" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column label="人数" width="100" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ row.submitted_count || 0 }}/{{ row.total_participants || 0 }}</template></el-table-column>
      <el-table-column label="开始时间" min-width="160" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ formatDateTime(row.start_time) }}</template></el-table-column>
      <el-table-column label="截止时间" min-width="160" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ formatDateTime(row.end_time) }}</template></el-table-column>
      <el-table-column label="操作" width="190" fixed="right">
        <template #default="{ row }">
          <el-button v-if="userStore.hasPermission('result.read')" link type="primary" @click="$router.push(`/statistics?exam=${row.id}`)">成绩</el-button>
          <el-button v-if="userStore.hasPermission('exam.publish') && !['CLOSED', 'FINISHED'].includes(row.status)" link type="danger" @click="close(row)">关闭</el-button>
          <el-button v-if="userStore.hasPermission('exam.publish')" link type="danger" :icon="Delete" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" title="创建考试任务" width="720px" class="exam-task-dialog">
      <el-form :model="form" label-width="100px">
        <el-form-item label="考试名称"><el-input v-model="form.name" maxlength="200" placeholder="请输入考试名称" /></el-form-item>
        <el-form-item label="试卷版本">
          <el-select v-model="form.paper_version_id" filterable style="width: 100%" placeholder="请选择已发布试卷" @change="changePaperVersion">
            <el-option v-for="item in publishedPapers" :key="item.id" :label="`${item.name} V${item.version_number}（${item.total_score}分）`" :value="item.id" />
            <template #empty><div class="empty-hint">当前范围没有已发布试卷，请先在试卷管理中发布试卷</div></template>
          </el-select>
        </el-form-item>
        <el-form-item label="下发车间">
          <el-select v-model="form.workshop_id" style="width: 100%" placeholder="请选择车间" :disabled="Boolean(form.paper_version_id)" @change="changeWorkshop">
            <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标类型">
          <el-select v-model="form.target_type" style="width: 100%" @change="changeTargetType">
            <el-option v-for="item in targetOptions" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="下发目标">
          <el-select v-model="form.target_id" filterable style="width: 100%" placeholder="请选择下发目标">
            <el-option v-for="item in targetItems" :key="item.id" :label="targetName(item)" :value="item.id" />
            <template #empty><div class="empty-hint">当前车间没有可用目标</div></template>
          </el-select>
        </el-form-item>
        <el-form-item label="开始时间"><el-date-picker v-model="form.start_time" type="datetime" placeholder="选择开始时间" style="width: 100%" /></el-form-item>
        <el-form-item label="截止时间"><el-date-picker v-model="form.end_time" type="datetime" placeholder="选择截止时间" style="width: 100%" /></el-form-item>
        <el-form-item label="时长(分钟)"><el-input-number v-model="form.duration_minutes" :min="1" :max="1440" /></el-form-item>
        <el-form-item label="合格分"><el-input-number v-model="form.passing_score" :min="0" :max="selectedPaper?.total_score || 10000" /><span v-if="selectedPaper" class="score-tip">试卷总分 {{ selectedPaper.total_score }} 分</span></el-form-item>
        <el-form-item label="考试次数"><el-input-number v-model="form.max_attempts" :min="1" :max="10" /></el-form-item>
        <el-form-item label="随机设置">
          <div class="result-options">
            <el-checkbox v-model="form.shuffle_questions">打乱题目</el-checkbox>
            <el-checkbox v-model="form.shuffle_options">打乱选项</el-checkbox>
          </div>
        </el-form-item>
        <el-form-item label="结果设置">
          <div class="result-options">
            <el-checkbox v-model="form.show_result_immediately">立即显示分数</el-checkbox>
            <el-checkbox v-model="form.show_answers">显示答案解析</el-checkbox>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">下发</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Delete, Plus } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  closeExamTask,
  createExamTask,
  deleteExamTask,
  listExamTasks,
  listPaperVersions,
  listPositions,
  listTeams,
  listWorkers,
  listWorkshops,
} from '@/api'
import { displayLabel, formatDateTime } from '@/utils/display'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const tasks = ref([])
const papers = ref([])
const workshops = ref([])
const teams = ref([])
const positions = ref([])
const workers = ref([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const targetOptions = [
  { label: '整个车间', value: 'WORKSHOP' },
  { label: '班组', value: 'TEAM' },
  { label: '岗位', value: 'POSITION' },
  { label: '指定工人', value: 'WORKER' },
]
const form = reactive({
  name: '',
  paper_version_id: '',
  workshop_id: '',
  target_type: 'WORKSHOP',
  target_id: '',
  start_time: null,
  end_time: null,
  duration_minutes: 60,
  passing_score: 60,
  max_attempts: 1,
  shuffle_questions: true,
  shuffle_options: true,
  show_result_immediately: true,
  show_answers: false,
})
const selectedPaper = computed(() => papers.value.find(item => item.id === form.paper_version_id))
const publishedPapers = computed(() => papers.value.filter(item => item.status === 'PUBLISHED' && (!form.workshop_id || item.workshop_id === form.workshop_id)))
const targetItems = computed(() => {
  if (!form.workshop_id) return []
  if (form.target_type === 'WORKSHOP') return workshops.value.filter(item => item.id === form.workshop_id)
  if (form.target_type === 'TEAM') return teams.value.filter(item => item.workshop_id === form.workshop_id)
  if (form.target_type === 'POSITION') return positions.value
  return workers.value.filter(item => item.workshop_id === form.workshop_id)
})

async function load() {
  loading.value = true
  try {
    const [examRes, paperRes, workshopRes, teamRes, positionRes, workerRes] = await Promise.all([
      listExamTasks(),
      listPaperVersions(),
      listWorkshops(),
      listTeams(),
      listPositions(),
      listWorkers({ page_size: 200 }),
    ])
    tasks.value = examRes.data || []
    papers.value = paperRes.data || []
    workshops.value = workshopRes.data || []
    teams.value = teamRes.data || []
    positions.value = positionRes.data || []
    workers.value = workerRes.data?.items || []
  } finally {
    loading.value = false
  }
}

function resetTarget() {
  form.target_id = form.target_type === 'WORKSHOP' ? form.workshop_id : ''
}

function changePaperVersion() {
  const paper = selectedPaper.value
  if (!paper) return
  form.workshop_id = paper.workshop_id
  form.passing_score = Math.min(paper.passing_score ?? paper.total_score ?? 0, paper.total_score ?? 0)
  form.shuffle_questions = paper.config?.shuffle_questions ?? true
  form.shuffle_options = paper.config?.shuffle_options ?? true
  resetTarget()
}

function changeWorkshop() {
  if (selectedPaper.value && selectedPaper.value.workshop_id !== form.workshop_id) form.paper_version_id = ''
  resetTarget()
}

function changeTargetType() {
  resetTarget()
}

function openCreate() {
  const firstWorkshopId = workshops.value[0]?.id || ''
  Object.assign(form, {
    name: '',
    paper_version_id: '',
    workshop_id: firstWorkshopId,
    target_type: 'WORKSHOP',
    target_id: firstWorkshopId,
    start_time: null,
    end_time: null,
    duration_minutes: 60,
    passing_score: 60,
    max_attempts: 1,
    shuffle_questions: true,
    shuffle_options: true,
    show_result_immediately: true,
    show_answers: false,
  })
  dialogVisible.value = true
}

function targetName(item) {
  return item.name || item.real_name || item.display_name || item.employee_no || item.id
}

async function save() {
  if (!form.name || !form.paper_version_id || !form.workshop_id || !form.target_id) return ElMessage.warning('请填写考试名称、试卷版本、下发车间和下发目标')
  if (selectedPaper.value?.workshop_id !== form.workshop_id) return ElMessage.warning('试卷所属车间与下发车间不一致')
  if (selectedPaper.value && form.passing_score > selectedPaper.value.total_score) return ElMessage.warning('合格分不能高于试卷总分')
  if (form.start_time && form.end_time && form.end_time <= form.start_time) return ElMessage.warning('截止时间必须晚于开始时间')
  saving.value = true
  try {
    await createExamTask({
      paper_version_id: form.paper_version_id,
      workshop_id: form.workshop_id,
      name: form.name,
      targets: [{ target_type: form.target_type, target_id: form.target_id }],
      start_time: form.start_time || null,
      end_time: form.end_time || null,
      duration_minutes: form.duration_minutes,
      passing_score: form.passing_score,
      max_attempts: form.max_attempts,
      allow_retake: form.max_attempts > 1,
      shuffle_questions: form.shuffle_questions,
      shuffle_options: form.shuffle_options,
      show_result_immediately: form.show_result_immediately,
      show_answers: form.show_answers,
    })
    ElMessage.success('考试已下发')
    dialogVisible.value = false
    await load()
  } finally {
    saving.value = false
  }
}

async function close(row) {
  await closeExamTask(row.id)
  ElMessage.success('考试已关闭')
  await load()
}

async function remove(row) {
  await ElMessageBox.confirm('删除只适用于误发且无人作答的考试任务；已有作答或成绩记录的任务会被系统拒绝删除。确定继续？', '删除考试任务', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消',
  })
  await deleteExamTask(row.id)
  ElMessage.success('考试任务已删除')
  await load()
}

onMounted(load)
</script>

<style scoped>
.page-toolbar{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}h2{margin:0;font-size:22px}p{margin:6px 0 0;color:#606266}.result-options{display:flex;gap:14px;flex-wrap:wrap}.empty-hint{padding:8px 12px;color:#909399;text-align:center}.score-tip{margin-left:10px;color:#606266;font-size:13px}@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column;gap:12px}.exam-task-dialog :deep(.el-dialog){width:calc(100vw - 24px)!important;margin-top:16px}.exam-task-dialog :deep(.el-form-item){display:block}.exam-task-dialog :deep(.el-form-item__label){justify-content:flex-start;width:auto!important;margin-bottom:6px}.exam-task-dialog :deep(.el-form-item__content){margin-left:0!important}.result-options{display:block}.result-options .el-checkbox{display:flex;margin-right:0}}
</style>
