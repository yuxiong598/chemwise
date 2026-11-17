<template>
  <el-dialog
    :model-value="modelValue"
    :title="chemical ? '编辑化学品' : '新增化学品'"
    width="680px"
    :close-on-click-modal="false"
    @update:model-value="(val) => emit('update:modelValue', val)"
    @closed="handleClosed"
  >
    <el-alert
      v-if="chemical"
      :title="stockTip"
      type="info"
      :closable="false"
      show-icon
      class="stock-alert"
    />

    <el-form ref="formRef" :model="form" :rules="rules" label-width="120px" @submit.prevent>
      <el-row :gutter="16">
        <el-col :span="12">
          <el-form-item label="中文名" prop="chinese_name">
            <el-input v-model.trim="form.chinese_name" maxlength="100" placeholder="如 无水乙醇" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="英文名" prop="english_name">
            <el-input v-model.trim="form.english_name" maxlength="200" placeholder="如 Ethanol" />
          </el-form-item>
        </el-col>
      </el-row>

      <el-row :gutter="16">
        <el-col :span="12">
          <el-form-item label="CAS 号" prop="cas_no">
            <el-input v-model.trim="form.cas_no" maxlength="30" placeholder="如 64-17-5" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="分类" prop="category_id">
            <el-select v-model="form.category_id" placeholder="请选择分类" style="width: 100%">
              <el-option v-for="c in categories" :key="c.id" :label="c.name" :value="c.id" />
            </el-select>
          </el-form-item>
        </el-col>
      </el-row>

      <ChemicalPropertyFields v-model:specification="form.specification" v-model:purity="form.purity" />
      <el-form-item label="危险/管控分类">
        <el-select v-model="form.hazard_category_ids" multiple clearable filterable placeholder="可多选，未核实可留空" style="width: 100%">
          <el-option v-for="item in hazardCategories" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
      </el-form-item>

      <el-row :gutter="16">
        <el-col :span="12">
          <el-form-item label="库存单位">
            <el-input model-value="g" disabled />
            <div class="form-tip">库存按带瓶质量记（含瓶），皮重仅作参考</div>
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="最低库存（带瓶）" prop="min_stock">
            <el-input-number
              v-model="form.min_stock"
              :min="0"
              :max="999999"
              :precision="2"
              :step="10"
              controls-position="right"
              style="width: 100%"
            />
            <div class="form-tip">单位 g（带瓶质量），低于此值提示库存不足</div>
          </el-form-item>
        </el-col>
      </el-row>
    </el-form>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { createChemical, updateChemical } from '@/api/chemical'
import { formatWeight } from '@/utils/format'
import ChemicalPropertyFields from '@/components/ChemicalPropertyFields.vue'
import { propertyError } from '@/utils/chemicalProperties'
import { getHazardCategories } from '@/api/hazardCategory'
const hazardCategories = ref([])
onMounted(async () => { try { hazardCategories.value = await getHazardCategories() } catch { /* 请求层提示 */ } })

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // 编辑时传入整行数据；新增时为 null
  chemical: { type: Object, default: null },
  categories: { type: Array, default: () => [] }
})

const emit = defineEmits(['update:modelValue', 'success'])

const formRef = ref()
const submitting = ref(false)

const form = reactive({
  chinese_name: '',
  english_name: '',
  cas_no: '',
  category_id: null,
  hazard_category_ids: [],
  specification: '',
  purity: '',
  unit: 'g',
  min_stock: 0
})

const stockTip = computed(() =>
  props.chemical
    ? `当前库存 ${formatWeight(props.chemical.stock)}（带瓶质量），库存只能通过出入库修改`
    : ''
)

function validateCas(rule, value, callback) {
  // 可空；填了就必须符合 CAS 号格式
  if (!value) return callback()
  if (!/^\d{2,7}-\d{2}-\d$/.test(value)) {
    return callback(new Error('CAS 号格式如 64-17-5'))
  }
  callback()
}

const rules = {
  specification: [{ validator: validateProperty, trigger: 'change' }],
  purity: [{ validator: validateProperty, trigger: 'change' }],
  chinese_name: [
    { required: true, message: '请输入中文名', trigger: 'blur' },
    { max: 100, message: '最多 100 个字符', trigger: 'blur' }
  ],
  category_id: [{ required: true, message: '请选择分类', trigger: 'change' }],
  cas_no: [{ validator: validateCas, trigger: 'blur' }],
  min_stock: [{ required: true, message: '请输入最低库存（带瓶）', trigger: 'blur' }]
}

function validateProperty(rule, value, callback) {
  // 未修改的旧格式允许保留，编辑其他信息不会破坏历史数据。
  if (props.chemical && value === props.chemical[rule.field]) return callback()
  const error = propertyError(rule.field, value)
  callback(error ? new Error(error) : undefined)
}

/** 打开弹窗时把行数据填进表单 */
function fillForm() {
  const data = props.chemical
  form.chinese_name = data?.chinese_name || ''
  form.english_name = data?.english_name || ''
  form.cas_no = data?.cas_no || ''
  form.category_id = data?.category_id ?? null
  form.hazard_category_ids = [...(data?.hazard_category_ids || [])]
  form.specification = data?.specification || ''
  form.purity = data?.purity || ''
  form.unit = 'g'
  form.min_stock = data ? Number(data.min_stock) : 0

  nextTick(() => formRef.value?.clearValidate())
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible) fillForm()
  }
)

async function handleSubmit() {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    const payload = {
      chinese_name: form.chinese_name,
      english_name: form.english_name || null,
      cas_no: form.cas_no || null,
      category_id: form.category_id,
      hazard_category_ids: [...form.hazard_category_ids],
      specification: form.specification || null,
      purity: form.purity || null,
      unit: 'g',
      min_stock: form.min_stock
    }

    if (props.chemical) {
      await updateChemical(props.chemical.id, payload)
      ElMessage.success('化学品已更新')
    } else {
      await createChemical(payload)
      ElMessage.success('化学品已新增，库存从 0 开始')
    }

    emit('update:modelValue', false)
    emit('success')
  } catch {
    // 错误提示已由 request.js 统一弹出
  } finally {
    submitting.value = false
  }
}

function handleClosed() {
  formRef.value?.resetFields()
}
</script>

<style scoped>
.stock-alert {
  margin-bottom: 16px;
}

.form-tip {
  margin-top: 4px;
  color: #909399;
  font-size: 12px;
  line-height: 1.4;
}
</style>
