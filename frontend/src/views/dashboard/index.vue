<template>
  <div class="dashboard">
    <el-card shadow="never">
      <template #header>快捷操作</template>
      <div class="quick-actions">
        <el-button v-if="userStore.canManageMembers" type="primary" :icon="Download" @click="router.push('/inbound')">化学品入库</el-button>
        <el-button type="primary" :icon="Upload" @click="router.push('/borrow')">化学品领用</el-button>
        <el-button type="success" :icon="RefreshLeft" @click="router.push('/return')">化学品归还</el-button>
        <el-button :icon="DataBoard" @click="router.push('/ledger')">查看台账</el-button>
      </div>
      <p v-if="!userStore.isTerminal && !userStore.userInfo?.face_registered" class="identity-hint">
        {{ userStore.isAdmin ? '当前账号尚未录入人脸。' : '办理业务前需录入人脸，请联系管理员。' }}
        <RouterLink v-if="userStore.isAdmin" to="/system/users">
          前往用户管理
        </RouterLink>
      </p>
    </el-card>
    <PendingChemicalLoans v-if="userStore.activeLaboratory" :key="userStore.activeLaboratory.id" />
    <el-empty v-else-if="userStore.laboratories.length > 1" description="请先选择实验室" />
    <PendingChemicalLoans v-else-if="userStore.isAdmin" />
    <el-empty v-else description="此账号尚未分配实验室，请联系管理员" />
  </div>
</template>

<script setup>
import { DataBoard, Download, RefreshLeft, Upload } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/store/user'
import PendingChemicalLoans from '@/components/PendingChemicalLoans.vue'

const userStore = useUserStore()
const router = useRouter()
</script>

<style scoped>
.dashboard {
  display: grid;
  gap: 20px;
  min-width: 0;
  container-type: inline-size;
}

.quick-actions {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  gap: 14px;
}

.quick-actions :deep(.el-button) {
  min-width: 0;
  min-height: 96px;
  margin-left: 0;
  padding-inline: 12px;
  font-size: 18px;
  white-space: normal;
}

.quick-actions :deep(.el-icon) {
  flex: none;
  font-size: 24px;
}

.identity-hint {
  margin: 12px 0 0;
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 1.6;
}

.identity-hint a {
  color: var(--el-color-primary-dark-2);
}

@container (max-width: 720px) {
  .quick-actions {
    grid-auto-flow: row;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@container (max-width: 380px) {
  .quick-actions {
    grid-template-columns: 1fr;
  }
}
</style>
