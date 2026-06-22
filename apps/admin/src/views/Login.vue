<template>
  <div class="login-container">
    <el-card class="login-card">
      <template #header>
        <div class="login-header">
          <h2>生产培训考试系统</h2>
          <p>负责人管理与工人在线考试</p>
        </div>
      </template>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="0" @submit.prevent="handleLogin">
        <el-form-item prop="username">
          <el-input v-model="form.username" placeholder="用户名" :prefix-icon="User" size="large" />
        </el-form-item>
        <el-form-item prop="password">
          <el-input v-model="form.password" type="password" placeholder="密码" :prefix-icon="Lock" size="large" show-password @keyup.enter="handleLogin" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" size="large" style="width: 100%" :loading="loading" @click="handleLogin">
            登 录
          </el-button>
        </el-form-item>
      </el-form>
      <div class="login-actions">
        <span>还没有账号？</span>
        <el-link type="primary" @click="router.push('/invitation-register')">使用邀请码注册</el-link>
      </div>
      <div class="login-note">系统不开放自由注册，账号须由管理员邀请激活</div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { User, Lock } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()
const formRef = ref()
const loading = ref(false)

const form = reactive({
  username: '',
  password: '',
})

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function handleLogin() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    loading.value = true
    try {
      await userStore.login(form)
      ElMessage.success('登录成功')
      router.push(userStore.mustChangePassword ? '/change-password' : userStore.normalizedRole === 'WORKER' ? '/worker/exams' : '/dashboard')
    } catch (e) {
      // 错误已在拦截器处理
    } finally {
      loading.value = false
    }
  })
}
</script>

<style scoped>
.login-container {
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #eef2f5;
}
.login-card {
  width: 420px;
}
.login-header {
  text-align: center;
}
.login-header h2 {
  margin-bottom: 8px;
  color: #303133;
}
.login-header p {
  color: #909399;
  font-size: 14px;
}
.login-note {
  text-align: center;
  color: #606266;
  font-size: 13px;
  border-top: 1px solid #ebeef5;
  padding-top: 16px;
}
.login-actions { display: flex; justify-content: center; gap: 8px; margin: 4px 0 16px; color: #606266; font-size: 14px; }

@media (max-width: 768px) {
  .login-container {
    align-items: stretch;
    padding: 24px 12px;
  }

  .login-card {
    align-self: center;
    width: 100%;
    max-width: 420px;
  }

  .login-header h2 {
    font-size: 20px;
    line-height: 1.35;
  }
}
</style>
