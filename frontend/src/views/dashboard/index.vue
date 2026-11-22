<template>
  <div class="dashboard">
    <section aria-labelledby="quick-actions-title">
      <h1 id="quick-actions-title">快捷操作</h1>
      <div class="quick-actions">
        <RouterLink v-for="action in actions" :key="action.path" :to="action.path" class="quick-action">
          <el-icon class="action-icon" :size="26"><component :is="action.icon" /></el-icon>
          <span>{{ action.label }}</span>
          <el-icon class="action-arrow" aria-hidden="true"><ArrowRight /></el-icon>
        </RouterLink>
      </div>
      <p v-if="!userStore.faceVerified" class="identity-hint">
        {{ userStore.userInfo?.face_registered
          ? '办理业务时，请在操作页完成人脸验证。'
          : userStore.isAdmin ? '当前账号尚未录入人脸。' : '办理业务前需录入人脸，请联系管理员。' }}
        <RouterLink v-if="userStore.isAdmin && !userStore.userInfo?.face_registered" to="/system/users">
          前往用户管理
        </RouterLink>
      </p>
    </section>
    <PendingChemicalLoans />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { ArrowRight, DataBoard, Download, RefreshLeft, Upload } from '@element-plus/icons-vue'
import { useUserStore } from '@/store/user'
import PendingChemicalLoans from '@/components/PendingChemicalLoans.vue'

const userStore = useUserStore()
const actions = computed(() => [
  ...(userStore.isAdmin ? [{ path: '/inbound', label: '入库', icon: Download }] : []),
  { path: '/borrow', label: '领用', icon: Upload },
  { path: '/return', label: '归还', icon: RefreshLeft },
  { path: '/ledger', label: '查看台账', icon: DataBoard }
])
</script>

<style scoped>
.dashboard {
  display: grid;
  gap: 28px;
  min-width: 0;
  padding: 8px 8px 0;
  container-type: inline-size;
}

h1 {
  margin: 0 0 16px;
  color: #182334;
  font-size: 24px;
  line-height: 1.4;
}

.quick-actions {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  gap: 14px;
}

.quick-action {
  display: flex;
  align-items: center;
  gap: 14px;
  box-sizing: border-box;
  min-height: 96px;
  padding: 16px;
  border: 1px solid #dce3ec;
  border-radius: 10px;
  background: #fff;
  color: #182334;
  font-size: 16px;
  font-weight: 600;
  text-decoration: none;
}

.quick-action:hover,
.quick-action:focus-visible {
  border-color: var(--el-color-primary);
  color: var(--el-color-primary-dark-2);
}

.quick-action:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}

.action-icon {
  flex: none;
  width: 48px;
  height: 48px;
  border-radius: 10px;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary-dark-2);
}

.action-arrow {
  flex: none;
  margin-left: auto;
  color: #687588;
}

.identity-hint {
  margin: 12px 0 0;
  color: #515d6d;
  font-size: 13px;
  line-height: 1.6;
}

.identity-hint a {
  color: var(--el-color-primary-dark-2);
}

@container (max-width: 760px) {
  .quick-actions {
    grid-auto-flow: row;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@container (max-width: 360px) {
  .quick-actions {
    grid-template-columns: 1fr;
  }
}
</style>
