<template>
  <div class="page-container generation-page">
    <div class="page-toolbar">
      <div>
        <h2>AI 出题</h2>
        <p>阶段一仅创建待处理任务；旧版资料出题能力保留在“旧版生成”中。</p>
      </div>
    </div>

    <el-tabs v-model="activeTab">
      <el-tab-pane label="AI 出题任务" name="tasks">
        <div class="task-actions">
          <el-select v-model="taskWorkshopId" placeholder="选择车间" clearable>
            <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
          <el-button type="primary" :icon="Plus" :loading="creatingTask" @click="createEmptyTask">创建空任务</el-button>
        </div>

        <el-alert
          class="task-alert"
          type="info"
          :closable="false"
          show-icon
          title="任务已创建，尚未开始资料解析和题目生成。"
        />

        <el-table v-loading="loadingTasks" :data="tasks" border>
          <el-table-column prop="status" label="状态" width="150">
            <template #default="{ row }">
              <el-tag :type="statusTag(row.status)">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="创建时间" min-width="180">
            <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
          </el-table-column>
          <el-table-column prop="created_by" label="创建人" min-width="180" />
          <el-table-column prop="total_candidate_count" label="候选题" width="100" />
          <el-table-column prop="passed_candidate_count" label="通过" width="90" />
          <el-table-column prop="failed_candidate_count" label="失败" width="90" />
          <el-table-column label="操作" width="120" align="center">
            <template #default="{ row }">
              <el-button :icon="View" circle text title="查看详情" @click="openTask(row)" />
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
      </el-tab-pane>

      <el-tab-pane label="旧版生成" name="legacy">
        <el-form :model="form" label-width="110px" class="generation-form">
          <el-form-item label="所属车间">
            <el-select v-model="form.workshop_id" placeholder="请选择车间" @change="syncDocuments">
              <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
          </el-form-item>

          <el-form-item label="培训资料">
            <el-select v-model="form.document_ids" multiple filterable placeholder="请选择已解析资料">
              <el-option
                v-for="item in availableDocuments"
                :key="item.id"
                :label="`${item.title} · ${item.file_version || '默认版本'}`"
                :value="item.id"
              />
            </el-select>
          </el-form-item>

          <el-form-item label="试卷名称">
            <el-input v-model="form.paper_name" placeholder="例如：A28 生产线检验培训试卷" />
          </el-form-item>

          <el-form-item label="题型配置">
            <el-table :data="form.question_types" border class="type-table">
              <el-table-column label="题型" min-width="180">
                <template #default="{ row }">
                  <el-select v-model="row.question_type" @change="onQuestionTypeChange(row)">
                    <el-option v-for="item in typeOptions" :key="item.value" :label="item.label" :value="item.value" />
                  </el-select>
                </template>
              </el-table-column>
              <el-table-column label="数量" width="130">
                <template #default="{ row }">
                  <el-input-number v-model="row.count" :min="1" :max="100" />
                </template>
              </el-table-column>
              <el-table-column label="每题分值" width="150">
                <template #default="{ row }">
                  <el-input-number v-model="row.score" :min="0.5" :step="0.5" />
                </template>
              </el-table-column>
              <el-table-column label="难度" width="140">
                <template #default="{ row }">
                  <el-select v-model="row.difficulty" :disabled="row.question_type === 'image_single_choice'">
                    <el-option label="简单" value="easy" />
                    <el-option label="中等" value="medium" />
                    <el-option label="困难" value="hard" />
                  </el-select>
                </template>
              </el-table-column>
              <el-table-column width="70" align="center">
                <template #default="{ $index }">
                  <el-button
                    :icon="Delete"
                    circle
                    text
                    type="danger"
                    title="删除题型"
                    @click="form.question_types.splice($index, 1)"
                  />
                </template>
              </el-table-column>
            </el-table>
            <el-button class="add-type" :icon="Plus" @click="addType">添加题型</el-button>
            <p class="hint">这是原系统已有资料出题入口，生成草稿试卷并复用既有审核发布流程。</p>
          </el-form-item>

          <el-form-item label="合格分数">
            <el-input-number v-model="form.passing_score" :min="0" :max="totalScore" />
            <span class="total-score">试卷总分 {{ totalScore }}</span>
          </el-form-item>

          <el-form-item label="生成设置">
            <el-checkbox v-model="form.generate_explanation">生成解析</el-checkbox>
            <el-checkbox v-model="form.shuffle_questions">打乱题目</el-checkbox>
            <el-checkbox v-model="form.shuffle_options">打乱选项</el-checkbox>
          </el-form-item>

          <el-form-item>
            <el-button type="primary" size="large" :loading="generating" :disabled="!canGenerate" @click="generate">
              <el-icon><MagicStick /></el-icon>
              <span>生成草稿试卷</span>
            </el-button>
          </el-form-item>
        </el-form>
      </el-tab-pane>
    </el-tabs>

    <el-drawer v-model="detailVisible" title="任务详情" size="720px">
      <template v-if="selectedTask">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="任务ID">{{ selectedTask.id }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ selectedTask.status }}</el-descriptions-item>
          <el-descriptions-item label="创建人">{{ selectedTask.created_by || '-' }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ formatDate(selectedTask.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="候选题总数">{{ selectedTask.total_candidate_count }}</el-descriptions-item>
          <el-descriptions-item label="通过数量">{{ selectedTask.passed_candidate_count }}</el-descriptions-item>
          <el-descriptions-item label="失败数量">{{ selectedTask.failed_candidate_count }}</el-descriptions-item>
          <el-descriptions-item label="错误信息">{{ selectedTask.error_message || '-' }}</el-descriptions-item>
        </el-descriptions>

        <el-alert
          class="task-alert"
          type="info"
          :closable="false"
          show-icon
          title="任务已创建，尚未开始资料解析和题目生成。"
        />

        <h3>候选题</h3>
        <el-table v-loading="loadingCandidates" :data="candidates" border>
          <el-table-column prop="question_type" label="题型" width="140" />
          <el-table-column prop="stem" label="题干" min-width="220" show-overflow-tooltip />
          <el-table-column prop="status" label="状态" width="140" />
          <el-table-column prop="validation_status" label="校验" width="120" />
          <el-table-column prop="generation_attempts" label="尝试" width="90" />
        </el-table>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Delete, MagicStick, Plus, View } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import {
  createQuestionGenerationTask,
  generateFromDocuments,
  listQuestionGenerationTaskCandidates,
  listQuestionGenerationTasks,
  listTrainingDocuments,
  listWorkshops,
} from '@/api'

const router = useRouter()
const activeTab = ref('tasks')
const workshops = ref([])
const documents = ref([])
const generating = ref(false)
const creatingTask = ref(false)
const loadingTasks = ref(false)
const loadingCandidates = ref(false)
const taskWorkshopId = ref('')
const tasks = ref([])
const candidates = ref([])
const selectedTask = ref(null)
const detailVisible = ref(false)
const taskTotal = ref(0)
const taskPager = reactive({ page: 1, page_size: 20 })

const typeOptions = [
  { label: '单项选择题', value: 'single_choice' },
  { label: '图片单选题', value: 'image_single_choice' },
  { label: '多项选择题', value: 'multiple_choice' },
  { label: '判断题', value: 'true_false' },
  { label: '填空题', value: 'fill_blank' },
  { label: '排序题', value: 'ordering' },
  { label: '情境选择题', value: 'scenario_choice' },
]

const form = reactive({
  workshop_id: '',
  document_ids: [],
  paper_name: '',
  question_types: [
    { question_type: 'single_choice', count: 5, score: 4, difficulty: 'medium' },
    { question_type: 'true_false', count: 5, score: 2, difficulty: 'easy' },
  ],
  passing_score: 18,
  generate_explanation: true,
  shuffle_questions: false,
  shuffle_options: false,
})

const availableDocuments = computed(() =>
  documents.value.filter(item => item.workshop_id === form.workshop_id && item.status === 'PARSED'),
)
const totalScore = computed(() => form.question_types.reduce((sum, item) => sum + item.count * item.score, 0))
const canGenerate = computed(() =>
  form.workshop_id
  && form.document_ids.length
  && form.paper_name
  && form.question_types.length
  && form.passing_score <= totalScore.value,
)

function formatDate(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString()
}

function statusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (status === 'COMPLETED') return 'success'
  if (status === 'PROCESSING' || status === 'VALIDATING') return 'warning'
  return 'info'
}

