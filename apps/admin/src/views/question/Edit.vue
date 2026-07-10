<template>
  <div class="page-container question-edit-page" v-loading="loading">
    <header class="page-toolbar">
      <div class="title-wrap"><el-button :icon="ArrowLeft" circle title="返回题库" @click="$router.push('/question')" /><div><h2>{{ isEdit ? '编辑题目' : '手工新增题目' }}</h2><p>生产培训客观题</p></div></div>
      <el-button type="primary" :icon="Check" :loading="saving" @click="handleSave">保存题目</el-button>
    </header>

    <section v-if="isEdit && form.source_document_id" class="source-band">
      <div><span>来源资料</span><strong>{{ documentName(form.source_document_id) }}</strong></div>
      <div><span>资料页码</span><strong>{{ form.source_page ? `第 ${form.source_page} 页` : '未标注' }}</strong></div>
      <div class="source-quote"><span>原文依据</span><p>{{ form.source_quote || '未保存原文片段' }}</p></div>
    </section>

    <section v-if="isEdit && sourceTraces.length" class="trace-band">
      <h3>来源证据</h3>
      <el-descriptions v-for="trace in sourceTraces" :key="trace.id" :column="2" border size="small" class="trace-item">
        <el-descriptions-item label="来源类型">{{ trace.source_kind }}</el-descriptions-item>
        <el-descriptions-item label="来源资料">{{ trace.source_document_id || '-' }}</el-descriptions-item>
        <el-descriptions-item label="PDF 页码">{{ trace.source_page ? `第 ${trace.source_page} 页` : '-' }}</el-descriptions-item>
        <el-descriptions-item label="知识块 ID">{{ trace.knowledge_block_id || '-' }}</el-descriptions-item>
        <el-descriptions-item label="检验对象">{{ trace.evidence_snapshot?.inspection_object || '-' }}</el-descriptions-item>
        <el-descriptions-item label="检验动作">{{ trace.evidence_snapshot?.inspection_action || '-' }}</el-descriptions-item>
        <el-descriptions-item label="标准要求" :span="2">{{ trace.evidence_snapshot?.standard || '-' }}</el-descriptions-item>
        <el-descriptions-item label="质量状态">{{ trace.evidence_snapshot?.quality_status || '-' }}</el-descriptions-item>
        <el-descriptions-item label="视觉块 ID">{{ (trace.visual_block_ids || []).join(', ') || '-' }}</el-descriptions-item>
        <el-descriptions-item label="bbox" :span="2">{{ bboxText(trace) }}</el-descriptions-item>
        <el-descriptions-item label="原文片段" :span="2">{{ trace.source_text || '-' }}</el-descriptions-item>
      </el-descriptions>
    </section>

    <section class="editor-band">
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
        <div class="form-grid">
          <el-form-item label="所属车间" prop="workshop_id"><el-select v-model="form.workshop_id" :disabled="isEdit"><el-option v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
          <el-form-item label="题型" prop="question_type"><el-select v-model="form.question_type" :disabled="isEdit" @change="onTypeChange"><el-option v-for="item in typeOptions" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item>
          <el-form-item label="难度"><el-select v-model="form.difficulty"><el-option label="简单" :value="0.2" /><el-option label="中等" :value="0.5" /><el-option label="困难" :value="0.8" /></el-select></el-form-item>
          <el-form-item label="分值"><el-input-number v-model="form.score" :min="0.5" :max="100" :step="0.5" /></el-form-item>
        </div>

        <QuestionImagePreview v-if="isEdit" :question="questionPayload" />
        <el-form-item label="题干" prop="stem"><el-input v-model="form.stem" type="textarea" :rows="4" placeholder="请输入与生产培训内容相关的题干" /></el-form-item>

        <el-form-item v-if="usesOptions" :label="form.question_type === 'ordering' ? '排序步骤' : '选项'">
          <div class="option-list">
            <div v-for="(option, index) in options" :key="index" class="option-row"><el-input v-model="option.key" class="option-key" /><el-input v-model="option.text" placeholder="请输入内容" /><el-button :icon="Delete" circle text type="danger" title="删除" @click="removeOption(index)" /></div>
            <el-button :icon="Plus" @click="addOption">添加{{ form.question_type === 'ordering' ? '步骤' : '选项' }}</el-button>
          </div>
        </el-form-item>

        <el-form-item v-if="isSingleChoice" label="正确选项"><el-select v-model="singleAnswer"><el-option v-for="option in options" :key="option.key" :label="optionLabel(option)" :value="option.key" /></el-select></el-form-item>
        <el-form-item v-else-if="form.question_type === 'multiple_choice'" label="正确选项"><el-select v-model="multipleAnswers" multiple><el-option v-for="option in options" :key="option.key" :label="optionLabel(option)" :value="option.key" /></el-select></el-form-item>
        <el-form-item v-else-if="form.question_type === 'ordering'" label="正确顺序"><el-select v-model="orderingAnswers" multiple><el-option v-for="option in options" :key="option.key" :label="optionLabel(option)" :value="option.key" /></el-select></el-form-item>
        <el-form-item v-else-if="form.question_type === 'true_false'" label="正确答案"><el-radio-group v-model="trueFalseValue"><el-radio-button :value="true">正确</el-radio-button><el-radio-button :value="false">错误</el-radio-button></el-radio-group></el-form-item>
        <template v-else-if="form.question_type === 'fill_blank'">
          <el-form-item label="标准填空答案"><el-select v-model="blankAnswers" multiple filterable allow-create default-first-option /></el-form-item>
          <el-form-item label="其他可接受答案"><el-select v-model="acceptedAnswers" multiple filterable allow-create default-first-option /></el-form-item>
        </template>

        <el-form-item label="答案解析"><el-input v-model="form.analysis" type="textarea" :rows="4" placeholder="请输入答案依据和解释" /></el-form-item>
        <el-form-item label="标签"><el-select v-model="form.tags" multiple filterable allow-create default-first-option /></el-form-item>
      </el-form>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Check, Delete, Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { createQuestion, getQuestion, getQuestionSourceTraces, listTrainingDocuments, listWorkshops, updateQuestion } from '@/api'
