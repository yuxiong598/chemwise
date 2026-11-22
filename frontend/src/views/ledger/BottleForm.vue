<template>
  <el-dialog
    :model-value="modelValue"
    title="编辑试剂瓶"
    width="min(480px, calc(100vw - 32px))"
    :close-on-click-modal="false"
    :close-on-press-escape="!submitting"
    :show-close="!submitting"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <el-form :model="form" :disabled="submitting" label-width="118px" @submit.prevent="handleSubmit">
      <el-form-item label="瓶号" required>
        <el-input v-model.trim="form.bottle_no" maxlength="50" />
      </el-form-item>
      <el-form-item v-for="field in weightFields" :key="field.key" :label="field.label" required>
        <el-input-number
          v-model="form[field.key]"
          :min="field.min"
          :max="999999.9999"
          :precision="4"
          :controls="false"
          class="full-width"
        />
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="form.status" class="full-width">
          <el-option v-for="status in statuses" :key="status" :value="status" :label="statusLabels[status]" />
        </el-select>
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model.trim="form.remark" type="textarea" maxlength="255" :rows="2" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="submitting" @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { updateBottle } from '@/api/bottle'

const props = defineProps({
  modelValue: Boolean,
  bottle: { type: Object, default: null },
  statusLabels: { type: Object, required: true }
})
const emit = defineEmits(['update:modelValue', 'success'])

const statuses = ['in_stock', 'empty', 'scrapped']
const weightFields = [
  { key: 'tare_weight', label: '皮重（g）', min: 0 },
  { key: 'initial_weight', label: '入库毛重（g）', min: 0.0001 },
  { key: 'current_weight', label: '当前毛重（g）', min: 0 }
]

const submitting = ref(false)
const form = reactive({
  bottle_no: '',
  tare_weight: null,
  initial_weight: null,
  current_weight: null,
  status: 'in_stock',
  remark: ''
})

watch(() => props.modelValue, (visible) => {
  if (!visible || !props.bottle) return
  for (const key of Object.keys(form)) {
    form[key] = props.bottle[key] ?? ''
  }
})

async function handleSubmit() {
  const bottle = props.bottle
  if (!bottle || submitting.value) return
  if (!form.bottle_no) {
    ElMessage.warning('请输入瓶号')
    return
  }
  if (weightFields.some(({ key }) => !Number.isFinite(form[key]))) {
    ElMessage.warning('请填写皮重、入库毛重和当前毛重')
    return
  }

  const changes = {}
  for (const key of Object.keys(form)) {
    const value = key === 'remark' ? form.remark || null : form[key]
    if (value !== bottle[key]) changes[key] = value
  }
  if (!Object.keys(changes).length) {
    emit('update:modelValue', false)
    return
  }

  submitting.value = true
  try {
    await updateBottle(bottle.chemical_id, bottle.id, changes)
    ElMessage.success('试剂瓶已更新')
    emit('update:modelValue', false)
    emit('success', bottle.chemical_id)
  } catch {
    // request.js 已提示
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.full-width {
  width: 100%;
}
</style>