function syncDocuments() {
  form.document_ids = form.document_ids.filter(id => availableDocuments.value.some(item => item.id === id))
}

function addType() {
  form.question_types.push({ question_type: 'single_choice', count: 1, score: 2, difficulty: 'medium' })
}

function onQuestionTypeChange(row) {
  if (row.question_type === 'image_single_choice') row.difficulty = 'medium'
}

function buildPayload() {
  return {
    ...form,
    question_types: form.question_types.map(item => ({
      question_type: item.question_type,
      source: item.question_type === 'image_single_choice' ? 'image' : 'text',
      count: item.count,
      score: item.score,
      difficulty: item.question_type === 'image_single_choice' ? 'medium' : item.difficulty,
    })),
  }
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

async function createEmptyTask() {
  creatingTask.value = true
  try {
    const res = await createQuestionGenerationTask({
      workshop_id: taskWorkshopId.value || undefined,
      metadata: { entry: 'admin-web-phase1' },
    })
    ElMessage.success('任务已创建，尚未开始资料解析和题目生成。')
    taskPager.page = 1
    await loadTasks()
    await openTask(res.data)
  } finally {
    creatingTask.value = false
  }
}

async function openTask(task) {
  selectedTask.value = task
  detailVisible.value = true
  loadingCandidates.value = true
  try {
    const res = await listQuestionGenerationTaskCandidates(task.id, { page: 1, page_size: 100 })
    candidates.value = res.data.items || []
  } finally {
    loadingCandidates.value = false
  }
}

async function generate() {
  generating.value = true
  try {
    const res = await generateFromDocuments(buildPayload())
    ElMessage.success('草稿试卷生成完成')
    router.push(`/paper-versions/${res.data.paper_version_id}/edit`)
  } finally {
    generating.value = false
  }
}

onMounted(async () => {
  const [workshopRes, documentRes] = await Promise.all([listWorkshops(), listTrainingDocuments()])
  workshops.value = workshopRes.data || []
  documents.value = documentRes.data || []
  form.workshop_id = workshops.value[0]?.id || ''
  taskWorkshopId.value = workshops.value[0]?.id || ''
  await loadTasks()
})
</script>

<style scoped>
.page-toolbar{margin-bottom:24px}
h2{margin:0;font-size:22px}
h3{margin:24px 0 12px;font-size:16px}
p{margin:6px 0 0;color:#606266}
.task-actions{display:flex;gap:12px;align-items:center;margin-bottom:12px}
.task-actions .el-select{width:260px}
.task-alert{margin:12px 0 16px}
.pagination-row{display:flex;justify-content:flex-end;margin-top:16px}
.generation-form{max-width:980px}
.generation-form :deep(.el-select){width:100%}
.type-table{width:100%}
.add-type{margin-top:10px}
.hint{margin:8px 0 0;font-size:13px;color:#909399}
.total-score{margin-left:16px;color:#606266}
@media(max-width:768px){
  .task-actions{display:block}
  .task-actions .el-select{width:100%;margin-bottom:10px}
  .generation-form{padding:0 12px}
  .generation-form :deep(.el-form-item){display:block}
  .generation-form :deep(.el-form-item__content){margin-left:0!important}
  .type-table{overflow-x:auto}
}
</style>
