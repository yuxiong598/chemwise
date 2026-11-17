<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>{{ categoryTitle }}</span>
        <el-button type="primary" :icon="Plus" :disabled="busy" @click="openCreate">新增分类</el-button>
      </div>
    </template>

    <div @dragover="dragOver" @drop="dropRow" @dragleave="leaveRow">
    <el-table v-loading="loading || savingOrder" :data="list" row-key="id" :row-class-name="rowClass" border stripe size="small">
      <el-table-column label="拖动排序" width="90" align="center">
        <template #default="{ row }"><DragOrderHandle :row-id="row.id" :disabled="busy" @start="startDrag($event, row.id)" @end="endDrag" @move="moveRow(row.id, $event)" /></template>
      </el-table-column>
      <el-table-column type="index" label="序号" width="60" align="center" />
      <el-table-column prop="name" label="分类名" min-width="160" />
      <el-table-column label="创建时间" min-width="170">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="140">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="busy" @click="openEdit(row)">编辑</el-button>
          <el-button link type="danger" :disabled="busy" @click="handleDelete(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
    </div>
  </el-card>

  <el-dialog
    v-model="dialogVisible"
    :title="isEdit ? '编辑分类' : '新增分类'"
    width="460px"
    @closed="resetForm"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-width="80px" @submit.prevent>
      <el-form-item label="分类名" prop="name">
        <el-input v-model.trim="form.name" maxlength="50" show-word-limit :placeholder="kind === 'hazard' ? '如 易制毒、易制爆、易燃' : '如 无机酸'" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { createCategory, deleteCategory, getCategories, updateCategory, reorderCategories } from '@/api/category'
import { formatDateTime } from '@/utils/format'
import { createHazardCategory, deleteHazardCategory, getHazardCategories, updateHazardCategory, reorderHazardCategories } from '@/api/hazardCategory'
import DragOrderHandle from '@/components/DragOrderHandle.vue'

const props = defineProps({ kind: { type: String, default: 'kind' } })
const categoryTitle = computed(() => props.kind === 'hazard' ? '化学品危险/管控分类' : '化学品种类分类')
const categoryApi = computed(() => props.kind === 'hazard'
  ? { list: getHazardCategories, create: createHazardCategory, update: updateHazardCategory, remove: deleteHazardCategory, reorder: reorderHazardCategories }
  : { list: getCategories, create: createCategory, update: updateCategory, remove: deleteCategory, reorder: reorderCategories })
let requestVersion = 0

const loading = ref(false)
const submitting = ref(false)
const savingOrder = ref(false), draggingId = ref(null), targetId = ref(null)
const busy = computed(() => loading.value || submitting.value || savingOrder.value)
const list = ref([])
const dialogVisible = ref(false)
const isEdit = ref(false)
const editingId = ref(null)
const formRef = ref()

const form = reactive({ name: '' })
const rules = {
  name: [
    { required: true, message: '请输入分类名', trigger: 'blur' },
    { max: 50, message: '最多 50 个字符', trigger: 'blur' }
  ]
}

function rowClass({ row }) { return row.id === targetId.value ? 'drop-target' : '' }
function startDrag(event, id) {
  if (busy.value) { event.preventDefault(); return }
  draggingId.value = id
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', String(id))
}
function endDrag() { draggingId.value = null; targetId.value = null }
function rowIdFrom(event) {
  const handle = event.target?.closest?.('tr')?.querySelector('[data-row-id]')
  return handle ? Number(handle.dataset.rowId) : null
}
function dragOver(event) {
  if (draggingId.value === null || busy.value) return
  const id = rowIdFrom(event)
  if (!list.value.some(row => row.id === id)) return
  event.preventDefault(); event.dataTransfer.dropEffect = 'move'; targetId.value = id
}
function leaveRow(event) {
  if (!event.currentTarget.contains(event.relatedTarget)) targetId.value = null
}
async function dropRow(event) {
  if (draggingId.value === null || busy.value) return
  event.preventDefault()
  const source = draggingId.value, destination = rowIdFrom(event)
  endDrag()
  await saveOrder(source, destination)
}
async function moveRow(id, direction) {
  const index = list.value.findIndex(row => row.id === id)
  const destination = list.value[index + direction]?.id
  if (index < 0 || destination === undefined) return
  await saveOrder(id, destination)
}
async function saveOrder(source, destination) {
  if (busy.value || source === destination) return
  const before = [...list.value]
  const from = before.findIndex(row => row.id === source), to = before.findIndex(row => row.id === destination)
  if (from < 0 || to < 0) return
  const after = [...before], [moved] = after.splice(from, 1)
  after.splice(to, 0, moved)
  const api = categoryApi.value, kind = props.kind, version = requestVersion
  list.value = after; savingOrder.value = true
  try {
    const saved = await api.reorder({ ordered_ids: after.map(row => row.id), previous_ids: before.map(row => row.id) })
    if (props.kind === kind && requestVersion === version) {
      list.value = saved
      ElMessage.success('顺序已保存')
    }
  } catch {
    if (props.kind === kind && requestVersion === version) { list.value = before; await fetchList() }
  } finally { savingOrder.value = false }
}

async function fetchList() {
  const version = ++requestVersion
  loading.value = true
  try {
    const items = await categoryApi.value.list()
    if (version === requestVersion) list.value = items
  } catch {
    // 错误提示已由 request.js 统一弹出
  } finally {
    if (version === requestVersion) loading.value = false
  }
}

function openCreate() {
  isEdit.value = false
  editingId.value = null
  form.name = ''
  dialogVisible.value = true
  nextTick(() => formRef.value?.clearValidate())
}

function openEdit(row) {
  isEdit.value = true
  editingId.value = row.id
  form.name = row.name
  dialogVisible.value = true
  nextTick(() => formRef.value?.clearValidate())
}

function resetForm() {
  formRef.value?.resetFields()
  form.name = ''
}

async function handleSubmit() {
  if (busy.value) return
  // 表单校验不通过时 validate 会抛异常，这里直接返回
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  const api = categoryApi.value
  try {
    const payload = { name: form.name }
    if (isEdit.value) {
      await api.update(editingId.value, payload)
      ElMessage.success('分类已更新')
    } else {
      await api.create(payload)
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
  const api = categoryApi.value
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
    await api.remove(row.id)
    ElMessage.success('分类已删除')
    await fetchList()
  } catch {
    // 错误提示已由 request.js 统一弹出
  }
}

onMounted(fetchList)
watch(() => props.kind, () => { endDrag(); dialogVisible.value = false; list.value = []; fetchList() })
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

:deep(.drop-target td.el-table__cell) { background: #ecf5ff; box-shadow: inset 0 -2px #409eff; }
</style>
