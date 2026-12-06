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

        <div v-if="currentStep === 0" class="step-body">
          <template v-if="!selection">
            <el-alert type="info" :closable="false" show-icon :title="scanPrompt" />
            <div class="scan-row">
              <BottleQrCapture :disabled="lookupPending" fallback="人工输入瓶号" @decoded="lookupBottle" />
              <el-button :disabled="lookupPending" @click="openManualEntry">人工输入瓶号</el-button>
            </div>
            <p v-if="lookupPending && !manualEntryOpen" role="status">正在查询瓶号…</p>
          </template>
          <template v-else>
            <el-descriptions :column="1" border>
              <el-descriptions-item label="化学品">{{ selection.chemical_name }}</el-descriptions-item>
              <el-descriptions-item label="CAS 号">{{ selection.cas_no || '—' }}</el-descriptions-item>
              <el-descriptions-item label="瓶号">{{ selection.bottle_no }}</el-descriptions-item>
              <el-descriptions-item v-if="selection.specification" label="规格">{{ selection.specification }}</el-descriptions-item>
              <el-descriptions-item v-if="selection.purity" label="纯度">{{ selection.purity }}</el-descriptions-item>
            </el-descriptions>
            <div class="scan-row">
              <el-button @click="clearSelection">重新选择试剂瓶</el-button>
            </div>
          </template>

          <el-dialog v-model="manualEntryOpen" title="人工输入瓶号" width="min(440px, 92vw)" destroy-on-close
            :close-on-click-modal="!lookupPending" :close-on-press-escape="!lookupPending"
            :show-close="!lookupPending" @opened="manualInput?.focus()">
            <el-form @submit.prevent="lookupBottle(manualBottleNo)">
              <el-form-item label="瓶号" required>
                <el-input ref="manualInput" v-model.trim="manualBottleNo" :disabled="lookupPending" maxlength="50"
                  placeholder="请按瓶身标签手动输入瓶号" />
              </el-form-item>
            </el-form>
            <template #footer>
              <el-button :disabled="lookupPending" @click="manualEntryOpen = false">取消</el-button>
              <el-button type="primary" :loading="lookupPending" :disabled="!manualBottleNo.trim()"
                @click="lookupBottle(manualBottleNo)">查询瓶号</el-button>
            </template>
          </el-dialog>
        </div>

        <div v-if="currentStep === 1" class="step-body">
          <BalanceReader ref="balanceRef" :initial-manual="restoredDraft" @weight="form.weight = $event" @automatic="automaticWeight = $event" />
          <el-form label-width="160px" @submit.prevent>
            <el-form-item label="化学品">{{ selection.chemical_name }}</el-form-item>
            <el-form-item label="瓶号">{{ selection.bottle_no }}</el-form-item>
            <el-form-item v-if="returning" label="领用人">{{ selection.borrower_name }}</el-form-item>
            <el-form-item v-if="returning" label="领用前毛重（带瓶）">{{ formatWeight(selection.weight_before) }}</el-form-item>
            <el-form-item v-else label="记录毛重（带瓶）">{{ formatWeight(selection.current_weight) }}</el-form-item>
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

        <div v-if="result" class="step-body">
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

        <div v-if="!result" class="step-footer">
          <el-button :disabled="submitting" @click="cancelOperation">取消本次{{ returning ? '归还' : '领用' }}</el-button>
          <el-button v-if="currentStep === 1" :disabled="submitting" @click="previous">上一步</el-button>
          <el-button v-if="currentStep === 0" type="primary" :disabled="!selection" @click="nextStep">确认并称重</el-button>
          <el-button v-else type="primary" :loading="submitting" @click="submit">确认{{ returning ? '归还' : '领用' }}</el-button>
        </div>
      </div>
    </StockIdentityGate>
  </el-card>
</template>

