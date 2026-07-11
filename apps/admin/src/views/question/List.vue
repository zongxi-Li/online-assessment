<template>
  <div class="page-container question-page">
    <header class="page-toolbar">
      <div>
        <h2>生产培训题库</h2>
        <p>培训资料题目与来源追溯</p>
      </div>
      <div class="toolbar-actions">
        <el-button v-if="userStore.hasPermission('question.create')" :icon="Plus" @click="$router.push('/question/create')">手工新增</el-button>
        <el-button v-if="userStore.hasPermission('question.generate')" type="primary" :icon="MagicStick" @click="$router.push('/generation')">资料智能出题</el-button>
      </div>
    </header>

    <section class="content-band">
      <el-form :inline="true" :model="search" class="filter-form">
        <el-form-item v-if="userStore.normalizedRole === 'ADMIN'" label="车间">
          <el-select v-model="search.workshop_id" clearable placeholder="全部车间" @change="onWorkshopChange">
            <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="来源资料">
          <el-select v-model="search.source_document_id" clearable filterable placeholder="全部资料">
            <el-option v-for="item in availableDocuments" :key="item.id" :label="item.title" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="题型">
          <el-select v-model="search.question_type" clearable placeholder="全部题型">
            <el-option v-for="item in typeOptions" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="来源类型">
          <el-select v-model="search.source_kind" clearable placeholder="全部来源">
            <el-option label="文本题" value="text" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="search.status" clearable placeholder="全部状态">
            <el-option label="草稿" value="draft" />
            <el-option label="待审核" value="pending_review" />
            <el-option label="已发布" value="published" />
            <el-option label="需修改" value="changes_requested" />
            <el-option label="已停用" value="disabled" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词" class="keyword-item">
          <el-input v-model="search.keyword" clearable placeholder="搜索题干" @keyup.enter="applySearch" />
        </el-form-item>
        <el-form-item class="filter-actions">
          <el-button type="primary" :icon="Search" @click="applySearch">查询</el-button>
          <el-button :icon="Refresh" @click="resetSearch">重置</el-button>
        </el-form-item>
      </el-form>

      <el-table v-loading="loading" :data="tableData" stripe row-key="id" empty-text="暂无生产培训题目" class="desktop-table">
        <el-table-column label="题目" min-width="360">
          <template #default="{ row }">
            <div class="stem-cell">
              <QuestionImagePreview :question="row" compact />
              <span class="stem-text">{{ row.stem }}</span>
              <span class="mobile-source">{{ sourceSummary(row) }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="题型" width="130" class-name="mobile-hidden" label-class-name="mobile-hidden">
          <template #default="{ row }"><el-tag effect="plain">{{ questionDisplayTypeLabel(row) }}</el-tag></template>
        </el-table-column>
        <el-table-column label="来源" min-width="230" class-name="mobile-hidden" label-class-name="mobile-hidden">
          <template #default="{ row }">
            <div class="source-cell"><span>{{ documentName(row.source_document_id) }}</span><small>{{ sourceMeta(row) }}</small></div>
          </template>
        </el-table-column>
        <el-table-column label="难度" width="82" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ difficultyLabel(row.difficulty) }}</template></el-table-column>
        <el-table-column prop="score" label="分值" width="72" class-name="mobile-hidden" label-class-name="mobile-hidden" />
        <el-table-column label="状态" width="96"><template #default="{ row }"><el-tag :type="statusType(row.status)" size="small">{{ displayLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column v-if="canOperate" label="操作" width="104" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-tooltip v-if="userStore.hasPermission('question.edit')" content="编辑题目" placement="top">
                <el-button :icon="Edit" circle title="编辑题目" @click="$router.push(`/question/edit/${row.id}`)" />
              </el-tooltip>
              <el-dropdown v-if="availableActions(row).length" trigger="click" @command="handleAction($event, row)">
                <el-button :icon="MoreFilled" circle title="更多操作" />
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item v-for="item in availableActions(row)" :key="item.command" :command="item.command" :divided="item.divided">{{ item.label }}</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div v-loading="loading" class="mobile-list">
        <article v-for="row in tableData" :key="row.id" class="question-card">
          <div class="card-top">
            <el-tag effect="plain" size="small">{{ questionDisplayTypeLabel(row) }}</el-tag>
            <el-tag :type="statusType(row.status)" size="small">{{ displayLabel(row.status) }}</el-tag>
          </div>
          <QuestionImagePreview :question="row" compact />
          <p class="card-stem">{{ row.stem }}</p>
          <div class="card-source"><strong>{{ documentName(row.source_document_id) }}</strong><span>{{ sourceMeta(row) }}</span></div>
          <footer>
            <span>{{ difficultyLabel(row.difficulty) }} · {{ row.score }} 分</span>
            <div v-if="canOperate" class="row-actions">
              <el-button v-if="userStore.hasPermission('question.edit')" :icon="Edit" circle title="编辑题目" @click="$router.push(`/question/edit/${row.id}`)" />
              <el-dropdown v-if="availableActions(row).length" trigger="click" @command="handleAction($event, row)">
                <el-button :icon="MoreFilled" circle title="更多操作" />
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item v-for="item in availableActions(row)" :key="item.command" :command="item.command" :divided="item.divided">{{ item.label }}</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </footer>
        </article>
        <el-empty v-if="!loading && !tableData.length" description="暂无生产培训题目" />
      </div>

      <div class="pagination-bar">
        <el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.page_size" :total="pagination.total" :page-sizes="[10, 20, 50]" layout="total, sizes, prev, pager, next" @size-change="loadData" @current-change="loadData" />
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Edit, MagicStick, MoreFilled, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { approveQuestion, deleteQuestion, disableQuestion, listQuestions, listTrainingDocuments, listWorkshops, rejectQuestion, submitReview } from '@/api'
import QuestionImagePreview from '@/components/QuestionImagePreview.vue'
import { displayLabel, isImageToTextQuestion, questionDisplayTypeLabel } from '@/utils/display'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const canOperate = computed(() => userStore.hasAnyPermission(['question.edit', 'question.submit', 'question.review', 'question.disable']))
const loading = ref(false)
const tableData = ref([])
const workshops = ref([])
const documents = ref([])
const typeOptions = [
  { label: '全部单选题', value: 'single_choice' },
  { label: '普通单选题', value: 'text_single_choice' },
  { label: '图片单选题', value: 'image_single_choice' },
  { label: '多项选择题', value: 'multiple_choice' },
  { label: '判断题', value: 'true_false' },
  { label: '填空题', value: 'fill_blank' },
  { label: '排序题', value: 'ordering' },
  { label: '情境选择题', value: 'scenario_choice' },
]
const search = reactive({ workshop_id: '', source_document_id: '', question_type: '', source_kind: '', status: '', keyword: '' })
const pagination = reactive({ page: 1, page_size: 10, total: 0 })
const availableDocuments = computed(() => documents.value.filter(item => !search.workshop_id || item.workshop_id === search.workshop_id))
const apiQuestionType = computed(() => {
  if (['image_single_choice', 'text_single_choice'].includes(search.question_type)) return 'single_choice'
  return search.question_type || undefined
})
const documentName = id => documents.value.find(item => item.id === id)?.title || (id ? '资料已归档' : '手工题目')
const sourceMeta = row => {
  const kind = row.is_ai_generated || row.source === 'ai' ? '智能生成' : '手工创建'
  return `${kind}${row.source_page ? ` · 第 ${row.source_page} 页` : ''}`
}
const sourceSummary = row => `${documentName(row.source_document_id)} · ${sourceMeta(row)}`
const difficultyLabel = value => Number(value) < 0.35 ? '简单' : Number(value) < 0.75 ? '中等' : '困难'
const statusType = status => ({ draft: 'info', pending_review: 'warning', published: 'success', changes_requested: 'danger', disabled: 'info', archived: 'info' }[String(status).toLowerCase()] || 'info')

