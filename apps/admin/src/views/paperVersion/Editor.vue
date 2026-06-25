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
        <el-button v-if="editable" type="primary" :icon="Check" :disabled="!selected" :loading="saving" @click="save">
          保存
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
            <strong>{{ typeLabel(item.section_name || item.snapshot.question_type) }}</strong>
            <small>{{ item.snapshot.stem }}</small>
          </span>
          <i v-if="item.manually_modified">已改</i>
        </button>
      </aside>

      <section class="question-editor">
        <div class="panel-title">题目编辑 <span>{{ selected.score }} 分</span></div>
        <el-form label-position="top" :disabled="!editable">
          <div v-if="sourceImageUrl" class="inline-image">
            <span>题目原图</span>
            <img :src="sourceImageUrl" alt="题目原图" @click="openImage(sourceImageUrl)" />
          </div>
          <el-form-item label="题干">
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
        <div class="panel-title">来源与答案设置</div>
        <div v-if="sourceImageUrl" class="source-image-box">
          <span>题目原图</span>
          <img :src="sourceImageUrl" alt="题目原图" @click="openImage(sourceImageUrl)" />
        </div>
        <div v-if="sourceContextImageUrl && sourceContextImageUrl !== sourceImageUrl" class="source-image-box">
          <span>上下文图</span>
          <img :src="sourceContextImageUrl" alt="上下文图" @click="openImage(sourceContextImageUrl)" />
        </div>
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
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ArrowLeft, Check, Delete, Download, Plus, Refresh, RefreshRight } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'
import {
  deletePaperQuestion,
  exportPaperVersion,
  getPaperVersion,
  listTrainingDocuments,
  regeneratePaper,
  regeneratePaperQuestion,
  regeneratePaperType,
  updatePaperQuestion,
} from '@/api'
import { displayLabel, questionTypeLabel } from '@/utils/display'

const route = useRoute()
const userStore = useUserStore()
const paper = reactive({ name: '', status: '', questions: [] })
const documents = ref([])
const selected = ref(null)
const loading = ref(false)
const saving = ref(false)
const exporting = ref(false)
const editor = reactive({ stem: '', options: [], answer: {}, accepted_answers: [], analysis: '', score: 1, sort_order: 0 })
const editable = computed(() => paper.status === 'DRAFT' && userStore.hasPermission('paper.create'))
const typeLabel = questionTypeLabel
const singleAnswer = computed({
  get: () => editor.answer.selected_keys?.[0] || '',
  set: value => { editor.answer.selected_keys = value ? [value] : [] },
})
const multiAnswer = computed({
  get: () => editor.answer.selected_keys || [],
  set: value => { editor.answer.selected_keys = value },
})
const sourceImageUrl = computed(() => selected.value?.snapshot.source_image_url || '')
const sourceContextImageUrl = computed(() => selected.value?.snapshot.source_context_image_url || '')
const generationLabel = computed(() => {
  if (selected.value?.snapshot.source_image_asset_id) return '图片题生成'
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
    documents.value = documentRes.data || []
    const item = paper.questions.find(x => x.id === (preferred || selected.value?.id)) || paper.questions[0]
    if (item) selectItem(item)
    else selected.value = null
  } finally {
    loading.value = false
  }
}

function addOption() {
  editor.options.push({ key: String.fromCharCode(65 + editor.options.length), text: '' })
}

function openImage(url) {
  if (url) window.open(url, '_blank', 'noopener,noreferrer')
}

async function save() {
  saving.value = true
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
    ElMessage.success('题目已保存')
    await load(selected.value.id)
  } finally {
    saving.value = false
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
.editor-page{height:calc(100vh - 100px);background:#fff}
.editor-header{min-height:60px;padding:10px 16px;border-bottom:1px solid #dcdfe6;display:flex;align-items:center;justify-content:space-between;gap:12px}
.editor-header>div{display:flex;align-items:center;gap:10px}
.paper-name{font-size:18px;font-weight:600}
.editor-grid{display:grid;grid-template-columns:260px minmax(420px,1fr) 320px;height:calc(100% - 60px)}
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
.inline-image,.source-image-box{margin:14px 0;padding:10px;border:1px solid #e4e7eb;background:#f7f9fb}
.inline-image span,.source-image-box span{display:block;margin-bottom:8px;color:#606266;font-size:13px}
.inline-image img,.source-image-box img{display:block;max-width:100%;max-height:360px;object-fit:contain;cursor:pointer;background:#fff}
.source-image-box img{max-height:220px}
.option-editor{display:flex;gap:8px;margin-bottom:8px;width:100%}
.option-key-input{width:64px}
.score-row{display:flex;gap:28px}
.danger-actions{display:flex;justify-content:space-between;border-top:1px solid #ebeef5;padding-top:16px}
.source-panel dl{display:grid;grid-template-columns:80px 1fr;gap:12px 8px;margin:18px 0}
.source-panel dt{color:#909399}
.source-panel dd{margin:0;word-break:break-word}
.quote{border-left:3px solid #409eff;background:#f5f7fa;padding:12px;margin-bottom:16px}
.quote span{font-weight:600}
.quote p{line-height:1.7;margin:8px 0 0;color:#606266}
.question-editor :deep(.el-select){width:100%}
@media(max-width:1100px){
  .editor-page{height:auto}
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
}
</style>
