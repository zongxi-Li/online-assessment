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

        <el-tabs v-model="detailTab" class="detail-tabs">
          <el-tab-pane label="资料" name="documents">
            <div class="inline-actions">
              <el-upload :auto-upload="false" :show-file-list="false" :on-change="uploadTaskDocument">
                <el-button type="primary" :icon="Upload" :loading="uploadingDocument">上传资料</el-button>
              </el-upload>
              <el-button :icon="Refresh" :loading="loadingDocuments" @click="loadTaskDocuments">刷新</el-button>
            </div>
            <el-table v-loading="loadingDocuments" :data="taskDocuments" border>
              <el-table-column prop="original_filename" label="文件名" min-width="180" show-overflow-tooltip />
              <el-table-column prop="document_type" label="类型" width="90" />
              <el-table-column prop="file_size" label="大小" width="110">
                <template #default="{ row }">{{ formatSize(row.file_size) }}</template>
              </el-table-column>
              <el-table-column prop="status" label="状态" width="130">
                <template #default="{ row }">
                  <el-tag :type="documentStatusTag(row.status)">{{ row.status }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="page_count" label="页数" width="80" />
              <el-table-column prop="error_message" label="失败原因" min-width="160" show-overflow-tooltip />
              <el-table-column label="操作" width="150" align="center">
                <template #default="{ row }">
                  <el-button :icon="Refresh" circle text title="启动解析" :loading="parsingDocumentId === row.id" @click="parseTaskDocument(row)" />
                  <el-button :icon="View" circle text title="查看解析结果" @click="openDocumentPages(row)" />
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="解析结果" name="pages">
            <el-empty v-if="!selectedDocument" description="请选择资料查看解析结果" />
            <template v-else>
              <div class="section-title">{{ selectedDocument.original_filename }}</div>
              <el-table v-loading="loadingPages" :data="documentPages" border>
                <el-table-column prop="page_number" label="页码" width="90" />
                <el-table-column prop="parse_channel" label="通道" width="120" />
                <el-table-column prop="parse_status" label="状态" width="120" />
                <el-table-column prop="normalized_text" label="文字" min-width="220" show-overflow-tooltip />
                <el-table-column label="操作" width="90" align="center">
                  <template #default="{ row }">
                    <el-button :icon="View" circle text title="查看页面" @click="openPageDetail(row)" />
                  </template>
                </el-table-column>
              </el-table>
              <div v-if="selectedPage" class="page-preview">
                <img v-if="selectedPage.rendered_image_url" :src="selectedPage.rendered_image_url" alt="页面预览" />
                <div class="region-list">
                  <div class="section-title">来源区域</div>
                  <el-tag v-for="region in selectedPage.regions" :key="region.id" class="region-tag">
                    {{ region.region_type }} · {{ region.coordinate_system }}
                  </el-tag>
                  <el-input v-model="selectedPage.normalized_text" type="textarea" :rows="5" readonly />
                </div>
              </div>
            </template>
          </el-tab-pane>

          <el-tab-pane label="考点库" name="knowledge">
            <div class="inline-actions">
              <el-select v-model="knowledgeFilters.document_id" clearable placeholder="按资料筛选" @change="loadKnowledgePoints">
                <el-option v-for="item in taskDocuments" :key="item.id" :label="item.original_filename" :value="item.id" />
              </el-select>
              <el-select v-model="knowledgeFilters.status" clearable placeholder="状态" @change="loadKnowledgePoints">
                <el-option label="自动提取" value="AUTO_EXTRACTED" />
                <el-option label="已确认" value="CONFIRMED" />
                <el-option label="已禁用" value="DISABLED" />
              </el-select>
              <el-input v-model="knowledgeFilters.keyword" clearable placeholder="搜索考点" @change="loadKnowledgePoints" />
              <el-button type="primary" :icon="MagicStick" :loading="extractingKnowledge" @click="extractKnowledge">提取考点</el-button>
            </div>
            <el-table v-loading="loadingKnowledge" :data="knowledgePoints" border @selection-change="onKnowledgeSelectionChange">
              <el-table-column type="selection" width="45" />
              <el-table-column prop="knowledge_text" label="考点" min-width="220" show-overflow-tooltip />
              <el-table-column prop="category" label="分类" width="140" show-overflow-tooltip />
              <el-table-column prop="inspection_object" label="对象" width="110" show-overflow-tooltip />
              <el-table-column prop="standard" label="标准" width="120" show-overflow-tooltip />
              <el-table-column prop="status" label="状态" width="120" />
              <el-table-column label="操作" width="210" align="center">
                <template #default="{ row }">
                  <el-button :icon="Edit" circle text title="编辑" @click="openKnowledgeEdit(row)" />
                  <el-button :icon="Check" circle text title="确认" @click="confirmKnowledge(row)" />
                  <el-button :icon="CircleClose" circle text title="禁用" @click="disableKnowledge(row)" />
                  <el-button :icon="Delete" circle text type="danger" title="删除" @click="deleteKnowledge(row)" />
                </template>
              </el-table-column>
            </el-table>
            <div class="inline-actions bottom-actions">
              <el-button :disabled="selectedKnowledgeRows.length !== 1" @click="openSplitDialog">拆分</el-button>
              <el-button :disabled="selectedKnowledgeRows.length < 2" @click="openMergeDialog">合并</el-button>
            </div>
          </el-tab-pane>

          <el-tab-pane label="候选题" name="candidates">
            <el-table v-loading="loadingCandidates" :data="candidates" border>
              <el-table-column prop="question_type" label="题型" width="140" />
              <el-table-column prop="stem" label="题干" min-width="220" show-overflow-tooltip />
              <el-table-column prop="status" label="状态" width="140" />
              <el-table-column prop="validation_status" label="校验" width="120" />
              <el-table-column prop="generation_attempts" label="尝试" width="90" />
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </template>
    </el-drawer>

    <el-dialog v-model="knowledgeEditVisible" title="编辑考点" width="620px">
      <el-form :model="knowledgeForm" label-width="100px">
        <el-form-item label="分类"><el-input v-model="knowledgeForm.category" /></el-form-item>
        <el-form-item label="检查对象"><el-input v-model="knowledgeForm.inspection_object" /></el-form-item>
        <el-form-item label="检查动作"><el-input v-model="knowledgeForm.inspection_action" /></el-form-item>
        <el-form-item label="标准"><el-input v-model="knowledgeForm.standard" /></el-form-item>
        <el-form-item label="考点文本"><el-input v-model="knowledgeForm.knowledge_text" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="来源文本"><el-input v-model="knowledgeForm.source_text" type="textarea" :rows="3" readonly /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="knowledgeEditVisible = false">取消</el-button>
        <el-button type="primary" @click="saveKnowledge">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="splitVisible" title="拆分考点" width="680px">
      <el-input v-model="splitText" type="textarea" :rows="6" placeholder="每行一个新考点" />
      <template #footer>
        <el-button @click="splitVisible = false">取消</el-button>
        <el-button type="primary" @click="splitKnowledge">拆分</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="mergeVisible" title="合并考点" width="680px">
      <el-input v-model="mergeText" type="textarea" :rows="4" placeholder="合并后的考点文本" />
      <template #footer>
        <el-button @click="mergeVisible = false">取消</el-button>
        <el-button type="primary" @click="mergeKnowledge">合并</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Check, CircleClose, Delete, Edit, MagicStick, Plus, Refresh, Upload, View } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import {
  createQuestionGenerationTask,
  confirmQuestionGenerationTaskKnowledgePoint,
  deleteQuestionGenerationTaskKnowledgePoint,
  disableQuestionGenerationTaskKnowledgePoint,
  extractQuestionGenerationTaskKnowledgePoints,
  generateFromDocuments,
  getQuestionGenerationTaskDocumentPage,
  listQuestionGenerationTaskDocumentPages,
  listQuestionGenerationTaskDocuments,
  listQuestionGenerationTaskCandidates,
  listQuestionGenerationTaskKnowledgePoints,
  listQuestionGenerationTasks,
  listTrainingDocuments,
  listWorkshops,
  mergeQuestionGenerationTaskKnowledgePoints,
  parseQuestionGenerationTaskDocument,
  splitQuestionGenerationTaskKnowledgePoint,
  updateQuestionGenerationTaskKnowledgePoint,
  uploadQuestionGenerationTaskDocument,
} from '@/api'

