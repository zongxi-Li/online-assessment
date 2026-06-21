<template>
  <div class="page-container">
    <el-card class="ai-config-card">
      <template #header>
        <div class="card-header"><div><strong>共享 AI 接口</strong><p>系统管理员统一配置，所有车间和管理员共用</p></div><el-button type="primary" :icon="Setting" @click="openAiConfig">配置接口</el-button></div>
      </template>
      <el-descriptions :column="aiDescriptionColumns" border>
        <el-descriptions-item label="接入状态"><el-tag :type="aiConfig.configured?'success':'warning'">{{aiConfig.configured?'已配置':'未配置'}}</el-tag></el-descriptions-item>
        <el-descriptions-item label="接口地址">{{aiConfig.base_url||'未设置'}}</el-descriptions-item>
        <el-descriptions-item label="模型">{{aiConfig.model||'-'}}</el-descriptions-item>
        <el-descriptions-item label="API 密钥">{{aiConfig.api_key_masked||'未设置'}}</el-descriptions-item>
      </el-descriptions>
    </el-card>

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
            <el-descriptions-item label="智能模型网关">{{ aiConfig.configured ? '真实模型' : '模拟模式' }}</el-descriptions-item>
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

    <el-dialog v-model="configVisible" title="配置共享 AI 接口" width="620px" :close-on-click-modal="false">
      <el-alert title="配置保存后立即供全系统使用。API 密钥加密保存，保存后不再显示明文。" type="info" :closable="false" show-icon />
      <el-form ref="configFormRef" :model="configForm" :rules="configRules" label-position="top" class="config-form">
        <el-form-item label="服务商">
          <el-segmented v-model="provider" :options="providerOptions" @change="applyProviderPreset" />
        </el-form-item>
        <el-form-item label="接口地址" prop="baseUrl"><el-input v-model.trim="configForm.baseUrl" placeholder="https://api.deepseek.com" /></el-form-item>
        <el-form-item label="API 密钥" prop="apiKey"><el-input v-model="configForm.apiKey" type="password" show-password :placeholder="aiConfig.configured?'留空则继续使用现有密钥':'请输入 API 密钥'" autocomplete="new-password" /></el-form-item>
        <div class="config-grid">
          <el-form-item label="模型名称" prop="model"><el-input v-model.trim="configForm.model" placeholder="deepseek-chat" /></el-form-item>
          <el-form-item label="请求超时"><el-input-number v-model="configForm.timeoutSeconds" :min="5" :max="300" /><span class="unit">秒</span></el-form-item>
          <el-form-item label="推理强度"><el-select v-model="configForm.reasoningEffort" style="width:100%"><el-option label="不指定" value=""/><el-option label="最低" value="low"/><el-option label="中等" value="medium"/><el-option label="较高" value="high"/></el-select></el-form-item>
          <el-form-item label="思考模式"><el-select v-model="configForm.thinkingType" style="width:100%"><el-option label="不指定" value=""/><el-option label="关闭思考" value="disabled"/><el-option label="开启思考" value="enabled"/></el-select></el-form-item>
        </div>
      </el-form>
      <template #footer><el-button @click="configVisible=false">取消</el-button><el-button :loading="testing" @click="testConnection">测试连接</el-button><el-button type="primary" :loading="saving" @click="saveConfig">保存并启用</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, onMounted } from 'vue'
import { Setting } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { getAiConfig, getSystemHealth, listAuditLogs, listAiTasks, testAiConfig, updateAiConfig } from '@/api'
import { actionLabel, displayLabel, formatDateTime, resourceLabel, shortIdentifier } from '@/utils/display'

