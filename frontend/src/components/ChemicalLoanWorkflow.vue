<template>
  <el-card shadow="never">
    <template #header>
      <span>{{ returning ? '化学品归还' : '化学品领用' }}</span>
    </template>
    <StockIdentityGate :operation="mode" :verification="operationVerification" :completed="!!result"
                       :operator-name="operatorName" @verified="acceptVerification">
      <div :inert="canceling || undefined">
        <el-steps :active="currentStep" finish-status="success" align-center class="steps">
          <el-step v-for="step in steps" :key="step" :title="step" />
        </el-steps>

        <div v-show="currentStep === 0" class="step-body">
          <LabelRecognition v-if="!userStore.isTerminal || !result" ref="labelRef"
                            :initial-chemical="selectedChemical" :draft-mode="mode"
                            :terminal-verification="userStore.isTerminal ? operationVerification : null"
                            @picked="acceptChemical" @clear="clearChemical" @verification-expired="reset" />
          <el-descriptions v-if="selectedChemical" :column="2" border>
            <el-descriptions-item label="化学品">{{ selectedChemical.chinese_name }}</el-descriptions-item>
            <el-descriptions-item label="CAS 号">{{ selectedChemical.cas_no || '-' }}</el-descriptions-item>
            <el-descriptions-item label="规格">{{ selectedChemical.specification || '-' }}</el-descriptions-item>
            <el-descriptions-item label="纯度">{{ selectedChemical.purity || '-' }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <div v-if="currentStep === 1" class="step-body">
          <el-alert type="info" :closable="false" show-icon :title="returning ? '确认本次归还的瓶' : '选择本次领用的瓶'" />
          <div class="scan-row">
            <el-input v-model.trim="form.bottle_no" :disabled="bottlesLoading" maxlength="50" placeholder="扫描或输入瓶号，按回车确认" @input="scanChanged" @keyup.enter="locateBottle" />
            <BottleQrCapture :disabled="bottlesLoading" @decoded="selectScannedBottle" />
            <el-button type="primary" plain :loading="bottlesLoading" @click="locateBottle">定位瓶号</el-button>
          </div>
          <el-table v-loading="bottlesLoading" :data="bottles" border highlight-current-row :max-height="360"
            :empty-text="returning ? '该品种没有未归还的瓶' : '该品种暂无可领用的瓶'" @current-change="selectBottle">
            <el-table-column prop="bottle_no" label="瓶号" min-width="160" />
            <template v-if="returning">
              <el-table-column prop="borrower_name" label="领用人" min-width="100" />
              <el-table-column label="领用时间" min-width="170"><template #default="{ row }">{{ formatDateTime(row.borrowed_at) }}</template></el-table-column>
              <el-table-column label="领用前毛重" min-width="140"><template #default="{ row }">{{ formatWeight(row.weight_before) }}</template></el-table-column>
            </template>
            <template v-else>
              <el-table-column label="记录毛重（带瓶）" min-width="160"><template #default="{ row }">{{ formatWeight(row.current_weight) }}</template></el-table-column>
              <el-table-column label="皮重（参考）" min-width="130"><template #default="{ row }">{{ formatWeight(row.tare_weight) }}</template></el-table-column>
            </template>
          </el-table>
          <el-alert v-if="selectedBottle" type="success" :closable="false" class="selected-alert" :title="`已确认瓶号：${selectedBottle.bottle_no}${selectedLoan ? '；领用人：' + selectedLoan.borrower_name : ''}`" />
        </div>

        <div v-if="currentStep === 2" class="step-body">
          <BalanceReader ref="balanceRef" :initial-manual="restoredDraft" @weight="form.weight = $event" @automatic="automaticWeight = $event" />
          <el-form label-width="160px" @submit.prevent>
            <el-form-item label="瓶号">{{ selectedBottle?.bottle_no }}</el-form-item>
            <el-form-item v-if="returning" label="领用人">{{ selectedLoan?.borrower_name }}</el-form-item>
            <el-form-item v-if="returning" label="领用前毛重（带瓶）">{{ formatWeight(selectedLoan?.weight_before) }}</el-form-item>
            <el-form-item :label="returning ? '领用后毛重（g）' : '领用前毛重（g）'" required>
              <el-input-number v-model="form.weight" :disabled="automaticWeight" :min="0" :max="999999" :precision="4" :step="1" controls-position="right" />
            </el-form-item>
            <el-form-item v-if="returning" label="本次用量（称重差值）">{{ formatWeight(usage) }}</el-form-item>
            <el-form-item v-if="returning" label="用完登记">
              <el-checkbox v-model="form.is_empty">本瓶已用完（空瓶不复用）</el-checkbox>
            </el-form-item>
            <el-form-item :label="returning ? '归还备注' : '用途'">
              <el-input v-model.trim="form.purpose" type="textarea" :rows="2" maxlength="255" show-word-limit placeholder="选填" />
            </el-form-item>
          </el-form>
        </div>

        <div v-if="currentStep === 3 && result" class="step-body">
          <el-result icon="success" :title="returning ? '归还成功' : '领用成功'" />
          <el-descriptions :column="2" border>
            <el-descriptions-item label="化学品">{{ result.chemical_name }}</el-descriptions-item>
            <el-descriptions-item label="瓶号">{{ result.bottle_no }}</el-descriptions-item>
            <el-descriptions-item v-if="!userStore.isTerminal" label="领用人">{{ result.borrower_name }}</el-descriptions-item>
            <el-descriptions-item label="领用时间">{{ formatDateTime(result.borrowed_at) }}</el-descriptions-item>
            <el-descriptions-item v-if="returning && !userStore.isTerminal" label="归还操作人">{{ result.returned_by_name }}</el-descriptions-item>
            <el-descriptions-item v-if="returning" label="实际用量">{{ formatWeight(result.quantity) }}</el-descriptions-item>
            <el-descriptions-item label="瓶状态">{{ returning ? (result.is_empty ? '已用完' : '在库') : '领用中 · 未归还' }}</el-descriptions-item>
          </el-descriptions>
          <div class="result-actions">
            <el-button type="primary" @click="startNextOperation">{{ returning ? '继续归还' : '继续领用' }}</el-button>
            <el-button @click="router.push('/dashboard')">返回首页</el-button>
            <el-button v-if="!userStore.isTerminal" @click="switchPerson">切换人员</el-button>
          </div>
        </div>

        <div v-if="currentStep < 3" class="step-footer">
          <el-button :disabled="submitting" @click="cancelOperation">取消本次{{ returning ? '归还' : '领用' }}</el-button>
          <el-button :disabled="currentStep === 0 || submitting" @click="previous">上一步</el-button>
          <el-button v-if="currentStep < 2" type="primary" :loading="bottlesLoading" :disabled="submitting" @click="nextStep">下一步</el-button>
          <el-button v-else type="primary" :loading="submitting" @click="submit">确认{{ returning ? '归还' : '领用' }}</el-button>
        </div>
      </div>
    </StockIdentityGate>
  </el-card>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import StockIdentityGate from '@/components/StockIdentityGate.vue'
import LabelRecognition from '@/components/LabelRecognition.vue'
import BalanceReader from '@/components/BalanceReader.vue'
import BottleQrCapture from '@/components/BottleQrCapture.vue'
import { useStockDraft } from '@/utils/stockDraft'
import { newRequestId } from '@/utils/labelCapture'
import { getChemical } from '@/api/chemical'
import { getBottle, getChemicalBottles } from '@/api/bottle'
import { borrowChemical, returnChemical, getChemicalLoans } from '@/api/stock'
import { useUserStore } from '@/store/user'
import { formatDateTime, formatWeight as sharedFormatWeight } from '@/utils/format'

const props = defineProps({ mode: { type: String, required: true } })
const mode = props.mode
const returning = mode === 'return'
const steps = returning ? ['确认品种', '确认瓶', '领用后称重', '领用结束'] : ['确认品种', '选择瓶', '领用前称重', '领用成功']
const route = useRoute(), router = useRouter(), userStore = useUserStore()
const formatWeight = value => sharedFormatWeight(value, 4)
const currentStep = ref(0), submitting = ref(false), bottlesLoading = ref(false), restoredDraft = ref(false)
const selectedChemical = ref(null), selectedBottle = ref(null), selectedLoan = ref(null), result = ref(null), bottles = ref([])
const operationVerification = ref(null), operatorName = ref('')
const labelRef = ref(), balanceRef = ref(), automaticWeight = ref(false)
const form = reactive({ chemical_id: null, bottle_no: '', weight: null, purpose: '', is_empty: false, request_id: newRequestId() })
let epoch = 0, alive = true
const usage = computed(() => selectedLoan.value && form.weight !== null ? Math.max(0, Number(selectedLoan.value.weight_before) - Number(form.weight)) : 0)

function clearBottle() {
  epoch++; bottles.value = []; selectedBottle.value = null; selectedLoan.value = null
  bottlesLoading.value = false
  form.bottle_no = ''; form.weight = null; form.is_empty = false; automaticWeight.value = false
}
function clearChemical() { form.chemical_id = null; selectedChemical.value = null; clearBottle() }
function acceptChemical(chemical) { clearBottle(); selectedChemical.value = chemical; form.chemical_id = chemical.id }
function acceptVerification(verification, name) {
  operationVerification.value = verification
  operatorName.value = name || ''
}
function selectBottle(row) {
  if (!row) return
  selectedLoan.value = returning ? row : null
  selectedBottle.value = returning ? { id: row.bottle_id, bottle_no: row.bottle_no, tare_weight: row.tare_weight } : row
  form.bottle_no = row.bottle_no; form.weight = null; form.is_empty = false
}
function scanChanged() { selectedBottle.value = null; selectedLoan.value = null; form.weight = null }
function selectScannedBottle(bottleNo) {
  form.bottle_no = bottleNo
  scanChanged()
  return locateBottle()
}
async function fetchBottles() {
  const version = ++epoch, chemicalId = form.chemical_id
  bottlesLoading.value = true
  try {
    let items
    if (returning) {
      const first = await getChemicalLoans({ chemical_id: chemicalId, active_only: true, page: 1, size: 100 }, operationVerification.value)
      items = first.items
      for (let page = 2; page <= Math.ceil(first.total / 100); page++) {
        if (!alive || version !== epoch) return false
        const data = await getChemicalLoans({ chemical_id: chemicalId, active_only: true, page, size: 100 }, operationVerification.value)
        items = items.concat(data.items)
      }
    } else items = await getChemicalBottles(chemicalId, { status: 'in_stock' })
    if (!alive || version !== epoch) return false
    bottles.value = items
    const wantedBottle = route.query.bottle_no
    const wanted = wantedBottle ? items.find(item => item.bottle_no === wantedBottle && (!returning || !route.query.loan_id || item.id === Number(route.query.loan_id))) : null
    if (wanted) selectBottle(wanted)
    else if (items.length === 1) selectBottle(items[0])
    return true
  } catch (error) {
    if (userStore.isTerminal && error.response?.headers?.['x-stock-face-verification'] === 'required') reset()
    return false
  }
  finally { if (alive && version === epoch) bottlesLoading.value = false }
}
async function locateBottle() {
  if (!form.bottle_no || bottlesLoading.value) return
  const bottleNo = form.bottle_no, version = epoch
  const row = bottles.value.find(item => item.bottle_no === bottleNo)
  if (row) { selectBottle(row); return }
  if (returning) { ElMessage.warning('该瓶没有当前品种的未归还领用单，请核对品种及瓶号'); return }
  try {
    const bottle = await getBottle(bottleNo)
    if (!alive || version !== epoch || currentStep.value !== 1 || form.bottle_no !== bottleNo) return
    if (bottle.chemical_id !== form.chemical_id || bottle.status !== 'in_stock') { ElMessage.warning('该瓶不属于当前品种或不在库'); return }
    bottles.value.unshift(bottle); selectBottle(bottle)
  } catch { /* 请求层提示 */ }
}
async function nextStep() {
  if (submitting.value || bottlesLoading.value) return
  if (currentStep.value === 0) {
    if (!selectedChemical.value || (labelRef.value && !labelRef.value.canProceed())) { ElMessage.warning('请先确认化学品信息'); return }
    if (await fetchBottles()) currentStep.value = 1
  } else if (currentStep.value === 1) {
    if (!selectedBottle.value) { ElMessage.warning('请先确认瓶号'); return }
    currentStep.value = 2; automaticWeight.value = false
  }
}
function previous() {
  if (submitting.value) return
  currentStep.value = Math.max(0, currentStep.value - 1)
  form.weight = null; automaticWeight.value = false
}
function validateWeight() {
  if (form.weight === null || form.weight === undefined || !Number.isFinite(Number(form.weight)) || Number(form.weight) < 0 || (!returning && Number(form.weight) === 0)) return '请输入有效的带瓶毛重'
  if (Number(form.weight) < Number(selectedBottle.value?.tare_weight || 0)) return '带瓶毛重不能小于皮重'
  if (returning && Number(form.weight) > Number(selectedLoan.value?.weight_before)) return '领用后毛重不能大于领用前毛重'
  return ''
}
async function submit() {
  if (submitting.value || !selectedBottle.value || (returning && !selectedLoan.value)) return
  if (balanceRef.value && !balanceRef.value.canProceed()) { ElMessage.warning('请取得新的稳定重量、锁定重量或切换人工输入'); return }
  const validation = validateWeight()
  if (validation) { ElMessage.warning(validation); return }
  submitting.value = true
  try {
    result.value = returning
      ? await returnChemical({ loan_id: selectedLoan.value.id, weight_after: form.weight, is_empty: form.is_empty, note: form.purpose || null }, operationVerification.value)
      : await borrowChemical({ request_id: form.request_id, bottle_no: selectedBottle.value.bottle_no, weight_before: form.weight, purpose: form.purpose || null }, operationVerification.value)
    currentStep.value = 3
    operationVerification.value = null
    ElMessage.success(returning ? '归还成功，领用结束' : '领用成功，可离开终端使用')
  } catch (error) {
    if (error.response?.headers?.['x-stock-face-verification'] === 'required') {
      if (userStore.isTerminal) reset()
      else operationVerification.value = null
    }
  }
  finally { submitting.value = false }
}
function reset() {
  operationVerification.value = null
  operatorName.value = ''
  clearChemical(); form.purpose = ''; form.request_id = newRequestId()
  result.value = null; currentStep.value = 0; restoredDraft.value = false; bottlesLoading.value = false
}
const { cancel: cancelOperation, canceling } = useStockDraft({
  mode, labelRef, submitting, persist: !userStore.isTerminal, finished: () => currentStep.value === 3,
  snapshot: () => ({ form: { ...form }, currentStep: currentStep.value, chemical: selectedChemical.value, selectedBottle: selectedBottle.value, selectedLoan: selectedLoan.value, result: result.value }),
  restore: saved => {
    const savedLoan = saved.result || saved.selectedLoan
    if (returning && userStore.isStudent && savedLoan && savedLoan.borrower_id !== userStore.userInfo.id) return
    Object.assign(form, saved.form); currentStep.value = saved.currentStep || 0
    selectedChemical.value = saved.chemical || null; selectedBottle.value = saved.selectedBottle || null
    selectedLoan.value = saved.selectedLoan || null; result.value = saved.result || null; restoredDraft.value = true
  }, reset
})
async function startNextOperation() {
  if (!await cancelOperation()) return
  if (userStore.isTerminal && Object.keys(route.query).length) await router.replace({ name: route.name })
}
async function switchPerson() {
  const failure = await router.push('/dashboard')
  if (failure) return
  userStore.logout()
  await router.replace('/login')
}
onMounted(async () => {
  if (!form.chemical_id && route.query.chemical_id) {
    const version = epoch
    try { const chemical = await getChemical(Number(route.query.chemical_id)); if (alive && version === epoch) acceptChemical(chemical) } catch { /* 请求层提示 */ }
  }
  if (currentStep.value === 1 && form.chemical_id) await fetchBottles()
})
onUnmounted(() => { alive = false; epoch++ })
</script>

<style scoped>
.steps { margin: 8px 0 28px; }
.step-body { max-width: 820px; margin: 0 auto; min-height: 300px; padding: 8px 0; }
.scan-row { display: flex; gap: 12px; margin: 16px 0; }
.selected-alert { margin-top: 16px; }
.step-footer, .result-actions { display: flex; justify-content: center; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
.step-footer { border-top: 1px solid #ebeef5; padding-top: 20px; }
</style>