const router = useRouter()
const activeTab = ref('tasks')
const workshops = ref([])
const documents = ref([])
const generating = ref(false)
const creatingTask = ref(false)
const loadingTasks = ref(false)
const loadingCandidates = ref(false)
const loadingDocuments = ref(false)
const loadingPages = ref(false)
const loadingKnowledge = ref(false)
const taskWorkshopId = ref('')
const tasks = ref([])
const candidates = ref([])
const taskDocuments = ref([])
const documentPages = ref([])
const knowledgePoints = ref([])
const selectedTask = ref(null)
const selectedDocument = ref(null)
const selectedPage = ref(null)
const selectedKnowledge = ref(null)
const selectedKnowledgeRows = ref([])
const detailVisible = ref(false)
const detailTab = ref('documents')
const uploadingDocument = ref(false)
const extractingKnowledge = ref(false)
const parsingDocumentId = ref('')
const knowledgeEditVisible = ref(false)
const splitVisible = ref(false)
const mergeVisible = ref(false)
const splitText = ref('')
const mergeText = ref('')
const taskTotal = ref(0)
const taskPager = reactive({ page: 1, page_size: 20 })
const knowledgeFilters = reactive({ document_id: '', status: '', keyword: '' })
const knowledgeForm = reactive({
  category: '',
  inspection_object: '',
  inspection_action: '',
  standard: '',
  knowledge_text: '',
  source_text: '',
})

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
  if (['PROCESSING', 'VALIDATING', 'PARSING', 'EXTRACTING_KNOWLEDGE', 'PENDING_REVIEW'].includes(status)) return 'warning'
  return 'info'
}