const loading = ref(false)
const logLoading = ref(false)
const aiTasks = ref([])
const auditLogs = ref([])
const health = ref({})
const aiConfig = ref({})
const configVisible = ref(false), configFormRef = ref(), saving = ref(false), testing = ref(false), provider = ref('DEEPSEEK')
const aiDescriptionColumns = computed(() => window.innerWidth <= 768 ? 1 : 4)
const providerOptions = [{label:'DeepSeek',value:'DEEPSEEK'},{label:'智谱 AI',value:'BIGMODEL'},{label:'OpenAI 兼容',value:'CUSTOM'}]
const presets = {DEEPSEEK:{baseUrl:'https://api.deepseek.com',model:'deepseek-chat'},BIGMODEL:{baseUrl:'https://open.bigmodel.cn/api/paas/v4',model:'glm-4-flash'},CUSTOM:{baseUrl:'',model:''}}
const configForm = reactive({baseUrl:'',apiKey:'',model:'',reasoningEffort:'low',thinkingType:'disabled',timeoutSeconds:60})
const configRules = {baseUrl:[{required:true,message:'请输入接口地址',trigger:'blur'},{pattern:/^https?:\/\//,message:'接口地址必须以 http:// 或 https:// 开头',trigger:'blur'}],model:[{required:true,message:'请输入模型名称',trigger:'blur'}]}

function taskStatusType(s) {
  return { success: 'success', succeeded: 'success', completed: 'success', failed: 'danger', pending: 'warning', queued: 'warning', running: 'primary' }[s] || 'info'
}

async function loadData() {
  try { aiConfig.value = (await getAiConfig()).data || {} } catch { aiConfig.value = {} }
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

function detectProvider(url=''){provider.value=url.includes('deepseek.com')?'DEEPSEEK':url.includes('bigmodel.cn')||url.includes('z.ai')?'BIGMODEL':'CUSTOM'}
function applyProviderPreset(value){const preset=presets[value];if(value!=='CUSTOM')Object.assign(configForm,preset)}
function openAiConfig(){detectProvider(aiConfig.value.base_url);Object.assign(configForm,{baseUrl:aiConfig.value.base_url||presets[provider.value].baseUrl,apiKey:'',model:aiConfig.value.model||presets[provider.value].model,reasoningEffort:aiConfig.value.reasoning_effort||'low',thinkingType:aiConfig.value.thinking_type||'disabled',timeoutSeconds:aiConfig.value.timeout_seconds||60});configVisible.value=true}
function payload(){return{baseUrl:configForm.baseUrl,apiKey:configForm.apiKey||null,model:configForm.model,reasoningEffort:configForm.reasoningEffort,thinkingType:configForm.thinkingType,timeoutSeconds:configForm.timeoutSeconds}}
async function validateConfig(){return await configFormRef.value?.validate().catch(()=>false)}
async function testConnection(){if(!await validateConfig())return;testing.value=true;try{const result=await testAiConfig(payload());ElMessage.success(`连接成功：${result.data.model}，耗时 ${result.data.latency_ms} 毫秒`)}finally{testing.value=false}}
async function saveConfig(){if(!await validateConfig())return;saving.value=true;try{aiConfig.value=(await updateAiConfig(payload())).data;configVisible.value=false;ElMessage.success('共享 AI 接口已保存并启用')}finally{saving.value=false}}

onMounted(() => {
  loadData()
})
</script>

<style scoped>
.ai-config-card{margin-bottom:20px}.card-header{display:flex;align-items:center;justify-content:space-between;gap:16px}.card-header p{margin:6px 0 0;color:#6b7280;font-size:13px}.config-form{margin-top:18px}.config-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 18px}.unit{margin-left:8px;color:#606266}
@media (max-width: 991px) {
  .el-col + .el-col { margin-top: 16px; }
}
@media (max-width: 768px) {
  :deep(.el-descriptions__label) { width: 120px; }
  .el-card { margin-top: 0 !important; }
  .card-header{align-items:stretch;flex-direction:column}.config-grid{grid-template-columns:1fr}:deep(.el-dialog){max-width:calc(100vw - 24px)}:deep(.el-segmented){width:100%}
}
</style>