function availableActions(row) {
  const status = String(row.status).toLowerCase()
  const actions = []
  if (['draft', 'changes_requested'].includes(status) && userStore.hasPermission('question.submit')) actions.push({ command: 'submit', label: '提交审核' })
  if (status === 'pending_review' && userStore.hasPermission('question.review')) actions.push({ command: 'approve', label: '审核通过' }, { command: 'reject', label: '驳回修改' })
  if (status === 'published' && userStore.hasPermission('question.disable')) actions.push({ command: 'disable', label: '停用题目', divided: true })
  if (['draft', 'changes_requested', 'disabled'].includes(status) && userStore.hasPermission('question.disable')) actions.push({ command: 'delete', label: '删除题目', divided: true })
  return actions
}

async function loadData() {
  loading.value = true
  try {
    const res = await listQuestions({
      page: pagination.page,
      page_size: pagination.page_size,
      training_only: true,
      workshop_id: search.workshop_id || undefined,
      source_document_id: search.source_document_id || undefined,
      question_type: apiQuestionType.value,
      source_kind: search.source_kind || undefined,
      status: search.status || undefined,
      keyword: search.keyword || undefined,
    })
    const rows = res.data.items || []
    tableData.value = rows.filter(row => {
      if (search.question_type === 'image_single_choice') return isImageToTextQuestion(row)
      if (search.question_type === 'text_single_choice') return row.question_type === 'single_choice' && !isImageToTextQuestion(row)
      return true
    })
    pagination.total = res.data.total || 0
  } finally {
    loading.value = false
  }
}

