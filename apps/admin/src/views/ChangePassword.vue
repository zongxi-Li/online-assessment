<template>
  <main class="password-page">
    <section class="password-panel">
      <h1>设置新密码</h1>
      <p>首次登录需要修改初始密码后才能继续使用系统。</p>
      <el-alert title="新密码至少 12 位，并包含大写字母、小写字母、数字和特殊字符。" type="warning" :closable="false" show-icon />
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <el-form-item label="当前密码" prop="currentPassword">
          <el-input v-model="form.currentPassword" type="password" show-password autocomplete="current-password" />
        </el-form-item>
        <el-form-item label="新密码" prop="newPassword">
          <el-input v-model="form.newPassword" type="password" show-password autocomplete="new-password" />
        </el-form-item>
        <el-form-item label="确认新密码" prop="confirmPassword">
          <el-input v-model="form.confirmPassword" type="password" show-password autocomplete="new-password" @keyup.enter="submit" />
        </el-form-item>
        <el-button type="primary" size="large" :loading="loading" @click="submit">确认修改</el-button>
      </el-form>
    </section>
  </main>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { changePassword } from '@/api'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()
const formRef = ref()
const loading = ref(false)
const form = reactive({ currentPassword: '', newPassword: '', confirmPassword: '' })
const strongPassword = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{12,128}$/
const rules = {
  currentPassword: [{ required: true, message: '请输入当前密码', trigger: 'blur' }],
  newPassword: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { pattern: strongPassword, message: '密码强度不符合要求', trigger: 'blur' },
  ],
  confirmPassword: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    { validator: (_, value, callback) => value === form.newPassword ? callback() : callback(new Error('两次输入的新密码不一致')), trigger: 'blur' },
  ],
}

async function submit() {
  if (!await formRef.value?.validate().catch(() => false)) return
  loading.value = true
  try {
    await changePassword(form)
    await userStore.fetchUserInfo()
    ElMessage.success('密码修改成功')
    router.replace(userStore.normalizedRole === 'WORKER' ? '/worker/exams' : '/dashboard')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.password-page{min-height:100vh;display:grid;place-items:center;padding:24px;background:#eef2f5}.password-panel{width:min(440px,100%);padding:32px;background:#fff;border:1px solid #dfe4ea;border-radius:8px;box-shadow:0 10px 30px rgba(31,45,61,.08)}h1{margin:0 0 8px;font-size:24px}p{margin:0 0 20px;color:#606266;line-height:1.6}.el-alert{margin-bottom:20px}.el-button{width:100%;margin-top:4px}@media(max-width:600px){.password-page{padding:12px}.password-panel{padding:24px 18px}}
</style>
