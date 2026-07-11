<template>
  <div class="page-container">
    <div class="page-toolbar">
      <div>
        <h2>试卷管理</h2>
        <p>已发布试卷不得直接修改，可复制为新版本</p>
      </div>
      <div class="toolbar-actions">
        <el-button v-if="userStore.hasPermission('paper.create')" :icon="Plus" @click="openQuestionPaperDialog">从题库组卷</el-button>
        <el-button v-if="userStore.hasPermission('question.generate')" type="primary" :icon="MagicStick" @click="$router.push('/generation')">AI 生成试卷</el-button>
      </div>
    </div>

    <el-table v-loading="loading" :data="rows" stripe class="desktop-table">
      <el-table-column prop="name" label="试卷名称" min-width="220" />
      <el-table-column prop="version_number" label="版本" width="80"><template #default="{ row }">V{{ row.version_number }}</template></el-table-column>
      <el-table-column prop="status" label="状态" width="100"><template #default="{ row }"><el-tag :type="statusType(row.status)">{{ displayLabel(row.status) }}</el-tag></template></el-table-column>
      <el-table-column prop="total_score" label="总分" width="80" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column label="题目数" width="90" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ row.questions.length }}</template></el-table-column>
      <el-table-column label="操作" width="390" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="$router.push(`/paper-versions/${row.id}/edit`)">{{ row.status === 'DRAFT' && userStore.hasPermission('paper.create') ? '编辑' : '查看' }}</el-button>
          <el-button v-if="userStore.hasPermission('paper.export')" link :icon="Download" :loading="exportingId === row.id" @click="exportWord(row)">导出 Word</el-button>
          <el-button v-if="row.status === 'DRAFT' && userStore.hasPermission('paper.create')" link type="success" @click="review(row)">提交审核</el-button>
          <el-button v-if="row.status === 'REVIEWING' && userStore.hasPermission('paper.publish')" link type="success" @click="publish(row)">发布</el-button>
          <el-button v-if="row.status === 'PUBLISHED' && userStore.hasPermission('paper.create')" link @click="copy(row)">复制新版本</el-button>
          <el-button v-if="userStore.hasPermission('paper.create')" link type="danger" :icon="Delete" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div v-loading="loading" class="mobile-list">
      <article v-for="row in rows" :key="row.id" class="paper-card">
        <header><strong>{{ row.name }}</strong><el-tag :type="statusType(row.status)" size="small">{{ displayLabel(row.status) }}</el-tag></header>
        <div class="paper-meta"><span>V{{ row.version_number }}</span><span>{{ row.total_score }} 分</span><span>{{ row.questions.length }} 题</span></div>
        <footer>
          <el-button link type="primary" @click="$router.push(`/paper-versions/${row.id}/edit`)">{{ row.status === 'DRAFT' && userStore.hasPermission('paper.create') ? '编辑' : '查看' }}</el-button>
          <el-button v-if="userStore.hasPermission('paper.export')" link :icon="Download" :loading="exportingId === row.id" @click="exportWord(row)">导出 Word</el-button>
          <el-button v-if="row.status === 'DRAFT' && userStore.hasPermission('paper.create')" link type="success" @click="review(row)">提交审核</el-button>
          <el-button v-if="row.status === 'REVIEWING' && userStore.hasPermission('paper.publish')" link type="success" @click="publish(row)">发布</el-button>
          <el-button v-if="row.status === 'PUBLISHED' && userStore.hasPermission('paper.create')" link @click="copy(row)">复制新版本</el-button>
          <el-button v-if="userStore.hasPermission('paper.create')" link type="danger" :icon="Delete" @click="remove(row)">删除</el-button>
        </footer>
      </article>
      <el-empty v-if="!loading && !rows.length" description="暂无试卷" />
    </div>

    <el-dialog v-model="questionPaperVisible" title="从当前题库组卷" width="980px" destroy-on-close>
      <el-form :model="paperForm" label-width="86px" class="manual-paper-form">
        <el-form-item label="试卷名称">
          <el-input v-model="paperForm.name" placeholder="请输入试卷名称" />
        </el-form-item>
        <el-form-item label="所属车间">
          <el-select v-model="paperForm.workshop_id" filterable placeholder="请选择车间" @change="handleManualWorkshopChange">
            <el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
        </el-form-item>
        <div class="manual-grid">
          <el-form-item label="每题分值">
            <el-input-number v-model="paperForm.score" :min="0.5" :step="0.5" />
          </el-form-item>
          <el-form-item label="合格分">
            <el-input-number v-model="paperForm.passing_score" :min="0" :step="1" />
          </el-form-item>
          <el-form-item label="时长分钟">
            <el-input-number v-model="paperForm.duration_minutes" :min="1" :max="1440" />
          </el-form-item>
        </div>
      </el-form>
      <div class="question-picker-toolbar">
        <el-select v-model="questionSearch.question_type" clearable placeholder="全部题型" @change="loadQuestionBank">
          <el-option label="全部单选题" value="single_choice" />
          <el-option label="普通单选题" value="text_single_choice" />
          <el-option label="图片单选题" value="image_single_choice" />
          <el-option label="多选题" value="multiple_choice" />
          <el-option label="判断题" value="true_false" />
          <el-option label="填空题" value="fill_blank" />
          <el-option label="排序题" value="ordering" />
          <el-option label="情景选择题" value="scenario_choice" />
        </el-select>
        <el-input v-model="questionSearch.keyword" clearable placeholder="搜索题干" @keyup.enter="loadQuestionBank" />
        <el-button :icon="Search" @click="loadQuestionBank">查询</el-button>
      </div>
      <el-table
        ref="questionTableRef"
        v-loading="questionLoading"
        :data="questionRows"
        row-key="id"
        height="360"
        @selection-change="handleQuestionSelectionChange"
      >
        <el-table-column type="selection" width="48" />
        <el-table-column label="题目" min-width="360">
          <template #default="{ row }">
            <div class="question-option-cell">
              <QuestionImagePreview :question="row" compact />
              <span>{{ row.stem }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="题型" width="120">
          <template #default="{ row }">{{ questionDisplayTypeLabel(row) }}</template>
        </el-table-column>
        <el-table-column prop="score" label="原分值" width="84" />
      </el-table>
      <div class="picker-summary">
        已选 {{ selectedQuestions.length }} 题，预计总分 {{ manualPaperTotalScore }}
      </div>
      <template #footer>
        <el-button @click="questionPaperVisible = false">取消</el-button>
        <el-button type="primary" :loading="creatingPaper" @click="createManualPaper">创建草稿试卷</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Delete, Download, MagicStick, Plus, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { copyPaperVersion, createPaperVersion, deletePaperVersion, exportPaperVersion, listPaperVersions, listQuestions, listWorkshops, publishPaperVersion, submitPaperReview } from '@/api'
import { displayLabel, isImageToTextQuestion, questionDisplayTypeLabel } from '@/utils/display'
import QuestionImagePreview from '@/components/QuestionImagePreview.vue'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const router = useRouter()
const rows = ref([])
const loading = ref(false)
const exportingId = ref('')
const workshops = ref([])
const questionPaperVisible = ref(false)
const questionLoading = ref(false)
const creatingPaper = ref(false)
const questionRows = ref([])
const selectedQuestions = ref([])
const paperForm = reactive({ name: '', workshop_id: '', score: 5, passing_score: 60, duration_minutes: 60 })
const questionSearch = reactive({ question_type: '', keyword: '' })
const manualPaperTotalScore = computed(() => Number((selectedQuestions.value.length * Number(paperForm.score || 0)).toFixed(2)))
const apiQuestionType = computed(() => {
  if (['image_single_choice', 'text_single_choice'].includes(questionSearch.question_type)) return 'single_choice'
  return questionSearch.question_type || undefined
})
const statusType = status => ({ DRAFT: 'info', REVIEWING: 'warning', PUBLISHED: 'success', DISABLED: 'danger' }[status] || 'info')

async function load() {
  loading.value = true
  try {
    rows.value = (await listPaperVersions()).data || []
  } finally {
    loading.value = false
  }
}

async function loadWorkshops() {
  workshops.value = (await listWorkshops()).data || []
}

async function openQuestionPaperDialog() {
  if (!workshops.value.length) await loadWorkshops()
  paperForm.name = `题库组卷_${new Date().toISOString().slice(0, 10)}`
  paperForm.workshop_id = workshops.value[0]?.id || ''
  paperForm.score = 5
  paperForm.passing_score = 60
  paperForm.duration_minutes = 60
  questionSearch.question_type = ''
  questionSearch.keyword = ''
  selectedQuestions.value = []
  questionPaperVisible.value = true
  await loadQuestionBank()
}

function handleManualWorkshopChange() {
  selectedQuestions.value = []
  loadQuestionBank()
}

function handleQuestionSelectionChange(selection) {
  selectedQuestions.value = selection
}

async function loadQuestionBank() {
  if (!paperForm.workshop_id) {
    questionRows.value = []
    return
  }
  questionLoading.value = true
  try {
    const res = await listQuestions({
      page: 1,
      page_size: 100,
      training_only: true,
      workshop_id: paperForm.workshop_id,
      status: 'published',
      question_type: apiQuestionType.value,
      keyword: questionSearch.keyword || undefined,
    })
    const rows = res.data.items || []
    questionRows.value = rows.filter(row => {
      if (questionSearch.question_type === 'image_single_choice') return isImageToTextQuestion(row)
      if (questionSearch.question_type === 'text_single_choice') return row.question_type === 'single_choice' && !isImageToTextQuestion(row)
      return true
    })
  } finally {
    questionLoading.value = false
  }
}

async function createManualPaper() {
  if (!paperForm.name.trim()) return ElMessage.warning('请输入试卷名称')
  if (!paperForm.workshop_id) return ElMessage.warning('请选择所属车间')
  if (!selectedQuestions.value.length) return ElMessage.warning('请选择题库题目')
  if (paperForm.passing_score > manualPaperTotalScore.value) return ElMessage.warning('合格分不能高于总分')
  creatingPaper.value = true
  try {
    const res = await createPaperVersion({
      name: paperForm.name.trim(),
      workshop_id: paperForm.workshop_id,
      passing_score: paperForm.passing_score,
      duration_minutes: paperForm.duration_minutes,
      config: { source: 'question-bank-selection' },
      questions: selectedQuestions.value.map((item, index) => ({
        question_id: item.id,
        score: paperForm.score,
        sort_order: index + 1,
        section_name: questionDisplayTypeLabel(item),
      })),
    })
    ElMessage.success('已创建草稿试卷')
    questionPaperVisible.value = false
    await load()
    await router.push(`/paper-versions/${res.data.id}/edit`)
  } finally {
    creatingPaper.value = false
  }
}

async function review(row) {
  await submitPaperReview(row.id)
  ElMessage.success('已提交审核')
  load()
}

async function publish(row) {
  await publishPaperVersion(row.id)
  ElMessage.success('发布成功')
  load()
}

async function copy(row) {
  await copyPaperVersion(row.id, { change_note: `复制自 V${row.version_number}` })
  ElMessage.success('已创建草稿版本')
  load()
}

async function remove(row) {
  await ElMessageBox.confirm('删除后该试卷版本不再出现在列表中；已下发考试引用的版本会被系统拒绝删除。确定继续？', '删除试卷版本', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消',
  })
  await deletePaperVersion(row.id)
  ElMessage.success('试卷版本已删除')
  load()
}

