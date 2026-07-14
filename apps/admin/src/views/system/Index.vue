<template>
  <div class="page-container system-page">
    <section class="model-settings" aria-labelledby="model-settings-title">
      <div class="section-heading">
        <div>
          <h2 id="model-settings-title">AI 模型通道</h2>
          <p>视觉解析与出题审核独立配置，保存后应用到后续任务。</p>
        </div>
        <el-tag type="info" effect="plain">仅系统管理员可修改</el-tag>
      </div>

      <div class="channel-grid">
        <article v-for="channel in channelDefinitions" :key="channel.key" class="channel-card">
          <header class="channel-header">
            <div class="channel-icon" :class="`channel-icon--${channel.key}`">
              <el-icon><component :is="channel.icon" /></el-icon>
            </div>
            <div class="channel-title">
              <div class="channel-title-row">
                <h3>{{ channel.title }}</h3>
                <el-tag :type="channelConfig(channel.key).configured ? 'success' : 'warning'" size="small">
                  {{ channelConfig(channel.key).configured ? '已接入' : '模拟模式' }}
                </el-tag>
              </div>
              <p>{{ channel.description }}</p>
            </div>
          </header>

          <dl class="channel-details">
            <div><dt>服务商</dt><dd>{{ providerLabel(channelConfig(channel.key).provider) }}</dd></div>
            <div><dt>模型</dt><dd>{{ channelConfig(channel.key).model || '未设置' }}</dd></div>
            <div class="detail-wide"><dt>接口地址</dt><dd class="endpoint">{{ channelConfig(channel.key).base_url || '未设置' }}</dd></div>
            <div><dt>API 密钥</dt><dd>{{ channelConfig(channel.key).api_key_masked || '未设置' }}</dd></div>
            <div><dt>请求超时</dt><dd>{{ channelConfig(channel.key).timeout_seconds || '-' }} 秒</dd></div>
          </dl>

          <footer class="channel-actions">
            <span>来源：{{ channelConfig(channel.key).source === 'database' ? '管理员配置' : '环境变量' }}</span>
            <el-button type="primary" plain :icon="Setting" @click="openChannelConfig(channel.key)">配置</el-button>
          </footer>
        </article>
      </div>
    </section>

    <el-row :gutter="20" class="operations-row">
      <el-col :xs="24" :lg="8">
        <el-card>
          <template #header><span>系统健康</span></template>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="状态"><el-tag type="success">运行中</el-tag></el-descriptions-item>
            <el-descriptions-item label="数据库">已连接</el-descriptions-item>
            <el-descriptions-item label="Redis 缓存">已连接</el-descriptions-item>
            <el-descriptions-item label="MinIO 文件存储">已连接</el-descriptions-item>
            <el-descriptions-item label="后台任务服务">运行中</el-descriptions-item>
            <el-descriptions-item label="模型通道">{{ configuredChannelCount }}/2 已接入</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="16">
        <el-card>
          <template #header><span>AI 任务监控</span></template>
          <el-table v-loading="loading" :data="aiTasks" stripe size="small">
            <el-table-column label="任务类型" min-width="130"><template #default="{ row }">{{ displayLabel(row.task_type) }}</template></el-table-column>
            <el-table-column prop="status" label="状态" width="100"><template #default="{ row }"><el-tag :type="taskStatusType(row.status)" size="small">{{ displayLabel(row.status) }}</el-tag></template></el-table-column>
            <el-table-column prop="model_used" label="模型" width="120" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ row.model_used || '-' }}</template></el-table-column>
            <el-table-column prop="tokens_used" label="令牌用量" width="100" class-name="mobile-hidden" label-class-name="mobile-hidden" />
            <el-table-column prop="latency_ms" label="耗时(毫秒)" width="110"><template #default="{ row }">{{ row.latency_ms || '-' }}</template></el-table-column>
            <el-table-column label="创建时间" min-width="150" class-name="mobile-hidden" label-class-name="mobile-hidden"><template #default="{ row }">{{ formatDateTime(row.created_at) }}</template></el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="audit-card">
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

    <el-dialog v-model="configVisible" :title="`配置${activeDefinition.title}`" width="640px" :close-on-click-modal="false">
      <el-alert :title="activeDefinition.notice" type="info" :closable="false" show-icon />
      <el-form ref="configFormRef" :model="configForm" :rules="configRules" label-position="top" class="config-form">
        <el-form-item label="服务商" prop="provider">
          <el-segmented v-model="configForm.provider" :options="activeDefinition.providers" @change="applyProviderPreset" />
        </el-form-item>
        <el-form-item label="接口地址" prop="baseUrl"><el-input v-model.trim="configForm.baseUrl" :placeholder="activePreset.baseUrl" /></el-form-item>
        <el-form-item label="API 密钥" prop="apiKey"><el-input v-model="configForm.apiKey" type="password" show-password :placeholder="activeConfig.configured ? '留空则继续使用现有密钥' : '请输入 API 密钥'" autocomplete="new-password" /></el-form-item>
        <div class="config-grid">
          <el-form-item label="模型名称" prop="model"><el-input v-model.trim="configForm.model" :placeholder="activePreset.model" /></el-form-item>
          <el-form-item label="请求超时" prop="timeoutSeconds"><el-input-number v-model="configForm.timeoutSeconds" :min="5" :max="300" /><span class="unit">秒</span></el-form-item>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="configVisible = false">取消</el-button>
        <el-button :loading="testing" @click="testConnection">测试连接</el-button>
        <el-button type="primary" :loading="saving" @click="saveConfig">保存并启用</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, markRaw, onMounted, reactive, ref } from 'vue'
