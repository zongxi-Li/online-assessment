<template>
  <div class="page-container dashboard-page">
    <header class="page-heading"><div><h2>{{ scopeTitle }}</h2><p>生产培训资料、试卷和考试任务概览</p></div><el-tag type="info">{{ roleLabel }}</el-tag></header>
    <section class="metric-grid" v-loading="loading">
      <div v-for="item in metrics" :key="item.label" class="metric"><el-icon :size="24"><component :is="item.icon" /></el-icon><div><strong>{{ item.value }}</strong><span>{{ item.label }}</span></div></div>
    </section>
    <section v-if="userStore.hasAnyPermission(['exam.create', 'exam.publish', 'result.read'])" class="work-band">
      <div class="section-heading"><h3>考试任务</h3><el-button link type="primary" @click="$router.push('/exam-tasks')">查看全部</el-button></div>
      <el-table :data="recentTasks" stripe><el-table-column prop="name" label="考试名称" min-width="180"/><el-table-column prop="status" label="状态" width="100"><template #default="{row}"><el-tag size="small">{{displayLabel(row.status)}}</el-tag></template></el-table-column><el-table-column prop="duration_minutes" label="时长(分钟)" width="110" class-name="mobile-hidden" label-class-name="mobile-hidden"/><el-table-column label="开始时间" min-width="160" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{row}">{{formatDateTime(row.start_time)}}</template></el-table-column><el-table-column v-if="userStore.hasPermission('result.read')" label="操作" width="80"><template #default="{row}"><el-button link type="primary" @click="$router.push(`/statistics?exam=${row.id}`)">成绩</el-button></template></el-table-column></el-table>
    </section>
    <section v-if="quickActions.length" class="work-band quick-band"><div class="section-heading"><h3>常用操作</h3></div><div class="quick-actions"><el-button v-for="item in quickActions" :key="item.path" :icon="item.icon" @click="$router.push(item.path)">{{ item.label }}</el-button></div></section>
  </div>
</template>
<script setup>
import { computed,onMounted,ref } from 'vue';import { Calendar,Files,MagicStick,Upload } from '@element-plus/icons-vue';import { listExamTasks,listPaperVersions,listTrainingDocuments,listWorkers } from '@/api';import { useUserStore } from '@/stores/user';import { displayLabel,formatDateTime } from '@/utils/display'
const userStore=useUserStore(),loading=ref(false),documents=ref([]),papers=ref([]),tasks=ref([]),workers=ref([])
const roleLabel=computed(()=>userStore.normalizedRole==='ADMIN'?'系统管理员':'车间负责人')
const scopeTitle=computed(()=>userStore.normalizedRole==='ADMIN'?'全公司数据总览':`${userStore.userInfo?.display_name || ''}的车间工作台`)
const recentTasks=computed(()=>tasks.value.slice(0,6))
const metrics=computed(()=>[
  userStore.hasAnyPermission(['content.create','content.parse'])&&{label:'启用培训资料',value:documents.value.filter(x=>x.enabled).length,icon:'FolderOpened'},
  userStore.hasAnyPermission(['paper.create','paper.publish'])&&{label:'草稿试卷',value:papers.value.filter(x=>x.status==='DRAFT').length,icon:'Files'},
  userStore.hasAnyPermission(['exam.create','exam.publish','result.read'])&&{label:'进行中考试',value:tasks.value.filter(x=>x.status==='IN_PROGRESS').length,icon:'Calendar'},
  userStore.hasPermission('workshop.manage')&&{label:'在册工人',value:workers.value.length,icon:'User'},
].filter(Boolean))
const quickActions=computed(()=>[
  userStore.hasPermission('content.create')&&{label:'上传资料',path:'/training',icon:Upload},
  userStore.hasPermission('question.generate')&&{label:'AI 出题',path:'/generation',icon:MagicStick},
  userStore.hasAnyPermission(['paper.create','paper.publish'])&&{label:'试卷审核',path:'/paper-versions',icon:Files},
  userStore.hasPermission('exam.create')&&{label:'下发考试',path:'/exam-tasks',icon:Calendar},
].filter(Boolean))
onMounted(async()=>{loading.value=true;try{const [d,p,t,w]=await Promise.all([
  userStore.hasAnyPermission(['content.create','content.parse'])?listTrainingDocuments():Promise.resolve({data:[]}),
  userStore.hasAnyPermission(['paper.create','paper.publish'])?listPaperVersions():Promise.resolve({data:[]}),
  userStore.hasAnyPermission(['exam.create','exam.publish','result.read'])?listExamTasks():Promise.resolve({data:[]}),
  userStore.hasPermission('workshop.manage')?listWorkers({page_size:200}):Promise.resolve({data:{items:[]}}),
]);documents.value=d.data||[];papers.value=p.data||[];tasks.value=t.data||[];workers.value=w.data?.items||[]}finally{loading.value=false}})
</script>
<style scoped>.page-heading,.section-heading{display:flex;align-items:center;justify-content:space-between}.page-heading{margin-bottom:18px}.page-heading h2,.section-heading h3{margin:0}.page-heading p{margin:6px 0 0;color:#606266}.metric-grid{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid #dcdfe6;background:#fff}.metric{display:flex;align-items:center;gap:14px;padding:20px;border-right:1px solid #dcdfe6}.metric:last-child{border:0}.metric strong,.metric span{display:block}.metric strong{font-size:26px}.metric span{font-size:13px;color:#606266;margin-top:4px}.work-band{margin-top:20px;background:#fff;border:1px solid #dcdfe6;padding:18px}.section-heading{margin-bottom:14px}.quick-actions{display:flex;gap:10px;flex-wrap:wrap}@media(max-width:850px){.metric-grid{grid-template-columns:repeat(2,1fr)}.metric{border-bottom:1px solid #dcdfe6}.page-heading{align-items:flex-start}.work-band{padding:12px}.quick-actions .el-button{flex:1 1 130px;margin:0}}</style>
