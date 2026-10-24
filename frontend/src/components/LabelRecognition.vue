<template>
  <div class="recognition">
    <el-alert :type="enabled ? 'info' : 'warning'" :closable="false" show-icon
      :title="enabled ? '上传标签识别名称，确认后再继续' : '标签识别尚未配置或暂不可用，可使用下方人工选择'"
      description="CAS 号为模型建议，需要人工核对；规格、纯度由人工填写，不确定可留空。识别结果不会直接修改库存。" />
    <div class="actions">
      <label><span class="file-label">选择标签图片</span><input ref="fileInput" type="file" accept="image/jpeg,image/png,image/webp" :disabled="!enabled || busy" @change="chooseFile" /></label>
      <el-button type="primary" :loading="submitting" :disabled="!enabled || !imageData || busy" @click="startRecognition">{{ job ? '重新识别' : '上传并识别' }}</el-button>
      <el-button :disabled="submitting || confirming" @click="useManual">纯人工输入</el-button>
    </div>
    <p class="tip">支持 JPEG、PNG、WebP，最大 4 MB。上传后会通过后端发送至识别服务。</p>
    <el-image v-if="previewUrl" :src="previewUrl" fit="contain" class="preview" :preview-src-list="[previewUrl]" />
    <el-alert v-if="job && ['queued', 'processing'].includes(job.status)" type="info" :closable="false" show-icon
      :title="job.status === 'queued' ? `正在排队，当前等待位置：${job.queue_position || 1}` : '正在识别标签，请稍候…'" />
    <el-alert v-if="error || job?.error_msg" type="warning" :title="error || job.error_msg" :closable="false" show-icon />
    <el-button v-if="pollPaused && job" class="actions" @click="poll">恢复查询</el-button>

    <template v-if="job && ['pending', 'failed'].includes(job.status)">
      <div class="actions">
        <el-tag v-if="job.status === 'pending'">识别完成，待人工确认</el-tag>
        <el-button @click="correcting = true">人工纠错</el-button>
        <el-button :disabled="!review.chinese_name || candidateLoading" :loading="candidateLoading" @click="findCandidates">按名称查找已有品种</el-button>
      </div>
      <p v-if="job.parsed_result?.warning" class="tip">{{ job.parsed_result.warning }}</p>
      <el-form label-width="110px" @submit.prevent>
        <el-form-item label="名称" required><el-input v-model.trim="review.chinese_name" :disabled="!correcting" maxlength="100" @input="nameChanged" /></el-form-item>
        <el-form-item label="CAS 建议/修正"><el-input v-model.trim="review.cas_no" :disabled="!correcting" maxlength="30" placeholder="未知可留空；点击人工纠错可修改或清空" @input="casChanged" /></el-form-item>
        <el-form-item v-if="review.cas_no" label="CAS 核对"><el-checkbox v-model="review.cas_reviewed">我已人工核对该 CAS 号，确认用于当前名称</el-checkbox></el-form-item>
        <el-form-item label="规格（人工）"><el-input v-model.trim="review.specification" maxlength="50" placeholder="选填，不确定可留空" /></el-form-item>
        <el-form-item label="纯度（人工）"><el-input v-model.trim="review.purity" maxlength="30" placeholder="选填，不确定可留空" /></el-form-item>
        <el-form-item label="品种处理">
          <el-radio-group v-model="matchMode"><el-radio value="existing">匹配已有品种</el-radio><el-radio v-if="allowCreate" value="new">新建品种</el-radio></el-radio-group>
        </el-form-item>
        <el-form-item v-if="matchMode === 'existing'" label="已有品种" required>
          <el-select v-model="chemicalId" filterable clearable placeholder="请明确选择，不会自动按名称合并" style="width: 100%">
            <el-option v-for="item in candidates" :key="item.id" :value="item.id" :label="[item.chinese_name, item.cas_no, item.specification, item.purity].filter(Boolean).join(' / ')" />
          </el-select>
          <p class="tip">匹配已有品种不会修改原资料；如实际规格不同，入库时请新建品种。出库只能选择已有品种。</p>
        </el-form-item>
        <template v-else>
          <el-form-item label="分类" required><el-select v-model="categoryId" style="width: 100%"><el-option v-for="item in categories" :key="item.id" :value="item.id" :label="item.name" /></el-select></el-form-item>
          <el-form-item label="最低带瓶库存"><el-input-number v-model="minStock" :min="0" :max="999999" :precision="2" /><span class="tip">g</span></el-form-item>
        </template>
        <el-form-item><el-button type="success" :loading="confirming" @click="confirmInformation">确认信息</el-button></el-form-item>
      </el-form>
    </template>
    <el-alert v-if="job?.status === 'confirmed'" title="信息已确认，已选中对应化学品，可以继续称重或选瓶。" type="success" :closable="false" show-icon />
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getChemicals } from '@/api/chemical'
import { getCategories } from '@/api/category'
import { confirmOcr, discardOcr, getActiveOcr, getOcr, getOcrConfig, getOcrImage, submitOcr } from '@/api/ocr'
import { useUserStore } from '@/store/user'

