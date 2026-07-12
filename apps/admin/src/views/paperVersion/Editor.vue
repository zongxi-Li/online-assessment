<template>
  <div class="editor-page" v-loading="loading">
    <header class="editor-header">
      <div>
        <el-button :icon="ArrowLeft" circle title="返回试卷列表" @click="$router.push('/paper-versions')" />
        <span class="paper-name">{{ paper.name }}</span>
        <el-tag>{{ displayLabel(paper.status) }}</el-tag>
      </div>
      <div class="header-actions">
        <el-button v-if="userStore.hasPermission('paper.export')" :icon="Download" :loading="exporting" @click="exportWord">
          导出完整试卷
        </el-button>
        <el-button v-if="editable && userStore.hasPermission('question.generate')" :icon="Refresh" @click="regenerateType">
          重新生成本题型
        </el-button>
        <el-button v-if="editable && userStore.hasPermission('question.generate')" :icon="RefreshRight" @click="regenerateAll">
          重新生成整卷
        </el-button>
        <el-button v-if="editable" :icon="Plus" @click="openAddQuestionsDialog">
          从题库添加
        </el-button>
        <el-button v-if="editable" :icon="Check" :disabled="!selected" :loading="savingQuestion" @click="saveQuestion">
          保存当前题
        </el-button>
        <el-button v-if="editable" type="primary" :icon="Check" :loading="savingPaper" @click="savePaper">
          保存试卷
        </el-button>
      </div>
    </header>

    <main v-if="selected" class="editor-grid">
      <aside class="question-list">
        <div class="panel-title">题目列表 <span>{{ paper.questions.length }} 题</span></div>
        <button
          v-for="(item,index) in paper.questions"
          :key="item.id"
          class="question-row"
          :class="{active:item.id===selected.id}"
          @click="selectItem(item)"
        >
          <span class="question-index">{{ index + 1 }}</span>
          <span class="question-summary">
            <strong>{{ typeLabel(item) }}</strong>
            <small>{{ item.snapshot.stem }}</small>
          </span>
          <i v-if="item.manually_modified">已改</i>
        </button>
      </aside>

      <section class="question-editor">
        <div class="panel-title">题目编辑 <span>{{ selected.score }} 分</span></div>
        <el-form label-position="top" :disabled="!editable">
          <el-form-item label="题干">
            <QuestionImagePreview :question="selected.snapshot" />
            <el-input v-model="editor.stem" type="textarea" :rows="4" />
          </el-form-item>
          <el-form-item v-if="editor.options.length" label="选项">
            <div v-for="(option,index) in editor.options" :key="index" class="option-editor">
              <el-input v-model="option.key" class="option-key-input" />
              <el-input v-model="option.text" />
              <el-button :icon="Delete" circle text type="danger" title="删除选项" @click="editor.options.splice(index,1)" />
            </div>
            <el-button :icon="Plus" @click="addOption">添加选项</el-button>
          </el-form-item>
          <el-form-item v-if="['single_choice','scenario_choice'].includes(selected.snapshot.question_type)" label="正确选项">
            <el-select v-model="singleAnswer">
              <el-option v-for="option in editor.options" :key="option.key" :label="optionLabel(option)" :value="option.key" />
            </el-select>
          </el-form-item>
          <el-form-item v-else-if="selected.snapshot.question_type === 'multiple_choice'" label="正确选项">
            <el-select v-model="multiAnswer" multiple>
              <el-option v-for="option in editor.options" :key="option.key" :label="optionLabel(option)" :value="option.key" />
            </el-select>
          </el-form-item>
          <el-form-item v-else-if="selected.snapshot.question_type === 'true_false'" label="正确答案">
            <el-radio-group v-model="editor.answer.value">
              <el-radio-button :value="true">正确</el-radio-button>
              <el-radio-button :value="false">错误</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-else-if="selected.snapshot.question_type === 'fill_blank'" label="标准填空答案">
            <el-select v-model="editor.answer.blanks" multiple filterable allow-create default-first-option />
          </el-form-item>
          <el-form-item v-else-if="selected.snapshot.question_type === 'ordering'" label="正确顺序">
            <el-select v-model="editor.answer.order" multiple>
              <el-option v-for="option in editor.options" :key="option.key" :label="optionLabel(option)" :value="option.key" />
            </el-select>
          </el-form-item>
          <el-form-item v-else label="标准答案">
            <el-input v-model="editor.answer.reference" type="textarea" :rows="3" />
          </el-form-item>
          <el-form-item v-if="selected.snapshot.question_type === 'fill_blank'" label="其他可接受答案">
            <el-select v-model="editor.accepted_answers" multiple filterable allow-create default-first-option />
          </el-form-item>
          <el-form-item label="答案解析">
            <el-input v-model="editor.analysis" type="textarea" :rows="4" />
          </el-form-item>
          <div class="score-row">
            <el-form-item label="分值"><el-input-number v-model="editor.score" :min="0.5" :step="0.5" /></el-form-item>
            <el-form-item label="顺序"><el-input-number v-model="editor.sort_order" :min="0" /></el-form-item>
          </div>
        </el-form>
        <div v-if="editable" class="danger-actions">
          <el-button type="danger" plain :icon="Delete" @click="remove">从试卷删除</el-button>
          <el-button v-if="userStore.hasPermission('question.generate')" :icon="Refresh" @click="regenerateOne">重新生成本题</el-button>
        </div>
      </section>

      <aside class="source-panel">
        <div class="panel-title">试卷设置</div>
        <el-form label-position="top" :disabled="!editable" class="paper-settings">
          <el-form-item label="试卷名称">
            <el-input v-model="paperForm.name" placeholder="请输入试卷名称" />
          </el-form-item>
          <el-form-item label="合格分">
            <el-input-number v-model="paperForm.passing_score" :min="0" :max="paper.total_score || 10000" :step="1" />
          </el-form-item>
          <el-form-item label="考试时长（分钟）">
            <el-input-number v-model="paperForm.duration_minutes" :min="1" :max="1440" />
          </el-form-item>
        </el-form>
        <div class="panel-title">来源与答案设置</div>
        <dl>
          <dt>来源资料</dt><dd>{{ sourceDocumentName(selected.snapshot.source_document_id) }}</dd>
          <dt>资料页码</dt><dd>{{ selected.snapshot.source_page ? `第 ${selected.snapshot.source_page} 页` : '未标注' }}</dd>
          <dt>生成方式</dt><dd>{{ generationLabel }}</dd>
        </dl>
        <div class="quote">
          <span>原文依据</span>
          <p>{{ selected.snapshot.source_quote || '该题没有关联资料原文。' }}</p>
        </div>
        <el-alert
          v-if="selected.manually_modified"
          title="此题有手工修改，默认重新生成时会跳过"
          type="warning"
          :closable="false"
          show-icon
        />
      </aside>
    </main>

    <el-empty v-else description="试卷暂无题目" />
  </div>
  <el-dialog v-model="addQuestionsVisible" title="从当前题库添加试题" width="920px" destroy-on-close>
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
      <el-input-number v-model="addScore" :min="0.5" :step="0.5" />
      <el-button :icon="Search" @click="loadQuestionBank">查询</el-button>
    </div>
    <el-table
      v-loading="questionLoading"
      :data="availableQuestionRows"
      row-key="id"
      height="390"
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
    <div class="picker-summary">已选 {{ selectedQuestionRows.length }} 题，将追加到当前草稿末尾</div>
    <template #footer>
      <el-button @click="addQuestionsVisible = false">取消</el-button>
      <el-button type="primary" :loading="addingQuestions" @click="addSelectedQuestions">添加到试卷</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ArrowLeft, Check, Delete, Download, Plus, Refresh, RefreshRight, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'
