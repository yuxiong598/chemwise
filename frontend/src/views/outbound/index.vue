<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-header">
        <span>化学品出库</span>
        <span class="header-tip">
          出库量 = 出库前带瓶毛重 − 出库后带瓶毛重；学生可出库
        </span>
      </div>
    </template>

    <el-steps :active="currentStep" finish-status="success" align-center class="steps">
      <el-step v-for="step in steps" :key="step" :title="step" />
    </el-steps>

    <!-- 步骤 0：人脸核验占位 -->
    <div v-if="currentStep === 0" class="step-body">
      <el-result icon="info" title="人脸核验暂未启用">
        <template #sub-title>
          人脸识别模块将在后续步骤接入，当前直接进入下一步。
          <br />
          当前操作人：{{ userStore.userInfo?.real_name || userStore.userInfo?.username }}
        </template>
      </el-result>
    </div>

    <!-- 步骤 1：识别化学品 -->
    <div v-else-if="currentStep === 1" class="step-body">
      <LabelRecognition ref="labelRef" @picked="acceptRecognized" @clear="clearRecognized" />

      <el-form label-width="100px" class="step-form">
        <el-form-item label="化学品" required>
          <el-select
            v-model="form.chemical_id"
            filterable
            clearable
            placeholder="按中文名 / 英文名 / CAS 搜索"
            style="width: 420px"
            @change="handleChemicalChange"
          >
            <el-option
              v-for="c in chemicals"
              :key="c.id"
              :label="chemicalLabel(c)"
              :value="c.id"
            />
          </el-select>
        </el-form-item>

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

        <el-empty v-if="!chemicals.length" description="还没有化学品品种" />
      </el-form>
    </div>

    <!-- 步骤 2：选择瓶 -->
    <div v-else-if="currentStep === 2" class="step-body">
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="选择本次取用的瓶"
        description="可以扫描瓶身条码定位，也可以直接在下方表格点选；同一品种可能有多个瓶。"
        class="step-alert"
      />

      <div class="scan-row">
        <el-input
          v-model.trim="form.bottle_no"
          maxlength="50"
          placeholder="扫描或输入瓶号后回车"
          style="width: 360px"
          @keyup.enter="locateBottle"
        />
        <el-button type="primary" plain @click="locateBottle">定位瓶号</el-button>
        <el-button v-if="userStore.isAdmin" link type="primary" @click="router.push('/inbound')">
          该品种没有瓶？去入库
        </el-button>
      </div>

      <el-table
        v-loading="bottlesLoading"
        :data="bottles"
        border
        size="small"
        highlight-current-row
        empty-text="该品种没有在库的瓶"
        @current-change="selectBottle"
      >
        <el-table-column prop="bottle_no" label="瓶号" min-width="160" />
        <el-table-column label="皮重（参考）" width="110" align="right">
          <template #default="{ row }">{{ formatWeight(row.tare_weight) }}</template>
        </el-table-column>
        <el-table-column label="当前毛重（带瓶）" width="140" align="right">
          <template #default="{ row }">{{ formatWeight(row.current_weight) }}</template>
        </el-table-column>
        <el-table-column label="参考净量" width="110" align="right">
          <template #default="{ row }">{{ formatWeight(row.net_weight) }}</template>
        </el-table-column>
        <el-table-column label="最近更新" min-width="170">
          <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
        </el-table-column>
      </el-table>

      <el-alert
        v-if="selectedBottle"
        type="success"
        :closable="false"
        show-icon
        class="selected-alert"
        :title="`已选瓶号：${selectedBottle.bottle_no}，瓶记录带瓶毛重 ${formatWeight(selectedBottle.current_weight)}，参考净量 ${formatWeight(selectedBottle.net_weight)}`"
      />
    </div>

    <!-- 步骤 3：出库前称重 -->
    <div v-else-if="currentStep === 3" class="step-body">
      <BalanceReader ref="balanceRef" key="before" @weight="form.weight_before = $event" @automatic="automaticWeight = $event" />

      <el-form label-width="160px" class="step-form">
        <el-form-item label="瓶号">
          <span>{{ selectedBottle?.bottle_no || '-' }}</span>
        </el-form-item>
        <el-form-item label="瓶记录毛重（带瓶）">
          <span>{{ formatWeight(selectedBottle?.current_weight) }}</span>
        </el-form-item>
        <el-form-item label="出库前毛重（带瓶，g）" required>
          <el-input-number
            v-model="form.weight_before"
            :disabled="automaticWeight"
            :min="0"
            :max="999999"
            :precision="4"
            :step="10"
            controls-position="right"
            style="width: 220px"
          />
          <span class="form-tip">称量「瓶 + 试剂」的总重量</span>
        </el-form-item>
      </el-form>

      <el-alert
        v-if="weightDiffText"
        type="warning"
        :closable="false"
        show-icon
        :title="weightDiffText"
      />
    </div>

    <!-- 步骤 4：领用 -->
    <div v-else-if="currentStep === 4" class="step-body">
      <el-result icon="info" title="请取用试剂">
        <template #sub-title>
          取用完成后点击下一步，再称量「出库后毛重」。
          <br />
          出库后重量与出库前重量的差值就是本次用量。
        </template>
      </el-result>
    </div>

    <!-- 步骤 5：出库后称重 + 确认 -->
    <div v-else-if="currentStep === 5" class="step-body">
      <BalanceReader ref="balanceRef" key="after" @weight="form.weight_after = $event" @automatic="automaticWeight = $event" />
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="请输入出库后毛重"
        description="出库后毛重必须小于出库前毛重，且不能小于空瓶皮重。"
        class="step-alert"
      />

      <el-form label-width="160px" class="step-form">
        <el-form-item label="出库前毛重（带瓶）">
          <span>{{ formatWeight(form.weight_before) }}</span>
        </el-form-item>
        <el-form-item label="出库后毛重（带瓶，g）" required>
          <el-input-number
            v-model="form.weight_after"
            :disabled="automaticWeight"
            :min="0"
            :max="999999"
            :precision="4"
            :step="10"
            controls-position="right"
            style="width: 220px"
          />
        </el-form-item>
        <el-form-item label="预计用量（差值）">
          <el-tag type="success" size="large">{{ formatWeight(usage) }}</el-tag>
        </el-form-item>
        <el-form-item label="用途">
          <el-input
            v-model.trim="form.purpose"
            type="textarea"
            :rows="2"
            maxlength="255"
            show-word-limit
            placeholder="选填，如实验名称、领用说明"
            style="width: 520px"
          />
        </el-form-item>
      </el-form>

      <el-descriptions :column="2" border>
        <el-descriptions-item label="化学品">{{ selectedChemical?.chinese_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="瓶号">{{ selectedBottle?.bottle_no || '-' }}</el-descriptions-item>
        <el-descriptions-item label="出库前（带瓶）">{{ formatWeight(form.weight_before) }}</el-descriptions-item>
        <el-descriptions-item label="出库后（带瓶）">{{ formatWeight(form.weight_after) }}</el-descriptions-item>
        <el-descriptions-item label="预计用量（差值）">{{ formatWeight(usage) }}</el-descriptions-item>
        <el-descriptions-item label="皮重（参考）">{{ formatWeight(selectedBottle?.tare_weight) }}</el-descriptions-item>
      </el-descriptions>
    </div>

    <!-- 步骤 6：完成 -->
    <div v-else-if="currentStep === 6 && result" class="step-body">
      <el-result icon="success" title="出库完成">
        <template #sub-title>
          {{ result.record.chemical_name }} · 瓶号 {{ result.bottle.bottle_no }} ·
          用量 {{ formatWeight(result.record.quantity) }}
        </template>
      </el-result>

      <el-alert
        v-if="result.weight_warning"
        type="warning"
        :closable="false"
        show-icon
        :title="result.weight_warning"
        class="step-alert"
      />

      <el-descriptions :column="2" border>
        <el-descriptions-item label="化学品">{{ result.record.chemical_name }}</el-descriptions-item>
        <el-descriptions-item label="瓶号">{{ result.bottle.bottle_no }}</el-descriptions-item>
        <el-descriptions-item label="出库前（带瓶）">{{ formatWeight(result.record.weight_before) }}</el-descriptions-item>
        <el-descriptions-item label="出库后（带瓶）">{{ formatWeight(result.record.weight_after) }}</el-descriptions-item>
        <el-descriptions-item label="出库量（差值）">{{ formatWeight(result.record.quantity) }}</el-descriptions-item>
        <el-descriptions-item label="未登记损耗">
          {{ formatWeight(result.record.loss_weight) }}
        </el-descriptions-item>
        <el-descriptions-item label="空瓶残余核销">
          {{ formatWeight(result.record.residual_weight) }}
        </el-descriptions-item>
        <el-descriptions-item label="品种库存（带瓶）">{{ formatWeight(result.chemical_stock) }}</el-descriptions-item>
        <el-descriptions-item label="瓶状态">
          {{ bottleStatusLabel[result.bottle.status] }}
        </el-descriptions-item>
        <el-descriptions-item label="操作人">{{ result.record.operator_name }}</el-descriptions-item>
      </el-descriptions>

      <div class="result-actions">
        <el-button type="primary" @click="continueSame">继续出库</el-button>
        <el-button @click="router.push('/records')">查看记录</el-button>
        <el-button @click="resetAll">重新开始</el-button>
      </div>
    </div>

    <div v-if="currentStep < 6" class="step-footer">
      <el-button :disabled="currentStep === 0 || submitting" @click="prevStep">上一步</el-button>
      <el-button
        v-if="currentStep < 5"
        type="primary"
        :disabled="submitting"
        @click="nextStep"
      >
        {{ currentStep === 0 ? '开始出库' : '下一步' }}
      </el-button>
      <el-button v-else type="primary" :loading="submitting" @click="submitOutbound">
        确认出库
      </el-button>
    </div>
  </el-card>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getChemicals } from '@/api/chemical'
import { getBottle, getChemicalBottles } from '@/api/bottle'
import { stockOut } from '@/api/stock'
import { useUserStore } from '@/store/user'
import { formatDateTime, formatWeight as formatSharedWeight } from '@/utils/format'
import LabelRecognition from '@/components/LabelRecognition.vue'
import BalanceReader from '@/components/BalanceReader.vue'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const formatWeight = (value) => formatSharedWeight(value, 4)

const steps = ['人脸核验', 'OCR识别', '选择瓶', '出库前称重', '领用', '出库后称重', '完成']
const currentStep = ref(0)
const submitting = ref(false)
const chemicals = ref([])
const bottles = ref([])
const bottlesLoading = ref(false)
const selectedBottle = ref(null)
const result = ref(null)
const labelRef = ref()
const balanceRef = ref()
const automaticWeight = ref(false)

function clearRecognized() { form.chemical_id = null; handleChemicalChange() }
function acceptRecognized(chemical) {
  const index = chemicals.value.findIndex((item) => item.id === chemical.id)
  if (index < 0) chemicals.value.push(chemical)
  else chemicals.value[index] = chemical
  form.chemical_id = chemical.id
  handleChemicalChange()
}

const bottleStatusLabel = {
  in_stock: '在库',
  empty: '已用完',
  scrapped: '已报废'
}

const form = reactive({
  chemical_id: null,
  bottle_no: '',
  weight_before: 0,
  weight_after: 0,
  purpose: ''
})

const selectedChemical = computed(() =>
  chemicals.value.find((item) => item.id === form.chemical_id) || null
)

const usage = computed(() => {
  const before = Number(form.weight_before) || 0
  const after = Number(form.weight_after) || 0
  return Math.max(before - after, 0)
})

const weightDiffText = computed(() => {
  if (!selectedBottle.value || !form.weight_before) return ''
  const expected = Number(selectedBottle.value.current_weight)
  const diff = Number(form.weight_before) - expected
  const tolerance = Math.max(1, expected * 0.01)
  if (Math.abs(diff) <= tolerance) return ''
  return `出库前带瓶毛重与瓶记录相差 ${Math.abs(diff).toFixed(2)} g，提交后系统会按未登记损耗调账，请确认是否拿错瓶。`
})

function chemicalLabel(chemical) {
  const parts = [chemical.chinese_name]
  if (chemical.cas_no) parts.push(chemical.cas_no)
  if (chemical.specification) parts.push(chemical.specification)
  return parts.join(' / ')
}

async function fetchChemicals() {
  try {
    const first = await getChemicals({ page: 1, size: 100 })
    let items = first.items || []
    const pages = Math.ceil((first.total || 0) / 100)
    for (let page = 2; page <= pages; page += 1) {
      const data = await getChemicals({ page, size: 100 })
      items = items.concat(data.items || [])
    }
    chemicals.value = items

    const presetId = Number(route.query.chemical_id)
    if (presetId && items.some((item) => item.id === presetId)) {
      form.chemical_id = presetId
      currentStep.value = 1
    }
  } catch {
    // request.js 已提示
  }
}

async function fetchBottles() {
  if (!form.chemical_id) return
  bottlesLoading.value = true
  try {
    bottles.value = await getChemicalBottles(form.chemical_id, { status: 'in_stock' })
    if (bottles.value.length === 1) {
      selectBottle(bottles.value[0])
    }
  } catch {
    bottles.value = []
  } finally {
    bottlesLoading.value = false
  }
}

function handleChemicalChange() {
  selectedBottle.value = null
  bottles.value = []
  form.bottle_no = ''
  form.weight_before = 0
  form.weight_after = 0
}

function selectBottle(bottle) {
  if (!bottle) return
  selectedBottle.value = bottle
  form.bottle_no = bottle.bottle_no
  // 实际称重必须来自天平或人工，不能把历史瓶重当作本次测量。
  form.weight_before = 0
}

async function locateBottle() {
  const bottleNo = form.bottle_no.trim()
  if (!bottleNo) {
    ElMessage.warning('请输入瓶号')
    return
  }
  try {
    const bottle = await getBottle(bottleNo)
    if (bottle.chemical_id !== form.chemical_id) {
      ElMessage.error('该瓶不属于当前化学品')
      return
    }
    if (bottle.status !== 'in_stock') {
      ElMessage.error('该瓶不在库，不能出库')
      return
    }
    if (!bottles.value.some((item) => item.id === bottle.id)) {
      bottles.value.unshift(bottle)
    }
    selectBottle(bottle)
    ElMessage.success(`已选中瓶号 ${bottle.bottle_no}`)
  } catch {
    // request.js 已提示
  }
}

async function nextStep() {
  if (currentStep.value === 1) {
    if (labelRef.value && !labelRef.value.canProceed()) {
      ElMessage.warning('请先确认识别信息，或点击纯人工输入')
      return
    }
    if (!form.chemical_id) {
      ElMessage.warning('请先选择化学品')
      return
    }
    await fetchBottles()
    currentStep.value = 2
    return
  }

  if (currentStep.value === 2) {
    if (!selectedBottle.value) {
      ElMessage.warning('请选择要出库的瓶')
      return
    }
    currentStep.value = 3
    return
  }

  if (currentStep.value === 3) {
    if (balanceRef.value && !balanceRef.value.canProceed()) { ElMessage.warning('请等待新的稳定读数或锁定重量，也可切换手工输入'); return }
    if (!form.weight_before || form.weight_before <= 0) {
      ElMessage.warning('请输入大于 0 的出库前毛重')
      return
    }
    currentStep.value = 4
    return
  }

  if (currentStep.value === 4) {
    currentStep.value = 5
    return
  }

  if (currentStep.value < 5) {
    currentStep.value += 1
  }
}

function prevStep() {
  if (currentStep.value > 0) currentStep.value -= 1
}

function validateAfterWeight() {
  if (form.weight_after === null || form.weight_after === undefined || form.weight_after < 0) {
    ElMessage.warning('请输入出库后毛重')
    return false
  }
  if (form.weight_after >= form.weight_before) {
    ElMessage.warning('出库后毛重必须小于出库前毛重')
    return false
  }
  if (selectedBottle.value && form.weight_after < Number(selectedBottle.value.tare_weight)) {
    ElMessage.warning('出库后毛重不能小于皮重')
    return false
  }
  return true
}

async function submitOutbound() {
  if (submitting.value) return
  if (balanceRef.value && !balanceRef.value.canProceed()) { ElMessage.warning('请先取得新的稳定出库后重量或切换手工输入'); return }
  if (!selectedBottle.value) {
    ElMessage.warning('请选择要出库的瓶')
    return
  }
  if (!validateAfterWeight()) return

  submitting.value = true
  try {
    result.value = await stockOut({
      bottle_no: selectedBottle.value.bottle_no,
      weight_before: form.weight_before,
      weight_after: form.weight_after,
      purpose: form.purpose || null
    })
    currentStep.value = 6
    ElMessage.success('出库完成')
  } catch {
    // request.js 已提示
  } finally {
    submitting.value = false
  }
}

async function continueSame() {
  selectedBottle.value = null
  form.bottle_no = ''
  form.weight_before = 0
  form.weight_after = 0
  form.purpose = ''
  result.value = null
  await fetchBottles()
  currentStep.value = 2
}

function resetAll() {
  form.chemical_id = null
  form.bottle_no = ''
  form.weight_before = 0
  form.weight_after = 0
  form.purpose = ''
  selectedBottle.value = null
  bottles.value = []
  result.value = null
  currentStep.value = 0
}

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

.step-form {
  margin-top: 8px;
}

.chem-desc {
  margin-top: 8px;
}

.scan-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}

.selected-alert {
  margin-top: 16px;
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
