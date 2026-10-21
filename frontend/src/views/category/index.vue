<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>分类管理</span>
        <el-button type="primary" :icon="Plus" @click="openCreate">新增分类</el-button>
      </div>
    </template>

    <el-table v-loading="loading" :data="list" border stripe size="small">
      <el-table-column type="index" label="序号" width="60" align="center" />
      <el-table-column prop="name" label="分类名" min-width="160" />
      <el-table-column prop="sort" label="排序值" width="90" align="center" />
      <el-table-column label="创建时间" min-width="170">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="140">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="danger" @click="handleDelete(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
  </el-card>

  <el-dialog
    v-model="dialogVisible"
    :title="isEdit ? '编辑分类' : '新增分类'"
    width="460px"
    @closed="resetForm"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-width="80px" @submit.prevent>
      <el-form-item label="分类名" prop="name">
        <el-input v-model.trim="form.name" maxlength="50" show-word-limit placeholder="如 无机酸" />
      </el-form-item>
      <el-form-item label="排序值" prop="sort">
        <el-input-number v-model="form.sort" :min="0" :max="9999" controls-position="right" />
        <span class="form-tip">数值越小越靠前</span>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { createCategory, deleteCategory, getCategories, updateCategory } from '@/api/category'
import { formatDateTime } from '@/utils/format'

const loading = ref(false)
const submitting = ref(false)
const list = ref([])
const dialogVisible = ref(false)
const isEdit = ref(false)
const editingId = ref(null)
const formRef = ref()

const form = reactive({ name: '', sort: 0 })
const rules = {
  name: [
    { required: true, message: '请输入分类名', trigger: 'blur' },
    { max: 50, message: '最多 50 个字符', trigger: 'blur' }
  ],
  sort: [{ required: true, message: '请输入排序值', trigger: 'blur' }]
}

async function fetchList() {
  loading.value = true
  try {
    list.value = await getCategories()
  } catch {
    // 错误提示已由 request.js 统一弹出
  } finally {
    loading.value = false
  }
}

function openCreate() {
  isEdit.value = false
  editingId.value = null
  form.name = ''
  form.sort = 0
  dialogVisible.value = true
  nextTick(() => formRef.value?.clearValidate())
}

function openEdit(row) {
  isEdit.value = true
  editingId.value = row.id
  form.name = row.name
  form.sort = row.sort
  dialogVisible.value = true
  nextTick(() => formRef.value?.clearValidate())
}

function resetForm() {
  formRef.value?.resetFields()
  form.name = ''
  form.sort = 0
}

async function handleSubmit() {
  // 表单校验不通过时 validate 会抛异常，这里直接返回
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    const payload = { name: form.name, sort: form.sort }
    if (isEdit.value) {
      await updateCategory(editingId.value, payload)
      ElMessage.success('分类已更新')
    } else {
      await createCategory(payload)
      ElMessage.success('分类已新增')
    }
    dialogVisible.value = false
    await fetchList()
  } catch {
    // 错误提示已由 request.js 统一弹出
  } finally {
    submitting.value = false
  }
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除分类「${row.name}」吗？分类下有化学品时不能删除。`,
      '提示',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return // 点了取消
  }

  try {
    await deleteCategory(row.id)
    ElMessage.success('分类已删除')
    await fetchList()
  } catch {
    // 错误提示已由 request.js 统一弹出
  }
}

onMounted(fetchList)
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.form-tip {
  margin-left: 8px;
  color: #909399;
  font-size: 12px;
}
</style>