import {
  deletePaperQuestion,
  exportPaperVersion,
  getPaperVersion,
  addPaperQuestions,
  listQuestions,
  listTrainingDocuments,
  regeneratePaper,
  regeneratePaperQuestion,
  regeneratePaperType,
  updatePaperQuestion,
  updatePaperVersion,
} from '@/api'
import { displayLabel, isImageToTextQuestion, questionDisplayTypeLabel } from '@/utils/display'
import QuestionImagePreview from '@/components/QuestionImagePreview.vue'

const route = useRoute()
const userStore = useUserStore()
const paper = reactive({ name: '', status: '', questions: [], total_score: 0, passing_score: 0, duration_minutes: 60 })
const paperForm = reactive({ name: '', passing_score: 0, duration_minutes: 60 })
const documents = ref([])
const selected = ref(null)
const loading = ref(false)
const savingQuestion = ref(false)
const savingPaper = ref(false)
const exporting = ref(false)
const addQuestionsVisible = ref(false)
const questionLoading = ref(false)
const addingQuestions = ref(false)
const questionRows = ref([])
const selectedQuestionRows = ref([])
const addScore = ref(5)
const questionSearch = reactive({ question_type: '', keyword: '' })
const editor = reactive({ stem: '', options: [], answer: {}, accepted_answers: [], analysis: '', score: 1, sort_order: 0 })
const editable = computed(() => paper.status === 'DRAFT' && userStore.hasPermission('paper.create'))
const typeLabel = item => questionDisplayTypeLabel(item?.snapshot || item)
const includedQuestionIds = computed(() => new Set(paper.questions.map(item => item.question_id)))
const availableQuestionRows = computed(() => questionRows.value.filter(item => !includedQuestionIds.value.has(item.id)))
const apiQuestionType = computed(() => {
  if (['image_single_choice', 'text_single_choice'].includes(questionSearch.question_type)) return 'single_choice'
  return questionSearch.question_type || undefined
})
const singleAnswer = computed({
  get: () => editor.answer.selected_keys?.[0] || '',
  set: value => { editor.answer.selected_keys = value ? [value] : [] },
})
const multiAnswer = computed({
  get: () => editor.answer.selected_keys || [],
  set: value => { editor.answer.selected_keys = value },
})
const generationLabel = computed(() => {
  return selected.value?.snapshot.source_document_id ? '智能生成' : '手工创建'
})

