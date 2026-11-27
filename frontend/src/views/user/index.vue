<template>
  <el-card shadow="never">
    <template #header>
      <div class="toolbar"><span>用户管理</span><el-button type="primary" @click="openForm()">新增用户</el-button></div>
    </template>
    <el-tabs :model-value="filters.role || 'all'" @tab-change="changeRole">
      <el-tab-pane label="全部" name="all" />
      <el-tab-pane label="学生" name="student" />
      <el-tab-pane label="教师" name="teacher" />
      <el-tab-pane label="管理员" name="admin" />
    </el-tabs>
    <el-form inline @submit.prevent="search">
      <el-form-item label="关键字"><el-input v-model.trim="filters.keyword" clearable maxlength="50" placeholder="用户名、姓名、学号/工号" /></el-form-item>
      <el-form-item label="状态"><el-select v-model="filters.status" clearable placeholder="全部" style="width: 120px"><el-option label="启用" :value="1" /><el-option label="禁用" :value="0" /></el-select></el-form-item>
      <el-form-item label="实验室">
        <el-select v-model="filters.laboratory_id" filterable clearable placeholder="全部实验室" style="width: 180px">
          <el-option v-for="laboratory in laboratories" :key="laboratory.id" :label="laboratory.name" :value="laboratory.id" />
        </el-select>
      </el-form-item>
      <el-form-item><el-button type="primary" native-type="submit">查询</el-button><el-button @click="resetSearch">重置</el-button></el-form-item>
    </el-form>
    <el-table v-loading="loading" :data="list" border stripe>
      <el-table-column prop="username" label="用户名" min-width="130" />
      <el-table-column prop="real_name" label="姓名" min-width="110" />
      <el-table-column prop="user_no" label="学号/工号" min-width="140" />
      <el-table-column label="角色" width="100"><template #default="{ row }">{{ ROLE_LABELS[row.role] }}</template></el-table-column>
      <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag :type="row.status === 1 ? 'success' : 'info'">{{ row.status === 1 ? '启用' : '禁用' }}</el-tag></template></el-table-column>
      <el-table-column label="创建时间" min-width="170"><template #default="{ row }">{{ formatDateTime(row.created_at) }}</template></el-table-column>
      <el-table-column label="人脸" width="90"><template #default="{ row }">{{ row.face_registered ? '已录入' : '未录入' }}</template></el-table-column>
      <el-table-column label="操作" width="450" fixed="right"><template #default="{ row }">
        <div class="user-actions">
          <el-button class="edit-action" link type="primary" @click="openForm(row)">编辑</el-button>
          <el-button v-if="row.role !== 'student'" class="password-action" link type="primary" @click="openPassword(row)">重置密码</el-button>
          <el-button class="status-action" link :type="row.status === 1 ? 'danger' : 'success'" :disabled="row.id === userStore.userInfo?.id || busyId === row.id" @click="toggleStatus(row)">{{ row.status === 1 ? '禁用' : '启用' }}</el-button>
          <el-button class="enroll-face-action" link type="primary" :disabled="row.status !== 1" @click="openFace(row)">{{ row.face_registered ? '重新录入人脸' : '录入人脸' }}</el-button>
          <el-button v-if="row.face_registered" class="delete-face-action" link type="danger" :disabled="busyId === row.id" @click="deleteFace(row)">删除人脸</el-button>
          <el-dropdown class="more-actions" :disabled="busyId === row.id" @command="removeUser(row)">
            <el-button link type="primary" :disabled="busyId === row.id">更多</el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="delete" :disabled="row.id === userStore.userInfo?.id">删除用户</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </template></el-table-column>
    </el-table>
    <el-pagination v-model:current-page="page" v-model:page-size="size" class="pagination" :total="total" :page-sizes="[10, 20, 50]" layout="total, sizes, prev, pager, next" @current-change="fetchList" @size-change="search" />
  </el-card>

  <el-dialog v-model="formVisible" :title="editingId ? '编辑用户' : '新增用户'" width="500px" :close-on-click-modal="false" :before-close="closeForm">
    <el-form ref="formRef" :model="form" :rules="rules" label-width="100px" @submit.prevent="save">
      <el-form-item label="用户名" prop="username"><el-input v-model.trim="form.username" maxlength="50" autocomplete="off" /></el-form-item>
      <el-form-item label="姓名" prop="real_name"><el-input v-model.trim="form.real_name" maxlength="50" /></el-form-item>
      <el-form-item label="学号/工号"><el-input v-model.trim="form.user_no" maxlength="30" placeholder="选填，不可重复" /></el-form-item>
      <el-form-item label="角色" prop="role"><el-select v-model="form.role" :disabled="editingId === userStore.userInfo?.id"><el-option v-for="(label, value) in ROLE_LABELS" :key="value" :label="label" :value="value" /></el-select></el-form-item>
      <el-form-item v-if="!editingId && form.role !== 'student'" label="初始密码" prop="password"><el-input v-model="form.password" type="password" show-password autocomplete="new-password" /></el-form-item>
    </el-form>
    <template #footer><el-button :disabled="saving" @click="formVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
  </el-dialog>

  <el-dialog v-model="passwordVisible" :title="`重置密码：${passwordUser?.username || ''}`" width="460px" :close-on-click-modal="false" :before-close="closePassword">
    <el-form ref="passwordRef" :model="passwordForm" :rules="passwordRules" label-width="90px" @submit.prevent="savePassword">
      <el-form-item label="新密码" prop="password"><el-input v-model="passwordForm.password" type="password" show-password autocomplete="new-password" /></el-form-item>
      <el-form-item label="确认密码" prop="confirm"><el-input v-model="passwordForm.confirm" type="password" show-password autocomplete="new-password" /></el-form-item>
    </el-form>
    <template #footer><el-button :disabled="savingPassword" @click="passwordVisible = false">取消</el-button><el-button type="primary" :loading="savingPassword" @click="savePassword">重置密码</el-button></template>
  </el-dialog>

  <el-dialog v-model="faceVisible" :title="`人脸录入：${faceUser?.real_name || faceUser?.username || ''}`" width="720px" destroy-on-close :close-on-click-modal="false">
    <p class="tip">重新录入或删除后，该账号之前的人脸验证状态失效，需要重新验证。</p>
    <FaceCapture v-if="faceVisible && faceUser" :key="faceUser.id" mode="enroll" :user-id="faceUser.id" :user-label="`${faceUser.real_name}（${faceUser.username}）`" @success="faceSaved" />
  </el-dialog>