function documentStatusTag(status) {
  if (status === 'FAILED') return 'danger'
  if (status === 'PARSED') return 'success'
  if (status === 'PARSING') return 'warning'
  return 'info'
}

function formatSize(value) {
  if (!value) return '0 B'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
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
  detailTab.value = 'documents'
  selectedDocument.value = null
  selectedPage.value = null
  loadingCandidates.value = true
  try {
    await Promise.all([loadTaskDocuments(), loadCandidates(), loadKnowledgePoints()])
  } finally {
    loadingCandidates.value = false
  }
}

async function loadCandidates() {
  if (!selectedTask.value) return
  const res = await listQuestionGenerationTaskCandidates(selectedTask.value.id, { page: 1, page_size: 100 })
  candidates.value = res.data.items || []
}

async function loadTaskDocuments() {
  if (!selectedTask.value) return
  loadingDocuments.value = true
  try {
    const res = await listQuestionGenerationTaskDocuments(selectedTask.value.id)
    taskDocuments.value = res.data || []
  } finally {
    loadingDocuments.value = false
  }
}

async function uploadTaskDocument(file) {
  if (!selectedTask.value || !file?.raw) return
  uploadingDocument.value = true
  try {
    const formData = new FormData()
    formData.append('file', file.raw)
    await uploadQuestionGenerationTaskDocument(selectedTask.value.id, formData)
    ElMessage.success('资料已上传')
    await loadTaskDocuments()
  } finally {
    uploadingDocument.value = false
  }
}

async function parseTaskDocument(row) {
  parsingDocumentId.value = row.id
  try {
    await parseQuestionGenerationTaskDocument(selectedTask.value.id, row.id)
    ElMessage.success('解析完成')
    await loadTaskDocuments()
    await openDocumentPages(row)
  } finally {
    parsingDocumentId.value = ''
  }
}

async function openDocumentPages(row) {
  selectedDocument.value = row
  selectedPage.value = null
  detailTab.value = 'pages'
  loadingPages.value = true
  try {
    const res = await listQuestionGenerationTaskDocumentPages(selectedTask.value.id, row.id)
    documentPages.value = res.data || []
  } finally {
    loadingPages.value = false
  }
}

async function openPageDetail(row) {
  if (!selectedDocument.value) return
  const res = await getQuestionGenerationTaskDocumentPage(selectedTask.value.id, selectedDocument.value.id, row.id)
  selectedPage.value = res.data
}

async function extractKnowledge() {
  if (!selectedTask.value) return
  extractingKnowledge.value = true
  try {
    const res = await extractQuestionGenerationTaskKnowledgePoints(selectedTask.value.id)
    ElMessage.success(`已提取 ${res.data.created || 0} 个考点`)
    await loadKnowledgePoints()
  } finally {
    extractingKnowledge.value = false
  }
}

