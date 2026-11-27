<template>
  <el-card shadow="never">
    <template #header>实验室成员管理</template>
    <el-empty v-if="!laboratoryId" description="暂无实验室">
      <RouterLink to="/system/laboratories">前往实验室管理新增实验室</RouterLink>
    </el-empty>
    <StockIdentityGate v-else-if="!mayView" />
    <template v-else>
      <el-form inline @submit.prevent="saveMember">
        <el-form-item label="人员">
          <el-select
            v-model="selectedUser"
            class="member-select"
            value-key="user_id"
            filterable remote clearable
            placeholder="输入姓名搜索"
            :disabled="saving || !laboratoryId"
            :loading="searching"
            :remote-method="searchMembers"
            @change="selectMember"
            :no-data-text="searchMessage"
            :no-match-text="searchMessage"
          >
            <el-option
              v-for="person in memberOptions"
              :key="person.user_id"
              :value="person"
              :label="memberLabel(person)"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="实验室角色">
          <el-select v-model="role" :disabled="saving">
            <el-option label="学生" value="student" />
            <el-option label="老师" value="teacher" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="saving" :disabled="!laboratoryId || !selectedUser">
            保存成员
          </el-button>
        </el-form-item>
      </el-form>
      <el-table v-loading="loadingMembers" :data="members" row-key="user_id" border>
        <el-table-column prop="real_name" label="姓名" min-width="110" />
        <el-table-column prop="username" label="用户名" min-width="130" />
        <el-table-column prop="user_no" label="学号/工号" min-width="130" />
        <el-table-column label="实验室角色" width="125">
          <template #default="{ row }">{{ row.role === 'teacher' ? '老师' : '学生' }}</template>
        </el-table-column>
        <el-table-column label="人脸" width="100">
          <template #default="{ row }">{{ row.face_registered ? '已录入' : '未录入' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="210">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="saving" @click="editRole(row)">调整角色</el-button>
            <el-button link type="danger" :disabled="saving || row.has_pending_loans" @click="removeMember(row)">移出</el-button>
            <span v-if="row.has_pending_loans" class="pending-loans">有未归还</span>
          </template>
        </el-table-column>
      </el-table>
    </template>
  </el-card>
  <el-dialog v-model="confirmationVisible" title="刷脸确认成员变更" destroy-on-close width="min(700px, 95vw)"
             :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
    <p v-if="pendingChange">{{ pendingChange.label }}</p>
    <FaceCapture v-if="confirmationVisible" :submit-image="submitConfirmation" @success="finishChange" />
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getLaboratoryMembers, removeLaboratoryMember, searchLaboratoryMemberCandidates, setLaboratoryMember
} from '@/api/laboratory'
import { useUserStore } from '@/store/user'
import FaceCapture from '@/components/FaceCapture.vue'
import StockIdentityGate from '@/components/StockIdentityGate.vue'

const userStore = useUserStore()
const laboratoryId = computed(() => userStore.activeLaboratory?.id)
const mayView = computed(() => userStore.isAdmin || (userStore.isTeacher && userStore.faceVerified))
const members = ref([]), selectedUser = ref(null), role = ref('student')
const loadingMembers = ref(false), saving = ref(false)
const confirmationVisible = ref(false), pendingChange = ref(null)
const candidates = ref([]), searchName = ref(''), searchMessage = ref('请输入姓名'), searching = ref(false)
const memberOptions = computed(() => {
  const selected = selectedUser.value
  return !searchName.value && selected ? [selected] : candidates.value
})
let listRequest = 0
let searchRequest = 0

async function loadMembers() {
  const requestId = ++listRequest
  loadingMembers.value = true
  try {
    const result = await getLaboratoryMembers(laboratoryId.value)
    if (requestId === listRequest) members.value = result
  } catch { /* 请求层统一提示。 */ }
  finally {
    if (requestId === listRequest) loadingMembers.value = false
  }
}

watch([laboratoryId, mayView], ([id, verified]) => {
  listRequest++
  members.value = []
  selectedUser.value = null
  void searchMembers('')
  role.value = 'student'
  if (id && verified) void loadMembers()
}, { immediate: true })

function editRole(member) {
  void searchMembers('')
  selectedUser.value = member
  role.value = member.role
}

function selectMember(person) {
  const existing = members.value.find(member => member.user_id === person?.user_id)
  role.value = existing?.role || (person?.account_role === 'teacher' ? 'teacher' : 'student')
}

function memberLabel(person) {
  return [person.real_name, person.username, person.user_no].filter(Boolean).join(' · ')
}

async function searchMembers(query) {
  const name = query.trim()
  const requestId = ++searchRequest
  searchName.value = name
  candidates.value = []
  searchMessage.value = name ? '未找到匹配的人员' : '请输入姓名'
  searching.value = Boolean(name)
  if (!name) return
  try {
    const result = await searchLaboratoryMemberCandidates(laboratoryId.value, name)
    if (requestId === searchRequest) candidates.value = result
  } catch {
    if (requestId === searchRequest) searchMessage.value = '搜索失败，请重新输入姓名'
  } finally {
    if (requestId === searchRequest) searching.value = false
  }
}

async function saveMember() {
  if (!laboratoryId.value || !selectedUser.value || saving.value) return
  const id = laboratoryId.value, userId = selectedUser.value.user_id, newRole = role.value
  await requestChange(`保存「${memberLabel(selectedUser.value)}」的实验室角色`,
    image => setLaboratoryMember(id, userId, newRole, image))
}

async function removeMember(person) {
  const id = laboratoryId.value
  try {
    await ElMessageBox.confirm(`将「${memberLabel(person)}」移出本实验室？`, '移出成员', { type: 'warning' })
  } catch { return }
  await requestChange(`移出「${memberLabel(person)}」`, image => removeLaboratoryMember(id, person.user_id, image))
}

async function requestChange(label, submit) {
  if (saving.value) return
  pendingChange.value = { label, submit }
  if (!userStore.isAdmin) {
    confirmationVisible.value = true
    return
  }
  try {
    await submitConfirmation()
    await finishChange()
  } catch { /* 请求层统一提示。 */ }
}

async function submitConfirmation(image) {
  saving.value = true
  try { return await pendingChange.value.submit(image) }
  finally { saving.value = false }
}

async function finishChange() {
  confirmationVisible.value = false
  pendingChange.value = null
  selectedUser.value = null
  void searchMembers('')
  role.value = 'student'
  ElMessage.success('实验室成员已更新')
  await userStore.fetchUserInfo()
  if (userStore.canManageMembers) await loadMembers()
}
</script>

<style scoped>
.el-select { width: 200px; }
.member-select { width: 300px; }
.pending-loans { margin-left: 8px; color: var(--el-text-color-secondary); font-size: 12px; }
</style>
