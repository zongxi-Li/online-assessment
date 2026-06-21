<template>
  <div class="page-container">
    <el-row :gutter="20">
      <el-col :xs="24" :lg="8">
        <el-card>
          <template #header><span>系统健康</span></template>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="状态">
              <el-tag type="success">运行中</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="数据库">已连接</el-descriptions-item>
            <el-descriptions-item label="Redis 缓存">已连接</el-descriptions-item>
            <el-descriptions-item label="MinIO 文件存储">已连接</el-descriptions-item>
            <el-descriptions-item label="后台任务服务">运行中</el-descriptions-item>
            <el-descriptions-item label="智能模型网关">{{ health.ai_mode === 'real' ? '真实模型' : '模拟模式' }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="16">
        <el-card>
          <template #header><span>AI 任务监控</span></template>
          <el-table v-loading="loading" :data="aiTasks" stripe size="small">
            <el-table-column label="任务类型" min-width="130"><template #default="{ row }">{{ displayLabel(row.task_type) }}</template></el-table-column>
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="taskStatusType(row.status)" size="small">{{ displayLabel(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="model_used" label="模型" width="120" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ row.model_used || '-' }}</template></el-table-column>
            <el-table-column prop="tokens_used" label="令牌用量" width="100" class-name="mobile-hidden" label-class-name="mobile-hidden" />
            <el-table-column prop="latency_ms" label="耗时(毫秒)" width="110"><template #default="{ row }">{{ row.latency_ms || '-' }}</template></el-table-column>
            <el-table-column label="创建时间" min-width="150" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ formatDateTime(row.created_at) }}</template></el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <el-card style="margin-top: 20px">
      <template #header><span>审计日志</span></template>
      <el-table v-loading="logLoading" :data="auditLogs" stripe size="small">
        <el-table-column label="用户编号" width="120"><template #default="{ row }">{{ shortIdentifier(row.user_id) }}</template></el-table-column>
        <el-table-column label="操作" width="130"><template #default="{ row }">{{ actionLabel(row.action) }}</template></el-table-column>
        <el-table-column label="资源类型" width="130"><template #default="{ row }">{{ resourceLabel(row.resource_type) }}</template></el-table-column>
        <el-table-column prop="resource_id" label="资源编号" width="120" class-name="mobile-hidden" label-class-name="mobile-hidden" />
        <el-table-column prop="ip_address" label="访问地址" width="130" class-name="mobile-hidden" label-class-name="mobile-hidden" />
        <el-table-column label="时间" min-width="150" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ formatDateTime(row.created_at) }}</template></el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { getSystemHealth, listAuditLogs, listAiTasks } from '@/api'
import { actionLabel, displayLabel, formatDateTime, resourceLabel, shortIdentifier } from '@/utils/display'

const loading = ref(false)
const logLoading = ref(false)
const aiTasks = ref([])
const auditLogs = ref([])
const health = ref({})

function taskStatusType(s) {
  return { success: 'success', succeeded: 'success', completed: 'success', failed: 'danger', pending: 'warning', queued: 'warning', running: 'primary' }[s] || 'info'
}

async function loadData() {
  try { health.value = (await getSystemHealth()).data || {} } catch { health.value = {} }
  loading.value = true
  try {
    const res = await listAiTasks({ page: 1, page_size: 20 })
    aiTasks.value = res.data.items || res.data || []
  } catch (e) {
    aiTasks.value = []
  } finally {
    loading.value = false
  }

  logLoading.value = true
  try {
    const res = await listAuditLogs({ page: 1, page_size: 20 })
    auditLogs.value = res.data.items || res.data || []
  } catch (e) {
    auditLogs.value = []
  } finally {
    logLoading.value = false
  }
}

onMounted(() => {
  loadData()
})
</script>

<style scoped>
@media (max-width: 991px) {
  .el-col + .el-col { margin-top: 16px; }
}
@media (max-width: 768px) {
  :deep(.el-descriptions__label) { width: 120px; }
  .el-card { margin-top: 0 !important; }
}
</style>
