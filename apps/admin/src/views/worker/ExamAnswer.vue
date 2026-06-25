<template>
  <div v-loading="loading" class="answer-page">
    <header>
      <el-button :icon="ArrowLeft" circle title="返回考试列表" @click="$router.push('/worker/exams')" />
      <div>
        <strong>在线答题</strong>
        <span>第 {{ currentIndex + 1 }} / {{ questions.length }} 题</span>
      </div>
      <time :class="{urgent: remainingSeconds < 300}">{{ remainingText }}</time>
    </header>

    <div v-if="current" class="answer-grid">
      <nav>
        <button
          v-for="(item,index) in questions"
          :key="item.paper_question_id"
          :class="{active:index===currentIndex,done:isAnswered(index)}"
          @click="currentIndex=index"
        >
          {{ index + 1 }}
        </button>
      </nav>

      <section class="question-panel">
        <div class="question-meta">
          <el-tag effect="plain">{{ typeLabel(current.question.question_type) }}</el-tag>
          <span>{{ current.score }} 分</span>
        </div>
        <h1>{{ current.question.stem }}</h1>
        <img v-if="questionImageUrl" class="question-image" :src="questionImageUrl" alt="题目原图" @click="previewImage" />

        <div v-if="choiceType" class="options">
          <button
            v-for="option in current.question.options"
            :key="option.key"
            :class="{selected:selectedKeys.includes(option.key)}"
            @click="selectOption(option.key)"
          >
            <b>{{ option.key }}</b><span>{{ option.text }}</span>
          </button>
        </div>
        <div v-else-if="current.question.question_type === 'true_false'" class="options boolean">
          <button :class="{selected:answer.value===true}" @click="setAnswer({value:true})">正确</button>
          <button :class="{selected:answer.value===false}" @click="setAnswer({value:false})">错误</button>
        </div>
        <el-input
          v-else-if="current.question.question_type === 'fill_blank'"
          :model-value="answer.blanks?.[0] || ''"
          type="textarea"
          :rows="4"
          placeholder="请输入答案"
          @input="setAnswer({blanks:[$event]})"
        />
        <div v-else-if="current.question.question_type === 'ordering'" class="options">
          <p>请按正确顺序依次点击，重复点击可取消。</p>
          <button
            v-for="option in current.question.options"
            :key="option.key"
            :class="{selected:answer.order?.includes(option.key)}"
            @click="selectOrder(option.key)"
          >
            <b>{{ orderIndex(option.key) }}</b><span>{{ option.text }}</span>
          </button>
        </div>

        <footer>
          <el-button :disabled="currentIndex === 0" @click="currentIndex--">上一题</el-button>
          <el-button v-if="currentIndex < questions.length - 1" type="primary" @click="currentIndex++">下一题</el-button>
          <el-button v-else type="danger" @click="confirmSubmit">提交试卷</el-button>
        </footer>
      </section>
    </div>

    <el-empty v-else-if="!loading" description="考试没有可作答题目" />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowLeft } from '@element-plus/icons-vue'
import { ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import { saveWorkerAnswers, startWorkerExam, submitWorkerExam } from '@/api'
import { questionTypeLabel } from '@/utils/display'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const attemptId = ref('')
const questions = ref([])
const answers = ref({})
const currentIndex = ref(0)
const remainingSeconds = ref(0)
const clientSeq = ref(0)
let timer = null
let saveTimer = null
let submitting = false

const current = computed(() => questions.value[currentIndex.value])
const answer = computed(() => answers.value[currentIndex.value] || {})
const choiceType = computed(() => ['single_choice', 'multiple_choice', 'scenario_choice'].includes(current.value?.question.question_type))
const questionImageUrl = computed(() => current.value?.question.source_image_url || current.value?.question.source_context_image_url || '')
const selectedKeys = computed(() => answer.value.selected_keys || [])
const remainingText = computed(() => `${Math.floor(remainingSeconds.value / 60)}:${String(remainingSeconds.value % 60).padStart(2, '0')}`)
const typeLabel = questionTypeLabel

function isAnswered(index) {
  const value = answers.value[index]
  return Boolean(value && Object.values(value).some(item => Array.isArray(item) ? item.length : item !== '' && item !== null && item !== undefined))
}

function setAnswer(value) {
  answers.value = { ...answers.value, [currentIndex.value]: value }
  queueSave()
}

function selectOption(key) {
  const type = current.value.question.question_type
  const keys = selectedKeys.value
  setAnswer({ selected_keys: type === 'multiple_choice' ? (keys.includes(key) ? keys.filter(x => x !== key) : [...keys, key]) : [key] })
}

function selectOrder(key) {
  const order = answer.value.order || []
  setAnswer({ order: order.includes(key) ? order.filter(x => x !== key) : [...order, key] })
}

function orderIndex(key) {
  const index = (answer.value.order || []).indexOf(key)
  return index < 0 ? '' : index + 1
}

function previewImage() {
  if (questionImageUrl.value) window.open(questionImageUrl.value, '_blank', 'noopener,noreferrer')
}

function queueSave() {
  clientSeq.value += 1
  clearTimeout(saveTimer)
  saveTimer = setTimeout(() => saveCurrent(), 500)
}

async function saveCurrent() {
  const item = current.value
  const value = answer.value
  if (!item || !Object.keys(value).length) return
  await saveWorkerAnswers(attemptId.value, { answers: [{ paper_question_id: item.paper_question_id, answer: value, client_seq: clientSeq.value }] })
}

async function saveAll() {
  const payload = questions.value.map((item, index) => ({ paper_question_id: item.paper_question_id, answer: answers.value[index] || {}, client_seq: clientSeq.value }))
  if (payload.length) await saveWorkerAnswers(attemptId.value, { answers: payload })
}

function startTimer() {
  timer = setInterval(() => {
    remainingSeconds.value -= 1
    if (remainingSeconds.value <= 0) {
      clearInterval(timer)
      submit(true)
    }
  }, 1000)
}

async function confirmSubmit() {
  const unanswered = questions.value.filter((_, index) => !isAnswered(index)).length
  await ElMessageBox.confirm(
    unanswered ? `还有 ${unanswered} 题未作答，确定提交吗？` : '提交后不能修改答案，确定提交吗？',
    '提交试卷',
    { type: 'warning' },
  )
  submit(false)
}

async function submit(timeout) {
  if (submitting) return
  submitting = true
  loading.value = true
  clearInterval(timer)
  try {
    await saveAll()
    await submitWorkerExam(attemptId.value, { idempotency_key: `web-${attemptId.value}` })
    router.replace(`/worker/results/${attemptId.value}`)
  } catch (e) {
    submitting = false
    if (!timeout) startTimer()
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  loading.value = true
  try {
    const detail = (await startWorkerExam(route.params.id)).data
    const restored = {}
    detail.questions.forEach((item, index) => { restored[index] = detail.saved_answers[item.paper_question_id] || {} })
    attemptId.value = detail.attempt_id
    questions.value = detail.questions
    answers.value = restored
    remainingSeconds.value = Math.max(0, Math.floor((new Date(detail.deadline).getTime() - Date.now()) / 1000))
    startTimer()
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => {
  clearInterval(timer)
  clearTimeout(saveTimer)
})
</script>

<style scoped>
.answer-page{min-height:600px;background:#fff;border:1px solid #dfe3e8}
.answer-page>header{height:66px;padding:0 18px;display:grid;grid-template-columns:44px 1fr auto;align-items:center;gap:12px;border-bottom:1px solid #e4e7eb}
.answer-page header strong,.answer-page header span{display:block}
.answer-page header span{margin-top:3px;font-size:12px;color:#667085}
.answer-page time{font-size:22px;font-weight:700;font-variant-numeric:tabular-nums}
.answer-page time.urgent{color:#c4322b}
.answer-grid{display:grid;grid-template-columns:210px 1fr;min-height:530px}
.answer-grid nav{padding:18px;display:grid;grid-template-columns:repeat(5,32px);align-content:start;gap:8px;border-right:1px solid #e4e7eb}
.answer-grid nav button{width:32px;height:32px;border:1px solid #cfd5dc;background:#fff;cursor:pointer}
.answer-grid nav button.done{border-color:#69a679;background:#eef8f0}
.answer-grid nav button.active{border-color:#3378be;background:#3378be;color:#fff}
.question-panel{max-width:760px;width:100%;padding:34px 40px;margin:0 auto}
.question-meta{display:flex;justify-content:space-between;align-items:center;color:#667085}
.question-panel h1{margin:22px 0 28px;font-size:21px;line-height:1.65}
.question-image{display:block;max-width:100%;max-height:420px;margin:0 0 24px;object-fit:contain;border:1px solid #dfe3e8;background:#f7f9fb;cursor:pointer}
.options{display:flex;flex-direction:column;gap:10px}
.options>p{color:#667085}
.options button{min-height:50px;padding:10px 14px;display:flex;align-items:center;gap:12px;border:1px solid #d5dae0;background:#fff;text-align:left;cursor:pointer}
.options button b{width:27px;height:27px;display:grid;place-items:center;border:1px solid #aeb6c0;border-radius:50%;flex:none}
.options button.selected{border-color:#3378be;background:#eef6ff}
.boolean{display:grid;grid-template-columns:1fr 1fr}
.boolean button{justify-content:center}
.question-panel footer{margin-top:36px;display:flex;justify-content:flex-end;gap:10px}
@media(max-width:760px){
  .answer-page{min-height:calc(100vh - 80px)}
  .answer-page>header{height:58px;padding:0 10px}
  .answer-page time{font-size:18px}
  .answer-grid{display:block}
  .answer-grid nav{padding:10px;display:flex;overflow-x:auto;border-right:0;border-bottom:1px solid #e4e7eb}
  .answer-grid nav button{flex:none}
  .question-panel{padding:20px 14px}
  .question-panel h1{margin:16px 0 20px;font-size:18px}
  .question-image{width:100%;max-height:58vh}
  .question-panel footer{position:sticky;bottom:0;padding:12px 0;margin-top:24px;background:#fff}
  .question-panel footer .el-button{flex:1;margin:0}
}
</style>
