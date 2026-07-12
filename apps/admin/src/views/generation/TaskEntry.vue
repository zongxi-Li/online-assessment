<template>
  <div class="page-container generation-entry">
    <div class="page-toolbar entry-toolbar">
      <div>
        <h2>AI 出题任务</h2>
        <p>这里只负责创建、查看和进入 V2 审核工作台；解析、确认、候选题审核、入库和下发都在工作台完成。</p>
      </div>
      <div class="toolbar-actions">
        <el-select v-model="taskWorkshopId" placeholder="全部车间" clearable @change="onTaskWorkshopChange">
          <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
        <el-button :icon="Refresh" :loading="loadingTasks" @click="loadTasks">刷新</el-button>
        <el-button type="primary" :icon="Plus" :loading="creatingTask" @click="createTask">
          新建任务
        </el-button>
      </div>
    </div>

    <el-alert
      class="entry-alert"
      type="info"
      :closable="false"
      show-icon
      title="旧版直接生成界面已隐藏。新链路必须经过 V2 工作台的人工确认、候选题审核和正式入库。"
    />

    <section class="entry-flow" aria-label="V2 出题流程">
      <div class="flow-step">
        <span>1</span>
        <strong>创建任务</strong>
        <small>建立资料与审核工作的容器</small>
      </div>
      <div class="flow-step">
        <span>2</span>
        <strong>进入工作台</strong>
        <small>上传资料并执行视觉解析 V2</small>
      </div>
      <div class="flow-step">
        <span>3</span>
        <strong>人工确认</strong>
        <small>确认知识块后生成四选候选题</small>
      </div>
      <div class="flow-step">
        <span>4</span>
        <strong>审核下发</strong>
        <small>候选题入库后组卷并下发考试</small>
      </div>
    </section>

    <el-table v-loading="loadingTasks" :data="tasks" border>
      <el-table-column prop="id" label="任务 ID" min-width="210" show-overflow-tooltip />
      <el-table-column prop="status" label="状态" width="150">
        <template #default="{ row }">
          <el-tag :type="statusTag(row.status)" effect="plain">{{ statusText(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="workshop_id" label="车间" min-width="140" show-overflow-tooltip>
        <template #default="{ row }">{{ workshopName(row.workshop_id) }}</template>
      </el-table-column>
      <el-table-column prop="created_at" label="创建时间" min-width="180">
        <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
      </el-table-column>
      <el-table-column prop="total_candidate_count" label="候选题" width="90" />
      <el-table-column prop="passed_candidate_count" label="通过" width="80" />
      <el-table-column prop="failed_candidate_count" label="失败" width="80" />
      <el-table-column label="操作" width="230" fixed="right" align="center">
        <template #default="{ row }">
          <el-button type="primary" text :icon="Finished" @click="openReviewWorkbench(row)">
            进入工作台
          </el-button>
          <el-button text type="danger" :icon="Delete" :loading="deletingTaskId === row.id" @click="deleteTask(row)">
            删除
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="pagination-row">
      <el-pagination
        layout="prev, pager, next, total"
        :total="taskTotal"
        :page-size="taskPager.page_size"
        :current-page="taskPager.page"
        @current-change="page => { taskPager.page = page; loadTasks() }"
      />
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { Delete, Finished, Plus, Refresh } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import {
  createQuestionGenerationTask,
  deleteQuestionGenerationTask,
  listQuestionGenerationTasks,
  listWorkshops,
} from '@/api'

const router = useRouter()
const workshops = ref([])
const taskWorkshopId = ref('')
const tasks = ref([])
const taskTotal = ref(0)
const taskPager = reactive({ page: 1, page_size: 20 })
const loadingTasks = ref(false)
const creatingTask = ref(false)
const deletingTaskId = ref('')

function formatDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString()
}

function statusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (['COMPLETED', 'PUBLISHED'].includes(status)) return 'success'
  if (['PROCESSING', 'VALIDATING', 'PARSING', 'EXTRACTING_KNOWLEDGE', 'PENDING_REVIEW'].includes(status)) return 'warning'
  return 'info'
}

function statusText(status) {
  const map = {
    PENDING: '待处理',
    PROCESSING: '处理中',
    PARSING: '解析中',
    EXTRACTING_KNOWLEDGE: '提取考点中',
    VALIDATING: '校验中',
    PENDING_REVIEW: '待审核',
    COMPLETED: '已完成',
    PUBLISHED: '已发布',
    FAILED: '失败',
  }
  return map[status] || status || '-'
}

function workshopName(id) {
  if (!id) return '-'
  return workshops.value.find(item => item.id === id)?.name || id
}

async function loadTasks() {
  loadingTasks.value = true
  try {
    const res = await listQuestionGenerationTasks({
      page: taskPager.page,
      page_size: taskPager.page_size,
      workshop_id: taskWorkshopId.value || undefined,
    })
    tasks.value = res.data.items || []
    taskTotal.value = res.data.total || 0
  } finally {
    loadingTasks.value = false
  }
}

function onTaskWorkshopChange() {
  taskPager.page = 1
  loadTasks()
}

async function createTask() {
  if (!taskWorkshopId.value) {
    ElMessage.warning('请先选择车间再新建任务')
    return
  }
  creatingTask.value = true
  try {
    const res = await createQuestionGenerationTask({
      workshop_id: taskWorkshopId.value || undefined,
      metadata: { entry: 'admin-web-v2-task-entry' },
    })
    ElMessage.success('任务已创建，请在 V2 工作台继续处理')
    await router.push({ path: '/generation-review', query: { taskId: res.data.id } })
  } finally {
    creatingTask.value = false
  }
}

function openReviewWorkbench(row) {
  router.push({ path: '/generation-review', query: { taskId: row.id } })
}

async function deleteTask(row) {
  await ElMessageBox.confirm(
    `确定删除任务 ${row.id} 吗？已正式入库的题目不会被删除。`,
    '删除 AI 出题任务',
    { type: 'warning' },
  )
  deletingTaskId.value = row.id
  try {
    await deleteQuestionGenerationTask(row.id)
    ElMessage.success('任务已删除')
    if (tasks.value.length === 1 && taskPager.page > 1) taskPager.page -= 1
    await loadTasks()
  } finally {
    deletingTaskId.value = ''
  }
}

onMounted(async () => {
  const workshopRes = await listWorkshops()
  workshops.value = workshopRes.data || []
  await loadTasks()
})
</script>

<style scoped>
.generation-entry{min-height:100%}
.entry-toolbar{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:14px}
.entry-toolbar h2{margin:0;font-size:22px}
.entry-toolbar p{margin:6px 0 0;color:#606266}
.toolbar-actions{display:flex;align-items:center;gap:10px}
.toolbar-actions .el-select{width:220px}
.entry-alert{margin-bottom:14px}
.entry-flow{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:14px}
.flow-step{min-width:0;padding:14px 16px;border:1px solid #e4e7ed;border-radius:6px;background:#fff}
.flow-step span{display:inline-grid;place-items:center;width:22px;height:22px;border-radius:50%;background:#ecf5ff;color:#409eff;font-size:12px;font-weight:600}
.flow-step strong{display:block;margin-top:8px;color:#303133;font-size:15px;line-height:1.2}
.flow-step small{display:block;margin-top:6px;overflow:hidden;color:#909399;font-size:12px;text-overflow:ellipsis;white-space:nowrap}
.pagination-row{display:flex;justify-content:flex-end;margin-top:16px}
@media(max-width:900px){
  .entry-toolbar{display:block}
  .toolbar-actions{margin-top:12px;flex-wrap:wrap}
  .toolbar-actions .el-select{width:100%}
  .entry-flow{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:560px){
  .entry-flow{grid-template-columns:1fr}
}
</style>
