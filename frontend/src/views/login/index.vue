<template>
  <div class="login-page">
    <DemoNotice />
    <el-card class="login-card" shadow="always">
      <h2 class="title">化学品智能管理系统</h2>
      <p class="subtitle">用户登录</p>

      <el-radio-group v-model="loginMode" class="login-modes">
        <el-radio-button value="password">账号密码登录</el-radio-button>
        <el-radio-button value="face">刷脸登录</el-radio-button>
      </el-radio-group>

      <el-form
        v-if="loginMode === 'password'"
        ref="formRef"
        :model="form"
        :rules="rules"
        size="large"
        @keyup.enter="handleLogin"
      >
        <el-form-item prop="username">
          <el-input v-model.trim="form.username" placeholder="请输入用户名" :prefix-icon="User" clearable />
        </el-form-item>

        <el-form-item prop="password">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="请输入密码"
            :prefix-icon="Lock"
            show-password
          />
        </el-form-item>

        <el-form-item>
          <el-button type="primary" class="login-btn" :loading="loading" @click="handleLogin">
            登 录
          </el-button>
        </el-form-item>
      </el-form>
      <FaceCapture v-else mode="login" @success="acceptFaceLogin" />
    </el-card>
    <SiteFooter />
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import { useUserStore } from '@/store/user'
import DemoNotice from '@/components/DemoNotice.vue'
import SiteFooter from '@/components/SiteFooter.vue'
import FaceCapture from '@/components/FaceCapture.vue'

const router = useRouter()
const userStore = useUserStore()

const formRef = ref()
const loading = ref(false)
const loginMode = ref('password')

function acceptFaceLogin(result) {
  userStore.acceptSession(result)
  ElMessage.success('刷脸登录成功，本次身份已验证')
  router.replace('/dashboard')
}

const form = reactive({
  username: '',
  password: ''
})

// 表单校验规则
const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }]
}

async function handleLogin() {
  if (loading.value) return
  // 表单校验不通过时 validate 会抛异常，这里直接返回
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  try {
    await userStore.login(form.username, form.password)
    ElMessage.success('登录成功')
    // 密码登录先到首页，验证身份后才可办理出入库。
    router.replace('/dashboard')
  } catch {
    // 错误提示已由 request.js 统一弹出，这里只清空密码
    form.password = ''
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  box-sizing: border-box;
  min-height: 100vh;
  padding: 20px 24px 24px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 24px;
  background: #dedee2 url('@/assets/login-background.jpg') center / cover no-repeat;
}

.login-card {
  width: 440px;
  max-width: 100%;
  margin-block: auto;
  margin-inline-start: clamp(0px, calc(12vw - 24px), 156px);
  border: 1px solid rgba(255, 255, 255, 0.85);
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(12px);
  box-shadow: 0 18px 60px rgba(38, 45, 59, 0.13);
}

.login-card :deep(.el-card__body) { padding: 36px 32px; }

.title {
  margin: 0 0 10px;
  text-align: center;
  color: #263244;
  font-size: 26px;
  font-weight: 600;
  letter-spacing: 0.02em;
}

.subtitle {
  margin: 0 0 28px;
  text-align: center;
  color: #7c8797;
  font-size: 14px;
}

.login-btn {
  width: 100%;
  height: 46px;
  border-radius: 10px;
  font-size: 16px;
}
.login-modes { display: flex; width: 100%; margin-bottom: 28px; }
.login-modes :deep(.el-radio-button) { flex: 1; }
.login-modes :deep(.el-radio-button__inner) { display: block; padding: 12px 8px; }
.login-card :deep(.el-input__wrapper) { min-height: 44px; box-sizing: border-box; border-radius: 10px; }
.login-card :deep(.el-form-item:last-child) { margin-bottom: 0; }
.login-card :deep(.face-capture > p) { font-size: 13px; line-height: 1.7; color: #657184; }
.login-card :deep(.face-capture .actions) { flex-wrap: wrap; }

@media (max-width: 768px) {
  .login-page { background-position: 68% center; }
  .login-card { align-self: center; margin-inline-start: 0; }
}

@media (max-width: 480px) {
  .login-card :deep(.el-card__body) { padding: 28px 20px; }
  .title { font-size: 22px; }
}
</style>
