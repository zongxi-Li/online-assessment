<template>
  <div class="exam-list-page">
    <header><div><h1>我的考试</h1><p>{{ userStore.userInfo?.display_name }}，请按时完成培训考试</p></div><el-button :icon="Refresh" circle title="刷新" :loading="loading" @click="load" /></header>
    <el-segmented v-model="active" :options="tabs" />
    <section v-loading="loading" class="exam-list">
      <article v-for="item in visibleExams" :key="item.id" class="exam-row">
        <div class="exam-state"><span :class="stateClass(item)">{{ stateLabel(item) }}</span></div>
        <div class="exam-main"><h2>{{ item.name }}</h2><p>{{ timeText(item) }}</p><small>考试时长 {{ item.duration_minutes }} 分钟 · 最多 {{ item.max_attempts }} 次</small></div>
        <div v-if="item.result" class="score"><strong>{{ item.result.score }}</strong><span>{{ item.result.is_passed ? '合格' : '不合格' }}</span></div>
        <el-button type="primary" @click="open(item)">{{ item.result ? '查看结果' : item.participant_status === 'ANSWERING' ? '继续答题' : '开始考试' }}</el-button>
      </article>
      <el-empty v-if="!loading && !visibleExams.length" description="当前没有考试任务" />
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { listWorkerExams } from '@/api'
import { useUserStore } from '@/stores/user'
import { formatDateTime } from '@/utils/display'

const router=useRouter(),userStore=useUserStore(),loading=ref(false),exams=ref([]),active=ref('pending')
const tabs=[{label:'待考试',value:'pending'},{label:'进行中',value:'answering'},{label:'已完成',value:'completed'}]
const visibleExams=computed(()=>exams.value.filter(item=>active.value==='completed'?['PASSED','FAILED','GRADED','SUBMITTED'].includes(item.participant_status):active.value==='answering'?item.participant_status==='ANSWERING':item.participant_status==='NOT_STARTED'))
const stateLabel=item=>item.result?(item.result.is_passed?'合格':'不合格'):item.participant_status==='ANSWERING'?'作答中':item.status==='NOT_STARTED'?'未开始':'待考试'
const stateClass=item=>item.result?(item.result.is_passed?'passed':'failed'):item.participant_status==='ANSWERING'?'answering':'pending'
const timeText=item=>item.start_time?`${formatDateTime(item.start_time)} 开始${item.end_time?`，${formatDateTime(item.end_time)} 截止`:''}`:'发布后即可开始'
function open(item){router.push(item.result?.attempt_id?`/worker/results/${item.result.attempt_id}`:`/worker/exams/${item.id}`)}
async function load(){loading.value=true;try{exams.value=(await listWorkerExams()).data||[]}finally{loading.value=false}}
onMounted(load)
</script>

<style scoped>
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}h1{margin:0;font-size:25px}header p{margin:6px 0 0;color:#667085}.exam-list{margin-top:16px;border:1px solid #dfe3e8;background:#fff}.exam-row{min-height:112px;padding:18px;display:grid;grid-template-columns:80px minmax(260px,1fr) 90px 110px;align-items:center;gap:18px;border-bottom:1px solid #e7eaee}.exam-row:last-child{border-bottom:0}.exam-state span{display:inline-block;padding:4px 8px;border-radius:4px;font-size:12px}.pending{background:#eef5ff;color:#2563a8}.answering{background:#fff5df;color:#9a6500}.passed{background:#eaf7ed;color:#27753c}.failed{background:#fff0f0;color:#b42318}.exam-main h2{margin:0 0 8px;font-size:17px}.exam-main p,.exam-main small{display:block;margin:0;color:#667085;line-height:1.6}.score{text-align:center}.score strong,.score span{display:block}.score strong{font-size:25px}.score span{font-size:12px;color:#667085}@media(max-width:700px){h1{font-size:21px}.exam-list-page :deep(.el-segmented){width:100%}.exam-list-page :deep(.el-segmented__group){width:100%}.exam-list-page :deep(.el-segmented__item){flex:1}.exam-row{grid-template-columns:1fr auto;gap:10px;padding:14px}.exam-state{grid-column:1}.exam-main{grid-column:1/-1}.score{grid-column:1;text-align:left}.score strong,.score span{display:inline;margin-right:7px}.exam-row>.el-button{grid-column:2;grid-row:3}}
</style>