</template>

<script setup>
import { nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { createUser, deleteUser, getUsers, resetUserPassword, updateUser, updateUserStatus } from '@/api/user'
import { getLaboratories } from '@/api/laboratory'
import { ROLE_LABELS, useUserStore } from '@/store/user'
import { formatDateTime } from '@/utils/format'
import FaceCapture from '@/components/FaceCapture.vue'
import { removeFace } from '@/api/face'

const userStore = useUserStore()
const filters = reactive({ keyword: '', role: '', status: '', laboratory_id: null })
const laboratories = ref([])
const page = ref(1), size = ref(20), total = ref(0), list = ref([]), loading = ref(false)
const formVisible = ref(false), editingId = ref(null), formRef = ref(), saving = ref(false), busyId = ref(null)
const form = reactive({ username: '', real_name: '', user_no: '', role: 'student', password: '' })
const passwordVisible = ref(false), passwordUser = ref(null), passwordRef = ref(), savingPassword = ref(false)
const passwordForm = reactive({ password: '', confirm: '' })
const faceVisible = ref(false), faceUser = ref(null)
function openFace(row) { faceUser.value = row; faceVisible.value = true }
async function faceSaved() {
  faceVisible.value = false
  ElMessage.success('人脸样本已录入')
  if (faceUser.value?.id === userStore.userInfo?.id) await userStore.fetchUserInfo()
  await fetchList()
}
async function deleteFace(row) {
  try { await ElMessageBox.confirm(`删除「${row.username}」的人脸资料？该账号已验证的身份将失效。`, '删除人脸', { type: 'warning' }) }
  catch { return }
  busyId.value = row.id
  try {
    await removeFace(row.id)
    if (row.id === userStore.userInfo?.id) await userStore.fetchUserInfo()
    ElMessage.success('人脸资料已删除'); await fetchList()
  } catch { /* 请求层提示 */ }
  finally { busyId.value = null }
}
const passwordRule = { validator: (_rule, value, callback) => {
  if (!value?.trim() || value.length < 6) return callback(new Error('请输入至少6个字符的密码'))
  if (new TextEncoder().encode(value).length > 72) return callback(new Error('密码太长，请缩短后重试'))
  callback()
}, trigger: 'blur' }
const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  real_name: [{ required: true, message: '请输入姓名', trigger: 'blur' }],
  role: [{ required: true, message: '请选择角色', trigger: 'change' }], password: [passwordRule]
}
const passwordRules = { password: [passwordRule], confirm: [{ validator: (_r, value, cb) => value && value === passwordForm.password ? cb() : cb(new Error('两次密码不一致')), trigger: 'blur' }] }
let listRequest = 0
async function fetchList() {
  const requestId = ++listRequest
  loading.value = true
  try {
    const result = await getUsers({
      page: page.value, size: size.value,
      keyword: filters.keyword || undefined,
      role: filters.role || undefined,
      status: filters.status === '' ? undefined : filters.status ?? undefined,
      laboratory_id: filters.laboratory_id || undefined
    })
    if (requestId === listRequest) { list.value = result.items; total.value = result.total }
  } catch { /* 请求层统一提示 */ }
  finally { if (requestId === listRequest) loading.value = false }
}
function search() { page.value = 1; fetchList() }
function changeRole(role) {
  filters.role = role === 'all' ? '' : role
  search()
}
async function removeUser(row) {
  if (busyId.value === row.id || row.id === userStore.userInfo?.id) return
  try {
    await ElMessageBox.confirm(
      `确定删除用户「${row.username}」吗？同时会删除其人脸资料和实验室成员关系。`,
      '删除用户', { type: 'warning', confirmButtonText: '删除用户', cancelButtonText: '取消' }
    )
  } catch { return }
  busyId.value = row.id
  try {
    await deleteUser(row.id)
    if (list.value.length === 1 && page.value > 1) page.value--
    ElMessage.success('用户已删除')
    await fetchList()
  } catch { /* 请求层统一提示。 */ }
  finally { busyId.value = null }
}
function resetSearch() { Object.assign(filters, { keyword: '', role: '', status: '', laboratory_id: null }); search() }
function openForm(row) {
  editingId.value = row?.id || null
  Object.assign(form, { username: row?.username || '', real_name: row?.real_name || '', user_no: row?.user_no || '', role: row?.role || 'student', password: '' })
  formVisible.value = true
  nextTick(() => formRef.value?.clearValidate())
}
function closeForm(done) { if (!saving.value) done() }
function closePassword(done) { if (!savingPassword.value) done() }
async function save() {
  if (saving.value || !await formRef.value.validate().catch(() => false)) return
  saving.value = true
  try {
    const payload = { username: form.username, real_name: form.real_name, user_no: form.user_no || null, role: form.role }
    if (editingId.value) {
      await updateUser(editingId.value, payload)
      if (editingId.value === userStore.userInfo?.id) await userStore.fetchUserInfo()
    } else await createUser(form.role === 'student' ? payload : { ...payload, password: form.password })
    ElMessage.success(editingId.value ? '用户已更新' : '用户已新增')
    form.password = ''; formVisible.value = false
    await fetchList()
  } catch { /* 请求层统一提示 */ }
  finally { saving.value = false }
}
async function toggleStatus(row) {
  try { await ElMessageBox.confirm(`确定${row.status === 1 ? '禁用' : '启用'}用户「${row.username}」吗？`, '账号状态', { type: 'warning', confirmButtonText: '确定', cancelButtonText: '取消' }) }
  catch { return }
  busyId.value = row.id
  try { await updateUserStatus(row.id, row.status === 1 ? 0 : 1); ElMessage.success('账号状态已更新'); await fetchList() }
  catch { /* 请求层统一提示 */ }
  finally { busyId.value = null }
}
function openPassword(row) {
  passwordUser.value = row
  Object.assign(passwordForm, { password: '', confirm: '' })
  passwordVisible.value = true
  nextTick(() => passwordRef.value?.clearValidate())
}
async function savePassword() {
  if (savingPassword.value || !await passwordRef.value.validate().catch(() => false)) return
  savingPassword.value = true
  try {
    await resetUserPassword(passwordUser.value.id, passwordForm.password)
    ElMessage.success('密码已重置')
    Object.assign(passwordForm, { password: '', confirm: '' }); passwordVisible.value = false
  } catch { /* 请求层统一提示 */ }
  finally { savingPassword.value = false }
}
onMounted(fetchList)
onMounted(async () => {
  try { laboratories.value = await getLaboratories() }
  catch { /* 请求层统一提示。 */ }
})
</script>

<style scoped>
.toolbar { display: flex; align-items: center; justify-content: space-between; }
.user-actions {
  display: grid;
  grid-template-areas: "edit password status enroll-face delete-face more";
  grid-template-columns: 44px 72px 44px 100px 72px 40px;
  gap: 8px;
  align-items: center;
  justify-items: start;
}
.user-actions > :deep(.el-button) { margin-left: 0; }
.edit-action { grid-area: edit; }
.password-action { grid-area: password; }
.status-action { grid-area: status; }
.enroll-face-action { grid-area: enroll-face; }
.delete-face-action { grid-area: delete-face; }
.more-actions { grid-area: more; }
.pagination { margin-top: 20px; justify-content: flex-end; }
.tip { font-size: 12px; color: #909399; line-height: 1.6; }
</style>
