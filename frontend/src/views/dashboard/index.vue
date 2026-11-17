<template>
  <div>
    <DemoNotice class="dashboard-notice" />
    <el-card shadow="never">
      <template #header>
        <span>欢迎使用化学品智能管理系统</span>
      </template>

      <el-descriptions v-if="userInfo" :column="2" border>
        <el-descriptions-item label="用户名">{{ userInfo.username }}</el-descriptions-item>
        <el-descriptions-item label="姓名">{{ userInfo.real_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="角色">
          <el-tag>{{ userStore.roleLabel }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="人脸录入">
          <el-tag :type="userInfo.face_registered ? 'success' : 'info'">
            {{ userInfo.face_registered ? '已录入' : '未录入' }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="注册时间">{{ userInfo.created_at }}</el-descriptions-item>
      </el-descriptions>
    </el-card>
    <el-card shadow="never" class="identity-card">
      <template #header>人脸识别 · 本次登录身份验证</template>
      <p>当前操作人：<strong>{{ userInfo?.real_name || userInfo?.username }}</strong></p>
      <el-alert v-if="userStore.faceVerified" type="success" :closable="false"
        :title="userStore.loginMethod === 'face' ? '已通过刷脸登录，无需再次验证' : '本次登录已验证，办理多次出入库无需重复刷脸'" />
      <template v-else>
        <el-alert type="info" title="请先在首页验证当前账号身份，验证后才能办理出入库" :closable="false" />
        <template v-if="!userInfo?.face_registered">
          <p>此账号尚未录入人脸，请联系管理员在“系统管理 → 用户管理”中录入。</p>
          <el-button v-if="userStore.isAdmin" @click="router.push('/system/users')">前往用户管理录入人脸</el-button>
        </template>
        <FaceCapture v-else :key="userInfo.id" mode="verify" @success="acceptVerification" />
      </template>
      <div class="quick-actions">
        <el-button v-if="userStore.isAdmin" type="primary" @click="router.push('/inbound')">化学品入库</el-button>
        <el-button type="primary" @click="router.push('/borrow')">化学品领用</el-button>
        <el-button type="success" @click="router.push('/return')">化学品归还</el-button>
      </div>
    </el-card>
    <PendingChemicalLoans />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useUserStore } from '@/store/user'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import DemoNotice from '@/components/DemoNotice.vue'
import FaceCapture from '@/components/FaceCapture.vue'
import PendingChemicalLoans from '@/components/PendingChemicalLoans.vue'

const userStore = useUserStore()
const userInfo = computed(() => userStore.userInfo)
const router = useRouter()
function acceptVerification(result) { userStore.acceptSession(result); ElMessage.success('身份验证成功，本次登录可办理出入库') }
</script>

<style scoped>
.dashboard-notice { margin-bottom: 12px; }
.identity-card { margin-top: 20px; }
.quick-actions { display: flex; gap: 12px; margin-top: 16px; }
</style>
