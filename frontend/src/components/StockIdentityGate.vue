<template>
  <div v-if="!verified" class="identity-gate">
    <el-alert :title="operation ? '请先刷脸确认本次操作' : '请先刷脸验证本人身份'" type="info" :closable="false" show-icon />
    <FaceCapture v-if="userStore.isTerminal || userStore.userInfo?.face_registered" mode="verify"
                 :submit-image="operation ? submitStockFace : undefined" @success="acceptVerification" />
    <p v-else>此账号尚未录入人脸，请联系管理员录入。</p>
  </div>
  <template v-else>
    <p v-if="operation && verification && !completed" class="verified-person">
      办理人 {{ operatorName || userStore.userInfo?.real_name || userStore.userInfo?.username }}
    </p>
    <slot />
  </template>
</template>

<script setup>
import { ElMessage } from 'element-plus'
import { computed } from 'vue'
import { verifyStockFace } from '@/api/face'
import { useUserStore } from '@/store/user'
import FaceCapture from '@/components/FaceCapture.vue'
const props = defineProps({ operation: String, verification: String, completed: Boolean, operatorName: String })
const emit = defineEmits(['verified'])
const userStore = useUserStore()
const verified = computed(() => props.operation ? props.verification || props.completed : userStore.faceVerified)
const submitStockFace = image => verifyStockFace(props.operation, image)
function acceptVerification(result) {
  if (props.operation) emit('verified', result.verification, result.operator_name)
  else userStore.acceptSession(result)
  ElMessage.success('身份验证成功，可以继续本次操作')
}
</script>

<style scoped>
.identity-gate { max-width: 820px; margin: 24px auto; }
.verified-person { margin: 0 0 12px; color: var(--el-text-color-regular); font-size: 14px; }
</style>
