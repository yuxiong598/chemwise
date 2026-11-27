<template>
  <div class="login-page">
    <DemoNotice />
    <el-card class="login-card" shadow="always">
      <h2 class="title">化学品智能管理系统</h2>
      <el-radio-group v-model="loginMode" class="login-mode" :disabled="loading" aria-label="登录方式">
        <el-radio-button value="laboratory">实验室登录</el-radio-button>
        <el-radio-button value="password">管理端登录</el-radio-button>
        <el-radio-button value="face">管理端刷脸</el-radio-button>
      </el-radio-group>

      <el-form
        v-if="loginMode !== 'face'"
        ref="formRef"
        :model="form"
        :rules="rules"
        size="large"
        @keyup.enter="handleLogin"
      >
        <el-form-item prop="username">
          <el-input v-model.trim="form.username" :placeholder="loginMode === 'laboratory' ? '请输入实验室账号' : '请输入教师或管理员账号'" :prefix-icon="User" autocomplete="username" clearable />
        </el-form-item>

        <el-form-item prop="password">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="请输入密码"
            :prefix-icon="Lock"
            autocomplete="current-password"
            show-password
          />
        </el-form-item>

        <el-form-item>
          <el-button type="primary" class="login-btn" :loading="loading" @click="handleLogin">
            登 录
          </el-button>
        </el-form-item>
      </el-form>
      <FaceCapture v-else mode="login" :submit-image="faceLogin" @success="acceptFaceLogin" />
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
import { faceLogin } from '@/api/face'
import FaceCapture from '@/components/FaceCapture.vue'
import DemoNotice from '@/components/DemoNotice.vue'
import SiteFooter from '@/components/SiteFooter.vue'

const router = useRouter()
const userStore = useUserStore()

const formRef = ref()
const loading = ref(false)
const loginMode = ref('laboratory')

function acceptFaceLogin(result) {
  userStore.acceptSession(result)
  ElMessage.success('登录成功')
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
    await userStore.login(form.username, form.password, loginMode.value === 'laboratory')
    ElMessage.success('登录成功')
    // 密码登录后在办理业务时验证身份。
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

.login-mode { display: flex; width: 100%; margin: 12px 0 24px; }
.login-mode :deep(.el-radio-button) { flex: 1; }
.login-mode :deep(.el-radio-button__inner) { display: block; }

.login-btn {
  width: 100%;
  height: 46px;
  border-radius: 10px;
  font-size: 16px;
}
.login-card :deep(.el-input__wrapper) { min-height: 44px; box-sizing: border-box; border-radius: 10px; }
.login-card :deep(.el-form-item:last-child) { margin-bottom: 0; }

@media (max-width: 768px) {
  .login-page { background-position: 68% center; }
  .login-card { align-self: center; margin-inline-start: 0; }
}

@media (max-width: 480px) {
  .login-mode :deep(.el-radio-button__inner) { padding-inline: 8px; }
  .login-card :deep(.el-card__body) { padding: 28px 20px; }
  .title { font-size: 22px; }
}
</style>
