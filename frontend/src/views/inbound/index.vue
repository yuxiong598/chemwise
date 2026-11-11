<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>化学品入库</span>
        <span class="header-tip">仅管理员可入库；支持标签识别、串口自动称重与人工输入</span>
      </div>
    </template>

    <StockIdentityGate>
      <div :inert="canceling || undefined">
      <el-steps :active="currentStep" finish-status="success" align-center class="steps">
        <el-step v-for="step in steps" :key="step" :title="step" />
      </el-steps>

      <!-- 步骤 0：确认品种 -->
      <div v-show="currentStep === 0" class="step-body">
        <LabelRecognition ref="labelRef" :initial-chemical="selectedChemical" allow-create @picked="acceptRecognized" @clear="clearRecognized" />

        <el-form label-width="100px" class="step-form">
          <div v-if="selectedChemical" class="actions">
            <strong>已选化学品</strong>
            <el-button link type="primary" @click="labelRef?.reselect()">重新选择</el-button>
          </div>

          <el-descriptions v-if="selectedChemical" :column="2" border class="chem-desc">
            <el-descriptions-item label="中文名">{{ selectedChemical.chinese_name }}</el-descriptions-item>
            <el-descriptions-item label="英文名">{{ selectedChemical.english_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="CAS 号">{{ selectedChemical.cas_no || '-' }}</el-descriptions-item>
            <el-descriptions-item label="分类">{{ selectedChemical.category_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="规格 / 纯度">
              {{ selectedChemical.specification || '-' }} / {{ selectedChemical.purity || '-' }}
            </el-descriptions-item>
            <el-descriptions-item label="当前库存（带瓶）">
              {{ formatWeight(selectedChemical.stock) }}
            </el-descriptions-item>
          </el-descriptions>

          <el-empty v-if="!chemicals.length" description="还没有化学品品种，请先去系统管理新增" />
        </el-form>
      </div>

      <!-- 步骤 1：称重 -->
      <div v-if="currentStep === 1" class="step-body">
        <BalanceReader ref="balanceRef" :initial-manual="restoredDraft" @weight="form.gross_weight = $event" @automatic="automaticWeight = $event" />

        <el-form label-width="140px" class="step-form">
          <el-form-item label="毛重（带瓶，g）" required>
            <el-input-number
              v-model="form.gross_weight"
              :disabled="automaticWeight"
              :min="0"
              :max="999999"
              :precision="4"
              :step="10"
              controls-position="right"
              style="width: 220px"
            />
            <span class="form-tip">瓶 + 内容物的总重量，库存按此值记录</span>
          </el-form-item>

          <el-form-item label="皮重（g，选填）">
            <el-input-number
              v-model="form.tare_weight"
              :min="0"
              :max="999999"
              :precision="2"
              :step="10"
              controls-position="right"
              style="width: 220px"
            />
            <span class="form-tip">只用于参考净量和判断用完，不参与库存扣减</span>
          </el-form-item>

          <el-form-item label="入库量（带瓶）">
            <el-tag type="success" size="large">{{ formatWeight(stockQuantity) }}</el-tag>
            <span class="form-tip">库存增加的就是这个带瓶质量</span>
          </el-form-item>

          <el-form-item label="参考净量">
            <span v-if="referenceNetWeight !== null">{{ formatWeight(referenceNetWeight) }}</span>
            <span v-else class="form-tip">未填皮重，无法计算参考净量</span>
            <span class="form-tip">净量 = 毛重 − 皮重，仅供参考</span>
          </el-form-item>
        </el-form>
      </div>

      <!-- 步骤 2：读取瓶号 -->
      <div v-else-if="currentStep === 2" class="step-body">
        <el-alert
          type="warning"
          :closable="false"
          show-icon
          title="请扫描或输入瓶身企业条码"
          description="每个瓶号只能入库一次，实验室空瓶不复用；扫描枪等同于键盘输入，手工输入后按回车进入下一步。"
          class="step-alert"
        />

        <el-form label-width="120px" class="step-form">
          <el-form-item label="瓶号" required>
            <el-input
              ref="bottleInputRef"
              v-model.trim="form.bottle_no"
              maxlength="50"
              placeholder="扫描瓶身条码，或手工输入，如 1123456790406"
              style="width: 420px"
              @keyup.enter="nextStep"
            />
          </el-form-item>
          <el-form-item label="所属化学品">
            <span>{{ selectedChemical?.chinese_name || '-' }}</span>
          </el-form-item>
        </el-form>
      </div>

      <!-- 步骤 3：上架入库确认 -->
      <div v-else-if="currentStep === 3" class="step-body">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="化学品">{{ selectedChemical?.chinese_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="CAS 号">{{ selectedChemical?.cas_no || '-' }}</el-descriptions-item>
          <el-descriptions-item label="瓶号">{{ form.bottle_no }}</el-descriptions-item>
          <el-descriptions-item label="毛重（带瓶）">{{ formatWeight(form.gross_weight) }}</el-descriptions-item>
          <el-descriptions-item label="皮重（参考）">
            {{ form.tare_weight === null ? '未填' : formatWeight(form.tare_weight) }}
          </el-descriptions-item>
          <el-descriptions-item label="入库量（带瓶）">{{ formatWeight(stockQuantity) }}</el-descriptions-item>
        </el-descriptions>

        <el-form label-width="120px" class="step-form">
          <el-form-item label="备注">
            <el-input
              v-model.trim="form.purpose"
              type="textarea"
              :rows="2"
              maxlength="255"
              show-word-limit
              placeholder="选填，如供货商、批次说明"
              style="width: 520px"
            />
          </el-form-item>
          <el-form-item label="上架">
            <span class="form-tip">暂不记录库位，确认入库后直接完成。</span>
          </el-form-item>
        </el-form>
      </div>

      <!-- 步骤 4：完成 -->
      <div v-else-if="currentStep === 4 && result" class="step-body">
        <el-result icon="success" title="入库完成">
          <template #sub-title>
            {{ result.record.chemical_name }} · 瓶号 {{ result.bottle.bottle_no }} ·
            入库 {{ formatWeight(result.record.quantity) }}
          </template>
        </el-result>

        <el-descriptions :column="2" border>
          <el-descriptions-item label="化学品">{{ result.record.chemical_name }}</el-descriptions-item>
          <el-descriptions-item label="瓶号">{{ result.bottle.bottle_no }}</el-descriptions-item>
          <el-descriptions-item label="入库量（带瓶）">{{ formatWeight(result.record.quantity) }}</el-descriptions-item>
          <el-descriptions-item label="瓶当前毛重">{{ formatWeight(result.bottle.current_weight) }}</el-descriptions-item>
          <el-descriptions-item label="品种库存（带瓶）">{{ formatWeight(result.chemical_stock) }}</el-descriptions-item>
          <el-descriptions-item label="操作人">{{ result.record.operator_name }}</el-descriptions-item>
        </el-descriptions>

        <div class="result-actions">
          <el-button type="primary" @click="continueSame">继续入库同款</el-button>
          <el-button @click="router.push('/ledger')">查看台账</el-button>
          <el-button @click="cancelOperation">重新开始</el-button>
        </div>
      </div>

      <div v-if="currentStep < 4" class="step-footer">
        <el-button :disabled="submitting" @click="cancelOperation">取消本次入库</el-button>
        <el-button :disabled="currentStep === 0 || submitting" @click="prevStep">上一步</el-button>
        <el-button
          v-if="currentStep < 3"
          type="primary"
          :disabled="submitting"
          @click="nextStep"
        >
          下一步
        </el-button>
        <el-button
          v-else
          type="primary"
          :loading="submitting"
          @click="submitInbound"
        >
          确认入库
        </el-button>
      </div>
      </div>
    </StockIdentityGate>
  </el-card>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import StockIdentityGate from '@/components/StockIdentityGate.vue'
import { useStockDraft } from '@/utils/stockDraft'
import { ElMessage } from 'element-plus'
import { getChemicals } from '@/api/chemical'
import { stockIn } from '@/api/stock'
import { useUserStore } from '@/store/user'
import { formatWeight as formatSharedWeight } from '@/utils/format'
import LabelRecognition from '@/components/LabelRecognition.vue'
import BalanceReader from '@/components/BalanceReader.vue'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const formatWeight = (value) => formatSharedWeight(value, 4)

const steps = ['确认品种', '称重', '读取瓶号', '上架入库', '完成']
const currentStep = ref(0)
const submitting = ref(false)
const chemicals = ref([])
const result = ref(null)
const bottleInputRef = ref()
const labelRef = ref()
const balanceRef = ref()
const automaticWeight = ref(false)
const restoredDraft = ref(false)
let operationEpoch = 0

function clearRecognized() {
  form.chemical_id = null
  form.gross_weight = 0
  form.tare_weight = null
  form.bottle_no = ''
  form.purpose = ''
}
function acceptRecognized(chemical) {
  const index = chemicals.value.findIndex((item) => item.id === chemical.id)
  if (index < 0) chemicals.value.push(chemical)
  else chemicals.value[index] = chemical
  form.chemical_id = chemical.id
}

const form = reactive({
  chemical_id: null,
  gross_weight: 0,
  tare_weight: null,
  bottle_no: '',
  purpose: ''
})

const selectedChemical = computed(() =>
  chemicals.value.find((item) => item.id === form.chemical_id) || null
)

// 入库量 = 带瓶毛重；皮重不参与库存
const stockQuantity = computed(() => Number(form.gross_weight) || 0)

// 参考净量：只有填了皮重才算，未填显示为空
const referenceNetWeight = computed(() => {
  if (form.tare_weight === null || form.tare_weight === undefined) return null
  const gross = Number(form.gross_weight) || 0
  const tare = Number(form.tare_weight) || 0
  return Math.max(gross - tare, 0)
})


async function fetchChemicals() {
  const version = operationEpoch
  try {
    const first = await getChemicals({ page: 1, size: 100 })
    let items = first.items || []
    const pages = Math.ceil((first.total || 0) / 100)
    for (let page = 2; page <= pages; page += 1) {
      const data = await getChemicals({ page, size: 100 })
      items = items.concat(data.items || [])
    }
    if (version !== operationEpoch) return
    chemicals.value = selectedChemical.value?.id === 'draft' ? [...items, selectedChemical.value] : items

    const presetId = Number(route.query.chemical_id)
    if (!form.chemical_id && presetId && items.some((item) => item.id === presetId)) {
      form.chemical_id = presetId
      currentStep.value = 0
    }
  } catch {
    // request.js 已提示
  }
}

function validateWeight() {
  if (!form.gross_weight || form.gross_weight <= 0) {
    ElMessage.warning('请输入大于 0 的带瓶毛重')
    return false
  }
  if (form.tare_weight !== null && form.tare_weight !== undefined) {
    if (form.tare_weight < 0) {
      ElMessage.warning('皮重不能为负数')
      return false
    }
    if (form.gross_weight <= form.tare_weight) {
      ElMessage.warning('毛重必须大于皮重')
      return false
    }
  }
  return true
}

async function nextStep() {
  if (currentStep.value === 0) {
    if (labelRef.value && !labelRef.value.canProceed()) {
      ElMessage.warning('请先确认识别信息，或点击纯人工输入')
      return
    }
    if (!form.chemical_id) {
      ElMessage.warning('请先选择化学品')
      return
    }
    currentStep.value = 1
    return
  }

  if (currentStep.value === 1) {
    if (balanceRef.value && !balanceRef.value.canProceed()) { ElMessage.warning('请等待新的稳定读数或锁定重量，也可切换手工输入'); return }
    if (!validateWeight()) return
    currentStep.value = 2
    nextTick(() => bottleInputRef.value?.focus())
    return
  }

  if (currentStep.value === 2) {
    if (!form.bottle_no) {
      ElMessage.warning('请扫描或输入瓶号')
      return
    }
    currentStep.value = 3
    return
  }

  if (currentStep.value < 3) {
    currentStep.value += 1
  }
}

function prevStep() {
  if (currentStep.value > 0) currentStep.value -= 1
}

async function submitInbound() {
  if (submitting.value) return
  if (!form.chemical_id || !form.bottle_no) {
    ElMessage.warning('入库信息不完整')
    return
  }
  if (!validateWeight()) return

  submitting.value = true
  try {
    result.value = await stockIn({
      chemical_id: form.chemical_id === 'draft' ? null : form.chemical_id,
      new_chemical: selectedChemical.value?.new_chemical || null,
      bottle_no: form.bottle_no.trim(),
      gross_weight: form.gross_weight,
      tare_weight: form.tare_weight,
      purpose: form.purpose || null
    })
    const savedChemical = selectedChemical.value
    acceptRecognized({ ...savedChemical, id: result.value.record.chemical_id, new_chemical: undefined, stock: result.value.chemical_stock })
    currentStep.value = 4
    ElMessage.success('入库完成')
  } catch {
    // request.js 已提示
  } finally {
    submitting.value = false
  }
}

function continueSame() {
  // 保留化学品，清空本次瓶号与重量，直接回到称重步骤
  form.gross_weight = 0
  form.tare_weight = null
  form.bottle_no = ''
  form.purpose = ''
  result.value = null
  currentStep.value = 1
}

function resetAll() {
  operationEpoch++
  restoredDraft.value = false
  form.chemical_id = null
  form.gross_weight = 0
  form.tare_weight = null
  form.bottle_no = ''
  form.purpose = ''
  result.value = null
  currentStep.value = 0
}

const { cancel: cancelOperation, canceling } = useStockDraft({
  mode: 'inbound', labelRef, submitting,
  finished: () => currentStep.value === 4,
  snapshot: () => ({ form: { ...form }, currentStep: currentStep.value, result: result.value, chemical: selectedChemical.value }),
  restore: (data) => {
    restoredDraft.value = true
    Object.assign(form, data.form)
    currentStep.value = data.currentStep || 0
    result.value = data.result || null
    if (data.chemical) chemicals.value = [data.chemical]
  },
  reset: () => { resetAll(); automaticWeight.value = false }
})

onMounted(fetchChemicals)
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.header-tip {
  color: #909399;
  font-size: 12px;
}

.steps {
  margin: 8px 0 28px;
}

.step-body {
  min-height: 300px;
  max-width: 820px;
  margin: 0 auto;
  padding: 8px 0;
}

.step-alert {
  margin-bottom: 20px;
}

.actions { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }

.step-form {
  margin-top: 8px;
}

.chem-desc {
  margin-top: 8px;
}

.inline-link {
  margin-left: 12px;
}

.form-tip {
  margin-left: 10px;
  color: #909399;
  font-size: 12px;
}

.step-footer {
  display: flex;
  justify-content: center;
  gap: 16px;
  padding-top: 24px;
  border-top: 1px solid #ebeef5;
  margin-top: 24px;
}

.result-actions {
  display: flex;
  justify-content: center;
  gap: 12px;
  margin-top: 20px;
}
</style>
