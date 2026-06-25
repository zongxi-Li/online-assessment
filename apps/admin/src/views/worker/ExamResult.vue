<template>
  <div v-loading="loading" class="result-page">
    <template v-if="result?.result_visible">
      <section class="summary">
        <span>考试成绩</span>
        <strong>{{ result.score }}<small>/ {{ result.max_score }}</small></strong>
        <el-tag :type="result.is_passed ? 'success' : 'danger'" size="large">
          {{ result.is_passed ? '合格' : '不合格' }}
        </el-tag>
      </section>

      <section class="metrics">
        <div><strong>{{ result.correct_count }}</strong><span>答对</span></div>
        <div><strong>{{ result.wrong_count }}</strong><span>答错</span></div>
        <div><strong>{{ result.unanswered_count }}</strong><span>未答</span></div>
        <div><strong>{{ result.accuracy }}%</strong><span>正确率</span></div>
      </section>

      <section v-if="result.questions?.length" class="analysis">
        <h2>答题解析</h2>
        <article v-for="(item,index) in result.questions" :key="item.paper_question_id">
          <header>
            <strong>第 {{ index + 1 }} 题</strong>
            <span :class="item.is_correct ? 'correct' : 'wrong'">{{ item.score }} / {{ item.max_score }} 分</span>
          </header>
          <p v-if="item.question?.stem" class="stem">{{ item.question.stem }}</p>
          <img v-if="questionImage(item)" class="result-image" :src="questionImage(item)" alt="题目原图" @click="openImage(questionImage(item))" />
          <p>你的答案：{{ answerText(item.student_answer) }}</p>
          <p>标准答案：{{ answerText(item.correct_answer) }}</p>
          <blockquote v-if="item.analysis">{{ item.analysis }}</blockquote>
        </article>
      </section>
    </template>

    <el-result v-else-if="result" icon="success" title="试卷已提交" sub-title="成绩将在考试结束后公布" />
    <div class="back"><el-button type="primary" @click="$router.push('/worker/exams')">返回考试列表</el-button></div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getWorkerExamResult } from '@/api'

const route = useRoute()
const loading = ref(false)
const result = ref(null)

function answerText(answer) {
  if (!answer) return '未作答'
  if (Array.isArray(answer.selected_keys)) return answer.selected_keys.join('、') || '未作答'
  if (typeof answer.value === 'boolean') return answer.value ? '正确' : '错误'
  if (Array.isArray(answer.blanks)) return answer.blanks.join('；') || '未作答'
  if (Array.isArray(answer.order)) return answer.order.join(' -> ') || '未作答'
  return answer.reference || '未作答'
}

function questionImage(item) {
  return item.question?.source_image_url || item.question?.source_context_image_url || ''
}

function openImage(url) {
  if (url) window.open(url, '_blank', 'noopener,noreferrer')
}

onMounted(async () => {
  loading.value = true
  try {
    result.value = (await getWorkerExamResult(route.params.attemptId)).data
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.result-page{max-width:860px;min-height:500px;margin:auto;padding:26px;background:#fff;border:1px solid #dfe3e8}
.summary{text-align:center}
.summary>span{display:block;color:#667085}
.summary>strong{display:block;margin:12px;font-size:54px}
.summary small{font-size:18px;color:#667085}
.metrics{margin:28px 0;display:grid;grid-template-columns:repeat(4,1fr);border:1px solid #e1e5ea}
.metrics div{padding:18px;text-align:center;border-right:1px solid #e1e5ea}
.metrics div:last-child{border:0}
.metrics strong,.metrics span{display:block}
.metrics strong{font-size:23px}
.metrics span{margin-top:5px;color:#667085}
.analysis h2{font-size:19px}
.analysis article{padding:18px 0;border-top:1px solid #e4e7eb}
.analysis article header{display:flex;justify-content:space-between}
.analysis article p{margin:10px 0;color:#4b5563}
.stem{font-weight:600;color:#1f2937!important;line-height:1.6}
.result-image{display:block;max-width:100%;max-height:360px;margin:12px 0;object-fit:contain;border:1px solid #dfe3e8;background:#f7f9fb;cursor:pointer}
.correct{color:#2f7d45}
.wrong{color:#b42318}
.analysis blockquote{margin:12px 0 0;padding:12px;border-left:3px solid #3378be;background:#f5f7fa;color:#4b5563}
.back{text-align:center;margin-top:24px}
@media(max-width:700px){
  .result-page{padding:16px 12px}
  .summary>strong{font-size:42px}
  .metrics{grid-template-columns:1fr 1fr}
  .metrics div{border-bottom:1px solid #e1e5ea}
  .metrics div:nth-child(2){border-right:0}
  .result-image{max-height:58vh}
}
</style>
