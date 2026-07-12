<template>
  <main class="register-page">
    <section class="register-panel">
      <header>
        <el-button text :icon="ArrowLeft" @click="router.push('/login')">返回登录</el-button>
        <div class="heading"><h1>邀请码注册</h1><p>账号角色和业务范围由邀请决定</p></div>
      </header>
      <el-alert type="info" :closable="false" show-icon title="请使用管理员提供的一次性邀请码。邀请码使用后立即失效。" />
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <el-form-item label="邀请码" prop="invitationCode"><el-input v-model.trim="form.invitationCode" size="large" placeholder="粘贴完整邀请码" /></el-form-item>
        <div class="form-grid">
          <el-form-item label="登录账号" prop="username">
            <el-input
              v-model.trim="form.username"
              autocomplete="username"
              placeholder="英文、数字、下划线等，如 chen_zk"
            />
          </el-form-item>
          <el-form-item label="手机号" prop="phone"><el-input v-model.trim="form.phone" inputmode="tel" maxlength="11" /></el-form-item>
          <el-form-item label="密码" prop="password"><el-input v-model="form.password" type="password" show-password autocomplete="new-password" /></el-form-item>
          <el-form-item label="确认密码" prop="confirmPassword"><el-input v-model="form.confirmPassword" type="password" show-password autocomplete="new-password" /></el-form-item>
        </div>
        <el-form-item label="工人账号（仅工人必填）" prop="employeeNo"><el-input v-model.trim="form.employeeNo" placeholder="管理员邀请无需填写" /></el-form-item>
        <el-button class="submit-button" type="primary" size="large" :loading="loading" @click="submit">完成注册</el-button>
      </el-form>
    </section>
  </main>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { invitationRegister } from '@/api'

const router = useRouter()
const formRef = ref()
const loading = ref(false)
const form = reactive({ invitationCode: '', username: '', phone: '', password: '', confirmPassword: '', employeeNo: '' })
const usernamePattern = /^[A-Za-z0-9_.-]+$/
const rules = {
  invitationCode: [{ required: true, message: '请输入邀请码', trigger: 'blur' }],
  username: [
    { required: true, message: '请输入登录账号', trigger: 'blur' },
    { min: 3, message: '登录账号至少 3 个字符', trigger: 'blur' },
    { pattern: usernamePattern, message: '登录账号只能包含英文、数字、下划线、点和短横线', trigger: 'blur' },
  ],
  phone: [{ required: true, message: '请输入手机号', trigger: 'blur' }, { pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }, { pattern: /^(?=.*[A-Za-z])(?=.*\d).{8,128}$/, message: '密码至少 8 位且包含字母和数字', trigger: 'blur' }],
  confirmPassword: [{ required: true, message: '请再次输入密码', trigger: 'blur' }, { validator: (_, value, done) => value === form.password ? done() : done(new Error('两次密码不一致')), trigger: 'blur' }],
}
async function submit() {
  if (!await formRef.value?.validate().catch(() => false)) return
  loading.value = true
  try {
    await invitationRegister({ ...form, employeeNo: form.employeeNo || null })
    ElMessage.success('注册成功，请使用新账号登录')
    router.replace('/login')
  } finally { loading.value = false }
}
</script>

<style scoped>
.register-page { min-height: 100vh; display: grid; place-items: center; padding: 32px 16px; background: #eef2f5; box-sizing: border-box; }
.register-panel { width: min(680px, 100%); padding: 28px 32px 32px; background: #fff; border: 1px solid #dfe4ea; border-radius: 8px; box-sizing: border-box; }
header { position: relative; margin-bottom: 22px; }
header .el-button { position: absolute; left: -12px; top: -8px; }
.heading { text-align: center; }
h1 { margin: 0; font-size: 25px; } p { margin: 8px 0 0; color: #68717d; }
.el-alert { margin-bottom: 22px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 18px; }
.submit-button { width: 100%; margin-top: 4px; }
@media (max-width: 600px) { .register-page { padding: 12px; } .register-panel { padding: 22px 18px; } header .el-button { position: static; margin-left: -12px; } .heading { margin-top: 10px; } .form-grid { grid-template-columns: 1fr; } }
</style>