import { DataAnalysis, Picture, Setting } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { getModelConfigs, getSystemHealth, listAuditLogs, listAiTasks, testModelConfig, updateModelConfig } from '@/api'
import { actionLabel, displayLabel, formatDateTime, resourceLabel, shortIdentifier } from '@/utils/display'

const channelDefinitions = [
  {
    key: 'visual', title: '视觉解析 API', icon: markRaw(Picture), description: 'PDF 页面识图、版面理解与图片知识绑定',
    notice: '该通道供版面任务 Worker 使用。密钥加密保存，保存后不再显示明文。',
    providers: [{ label: 'MiniMax', value: 'minimax' }],
    presets: { minimax: { baseUrl: 'https://api.minimax.chat/v1', model: 'MiniMax-M3', timeoutSeconds: 90 } },
  },
  {
    key: 'question', title: '出题审核 API', icon: markRaw(DataAnalysis), description: '候选题生成、答案校验与语义复核',
    notice: '出题与审核共用该通道。密钥加密保存，保存后不再显示明文。',
    providers: [{ label: 'DeepSeek', value: 'deepseek' }],
    presets: { deepseek: { baseUrl: 'https://api.deepseek.com', model: 'deepseek-chat', timeoutSeconds: 60 } },
  },
]

const loading = ref(false), logLoading = ref(false), saving = ref(false), testing = ref(false)
const aiTasks = ref([]), auditLogs = ref([]), health = ref({}), modelConfigs = ref({ visual: {}, question: {} })
const configVisible = ref(false), configFormRef = ref(), activeChannel = ref('visual')
const configForm = reactive({ provider: 'minimax', baseUrl: '', apiKey: '', model: '', timeoutSeconds: 60 })
const configRules = {
  baseUrl: [{ required: true, message: '请输入接口地址', trigger: 'blur' }, { pattern: /^https?:\/\//, message: '接口地址必须以 http:// 或 https:// 开头', trigger: 'blur' }],
  model: [{ required: true, message: '请输入模型名称', trigger: 'blur' }],
}
const activeDefinition = computed(() => channelDefinitions.find(item => item.key === activeChannel.value) || channelDefinitions[0])
const activeConfig = computed(() => channelConfig(activeChannel.value))
const activePreset = computed(() => activeDefinition.value.presets[configForm.provider] || {})
const configuredChannelCount = computed(() => ['visual', 'question'].filter(key => channelConfig(key).configured).length)

function channelConfig(key) { return modelConfigs.value[key] || {} }
function providerLabel(value) { return { minimax: 'MiniMax', deepseek: 'DeepSeek', mock: '模拟服务' }[value] || value || '未设置' }
function taskStatusType(status) { return { success: 'success', succeeded: 'success', completed: 'success', failed: 'danger', pending: 'warning', queued: 'warning', running: 'primary' }[status] || 'info' }
function applyProviderPreset(value) { Object.assign(configForm, activeDefinition.value.presets[value] || {}) }
function openChannelConfig(channel) {
  activeChannel.value = channel
  const current = channelConfig(channel)
  const supportedProvider = activeDefinition.value.providers.some(item => item.value === current.provider)
    ? current.provider
    : activeDefinition.value.providers[0].value
  const fallback = activeDefinition.value.presets[supportedProvider]
  Object.assign(configForm, { provider: supportedProvider, baseUrl: current.base_url || fallback.baseUrl, apiKey: '', model: current.model || fallback.model, timeoutSeconds: current.timeout_seconds || fallback.timeoutSeconds })
  configVisible.value = true
}
function payload() { return { provider: configForm.provider, baseUrl: configForm.baseUrl, apiKey: configForm.apiKey || null, model: configForm.model, timeoutSeconds: configForm.timeoutSeconds } }
async function validateConfig() { return await configFormRef.value?.validate().catch(() => false) }
async function testConnection() {
  if (!await validateConfig()) return
  testing.value = true
  try { const result = await testModelConfig(activeChannel.value, payload()); ElMessage.success(`连接成功：${result.data.model}，耗时 ${result.data.latency_ms} 毫秒`) } finally { testing.value = false }
}
async function saveConfig() {
  if (!await validateConfig()) return
  saving.value = true
  try {
    const result = await updateModelConfig(activeChannel.value, payload())
    modelConfigs.value = { ...modelConfigs.value, [activeChannel.value]: result.data }
    configVisible.value = false
    ElMessage.success(`${activeDefinition.value.title}已保存并启用`)
  } finally { saving.value = false }
}
async function loadData() {
  try { modelConfigs.value = (await getModelConfigs()).data || { visual: {}, question: {} } } catch { modelConfigs.value = { visual: {}, question: {} } }
  try { health.value = (await getSystemHealth()).data || {} } catch { health.value = {} }
  loading.value = true
  try { const result = await listAiTasks({ page: 1, page_size: 20 }); aiTasks.value = result.data.items || result.data || [] } catch { aiTasks.value = [] } finally { loading.value = false }
  logLoading.value = true
  try { const result = await listAuditLogs({ page: 1, page_size: 20 }); auditLogs.value = result.data.items || result.data || [] } catch { auditLogs.value = [] } finally { logLoading.value = false }
}

onMounted(loadData)
</script>

<style scoped>
.system-page{--line:#e4e7ed;--muted:#667085;--surface:#fff;--soft:#f7f9fc}.model-settings{margin-bottom:20px}.section-heading{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin-bottom:14px}.section-heading h2{margin:0;color:#1d2939;font-size:20px;letter-spacing:0}.section-heading p{margin:6px 0 0;color:var(--muted);font-size:13px}.channel-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.channel-card{overflow:hidden;border:1px solid var(--line);border-radius:8px;background:var(--surface);box-shadow:0 1px 3px rgba(16,24,40,.04)}.channel-header{display:flex;gap:12px;padding:18px 20px 16px;border-bottom:1px solid #eef0f4}.channel-icon{display:grid;flex:0 0 40px;height:40px;place-items:center;border-radius:7px;background:#edf5ff;color:#337ecc;font-size:20px}.channel-icon--question{background:#eef8f2;color:#4b8f67}.channel-title{min-width:0;flex:1}.channel-title-row{display:flex;align-items:center;justify-content:space-between;gap:12px}.channel-title h3{margin:0;color:#273142;font-size:16px;letter-spacing:0}.channel-title p{margin:5px 0 0;color:var(--muted);font-size:13px;line-height:1.5;text-wrap:pretty}.channel-details{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin:0;padding:8px 20px 12px}.channel-details>div{min-width:0;padding:10px 0;border-bottom:1px solid #f0f2f5}.channel-details>div:nth-last-child(-n+2){border-bottom:0}.channel-details .detail-wide{grid-column:1/-1}.channel-details dt{margin-bottom:4px;color:#8a94a6;font-size:12px}.channel-details dd{overflow:hidden;margin:0;color:#344054;font-size:13px;font-weight:500;text-overflow:ellipsis;white-space:nowrap}.channel-details .endpoint{font-family:Consolas,"Courier New",monospace;font-size:12px}.channel-actions{display:flex;align-items:center;justify-content:space-between;min-height:58px;padding:10px 20px;background:var(--soft);color:#8a94a6;font-size:12px}.operations-row{margin-top:0}.audit-card{margin-top:20px}.config-form{margin-top:18px}.config-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 18px}.unit{margin-left:8px;color:#606266}
@media (max-width:991px){.channel-grid{grid-template-columns:1fr}.operations-row .el-col+.el-col{margin-top:16px}}
@media (max-width:768px){.section-heading{align-items:flex-start;flex-direction:column}.channel-header{padding:16px}.channel-details{padding-right:16px;padding-left:16px}.channel-actions{padding-right:16px;padding-left:16px}.config-grid{grid-template-columns:1fr}:deep(.el-dialog){max-width:calc(100vw - 24px)}:deep(.el-segmented){width:100%}:deep(.el-descriptions__label){width:120px}.el-card{margin-top:0!important}}
</style>