import QuestionImagePreview from '@/components/QuestionImagePreview.vue'

const route = useRoute(), router = useRouter(), formRef = ref()
const loading = ref(false), saving = ref(false), workshops = ref([]), documents = ref([]), sourceTraces = ref([]), questionPayload = ref({})
const isEdit = computed(() => Boolean(route.params.id))
const typeOptions = [
  { label: '单项选择题', value: 'single_choice' }, { label: '多项选择题', value: 'multiple_choice' },
  { label: '判断题', value: 'true_false' }, { label: '填空题', value: 'fill_blank' },
  { label: '排序题', value: 'ordering' }, { label: '情境选择题', value: 'scenario_choice' },
]
const form = reactive({ workshop_id: '', question_type: 'single_choice', stem: '', analysis: '', difficulty: 0.5, score: 2, tags: [], source_document_id: null, source_page: null, source_quote: null })
const options = ref(defaultOptions()), singleAnswer = ref('A'), multipleAnswers = ref([]), orderingAnswers = ref([]), trueFalseValue = ref(true), blankAnswers = ref([]), acceptedAnswers = ref([])
const usesOptions = computed(() => ['single_choice', 'multiple_choice', 'scenario_choice', 'ordering'].includes(form.question_type))
const isSingleChoice = computed(() => ['single_choice', 'scenario_choice'].includes(form.question_type))
const rules = { workshop_id: [{ required: true, message: '请选择所属车间', trigger: 'change' }], question_type: [{ required: true, message: '请选择题型', trigger: 'change' }], stem: [{ required: true, message: '请输入题干', trigger: 'blur' }] }
const documentName = id => documents.value.find(item => item.id === id)?.title || '资料已归档'
const optionLabel = option => new RegExp(`^${option.key}[.、．]\\s*`, 'i').test(option.text || '') ? option.text : `${option.key}. ${option.text || ''}`
const normalizeDifficulty = value => Number(value) < 0.35 ? 0.2 : Number(value) < 0.75 ? 0.5 : 0.8
const bboxText = trace => Array.isArray(trace.source_locator?.bbox) && trace.source_locator.bbox.length ? trace.source_locator.bbox.join(', ') : '-'

