<template>
  <div class="login-page">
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
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import { useUserStore } from '@/store/user'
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
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #1f4e79 0%, #2d8cf0 100%);
}

.login-card {
  width: 400px;
  padding: 10px 20px;
  border-radius: 8px;
}

.title {
  margin: 10px 0 4px;
  text-align: center;
  color: #303133;
}

.subtitle {
  margin: 0 0 24px;
  text-align: center;
  color: #909399;
  font-size: 14px;
}

.login-btn {
  width: 100%;
}
.login-modes { margin-bottom: 20px; }
</style>