<script setup>
import { computed, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import StockIdentityGate from '@/components/StockIdentityGate.vue'
import BalanceReader from '@/components/BalanceReader.vue'
import BottleQrCapture from '@/components/BottleQrCapture.vue'
import { useStockDraft } from '@/utils/stockDraft'
import { newRequestId } from '@/utils/labelCapture'
import { getBottle } from '@/api/bottle'
import { borrowChemical, returnChemical, getChemicalLoans } from '@/api/stock'
import { useUserStore } from '@/store/user'
import { formatDateTime, formatWeight as sharedFormatWeight } from '@/utils/format'

const props = defineProps({ mode: { type: String, required: true } })
const mode = props.mode
const returning = mode === 'return'
const steps = ['确认瓶号', returning ? '领用后称重' : '领用前称重', returning ? '归还成功' : '领用成功']
const route = useRoute(), router = useRouter(), userStore = useUserStore()
const formatWeight = value => sharedFormatWeight(value, 4)
const currentStep = ref(0), submitting = ref(false), lookupPending = ref(false), restoredDraft = ref(false)
const selection = ref(null), result = ref(null)
const operationVerification = ref(null), operatorName = ref('')
const manualEntryOpen = ref(false), manualBottleNo = ref(''), manualInput = ref()
const balanceRef = ref(), automaticWeight = ref(false)
const form = reactive({ weight: null, purpose: '', is_empty: false, request_id: newRequestId() })
let epoch = 0

const scanPrompt = computed(() => {
  if (returning && route.query.loan_id) return '请扫描待归还记录对应的试剂瓶二维码'
  if (route.query.chemical_id) return '请扫描所选化学品的试剂瓶二维码'
  return '请扫描瓶身上入库时登记的二维码'
})
const usage = computed(() => returning && selection.value && form.weight !== null
  ? Math.max(0, Number(selection.value.weight_before) - Number(form.weight)) : 0)

function acceptVerification(verification, name) {
  operationVerification.value = verification
  operatorName.value = name || ''
}

function clearSelection() {
  epoch++
  lookupPending.value = false
  selection.value = null
  manualEntryOpen.value = false
  manualBottleNo.value = ''
  form.weight = null
  form.is_empty = false
  form.request_id = newRequestId()
  automaticWeight.value = false
  restoredDraft.value = false
}

function matchesRoute(row) {
  const { chemical_id, bottle_no, loan_id } = route.query
  return (!chemical_id || row.chemical_id === Number(chemical_id)) &&
    (!bottle_no || row.bottle_no === bottle_no) &&
    (!returning || !loan_id || row.id === Number(loan_id))
}

function openManualEntry() {
  manualBottleNo.value = ''
  manualEntryOpen.value = true
}

async function lookupBottle(bottleNo) {
  const code = bottleNo?.trim()
  if (!code || code.length > 50 || lookupPending.value || selection.value || currentStep.value !== 0) return
  lookupPending.value = true
  const version = ++epoch
  try {
    const row = returning
      ? (await getChemicalLoans({ bottle_no: code, active_only: true, size: 1 }, operationVerification.value)).items[0]
      : await getBottle(code)
    if (version !== epoch) return
    if (!row || row.bottle_no !== code || (!returning && row.status !== 'in_stock')) {
      ElMessage.warning(returning ? '该瓶没有可办理归还的未归还领用记录' : '该瓶当前不可领用，请核对瓶号和在库状态')
      return
    }
    if (!matchesRoute(row)) {
      ElMessage.warning(returning ? '该瓶与所选待归还记录不一致' : '该瓶不属于所选化学品')
      return
    }
    selection.value = row
    manualEntryOpen.value = false
    manualBottleNo.value = ''
  } catch (error) {
    if (version === epoch && userStore.isTerminal && error.response?.headers?.['x-stock-face-verification'] === 'required') reset()
  } finally {
    if (version === epoch) lookupPending.value = false
  }
}

function nextStep() {
  if (currentStep.value !== 0 || !selection.value) return
  currentStep.value = 1
}

function previous() {
  if (currentStep.value !== 1 || submitting.value) return
  currentStep.value = 0
  form.weight = null; automaticWeight.value = false
}
function validateWeight() {
  if (form.weight === null || form.weight === undefined || !Number.isFinite(Number(form.weight)) || Number(form.weight) < 0 || (!returning && Number(form.weight) === 0)) return '请输入有效的带瓶毛重'
  if (Number(form.weight) < Number(selection.value.tare_weight || 0)) return '带瓶毛重不能小于皮重'
  if (returning && Number(form.weight) > Number(selection.value.weight_before)) return '领用后毛重不能大于领用前毛重'
  return ''
}
async function submit() {
  if (submitting.value || currentStep.value !== 1 || !selection.value) return
  if (balanceRef.value && !balanceRef.value.canProceed()) { ElMessage.warning('请取得新的稳定重量、锁定重量或切换人工输入'); return }
  const validation = validateWeight()
  if (validation) { ElMessage.warning(validation); return }
  submitting.value = true
  try {
    result.value = returning
      ? await returnChemical({ loan_id: selection.value.id, weight_after: form.weight, is_empty: form.is_empty, note: form.purpose || null }, operationVerification.value)
      : await borrowChemical({ request_id: form.request_id, bottle_no: selection.value.bottle_no, weight_before: form.weight, purpose: form.purpose || null }, operationVerification.value)
    currentStep.value = 2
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
  clearSelection()
  form.purpose = ''
  result.value = null
  currentStep.value = 0
}
const { cancel: cancelOperation, canceling } = useStockDraft({
  mode, submitting, persist: !userStore.isTerminal, finished: () => !!result.value, hasWork: () => !!selection.value,
  snapshot: () => ({ form: { ...form }, currentStep: currentStep.value, selection: selection.value, result: result.value }),
  restore: saved => {
    const row = saved.result || saved.selection
    if (!row || !matchesRoute(row)) return
    if (returning && userStore.isStudent && row.borrower_id !== userStore.userInfo?.id) return
    if (saved.result) {
      result.value = saved.result
      currentStep.value = 2
      return
    }
    selection.value = row
    const { weight = null, purpose = '', is_empty = false, request_id = form.request_id } = saved.form || {}
    Object.assign(form, { weight, purpose, is_empty, request_id })
    if (saved.currentStep === 1) {
      currentStep.value = 1
      restoredDraft.value = true
    }
  }, reset
})
async function startNextOperation() {
  if (!await cancelOperation()) return
  if (Object.keys(route.query).length) await router.replace({ name: route.name })
}
async function switchPerson() {
  const failure = await router.push('/dashboard')
  if (failure) return
  userStore.logout()
  await router.replace('/login')
}
onUnmounted(() => { epoch++ })
</script>

<style scoped>
.steps { margin: 8px 0 28px; }
.step-body { max-width: 820px; margin: 0 auto; min-height: 300px; padding: 8px 0; }
.scan-row { display: flex; flex-wrap: wrap; gap: 12px; margin: 16px 0; }
.scan-row :deep(.el-button + .el-button) { margin-left: 0; }
.step-footer, .result-actions { display: flex; justify-content: center; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
.step-footer { border-top: 1px solid #ebeef5; padding-top: 20px; }
</style>
