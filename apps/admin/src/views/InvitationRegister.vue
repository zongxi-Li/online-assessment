<template>
  <main class="register-page">
    <section class="register-panel">
      <header>
        <el-button text :icon="ArrowLeft" @click="router.push('/login')">返回登录</el-button>
        <div class="heading"><h1>邀请码注册</h1><p>账号角色和业务范围由邀请决定</p></div>
      </header>

      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <el-form-item label="邀请码" prop="invitationCode">
          <div class="token-row">
            <el-input v-model.trim="form.invitationCode" size="large" placeholder="粘贴完整邀请码" @input="resetPreview" />
            <el-button size="large" :loading="previewLoading" @click="loadPreview">查看邀请</el-button>
          </div>
        </el-form-item>

        <el-alert
          v-if="previewData && !previewData.valid"
          type="error"
          :closable="false"
          show-icon
          :title="invalidStatusText"
        />

        <template v-if="previewData?.valid">
          <el-descriptions v-if="isWorker" :column="2" border class="worker-summary">
            <el-descriptions-item label="姓名">{{ previewData.worker.realName }}</el-descriptions-item>
            <el-descriptions-item label="工号">{{ previewData.worker.employeeNo }}</el-descriptions-item>
            <el-descriptions-item label="手机号">{{ previewData.worker.maskedPhone }}</el-descriptions-item>
            <el-descriptions-item label="车间">{{ previewData.worker.workshopName }}</el-descriptions-item>
            <el-descriptions-item label="班组">{{ previewData.worker.teamName }}</el-descriptions-item>
            <el-descriptions-item label="岗位">{{ previewData.worker.positionName }}</el-descriptions-item>
          </el-descriptions>

          <el-alert
            type="info"
            :closable="false"
            show-icon
            :title="isWorker ? '工号即登录账号，组织信息由管理员确定。' : `邀请手机号：${previewData.maskedPhone}`"
          />

          <div v-if="!isWorker" class="form-grid identity-fields">
            <el-form-item label="登录账号" prop="username">
              <el-input v-model.trim="form.username" autocomplete="username" placeholder="英文、数字、下划线等" />
            </el-form-item>
            <el-form-item label="手机号" prop="phone">
              <el-input v-model.trim="form.phone" inputmode="tel" maxlength="11" />
            </el-form-item>
          </div>

          <div class="form-grid password-fields">
            <el-form-item label="密码" prop="password">
              <el-input v-model="form.password" type="password" show-password autocomplete="new-password" />
            </el-form-item>
            <el-form-item label="确认密码" prop="confirmPassword">
              <el-input v-model="form.confirmPassword" type="password" show-password autocomplete="new-password" />
            </el-form-item>
          </div>
          <el-button class="submit-button" type="primary" size="large" :loading="loading" @click="submit">完成注册</el-button>
        </template>
      </el-form>
    </section>
  </main>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { invitationRegister, previewInvitation } from '@/api'

const route = useRoute()
const router = useRouter()
const formRef = ref()
const loading = ref(false)
const previewLoading = ref(false)
const previewData = ref(null)
const form = reactive({ invitationCode: '', username: '', phone: '', password: '', confirmPassword: '' })
const isWorker = computed(() => previewData.value?.targetRole === 'WORKER')
const invalidStatusText = computed(() => ({
  USED: '该邀请码已使用',
  EXPIRED: '该邀请码已过期',
  REVOKED: '该邀请码已撤销',
  LOCKED: '该邀请码已锁定',
  WORKER_PROFILE_NOT_FOUND: '邀请关联的工人档案不存在',
}[previewData.value?.status] || '该邀请码当前不可使用'))
const rules = {
  invitationCode: [{ required: true, message: '请输入邀请码', trigger: 'blur' }],
  username: [
    { required: true, message: '请输入登录账号', trigger: 'blur' },
    { min: 3, message: '登录账号至少 3 个字符', trigger: 'blur' },
    { pattern: /^[A-Za-z0-9_.-]+$/, message: '登录账号只能包含英文、数字、下划线、点和短横线', trigger: 'blur' },
  ],
  phone: [{ required: true, message: '请输入手机号', trigger: 'blur' }, { pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }, { pattern: /^(?=.*[A-Za-z])(?=.*\d).{8,128}$/, message: '密码至少 8 位且包含字母和数字', trigger: 'blur' }],
  confirmPassword: [{ required: true, message: '请再次输入密码', trigger: 'blur' }, { validator: (_, value, done) => value === form.password ? done() : done(new Error('两次密码不一致')), trigger: 'blur' }],
}

function resetPreview() {
  previewData.value = null
}

async function loadPreview() {
  if (!form.invitationCode) return ElMessage.warning('请输入邀请码')
  previewLoading.value = true
  try {
    const response = await previewInvitation(form.invitationCode)
    previewData.value = response.data
    formRef.value?.clearValidate()
  } finally {
    previewLoading.value = false
  }
}

async function submit() {
  if (!previewData.value?.valid) return ElMessage.warning('请先查看并确认邀请信息')
  if (!await formRef.value?.validate().catch(() => false)) return
  loading.value = true
  try {
    const payload = {
      invitationCode: form.invitationCode,
      password: form.password,
      confirmPassword: form.confirmPassword,
    }
    if (!isWorker.value) Object.assign(payload, { username: form.username, phone: form.phone })
    await invitationRegister(payload)
    ElMessage.success('注册成功，请使用新账号登录')
    router.replace('/login')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  const token = String(route.query.token || '')
  if (token) {
    form.invitationCode = token
    await loadPreview()
  }
})
</script>

<style scoped>
.register-page{min-height:100vh;display:grid;place-items:center;padding:32px 16px;background:#eef2f5;box-sizing:border-box}.register-panel{width:min(680px,100%);padding:28px 32px 32px;background:#fff;border:1px solid #dfe4ea;border-radius:8px;box-sizing:border-box}header{position:relative;margin-bottom:22px}header .el-button{position:absolute;left:-12px;top:-8px}.heading{text-align:center}h1{margin:0;font-size:25px}p{margin:8px 0 0;color:#68717d}.token-row{display:grid;grid-template-columns:1fr auto;gap:10px;width:100%}.worker-summary{margin:4px 0 18px}.el-alert{margin-bottom:18px}.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 18px}.identity-fields,.password-fields{margin-top:4px}.submit-button{width:100%;margin-top:4px}
@media(max-width:600px){.register-page{padding:12px}.register-panel{padding:22px 18px}header .el-button{position:static;margin-left:-12px}.heading{margin-top:10px}.token-row,.form-grid{grid-template-columns:1fr}.worker-summary:deep(.el-descriptions__body) table{table-layout:fixed}}
</style>
