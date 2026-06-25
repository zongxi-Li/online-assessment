<template>
  <div class="page-container">
    <div class="page-toolbar">
      <div>
        <h2>试卷管理</h2>
        <p>已发布试卷不得直接修改，可复制为新版本</p>
      </div>
      <el-button v-if="userStore.hasPermission('question.generate')" type="primary" :icon="MagicStick" @click="$router.push('/generation')">AI 生成试卷</el-button>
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
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { Delete, Download, MagicStick } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { copyPaperVersion, deletePaperVersion, exportPaperVersion, listPaperVersions, publishPaperVersion, submitPaperReview } from '@/api'
import { displayLabel } from '@/utils/display'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const rows = ref([])
const loading = ref(false)
const exportingId = ref('')
const statusType = status => ({ DRAFT: 'info', REVIEWING: 'warning', PUBLISHED: 'success', DISABLED: 'danger' }[status] || 'info')

async function load() {
  loading.value = true
  try {
    rows.value = (await listPaperVersions()).data || []
  } finally {
    loading.value = false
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

onMounted(load)
</script>

<style scoped>
.page-toolbar{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}h2{margin:0;font-size:22px}p{margin:6px 0 0;color:#606266}.mobile-list{display:none}@media(max-width:768px){.page-toolbar{align-items:stretch;flex-direction:column;gap:12px}.desktop-table{display:none}.mobile-list{display:block}.paper-card{padding:14px 0;border-bottom:1px solid #dcdfe6}.paper-card:first-child{padding-top:0}.paper-card header{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.paper-card strong{min-width:0;line-height:1.5;word-break:break-word}.paper-meta{display:flex;gap:16px;margin-top:9px;color:#606266;font-size:13px}.paper-card footer{display:flex;flex-wrap:wrap;gap:4px 12px;margin-top:8px}.paper-card footer .el-button{margin:0}}
</style>