const props = defineProps({ allowCreate: { type: Boolean, default: false } })
const emit = defineEmits(['picked', 'clear'])
const storageKey = `ocr_active_${useUserStore().userInfo?.id}`
const enabled = ref(false), initializing = ref(true), submitting = ref(false), confirming = ref(false), candidateLoading = ref(false)
const job = ref(null), error = ref(''), pollPaused = ref(false), correcting = ref(false)
const imageData = ref(''), previewUrl = ref(''), fileInput = ref()
const candidates = ref([]), categories = ref([]), matchMode = ref('existing'), chemicalId = ref(null), categoryId = ref(null), minStock = ref(0)
const review = reactive({ chinese_name: '', cas_no: '', specification: '', purity: '', cas_source: 'none', cas_reviewed: false })
const busy = computed(() => initializing.value || submitting.value || confirming.value || ['queued', 'processing'].includes(job.value?.status))
let timer, alive = true, requestId = null, candidateRequest = 0

function message(exc) { return typeof exc.response?.data?.detail === 'string' ? exc.response.data.detail : '操作失败，请稍后再试或使用人工输入' }
function stopPolling() { clearTimeout(timer) }
function setPreview(url) { if (previewUrl.value.startsWith('blob:')) URL.revokeObjectURL(previewUrl.value); previewUrl.value = url }
function nameChanged() { review.cas_no = ''; review.cas_source = 'none'; review.cas_reviewed = false; chemicalId.value = null; candidates.value = []; candidateRequest++; candidateLoading.value = false }
function casChanged() { review.cas_source = review.cas_no ? 'manual' : 'none'; review.cas_reviewed = false }
function loadReview() {
  const parsed = job.value.parsed_result || {}
  Object.assign(review, { chinese_name: parsed.chinese_name || '', cas_no: parsed.cas_suggestion || '', specification: '', purity: '', cas_source: parsed.cas_suggestion ? 'model' : 'none', cas_reviewed: false })
  correcting.value = job.value.status === 'failed'
  chemicalId.value = null
  if (review.chinese_name) findCandidates()
}
async function findCandidates() {
  const version = ++candidateRequest
  candidateLoading.value = true
  try {
    const data = await getChemicals({ page: 1, size: 100, keyword: review.chinese_name })
    if (version === candidateRequest && alive) { candidates.value = data.items; chemicalId.value = null }
  } catch { /* 请求层统一提示 */ }
  finally { if (version === candidateRequest) candidateLoading.value = false }
}
async function poll() {
  stopPolling(); pollPaused.value = false; error.value = ''
  if (!job.value || !alive) return
  const id = job.value.id
  try {
    const data = await getOcr(id)
    if (!alive || job.value?.id !== id) return
    job.value = data
    if (['queued', 'processing'].includes(data.status)) timer = setTimeout(poll, 1200)
    else if (['pending', 'failed'].includes(data.status)) loadReview()
  } catch (exc) { if (alive) { error.value = message(exc); pollPaused.value = true } }
}
async function abandonCurrent() {
  if (job.value && !['confirmed', 'discarded'].includes(job.value.status)) await discardOcr(job.value.id)
  stopPolling(); sessionStorage.removeItem(storageKey); job.value = null
}
async function chooseFile(event) {
  const file = event.target.files?.[0]
  if (!file) return
  if (file.size > 4 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    ElMessage.warning('请选择不超过 4 MB 的 JPEG、PNG 或 WebP 图片'); event.target.value = ''; return
  }
  submitting.value = true
  try {
    await abandonCurrent()
    const dataUrl = await new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = reject; reader.readAsDataURL(file) })
    if (!alive) return
    setPreview(URL.createObjectURL(file)); imageData.value = dataUrl.split(',')[1]; requestId = crypto.randomUUID()
    error.value = ''; emit('clear')
  } catch (exc) { error.value = message(exc) }
  finally { submitting.value = false }
}
async function startRecognition() {
  if (busy.value || !imageData.value) return
  submitting.value = true; error.value = ''
  try {
    if (job.value) { await abandonCurrent(); requestId = crypto.randomUUID() }
    const data = await submitOcr({ request_id: requestId, image_base64: imageData.value })
    if (!alive) return
    job.value = data; sessionStorage.setItem(storageKey, String(data.id)); emit('clear'); poll()
  } catch (exc) { if (alive) error.value = message(exc) }
  finally { submitting.value = false }
}
async function useManual() {
  if (initializing.value || submitting.value || confirming.value) return
  try { await abandonCurrent(); imageData.value = ''; setPreview(''); error.value = ''; pollPaused.value = false; if (fileInput.value) fileInput.value.value = ''; emit('clear') }
  catch (exc) { error.value = message(exc) }
}
async function confirmInformation() {
  if (confirming.value) return
  if (!review.chinese_name || (review.cas_no && !review.cas_reviewed)) { ElMessage.warning('请填写名称，并核对 CAS 建议或将其清空'); return }
  if ((matchMode.value === 'existing' && !chemicalId.value) || (matchMode.value === 'new' && !categoryId.value)) { ElMessage.warning('请选择已有品种或新建品种的分类'); return }
  confirming.value = true; error.value = ''
  try {
    const data = await confirmOcr(job.value.id, {
      review: { ...review, cas_no: review.cas_no || null, specification: review.specification || null, purity: review.purity || null, cas_source: review.cas_no ? review.cas_source : 'none' },
      chemical_id: matchMode.value === 'existing' ? chemicalId.value : null,
      category_id: matchMode.value === 'new' ? categoryId.value : null,
      min_stock: matchMode.value === 'new' ? minStock.value : 0
    })
    job.value = data; sessionStorage.removeItem(storageKey)
    emit('picked', data.confirmed_result.chemical); ElMessage.success('信息已人工确认，尚未修改库存')
  } catch (exc) { error.value = message(exc) }
  finally { confirming.value = false }
}
defineExpose({ canProceed: () => !busy.value && ((!job.value && !imageData.value) || job.value?.status === 'confirmed') })
onMounted(async () => {
  try {
  try { enabled.value = (await getOcrConfig()).enabled } catch { /* 人工输入仍可用 */ }
  if (props.allowCreate) { try { categories.value = await getCategories() } catch { /* 请求层提示 */ } }
  let id = Number(sessionStorage.getItem(storageKey))
  if (!id && alive) {
    try {
      const active = await getActiveOcr()
      if (active && alive) { id = active.id; sessionStorage.setItem(storageKey, String(id)) }
    } catch { /* 查询失败不阻止人工输入 */ }
  }
  if (id && alive) {
    try {
      const data = await getOcr(id)
      if (!alive) return
      job.value = data
      if (['confirmed', 'discarded'].includes(data.status)) { job.value = null; sessionStorage.removeItem(storageKey); return }
      emit('clear')
      const image = await getOcrImage(id)
      if (!alive) return
      setPreview(URL.createObjectURL(image.data))
      // 恢复后可直接继续查询，也可以重新上传原始图片。
      imageData.value = await new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(',')[1]); reader.onerror = reject; reader.readAsDataURL(image.data) })
      requestId = crypto.randomUUID(); poll()
    } catch (exc) { error.value = message(exc); pollPaused.value = true }
  }
  } finally { initializing.value = false }
})
onUnmounted(() => { alive = false; stopPolling(); if (previewUrl.value.startsWith('blob:')) URL.revokeObjectURL(previewUrl.value) })
</script>

<style scoped>
.recognition { margin-bottom: 24px; padding-bottom: 16px; border-bottom: 1px solid #ebeef5; }
.actions { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin: 16px 0; }
.file-label { display: block; margin-bottom: 6px; font-size: 13px; }
.tip { color: #606266; font-size: 12px; line-height: 1.6; }
.preview { display: block; width: 100%; height: 200px; margin-bottom: 16px; background: #f5f7fa; }
</style>
