<template>
  <div v-if="!userStore.faceVerified" class="identity-gate">
    <el-alert title="请先完成人脸验证，验证后可继续本页操作" type="info" :closable="false" show-icon />
    <FaceCapture v-if="userStore.userInfo?.face_registered" mode="verify" @success="acceptVerification" />
    <p v-else>此账号尚未录入人脸，请联系管理员录入。</p>
  </div>
  <slot v-else />
</template>

<script setup>
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/store/user'
import FaceCapture from '@/components/FaceCapture.vue'
const userStore = useUserStore()
function acceptVerification(result) {
  userStore.acceptSession(result)
  ElMessage.success('身份验证成功，可以继续本次操作')
}
</script>

<style scoped>
.identity-gate { max-width: 820px; margin: 24px auto; }
</style>
