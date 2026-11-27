<template>
  <el-card shadow="never">
    <template #header>
      <div class="toolbar">
        <span>实验室管理</span>
        <el-button type="primary" :disabled="actionsBusy" @click="openCreate">新增实验室</el-button>
      </div>
    </template>
    <el-table v-loading="loading" :data="laboratories" row-key="id" empty-text="暂无实验室" border>
      <el-table-column prop="name" label="实验室名称" />
      <el-table-column prop="account_username" label="登录账号" min-width="145" show-overflow-tooltip>
        <template #default="{ row }">{{ row.account_username || '—' }}</template>
      </el-table-column>
      <el-table-column label="账号状态" width="100">
        <template #default="{ row }">
          <el-tag :type="row.account_enabled ? 'success' : 'info'">
            {{ row.account_username ? (row.account_enabled ? '启用' : '禁用') : '未设置' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="365">
        <template #default="{ row }">
          <div class="laboratory-actions">
            <el-button link type="primary" :disabled="actionsBusy" @click="openAccount(row)">
              {{ row.account_username ? '修改账号' : '设置登录账号' }}
            </el-button>
            <el-button v-if="row.account_username" class="reset-action" link type="primary"
                       :disabled="actionsBusy" @click="openAccount(row, true)">重置密码</el-button>
            <el-button v-if="row.account_username" class="status-action" link :type="row.account_enabled ? 'danger' : 'success'"
                       :disabled="actionsBusy" @click="toggleAccount(row)">{{ row.account_enabled ? '禁用' : '启用' }}</el-button>
            <el-button class="delete-action" link type="danger" :disabled="actionsBusy"
                       @click="removeLaboratory(row)">删除实验室</el-button>
          </div>
        </template>
      </el-table-column>
    </el-table>
  </el-card>
  <el-dialog v-model="createVisible" title="新增实验室" width="min(460px, 90vw)"
             :close-on-click-modal="false" :close-on-press-escape="!creating" :show-close="!creating"
             @closed="createForm.password = ''">
    <el-form label-width="auto" :disabled="creating" @submit.prevent="addLaboratory">
      <el-form-item label="实验室名称" required><el-input v-model.trim="createForm.name" maxlength="80" /></el-form-item>
      <el-form-item label="登录账号"><el-input v-model.trim="createForm.username" maxlength="50" autocomplete="off" /></el-form-item>
      <el-form-item label="登录密码"><el-input v-model="createForm.password" type="password" show-password autocomplete="new-password" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="creating" @click="createVisible = false">取消</el-button>
      <el-button type="primary" :loading="creating" @click="addLaboratory">保存</el-button>
    </template>
  </el-dialog>
  <el-dialog v-model="accountVisible" :title="`${resettingPassword ? '重置密码' : '设置登录账号'} · ${accountLab?.name || ''}`" width="min(460px, 90vw)"
             :close-on-click-modal="false" :close-on-press-escape="!savingAccount" :show-close="!savingAccount"
             @closed="accountForm.password = ''">
    <el-form label-width="90px" @submit.prevent="saveAccount">
      <el-form-item label="登录账号" :required="!resettingPassword">
        <span v-if="resettingPassword">{{ accountForm.username }}</span>
        <el-input v-else v-model.trim="accountForm.username" maxlength="50" autocomplete="off" />
      </el-form-item>
      <el-form-item label="新密码" required><el-input v-model="accountForm.password" type="password" show-password autocomplete="new-password" /></el-form-item>
    </el-form>
    <p class="account-tip">设置新密码后，该实验室已登录的终端需要重新登录。</p>
    <template #footer>
      <el-button :disabled="savingAccount" @click="accountVisible = false">取消</el-button>
      <el-button type="primary" :loading="savingAccount" @click="saveAccount">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createLaboratory, deleteLaboratory, getLaboratories, getLaboratoryAccount,
  resetLaboratoryPassword, saveLaboratoryAccount, setLaboratoryAccountStatus
} from '@/api/laboratory'
import { useUserStore } from '@/store/user'

const userStore = useUserStore()
const laboratories = ref([]), loading = ref(false), creating = ref(false), deleting = ref(false)
const createVisible = ref(false)
const createForm = reactive({ name: '', username: '', password: '' })
const accountLab = ref(null), accountVisible = ref(false), openingId = ref(null), savingAccount = ref(false)
const resettingPassword = ref(false), changingStatus = ref(false)
const accountForm = reactive({ username: '', password: '' })
const actionsBusy = computed(() => deleting.value || creating.value || openingId.value !== null
  || savingAccount.value || changingStatus.value)

function validateAccount(username, password) {
  if (!username || !password.trim() || [...password].length < 6 || new TextEncoder().encode(password).length > 72) {
    ElMessage.warning('请输入登录账号和至少 6 个字符且不超过 72 字节的密码')
    return false
  }
  return true
}

async function openAccount(laboratory, resetPassword = false) {
  if (actionsBusy.value) return
  openingId.value = laboratory.id
  try {
    const account = await getLaboratoryAccount(laboratory.id)
    accountLab.value = laboratory
    resettingPassword.value = resetPassword && !!account
    Object.assign(accountForm, { username: account?.username || '', password: '' })
    accountVisible.value = true
  } catch { /* 请求层统一提示。 */ }
  finally { openingId.value = null }
}

async function saveAccount() {
  if (savingAccount.value) return
  const { username, password } = accountForm
  if (!validateAccount(username, password)) return
  savingAccount.value = true
  try {
    if (resettingPassword.value) await resetLaboratoryPassword(accountLab.value.id, password)
    else await saveLaboratoryAccount(accountLab.value.id, { username, password })
    accountVisible.value = false
    ElMessage.success(resettingPassword.value ? '密码已重置' : '实验室登录账号已保存')
    await loadLaboratories()
  } catch { /* 请求层统一提示。 */ }
  finally { savingAccount.value = false }
}

async function toggleAccount(laboratory) {
  if (actionsBusy.value) return
  changingStatus.value = true
  const enable = !laboratory.account_enabled
  const action = enable ? '启用' : '禁用'
  try {
    if (!enable) {
      await ElMessageBox.confirm(
        `禁用「${laboratory.name}」的登录账号？已登录的终端会失效。`,
        '禁用实验室账号', { type: 'warning', confirmButtonText: '禁用', cancelButtonText: '取消' }
      )
    }
    await setLaboratoryAccountStatus(laboratory.id, enable)
    ElMessage.success(`实验室账号已${action}`)
    await loadLaboratories()
  } catch { /* 请求层统一提示。 */ }
  finally { changingStatus.value = false }
}

async function loadLaboratories() {
  loading.value = true
  try {
    laboratories.value = await getLaboratories()
  } catch { /* 请求层统一提示。 */ }
  finally { loading.value = false }
}

function openCreate() {
  Object.assign(createForm, { name: '', username: '', password: '' })
  createVisible.value = true
}

async function addLaboratory() {
  if (creating.value || deleting.value) return
  const { name, username, password } = createForm
  if (!name) {
    ElMessage.warning('请输入实验室名称')
    return
  }
  const account = username || password ? { username, password } : null
  if (account && !validateAccount(username, password)) return
  creating.value = true
  try {
    await createLaboratory({ name, account })
    createVisible.value = false
    ElMessage.success('实验室已新增')
    await Promise.all([loadLaboratories(), userStore.fetchUserInfo()])
  } catch { /* 请求层统一提示。 */ }
  finally { creating.value = false }
}

async function removeLaboratory(laboratory) {
  if (actionsBusy.value) return
  deleting.value = true
  try {
    await ElMessageBox.confirm(
      `删除「${laboratory.name}」会移除其成员关系、实验室登录账号和天平配置。`,
      '删除实验室', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
    await deleteLaboratory(laboratory.id)
    ElMessage.success('实验室已删除')
    await Promise.all([loadLaboratories(), userStore.fetchUserInfo()])
  } catch { /* 请求层统一提示，取消时关闭对话框。 */ }
  finally { deleting.value = false }
}

onMounted(loadLaboratories)
</script>

<style scoped>
.toolbar { display: flex; align-items: center; justify-content: space-between; }
.laboratory-actions {
  display: grid;
  grid-template-columns: 94px 68px 44px 76px;
  gap: 8px;
  align-items: center;
  justify-items: start;
}
.laboratory-actions > :deep(.el-button) { margin-left: 0; }
.reset-action { grid-column: 2; }
.status-action { grid-column: 3; }
.delete-action { grid-column: 4; }
.account-tip { color: var(--el-text-color-secondary); font-size: 14px; }
</style>
