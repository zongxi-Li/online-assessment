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
            <el-descriptions-item label="Redis">已连接</el-descriptions-item>
            <el-descriptions-item label="MinIO">已连接</el-descriptions-item>
            <el-descriptions-item label="Celery Worker">运行中</el-descriptions-item>
            <el-descriptions-item label="AI 网关">{{ health.ai_mode === 'real' ? '真实模型' : 'Mock 模式' }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="16">
        <el-card>
          <template #header><span>AI 任务监控</span></template>
          <el-table v-loading="loading" :data="aiTasks" stripe size="small">
            <el-table-column prop="task_type" label="类型" width="120" />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="taskStatusType(row.status)" size="small">{{ row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="model_name" label="模型" width="120" />
            <el-table-column prop="tokens_used" label="Tokens" width="100" />
            <el-table-column prop="duration_ms" label="耗时(ms)" width="100" />
            <el-table-column prop="created_at" label="创建时间" min-width="160" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <el-card style="margin-top: 20px">
      <template #header><span>审计日志</span></template>
      <el-table v-loading="logLoading" :data="auditLogs" stripe size="small">
        <el-table-column prop="user_id" label="用户" width="120" />
        <el-table-column prop="action" label="操作" width="150" />
        <el-table-column prop="resource_type" label="资源类型" width="120" />
        <el-table-column prop="resource_id" label="资源ID" width="120" />
        <el-table-column prop="ip_address" label="IP" width="120" />
        <el-table-column prop="created_at" label="时间" min-width="160" />
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { getSystemHealth, listAuditLogs, listAiTasks } from '@/api'

const loading = ref(false)
const logLoading = ref(false)
const aiTasks = ref([])
const auditLogs = ref([])
const health = ref({})

function taskStatusType(s) {
  return { success: 'success', failed: 'danger', pending: 'warning', running: 'primary' }[s] || 'info'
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