function defaultOptions() { return ['A', 'B', 'C', 'D'].map(key => ({ key, text: '' })) }
function addOption() { options.value.push({ key: String.fromCharCode(65 + options.value.length), text: '' }) }
function removeOption(index) { options.value.splice(index, 1) }
function onTypeChange() { options.value = defaultOptions(); singleAnswer.value = 'A'; multipleAnswers.value = []; orderingAnswers.value = []; trueFalseValue.value = true; blankAnswers.value = []; acceptedAnswers.value = [] }
function buildAnswer() {
  if (isSingleChoice.value) return { selected_keys: singleAnswer.value ? [singleAnswer.value] : [] }
  if (form.question_type === 'multiple_choice') return { selected_keys: multipleAnswers.value }
  if (form.question_type === 'true_false') return { value: trueFalseValue.value }
  if (form.question_type === 'fill_blank') return { blanks: blankAnswers.value }
  if (form.question_type === 'ordering') return { order: orderingAnswers.value }
  return {}
}
function validateAnswer() {
  const answer = buildAnswer()
  if (isSingleChoice.value && !answer.selected_keys.length) return '请选择正确选项'
  if (form.question_type === 'multiple_choice' && answer.selected_keys.length < 2) return '多项选择题至少选择两个正确答案'
  if (form.question_type === 'fill_blank' && !answer.blanks.some(item => item.trim())) return '请输入标准填空答案'
  if (form.question_type === 'ordering' && answer.order.length !== options.value.length) return '请设置完整的正确顺序'
  return ''
}
async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async valid => {
    if (!valid) return
    const answerError = validateAnswer(); if (answerError) return ElMessage.warning(answerError)
    saving.value = true
    try {
      const payload = { workshop_id: form.workshop_id, question_type: form.question_type, stem: form.stem, options: usesOptions.value ? options.value : [], answer: JSON.stringify(buildAnswer()), accepted_answers: acceptedAnswers.value, analysis: form.analysis, difficulty: form.difficulty, score: form.score, tags: form.tags, knowledge_point_ids: [] }
      if (isEdit.value) { await updateQuestion(route.params.id, payload); ElMessage.success('题目已更新') } else { await createQuestion(payload); ElMessage.success('题目已创建') }
      router.push('/question')
    } finally { saving.value = false }
  })
}
function applyAnswer(question) {
  let answer = {}; try { answer = JSON.parse(question.answer || '{}') } catch { answer = {} }
  if (isSingleChoice.value) singleAnswer.value = answer.selected_keys?.[0] || ''
  if (form.question_type === 'multiple_choice') multipleAnswers.value = answer.selected_keys || []
  if (form.question_type === 'true_false') trueFalseValue.value = typeof answer.value === 'boolean' ? answer.value : true
  if (form.question_type === 'fill_blank') blankAnswers.value = answer.blanks || []
  if (form.question_type === 'ordering') orderingAnswers.value = answer.order || []
  acceptedAnswers.value = question.accepted_answers || []
}
onMounted(async () => {
  loading.value = true
  try {
    const [workshopRes, documentRes] = await Promise.all([listWorkshops(), listTrainingDocuments()]); workshops.value = workshopRes.data || []; documents.value = documentRes.data || []; form.workshop_id = workshops.value[0]?.id || ''
    if (isEdit.value) { const question = (await getQuestion(route.params.id)).data; questionPayload.value = question || {}; Object.assign(form, { workshop_id: question.workshop_id, question_type: question.question_type, stem: question.stem, analysis: question.analysis || '', difficulty: normalizeDifficulty(question.difficulty), score: question.score, tags: question.tags || [], source_document_id: question.source_document_id, source_page: question.source_page, source_quote: question.source_quote }); options.value = question.options?.length ? question.options : defaultOptions(); applyAnswer(question); sourceTraces.value = (await getQuestionSourceTraces(route.params.id)).data.traces || [] }
  } finally { loading.value = false }
})
</script>

<style scoped>
.page-toolbar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:16px}.title-wrap{display:flex;align-items:center;gap:12px}.page-toolbar h2{margin:0;font-size:22px}.page-toolbar p{margin:4px 0 0;color:#606266}.source-band{display:grid;grid-template-columns:1fr 140px 2fr;gap:20px;margin-bottom:16px;padding:16px;border:1px solid #dcdfe6;background:#fff}.source-band div{display:flex;flex-direction:column;gap:6px}.source-band span{font-size:13px;color:#909399}.source-band p{margin:0;line-height:1.6;color:#606266}.trace-band{max-width:980px;margin-bottom:16px;padding:16px;border:1px solid #dcdfe6;background:#fff}.trace-band h3{margin:0 0 12px;font-size:16px}.trace-item{margin-bottom:12px}.editor-band{max-width:980px;padding:20px;border:1px solid #dcdfe6;background:#fff}.form-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:0 16px}.editor-band :deep(.el-select){width:100%}.option-list{width:100%}.option-row{display:grid;grid-template-columns:64px 1fr 34px;gap:8px;margin-bottom:8px}.option-key{width:64px}
@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column}.page-toolbar>.el-button{width:100%;margin:0}.source-band{grid-template-columns:1fr}.editor-band{padding:14px}.form-grid{grid-template-columns:1fr 1fr;gap:0 10px}.option-row{grid-template-columns:52px minmax(0,1fr) 34px}.option-key{width:52px}}
</style>