function applySearch() {
  pagination.page = 1
  loadData()
}

function onWorkshopChange() {
  if (!availableDocuments.value.some(item => item.id === search.source_document_id)) search.source_document_id = ''
  applySearch()
}

function resetSearch() {
  Object.assign(search, { workshop_id: '', source_document_id: '', question_type: '', source_kind: '', status: '', keyword: '' })
  pagination.page = 1
  loadData()
}

async function handleAction(command, row) {
  if (command === 'submit') {
    await ElMessageBox.confirm('提交后将进入审核流程，确定继续吗？', '提交审核')
    await submitReview(row.id)
    ElMessage.success('已提交审核')
  }
  if (command === 'approve') {
    await ElMessageBox.confirm('确定审核通过并发布这道题吗？', '审核题目')
    await approveQuestion(row.id, { decision: 'approved', comment: '审核通过' })
    ElMessage.success('题目已发布')
  }
  if (command === 'reject') {
    const { value } = await ElMessageBox.prompt('请输入需要修改的内容', '驳回题目', { inputType: 'textarea', inputValidator: value => Boolean(value?.trim()) || '请输入驳回原因' })
    await rejectQuestion(row.id, { decision: 'rejected', comment: value })
    ElMessage.success('已驳回修改')
  }
  if (command === 'disable') {
    await ElMessageBox.confirm('停用后题目将不能用于新试卷，确定继续吗？', '停用题目', { type: 'warning' })
    await disableQuestion(row.id)
    ElMessage.success('题目已停用')
  }
  if (command === 'delete') {
    await ElMessageBox.confirm('删除后题目不再出现在题库中；已入卷或已有考试结果的题目会被系统拒绝删除。确定继续？', '删除题目', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
    await deleteQuestion(row.id)
    ElMessage.success('题目已删除')
  }
  await loadData()
}

onMounted(async () => {
  const [workshopRes, documentRes] = await Promise.all([listWorkshops(), listTrainingDocuments()])
  workshops.value = workshopRes.data || []
  documents.value = documentRes.data || []
  await loadData()
})
</script>

<style scoped>
.page-toolbar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:16px}.page-toolbar h2{margin:0;font-size:22px}.page-toolbar p{margin:6px 0 0;color:#606266}.toolbar-actions{display:flex;gap:10px}.toolbar-actions .el-button{margin:0}.content-band{background:#fff;border:1px solid #dcdfe6;padding:16px}.filter-form{display:flex;flex-wrap:wrap;gap:0 8px}.filter-form :deep(.el-form-item){margin-right:8px}.filter-form :deep(.el-select){width:168px}.keyword-item :deep(.el-input){width:210px}.stem-cell,.source-cell{display:flex;min-width:0;flex-direction:column}.stem-text{line-height:1.5;word-break:break-word}.source-cell span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.source-cell small,.mobile-source{margin-top:4px;color:#909399;font-size:12px}.mobile-source,.mobile-list{display:none}.row-actions{display:flex;gap:6px}.row-actions .el-button{margin:0}
@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column}.toolbar-actions .el-button{flex:1}.content-band{padding:12px}.filter-form{display:grid;grid-template-columns:1fr 1fr;gap:0 8px}.filter-form :deep(.el-form-item){display:block;margin:0 0 10px}.filter-form :deep(.el-form-item__label){display:block;width:100%;height:26px;line-height:26px}.filter-form :deep(.el-form-item__content),.filter-form :deep(.el-select),.keyword-item :deep(.el-input){width:100%}.keyword-item,.filter-actions{grid-column:1/-1}.filter-actions :deep(.el-form-item__content){display:flex;gap:8px}.filter-actions .el-button{flex:1;margin:0}.desktop-table{display:none}.mobile-list{display:block}.question-card{padding:14px 0;border-top:1px solid #ebeef5}.question-card:first-child{border-top:0}.card-top,.question-card footer{display:flex;align-items:center;justify-content:space-between;gap:8px}.card-stem{margin:10px 0;line-height:1.55;color:#303133;word-break:break-word}.card-source{display:flex;min-width:0;flex-direction:column;gap:3px}.card-source strong{overflow:hidden;font-size:12px;font-weight:500;color:#606266;text-overflow:ellipsis;white-space:nowrap}.card-source span{font-size:12px;color:#909399}.question-card footer{margin-top:10px;color:#606266;font-size:12px}.pagination-bar{overflow-x:auto}}
</style>