const sourceDocumentName = id => documents.value.find(item => item.id === id)?.title || (id ? '资料已归档' : '手工题目')
const optionLabel = option => new RegExp(`^${option.key}[.、]\\s*`, 'i').test(option.text || '') ? (option.text || '') : `${option.key}. ${option.text || ''}`

function defaultAnswer(type, answer) {
  const value = JSON.parse(JSON.stringify(answer || {}))
  if (['single_choice', 'multiple_choice', 'scenario_choice'].includes(type) && !Array.isArray(value.selected_keys)) value.selected_keys = []
  if (type === 'fill_blank' && !Array.isArray(value.blanks)) value.blanks = []
  if (type === 'ordering' && !Array.isArray(value.order)) value.order = []
  if (type === 'true_false' && typeof value.value !== 'boolean') value.value = true
  return value
}

function selectItem(item) {
  selected.value = item
  const s = item.snapshot
  Object.assign(editor, {
    stem: s.stem || '',
    options: JSON.parse(JSON.stringify(s.options || [])),
    answer: defaultAnswer(s.question_type, s.answer),
    accepted_answers: s.accepted_answers || [],
    analysis: s.analysis || '',
    score: item.score,
    sort_order: item.sort_order,
  })
}

async function load(preferred) {
  loading.value = true
  try {
    const [paperRes, documentRes] = await Promise.all([getPaperVersion(route.params.id), listTrainingDocuments()])
    Object.assign(paper, paperRes.data)
    Object.assign(paperForm, {
      name: paper.name || '',
      passing_score: paper.passing_score || 0,
      duration_minutes: paper.duration_minutes || 60,
    })
    documents.value = documentRes.data || []
    const item = paper.questions.find(x => x.id === (preferred || selected.value?.id)) || paper.questions[0]
    if (item) selectItem(item)
    else selected.value = null
  } finally {
    loading.value = false
  }
}

async function openAddQuestionsDialog() {
  questionSearch.question_type = ''
  questionSearch.keyword = ''
  selectedQuestionRows.value = []
  addScore.value = selected.value?.score || 5
  addQuestionsVisible.value = true
  await loadQuestionBank()
}