async function loadKnowledgePoints() {
  if (!selectedTask.value) return
  loadingKnowledge.value = true
  try {
    const res = await listQuestionGenerationTaskKnowledgePoints(selectedTask.value.id, {
      page: 1,
      page_size: 100,
      document_id: knowledgeFilters.document_id || undefined,
      status: knowledgeFilters.status || undefined,
      keyword: knowledgeFilters.keyword || undefined,
    })
    knowledgePoints.value = res.data.items || []
  } finally {
    loadingKnowledge.value = false
  }
}

function openKnowledgeEdit(row) {
  selectedKnowledge.value = row
  Object.assign(knowledgeForm, {
    category: row.category || '',
    inspection_object: row.inspection_object || '',
    inspection_action: row.inspection_action || '',
    standard: row.standard || '',
    knowledge_text: row.knowledge_text || '',
    source_text: row.source_text || '',
  })
  knowledgeEditVisible.value = true
}

function onKnowledgeSelectionChange(rows) {
  selectedKnowledgeRows.value = rows
}

async function saveKnowledge() {
  await updateQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, selectedKnowledge.value.id, {
    category: knowledgeForm.category || null,
    inspection_object: knowledgeForm.inspection_object || null,
    inspection_action: knowledgeForm.inspection_action || null,
    standard: knowledgeForm.standard || null,
    knowledge_text: knowledgeForm.knowledge_text,
  })
  knowledgeEditVisible.value = false
  ElMessage.success('考点已更新')
  await loadKnowledgePoints()
}

async function confirmKnowledge(row) {
  await confirmQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, row.id)
  await loadKnowledgePoints()
}

async function disableKnowledge(row) {
  await disableQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, row.id)
  await loadKnowledgePoints()
}

async function deleteKnowledge(row) {
  await deleteQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, row.id)
  await loadKnowledgePoints()
}

function openSplitDialog() {
  splitText.value = selectedKnowledgeRows.value[0]?.knowledge_text || ''
  splitVisible.value = true
}

async function splitKnowledge() {
  const source = selectedKnowledgeRows.value[0]
  const points = splitText.value.split('\n').map(item => item.trim()).filter(Boolean).map(text => ({ knowledge_text: text }))
  await splitQuestionGenerationTaskKnowledgePoint(selectedTask.value.id, source.id, { points })
  splitVisible.value = false
  await loadKnowledgePoints()
}

function openMergeDialog() {
  mergeText.value = selectedKnowledgeRows.value.map(item => item.knowledge_text).join('；')
  mergeVisible.value = true
}

async function mergeKnowledge() {
  await mergeQuestionGenerationTaskKnowledgePoints(selectedTask.value.id, {
    point_ids: selectedKnowledgeRows.value.map(item => item.id),
    knowledge_text: mergeText.value,
  })
  mergeVisible.value = false
  await loadKnowledgePoints()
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
.detail-tabs{margin-top:18px}
.inline-actions{display:flex;gap:10px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
.inline-actions .el-select{width:180px}
.inline-actions .el-input{width:220px}
.bottom-actions{margin-top:12px}
.section-title{font-weight:600;margin:6px 0 12px;color:#303133}
.page-preview{display:grid;grid-template-columns:minmax(220px,320px) 1fr;gap:16px;margin-top:14px;align-items:start}
.page-preview img{width:100%;border:1px solid #dcdfe6;border-radius:4px;background:#f5f7fa}
.region-list{min-width:0}
.region-tag{margin:0 6px 6px 0}
.generation-form{max-width:980px}
.generation-form :deep(.el-select){width:100%}
.type-table{width:100%}
.add-type{margin-top:10px}
.hint{margin:8px 0 0;font-size:13px;color:#909399}
.total-score{margin-left:16px;color:#606266}
@media(max-width:768px){
  .task-actions{display:block}
  .task-actions .el-select{width:100%;margin-bottom:10px}
  .inline-actions{display:block}
  .inline-actions .el-select,.inline-actions .el-input{width:100%;margin-bottom:10px}
  .page-preview{display:block}
  .page-preview img{margin-bottom:12px}
  .generation-form{padding:0 12px}
  .generation-form :deep(.el-form-item){display:block}
  .generation-form :deep(.el-form-item__content){margin-left:0!important}
  .type-table{overflow-x:auto}
}
</style>
