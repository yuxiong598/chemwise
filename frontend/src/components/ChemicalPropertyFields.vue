<template>
  <el-form-item :label="specificationLabel" prop="specification" :error="errors.specification">
    <div class="property-row">
      <el-input v-model="spec.amount" inputmode="decimal" aria-label="规格数量" placeholder="数量（选填）" maxlength="40" class="amount" @input="updateSpecification" />
      <el-select v-model="spec.unit" aria-label="规格单位" class="unit" @change="updateSpecification">
        <el-option v-for="unit in specificationUnits" :key="unit" :label="unit" :value="unit" />
      </el-select>
    </div>
    <div v-if="spec.legacy" class="legacy">原规格：{{ spec.legacy }}；修改时请使用数字和单位。</div>
  </el-form-item>
  <el-form-item :label="purityLabel" prop="purity" :error="errors.purity">
    <div class="property-row purity-row">
      <el-select v-model="purityState.grade" aria-label="纯度等级" placeholder="选择等级（选填）" clearable class="grade" @change="updateGrade">
        <el-option-group v-for="group in purityGradeGroups" :key="group.label" :label="group.label">
          <el-option v-for="grade in group.options" :key="grade.value" :label="grade.label" :value="grade.value" />
        </el-option-group>
        <el-option label="其他（自定义）" value="custom" />
      </el-select>
      <el-input v-model="purityState.amount" :disabled="purityState.grade !== 'custom'" inputmode="decimal" aria-label="自定义纯度数值" placeholder="自定义数值" maxlength="20" class="amount" @input="updatePurity" />
      <el-select v-model="purityState.unit" :disabled="purityState.grade !== 'custom'" aria-label="自定义纯度单位" class="unit" @change="updatePurity">
        <el-option v-for="unit in purityUnits" :key="unit" :label="unit" :value="unit" />
      </el-select>
    </div>
    <div v-if="purityState.legacy" class="legacy">原纯度：{{ purityState.legacy }}；修改时请选择等级或填写自定义数值。</div>
  </el-form-item>
</template>

<script setup>
import { reactive, watch } from 'vue'
import { parseSpecification, parsePurity, propertyError, purityGradeGroups, specificationUnits, purityUnits } from '@/utils/chemicalProperties'

const props = defineProps({
  specification: { type: String, default: '' },
  purity: { type: String, default: '' },
  specificationLabel: { type: String, default: '规格' },
  purityLabel: { type: String, default: '纯度' }
})
const emit = defineEmits(['update:specification', 'update:purity'])
const spec = reactive(parseSpecification(props.specification))
const purityState = reactive(parsePurity(props.purity))
const errors = reactive({ specification: '', purity: '' })
let emittedSpecification, emittedPurity
// 保留已有字符串，只有实际编辑才输出新值，避免打开旧资料时悄悄改写。
watch(() => props.specification, value => {
  if (value === emittedSpecification) return
  Object.assign(spec, parseSpecification(value)); errors.specification = ''
})
watch(() => props.purity, value => {
  if (value === emittedPurity) return
  Object.assign(purityState, parsePurity(value)); errors.purity = ''
})
function updateSpecification() {
  spec.legacy = ''
  const value = spec.amount ? `${spec.amount}${spec.unit === 'ml' ? 'mL' : spec.unit}` : ''
  emittedSpecification = value
  emit('update:specification', value)
  errors.specification = propertyError('specification', value)
}
function updateGrade() {
  purityState.legacy = ''; purityState.amount = ''; purityState.unit = '%'
  updatePurity()
}
function updatePurity() {
  purityState.legacy = ''
  const value = purityState.grade === 'custom' ? `${purityState.amount}${purityState.unit}` : purityState.grade || ''
  emittedPurity = value
  emit('update:purity', value)
  errors.purity = propertyError('purity', value)
}
</script>

<style scoped>
.property-row { display: flex; gap: 8px; width: 100%; flex-wrap: wrap; }
.amount { flex: 1 1 120px; min-width: 100px; }
.unit { flex: 0 0 100px; }
.grade { flex: 1.3 1 180px; min-width: 170px; }
.legacy { width: 100%; color: #b88230; font-size: 12px; line-height: 1.6; }
</style>