async function loadQuestionBank() {
  questionLoading.value = true
  try {
    const res = await listQuestions({
      page: 1,
      page_size: 100,
      training_only: true,
      workshop_id: paper.workshop_id || undefined,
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

function handleQuestionSelectionChange(selection) {
  selectedQuestionRows.value = selection
}

async function addSelectedQuestions() {
  if (!selectedQuestionRows.value.length) return ElMessage.warning('请选择要添加的题目')
  const maxOrder = paper.questions.reduce((max, item) => Math.max(max, Number(item.sort_order || 0)), 0)
  addingQuestions.value = true
  try {
    await addPaperQuestions(paper.id, {
      questions: selectedQuestionRows.value.map((item, index) => ({
        question_id: item.id,
        score: addScore.value,
        sort_order: maxOrder + index + 1,
        section_name: questionDisplayTypeLabel(item),
      })),
    })
    ElMessage.success('已添加到试卷')
    addQuestionsVisible.value = false
    await load()
  } finally {
    addingQuestions.value = false
  }
}

function addOption() {
  editor.options.push({ key: String.fromCharCode(65 + editor.options.length), text: '' })
}


async function saveQuestion({ silent = false } = {}) {
  if (!selected.value) return
  savingQuestion.value = true
  try {
    await updatePaperQuestion(paper.id, selected.value.id, {
      stem: editor.stem,
      options: editor.options,
      answer: editor.answer,
      accepted_answers: editor.accepted_answers,
      analysis: editor.analysis,
      score: editor.score,
      sort_order: editor.sort_order,
    })
    if (!silent) ElMessage.success('当前题已保存')
    await load(selected.value.id)
  } finally {
    savingQuestion.value = false
  }
}

async function savePaper() {
  if (!paperForm.name.trim()) return ElMessage.warning('请输入试卷名称')
  if (paperForm.passing_score > Number(paper.total_score || 0)) return ElMessage.warning('合格分不能高于试卷总分')
  const payload = {
    name: paperForm.name.trim(),
    passing_score: paperForm.passing_score,
    duration_minutes: paperForm.duration_minutes,
  }
  savingPaper.value = true
  try {
    if (selected.value) await saveQuestion({ silent: true })
    const res = await updatePaperVersion(paper.id, payload)
    Object.assign(paper, res.data)
    Object.assign(paperForm, {
      name: paper.name || '',
      passing_score: paper.passing_score || 0,
      duration_minutes: paper.duration_minutes || 60,
    })
    ElMessage.success('试卷已保存')
  } finally {
    savingPaper.value = false
  }
}

async function remove() {
  await ElMessageBox.confirm('确定从当前草稿删除这道题吗？', '删除题目', { type: 'warning' })
  await deletePaperQuestion(paper.id, selected.value.id)
  ElMessage.success('已删除')
  await load()
}

async function regenerateOne() {
  const overwrite = selected.value.manually_modified
    ? await ElMessageBox.confirm('此题有手工修改，重新生成将覆盖当前内容。', '覆盖确认', { type: 'warning' }).then(() => true)
    : false
  await regeneratePaperQuestion(paper.id, selected.value.id, { preserve_manual_changes: !overwrite })
  ElMessage.success('单题已重新生成')
  await load(selected.value.id)
}

async function regenerateType() {
  const sectionKey = selected.value.section_name || selected.value.snapshot.question_type
  await regeneratePaperType(paper.id, sectionKey, { preserve_manual_changes: true })
  ElMessage.success('该题型已重新生成，手工修改题已跳过')
  await load(selected.value.id)
}

async function regenerateAll() {
  await ElMessageBox.confirm('整卷重新生成将跳过手工修改题，是否继续？', '整卷重生', { type: 'warning' })
  await regeneratePaper(paper.id, { preserve_manual_changes: true })
  ElMessage.success('整卷重新生成完成')
  await load(selected.value.id)
}

async function exportWord() {
  exporting.value = true
  try {
    const blob = await exportPaperVersion(paper.id)
    const url = URL.createObjectURL(blob instanceof Blob ? blob : new Blob([blob]))
    const link = document.createElement('a')
    link.href = url
    link.download = `${paper.name.replace(/[\\/:*?"<>|]/g, '_')}-V${paper.version_number}.docx`
    link.click()
    URL.revokeObjectURL(url)
    ElMessage.success('完整试卷已导出')
  } finally {
    exporting.value = false
  }
}

onMounted(() => load())
</script>

<style scoped>
.editor-page{min-height:100%;height:100%;display:flex;flex-direction:column;background:#fff}
.editor-header{min-height:64px;padding:10px 20px;border-bottom:1px solid #dcdfe6;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-shrink:0}
.editor-header>div{display:flex;align-items:center;gap:10px}
.paper-name{font-size:18px;font-weight:600}
.editor-grid{display:grid;grid-template-columns:260px minmax(420px,1fr) 320px;min-height:0;flex:1}
.question-list,.question-editor,.source-panel{overflow:auto}
.question-list{border-right:1px solid #dcdfe6}
.source-panel{border-left:1px solid #dcdfe6;padding:0 16px}
.question-editor{padding:0 24px 24px}
.panel-title{height:52px;display:flex;align-items:center;justify-content:space-between;font-weight:600;border-bottom:1px solid #ebeef5}
.panel-title span{font-size:13px;color:#909399}
.question-row{width:100%;border:0;border-bottom:1px solid #ebeef5;background:#fff;padding:12px;display:flex;gap:10px;text-align:left;cursor:pointer}
.question-row.active{background:#ecf5ff}
.question-index{width:26px;height:26px;display:grid;place-items:center;border:1px solid #c0c4cc;border-radius:50%;flex:none}
.question-summary{min-width:0;display:flex;flex-direction:column;gap:4px}
.question-summary small{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#606266}
.question-row i{font-size:11px;color:#e6a23c;font-style:normal}
.option-editor{display:flex;gap:8px;margin-bottom:8px;width:100%}
.option-key-input{width:64px}
.score-row{display:flex;gap:28px}
.danger-actions{display:flex;justify-content:space-between;border-top:1px solid #ebeef5;padding-top:16px}
.question-picker-toolbar{display:grid;grid-template-columns:160px 1fr 130px auto;gap:10px;margin-bottom:12px}
.question-option-cell{display:flex;min-width:0;flex-direction:column;gap:6px}
.question-option-cell span{line-height:1.5;word-break:break-word}
.picker-summary{padding-top:10px;color:#606266}
.source-panel dl{display:grid;grid-template-columns:80px 1fr;gap:12px 8px;margin:18px 0}
.source-panel dt{color:#909399}
.source-panel dd{margin:0;word-break:break-word}
.quote{border-left:3px solid #409eff;background:#f5f7fa;padding:12px;margin-bottom:16px}
.quote span{font-weight:600}
.quote p{line-height:1.7;margin:8px 0 0;color:#606266}
.question-editor :deep(.el-select){width:100%}
@media(max-width:1100px){
  .editor-page{height:auto;min-height:100%}
  .editor-header{align-items:flex-start;flex-direction:column}
  .header-actions{max-width:100%;flex-wrap:wrap}
  .editor-grid{grid-template-columns:190px minmax(360px,1fr);height:auto}
  .source-panel{grid-column:1/-1;border-left:0;border-top:1px solid #dcdfe6}
  .question-list,.question-editor{max-height:none}
  .question-editor{padding:0 14px 20px}
}
@media(max-width:700px){
  .editor-header{padding:10px 12px}
  .editor-header>div:first-child{max-width:100%;flex-wrap:wrap}
  .paper-name{max-width:230px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .header-actions{display:grid!important;grid-template-columns:1fr 1fr;width:100%}
  .header-actions .el-button{margin:0}
  .editor-grid{display:block}
  .question-list{max-height:220px;border-right:0}
  .score-row{display:block}
  .option-editor{align-items:flex-start}
  .danger-actions{gap:8px;flex-wrap:wrap}
  .danger-actions .el-button{flex:1;margin:0}
  .question-picker-toolbar{grid-template-columns:1fr}
}
</style>
