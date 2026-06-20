<template>
  <div class="page-container">
    <div class="page-toolbar"><div><h2>试卷管理</h2><p>已发布试卷不可直接修改，可复制为新版本</p></div><el-button v-if="userStore.hasPermission('question.generate')" type="primary" :icon="MagicStick" @click="$router.push('/generation')">AI 生成试卷</el-button></div>
    <el-table v-loading="loading" :data="rows" stripe>
      <el-table-column prop="name" label="试卷名称" min-width="220" />
      <el-table-column prop="version_number" label="版本" width="80"><template #default="{row}">V{{row.version_number}}</template></el-table-column>
      <el-table-column prop="status" label="状态" width="100"><template #default="{row}"><el-tag :type="statusType(row.status)">{{displayLabel(row.status)}}</el-tag></template></el-table-column>
      <el-table-column prop="total_score" label="总分" width="80" class-name="mobile-hidden" label-class-name="mobile-hidden" />
      <el-table-column label="题目数" width="90" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{row}">{{row.questions.length}}</template></el-table-column>
      <el-table-column label="操作" width="260" fixed="right"><template #default="{row}"><el-button link type="primary" @click="$router.push(`/paper-versions/${row.id}/edit`)">{{row.status==='DRAFT'&&userStore.hasPermission('paper.create')?'编辑':'查看'}}</el-button><el-button v-if="row.status==='DRAFT' && userStore.hasPermission('paper.create')" link type="success" @click="review(row)">提交审核</el-button><el-button v-if="row.status==='REVIEWING' && userStore.hasPermission('paper.publish')" link type="success" @click="publish(row)">发布</el-button><el-button v-if="row.status==='PUBLISHED' && userStore.hasPermission('paper.create')" link @click="copy(row)">复制新版本</el-button></template></el-table-column>
    </el-table>
  </div>
</template>
<script setup>
import { onMounted, ref } from 'vue'; import { MagicStick } from '@element-plus/icons-vue'; import { ElMessage } from 'element-plus'; import { copyPaperVersion,listPaperVersions,publishPaperVersion,submitPaperReview } from '@/api';import { displayLabel } from '@/utils/display';import { useUserStore } from '@/stores/user'
const userStore=useUserStore(),rows=ref([]),loading=ref(false); const statusType=s=>({DRAFT:'info',REVIEWING:'warning',PUBLISHED:'success',DISABLED:'danger'}[s]||'info')
async function load(){loading.value=true;try{rows.value=(await listPaperVersions()).data||[]}finally{loading.value=false}} async function review(row){await submitPaperReview(row.id);ElMessage.success('已提交审核');load()} async function publish(row){await publishPaperVersion(row.id);ElMessage.success('发布成功');load()} async function copy(row){await copyPaperVersion(row.id,{change_note:`复制自 V${row.version_number}`});ElMessage.success('已创建草稿版本');load()} onMounted(load)
</script>
<style scoped>.page-toolbar{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}h2{margin:0;font-size:22px}p{margin:6px 0 0;color:#606266}@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column;gap:12px}}</style>