async function exportWord(row) {
  exportingId.value = row.id
  try {
    const blob = await exportPaperVersion(row.id)
    const url = URL.createObjectURL(blob instanceof Blob ? blob : new Blob([blob]))
    const link = document.createElement('a')
    link.href = url
    link.download = `${row.name.replace(/[\\/:*?"<>|]/g, '_')}-V${row.version_number}.docx`
    link.click()
    URL.revokeObjectURL(url)
    ElMessage.success('完整试卷已导出')
  } finally {
    exportingId.value = ''
  }
}

onMounted(async () => {
  await Promise.all([load(), loadWorkshops()])
})
</script>

<style scoped>
.page-toolbar{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}h2{margin:0;font-size:22px}p{margin:6px 0 0;color:#606266}.toolbar-actions{display:flex;gap:10px}.toolbar-actions .el-button{margin:0}.manual-paper-form :deep(.el-select),.manual-paper-form :deep(.el-input){width:100%}.manual-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.question-picker-toolbar{display:grid;grid-template-columns:180px 1fr auto;gap:10px;margin:8px 0 12px}.question-option-cell{display:flex;min-width:0;flex-direction:column;gap:6px}.question-option-cell span{line-height:1.5;word-break:break-word}.picker-summary{padding-top:10px;color:#606266}.mobile-list{display:none}@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column;gap:12px}.toolbar-actions{display:grid;grid-template-columns:1fr 1fr}.manual-grid,.question-picker-toolbar{grid-template-columns:1fr}.desktop-table{display:none}.mobile-list{display:block}.paper-card{padding:14px 0;border-bottom:1px solid #dcdfe6}.paper-card:first-child{padding-top:0}.paper-card header{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.paper-card strong{min-width:0;line-height:1.5;word-break:break-word}.paper-meta{display:flex;gap:16px;margin-top:9px;color:#606266;font-size:13px}.paper-card footer{display:flex;flex-wrap:wrap;gap:4px 12px;margin-top:8px}.paper-card footer .el-button{margin:0}}
</style>
