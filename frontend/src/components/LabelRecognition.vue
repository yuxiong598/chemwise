<template>
  <div class="recognition">
    <el-alert :type="manualMode || enabled ? 'info' : 'warning'" :closable="false" show-icon
      :title="manualMode ? '已切换纯人工输入，请填写名称并选择或新建品种' : initializing ? '正在检查识别服务，可随时切换人工输入' : enabled ? '摄像头拍照或上传标签图片，确认后再继续' : '标签识别暂不可用，请点击纯人工输入'" />
    <div class="actions">
      <template v-if="!manualMode">
        <el-button :disabled="!enabled || busy || !!imageData" :loading="cameraStarting" @click="openCamera()">摄像头拍照</el-button>
        <label><span class="file-label">上传标签图片</span><input ref="fileInput" type="file" accept="image/jpeg,image/png,image/webp" :disabled="!enabled || busy || !!imageData" @change="chooseFile" /></label>
        <el-button type="primary" :loading="submitting" :disabled="!enabled || !imageData || busy" @click="startRecognition">{{ job ? '重新识别' : '识别此图片' }}</el-button>
      </template>
      <el-button :type="manualMode ? 'primary' : 'default'" :disabled="confirming" @click="useManual">纯人工输入</el-button>
      <el-button v-if="manualMode" :disabled="confirming" @click="returnToRecognition">返回拍照 / 上传识别</el-button>
    </div>
    <template v-if="cameraOpen && !manualMode">
      <div class="camera-panel">
        <video ref="cameraVideo" autoplay muted playsinline class="camera-video" @loadeddata="cameraReady = true" />
        <div class="actions">
          <el-select v-if="cameraDevices.length > 1" v-model="cameraId" aria-label="选择摄像头" style="width: 220px" :disabled="cameraStarting" @change="openCamera">
            <el-option v-for="device in cameraDevices" :key="device.deviceId" :label="device.label || '摄像头'" :value="device.deviceId" />
          </el-select>
          <el-button type="primary" :disabled="!cameraReady || cameraStarting || busy" @click="takePhoto">拍摄照片</el-button>
          <el-button @click="closeCamera">关闭摄像头</el-button>
        </div>
        <p class="tip">请对准瓶身标签，确保名称清晰。拍照后先预览，再点击“识别此图片”。</p>
      </div>
    </template>
    <p v-if="!manualMode" class="tip">支持 JPEG、PNG、WebP，最大 4 MB。</p>
    <el-image v-if="previewUrl" :src="previewUrl" fit="contain" class="preview" :preview-src-list="[previewUrl]" />
    <el-alert v-if="job && ['queued', 'processing'].includes(job.status)" type="info" :closable="false" show-icon
      :title="job.status === 'queued' ? `正在排队，当前等待位置：${job.queue_position || 1}` : '正在识别标签，请稍候…'" />
    <el-alert v-if="error || job?.error_msg" type="warning" :title="error || job.error_msg" :closable="false" show-icon />
    <el-button v-if="pollPaused && job" class="actions" @click="poll">恢复查询</el-button>

    <template v-if="showReview">
      <div class="actions">
        <el-tag v-if="manualMode">人工输入，无需上传图片</el-tag>
        <el-tag v-else-if="job.status === 'pending'">识别完成，待人工确认</el-tag>
        <el-button v-if="!manualMode" @click="correcting = true">人工纠错</el-button>
      </div>
      <p v-if="job?.parsed_result?.warning" class="tip">{{ job.parsed_result.warning }}</p>
      <el-form label-width="110px" :disabled="confirming || submitting" @submit.prevent>
        <el-form-item label="品种处理">
          <el-radio-group v-model="matchMode"><el-radio value="existing">匹配已有品种</el-radio><el-radio v-if="allowCreate" value="new">新建品种</el-radio></el-radio-group>
        </el-form-item>
        <el-form-item v-if="matchMode === 'existing'" label="选择品种" required>
          <el-select v-model="chemicalId" filterable clearable remote remote-show-suffix :reserve-keyword="false"
            :remote-method="searchCandidates" :loading="candidateLoading" :no-data-text="candidateError || '未找到品种，请更换关键词'"
            no-match-text="未找到品种，请更换关键词" placeholder="输入中文名 / 英文名 / CAS 搜索并选择" style="width: 100%"
            @visible-change="openCandidates">
            <el-option v-for="item in candidates" :key="item.id" :value="item.id" :label="[item.chinese_name, item.cas_no, item.specification, item.purity].filter(Boolean).join(' / ')" />
          </el-select>
          <p v-if="candidateError" class="search-error" role="alert">{{ candidateError }}</p>
          <p v-else-if="candidateTotal > 100" class="tip">找到 {{ candidateTotal }} 个品种，当前显示前 100 个，请输入更具体的关键词。</p>
        </el-form-item>
        <el-form-item label="名称" required><el-input ref="nameInput" v-model.trim="review.chinese_name" :disabled="!manualMode && !correcting" maxlength="100" placeholder="输入或核对完整中文名或英文名" @input="nameChanged" /></el-form-item>
        <el-form-item v-if="catalogName" label="名录匹配">
          <el-space v-if="catalogMatches?.length" wrap>
            <el-tag v-for="name in catalogMatches" :key="name" type="warning">{{ name }}</el-tag>
          </el-space>
          <el-space v-else-if="catalogError" wrap>
            <span role="status">{{ catalogError }}</span>
            <el-button link type="primary" @click="lookupCatalog()">重试</el-button>
          </el-space>
          <span v-else role="status">{{ catalogMatches === null ? '正在查询本地名录…' : '当前本地名录未命中' }}</span>
        </el-form-item>
        <el-form-item :label="manualMode ? 'CAS 号（选填）' : 'CAS 建议/修正'"><el-input v-model.trim="review.cas_no" :disabled="!manualMode && !correcting" maxlength="30" placeholder="不确定可留空" @input="casChanged" /></el-form-item>
        <el-form-item v-if="review.cas_no" label="CAS 核对"><el-checkbox v-model="review.cas_reviewed">我已人工核对该 CAS 号，确认用于当前名称</el-checkbox></el-form-item>
        <template v-if="allowCreate && matchMode === 'new'">
          <ChemicalPropertyFields v-model:specification="review.specification" v-model:purity="review.purity" specification-label="规格（人工）" purity-label="纯度（人工）" />
          <el-form-item label="分类" required><el-select v-model="categoryId" style="width: 100%"><el-option v-for="item in categories" :key="item.id" :value="item.id" :label="item.name" /></el-select></el-form-item>
          <el-form-item label="危险/管控分类"><el-select v-model="hazardCategoryIds" multiple clearable filterable placeholder="可手工补充分类" style="width: 100%"><el-option v-for="item in hazardCategories" :key="item.id" :value="item.id" :label="item.name" /></el-select></el-form-item>
          <el-form-item label="最低带瓶库存"><el-input-number v-model="minStock" :min="0" :max="999999" :precision="2" /><span class="tip">g</span></el-form-item>
        </template>
        <el-form-item><el-button type="success" :loading="confirming" :disabled="submitting || candidateLoading || manualConfirmed" @click="confirmInformation">{{ manualConfirmed ? '已确认' : '确认信息' }}</el-button></el-form-item>
      </el-form>
    </template>
    <el-alert v-if="(job?.status === 'confirmed' || manualConfirmed) && props.initialChemical && !chemicalReviewError(activeReview, props.initialChemical)" title="信息已确认，已选中对应化学品，可以继续称重或选瓶。" type="success" :closable="false" show-icon />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { getChemical, getChemicals } from '@/api/chemical'
import { getCategories } from '@/api/category'
import { confirmOcr, discardOcr, getOcrByRequest, getOcr, getOcrConfig, matchHazardCatalog, submitOcr } from '@/api/ocr'
import { draftKey, readDraft, loadDraftImage, saveDraftImage, deleteDraftImage } from '@/utils/stockDraft'
import { cameraErrorMessage, captureFrame, newRequestId, stopStream } from '@/utils/labelCapture'
import ChemicalPropertyFields from '@/components/ChemicalPropertyFields.vue'
import { propertyError } from '@/utils/chemicalProperties'
import { chemicalReviewError } from '@/utils/chemicalIdentity'
import { getHazardCategories } from '@/api/hazardCategory'

const props = defineProps({ allowCreate: { type: Boolean, default: false }, initialChemical: { type: Object, default: null }, draftMode: { type: String, default: '' }, terminalVerification: String })
const emit = defineEmits(['picked', 'clear', 'verification-expired'])
const terminalVerification = props.terminalVerification
const storageKey = terminalVerification ? null : `${draftKey(props.draftMode || (props.allowCreate ? 'inbound' : 'outbound'))}_recognition`
const enabled = ref(false), initializing = ref(true), submitting = ref(false), confirming = ref(false), candidateLoading = ref(false)
const manualMode = ref(false), manualConfirmed = ref(false)
const job = ref(null), error = ref(''), pollPaused = ref(false), correcting = ref(false)
const imageData = ref(''), previewUrl = ref(''), fileInput = ref(), nameInput = ref()
const cameraVideo = ref(), cameraOpen = ref(false), cameraStarting = ref(false), cameraReady = ref(false)
const cameraDevices = ref([]), cameraId = ref('')
const candidates = ref([]), categories = ref([]), matchMode = ref('existing'), chemicalId = ref(null), categoryId = ref(null), minStock = ref(0)
const hazardCategories = ref([]), hazardCategoryIds = ref([])
const catalogMatches = ref(null), catalogError = ref('')
const candidateError = ref(''), candidateTotal = ref(0)
const review = reactive({ chinese_name: '', cas_no: '', specification: '', purity: '', cas_source: 'none', cas_reviewed: false })
const activeReview = computed(() => matchMode.value === 'new' ? review : { ...review, specification: '', purity: '' })
const busy = computed(() => initializing.value || submitting.value || confirming.value || ['queued', 'processing'].includes(job.value?.status))
const showReview = computed(() => manualMode.value || ['pending', 'failed'].includes(job.value?.status))
const catalogName = computed(() => showReview.value ? review.chinese_name.trim() : '')
function invalidateManualConfirmation() {
  if (!initializing.value && manualConfirmed.value) { manualConfirmed.value = false; emit('clear') }
}
watch(() => [review.chinese_name, review.cas_no, review.specification, review.purity, review.cas_reviewed, matchMode.value, chemicalId.value, categoryId.value, minStock.value, ...hazardCategoryIds.value], () => {
  invalidateManualConfirmation()
}, { flush: 'sync' })
// 切换模式或图片时递增版本，阻止旧初始化、轮询和上传结果覆盖新表单。
let timer, alive = true, epoch = 0, requestId = null, candidateRequest = 0, cameraRequest = 0, cameraStream = null, pendingUpload = null
let catalogRequest = 0

function resetCatalogPreview() {
  catalogRequest++
  catalogMatches.value = null
  catalogError.value = ''
}

watch(catalogName, (name, _, onCleanup) => {
  resetCatalogPreview()
  if (!name) return
  const lookup = setTimeout(lookupCatalog, 250)
  onCleanup(() => clearTimeout(lookup))
}, { flush: 'sync' })

async function lookupCatalog() {
  const name = catalogName.value
  if (!name || !alive) return
  resetCatalogPreview()
  const request = catalogRequest
  try {
    const matches = await matchHazardCatalog(name)
    if (!alive || request !== catalogRequest) return
    if (!Array.isArray(matches) || matches.some(item => typeof item !== 'string')) {
      catalogError.value = '名录接口响应格式不正确，请检查前后端版本。'
      return
    }
    catalogMatches.value = matches
  } catch (exc) {
    if (!alive || request !== catalogRequest) return
    const { status, data } = exc?.response || {}
    const pathError = status === 422 && Array.isArray(data?.detail) && data.detail.some(item => item?.loc?.[0] === 'path')
    catalogError.value = status === 404 || status === 405 || pathError
      ? '名录接口不可用，请确认后端已更新。'
      : '本地名录查询失败，请重试。'
  }
}

function verificationExpired(exc) {
  return !!terminalVerification && (exc?.response?.status === 401
    || exc?.response?.headers?.['x-stock-face-verification'] === 'required')
}
function message(exc) {
  if (verificationExpired(exc)) emit('verification-expired')
  return typeof exc?.response?.data?.detail === 'string' ? exc.response.data.detail : '操作失败，请稍后再试或使用人工输入'
}
function current(version) { return alive && version === epoch }
function stopPolling() { clearTimeout(timer) }
function setPreview(url) { if (previewUrl.value.startsWith('blob:')) URL.revokeObjectURL(previewUrl.value); previewUrl.value = url }
function clearImage() {
  requestId = null; imageData.value = ''; setPreview('')
  if (fileInput.value) fileInput.value.value = ''
  if (storageKey) deleteDraftImage(storageKey).catch(() => {})
}
function closeCamera() {
  cameraRequest++
  stopStream(cameraStream); cameraStream = null
  if (cameraVideo.value) cameraVideo.value.srcObject = null
  cameraOpen.value = false; cameraStarting.value = false; cameraReady.value = false
}
function cancelInBackground(record) {
  if (!record || ['confirmed', 'discarded'].includes(record.status)) return
  // 人工模式不等待服务器取消；离线时也必须立即显示输入表单。
  discardOcr(record.id, terminalVerification).catch(() => {
    if (alive && manualMode.value) error.value = '已进入人工输入。旧识别任务取消未成功，可能仍会完成，但不会覆盖当前输入。'
  })
}
function resetWork() {
  const previous = job.value
  epoch++; candidateRequest++; stopPolling(); closeCamera()
  job.value = null; initializing.value = false; submitting.value = false; candidateLoading.value = false; candidateError.value = ''
  manualConfirmed.value = false; pollPaused.value = false; error.value = ''
  if (storageKey) sessionStorage.removeItem(storageKey)
  cancelInBackground(previous)
  return epoch
}
function nameChanged() {
  invalidateManualConfirmation()
  review.cas_no = ''; review.cas_source = 'none'; review.cas_reviewed = false
  candidates.value = []; candidateRequest++; candidateLoading.value = false; candidateError.value = ''; candidateTotal.value = 0
}
function casChanged() { invalidateManualConfirmation(); review.cas_source = review.cas_no ? 'manual' : 'none'; review.cas_reviewed = false }
function loadReview() {
  hazardCategoryIds.value = []
  const parsed = job.value.parsed_result || {}
  Object.assign(review, { chinese_name: parsed.chinese_name || '', cas_no: parsed.cas_suggestion || '', specification: '', purity: '', cas_source: parsed.cas_suggestion ? 'model' : 'none', cas_reviewed: false })
  correcting.value = job.value.status === 'failed'
  chemicalId.value = null
  if (review.chinese_name) findCandidates()
}
function searchCandidates(keyword) { return findCandidates(keyword) }
function openCandidates(visible) {
  if (visible && !candidateLoading.value && (!candidates.value.length || candidateError.value)) return findCandidates()
}
async function findCandidates(keyword = review.chinese_name) {
  if (typeof keyword !== 'string') keyword = review.chinese_name
  if (confirming.value) return
  const version = ++candidateRequest
  keyword = keyword.trim().slice(0, 100)
  candidateLoading.value = true; candidateError.value = ''; candidates.value = []; candidateTotal.value = 0
  try {
    const data = await getChemicals({ page: 1, size: 100, keyword, ...(terminalVerification ? { inventory_only: true } : {}) })
    // Searching must not clear a selection (the select may issue an empty query after picking).
    if (version === candidateRequest && alive) { candidates.value = data.items; candidateTotal.value = data.total ?? data.items.length }
  } catch (exc) {
    if (version === candidateRequest && alive) candidateError.value = message(exc)
  }
  finally { if (version === candidateRequest) candidateLoading.value = false }
}
async function poll() {
  stopPolling(); pollPaused.value = false; error.value = ''
  if (!job.value || !alive || manualMode.value) return
  const id = job.value.id, version = epoch
  try {
    const data = await getOcr(id, terminalVerification)
    if (!current(version) || job.value?.id !== id) return
    job.value = data
    if (['queued', 'processing'].includes(data.status)) timer = setTimeout(poll, 1200)
    else if (['pending', 'failed'].includes(data.status)) loadReview()
    else if (data.status === 'discarded') clearImage()
  } catch (exc) { if (current(version)) { error.value = message(exc); pollPaused.value = true } }
}
async function prepareImage(file) {
  const version = resetWork()
  imageData.value = ''; setPreview(''); submitting.value = true; emit('clear')
  try {
    const dataUrl = await readImage(file)
    if (!current(version)) return
    if (storageKey) await saveDraftImage(storageKey, dataUrl)
    if (!current(version)) return
    setPreview(URL.createObjectURL(file)); imageData.value = dataUrl.split(',')[1]; requestId = newRequestId()
  } catch (exc) { if (current(version)) error.value = message(exc) }
  finally { if (current(version)) submitting.value = false }
}
function readImage(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = () => reject(new Error('读取图片失败'))
    reader.readAsDataURL(file)
  })
}
async function chooseFile(event) {
  const file = event.target.files?.[0]
  if (!file || busy.value || manualMode.value) return
  if (file.size > 4 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    ElMessage.warning('请选择不超过 4 MB 的 JPEG、PNG 或 WebP 图片'); event.target.value = ''; return
  }
  await prepareImage(file)
}
async function openCamera(deviceId = '') {
  if (busy.value || manualMode.value) return
  if (!navigator.mediaDevices?.getUserMedia) {
    error.value = '当前浏览器无法打开摄像头。请通过 localhost 或 HTTPS 访问，或使用上传图片。'
    return
  }
  closeCamera(); cameraOpen.value = true; cameraStarting.value = true; error.value = ''
  const version = epoch, cameraVersion = cameraRequest
  let stream
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: deviceId
      ? { deviceId: { exact: deviceId }, width: { ideal: 1920 }, height: { ideal: 1080 } }
      : { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } } })
    if (!current(version) || cameraVersion !== cameraRequest) { stopStream(stream); return }
    cameraStream = stream
    await nextTick()
    if (!current(version) || cameraVersion !== cameraRequest || !cameraVideo.value) { stopStream(stream); return }
    cameraVideo.value.srcObject = stream
    await cameraVideo.value.play()
    if (!current(version) || cameraVersion !== cameraRequest) return
    cameraReady.value = cameraVideo.value.readyState >= 2
    cameraStarting.value = false
    cameraId.value = stream.getVideoTracks()[0]?.getSettings?.().deviceId || deviceId
    // 部分浏览器不支持枚举设备，仍然允许使用当前摄像头拍照。
    try {
      const devices = await navigator.mediaDevices.enumerateDevices?.()
      if (current(version) && cameraVersion === cameraRequest) cameraDevices.value = (devices || []).filter((device) => device.kind === 'videoinput')
    } catch { /* 当前画面仍然可用 */ }
  } catch (exc) {
    stopStream(stream)
    if (current(version) && cameraVersion === cameraRequest) { closeCamera(); error.value = cameraErrorMessage(exc) }
  } finally { if (current(version) && cameraVersion === cameraRequest) cameraStarting.value = false }
}
async function takePhoto() {
  if (busy.value || !cameraReady.value) return
  const version = epoch, cameraVersion = cameraRequest
  submitting.value = true
  try {
    const photo = await captureFrame(cameraVideo.value)
    if (!current(version) || cameraVersion !== cameraRequest) return
    // 拍照后关闭摄像头；照片预览沿用上传图片的识别入口。
    await prepareImage(photo)
  } catch (exc) { if (current(version)) error.value = exc.message || '拍照失败，请重试或上传图片' }
  finally { if (current(version)) submitting.value = false }
}
async function startRecognition() {
  if (busy.value || manualMode.value || !imageData.value) return
  const previous = job.value
  const version = resetWork()
  if (previous) requestId = newRequestId()
  requestId ||= newRequestId()
  submitting.value = true
  try {
    pendingUpload = submitOcr({ request_id: requestId, image_base64: imageData.value }, terminalVerification)
    const data = await pendingUpload
    if (!current(version)) { cancelInBackground(data); return }
    job.value = data; emit('clear'); poll()
  } catch (exc) { if (current(version)) error.value = message(exc) }
  finally { if (current(version)) submitting.value = false }
}
function useManual() {
  if (confirming.value) return
  resetWork(); manualMode.value = true; correcting.value = true
  clearImage()
  Object.assign(review, { chinese_name: '', cas_no: '', specification: '', purity: '', cas_source: 'none', cas_reviewed: false })
  chemicalId.value = null; matchMode.value = 'existing'; emit('clear')
  hazardCategoryIds.value = []
  findCandidates('')
  nextTick(() => nameInput.value?.focus())
}
function returnToRecognition() {
  if (confirming.value) return
  resetWork(); manualMode.value = false; clearImage(); emit('clear')
  initializeRecognition(false)
}
async function confirmInformation() {
  if (confirming.value || submitting.value || candidateLoading.value || (manualMode.value && manualConfirmed.value)) return
  for (const field of ['specification', 'purity']) {
    const validationError = propertyError(field, activeReview.value[field])
    if (validationError) { ElMessage.warning(validationError); return }
  }
  if (!review.chinese_name.trim() || (review.cas_no && !review.cas_reviewed)) { ElMessage.warning('请填写名称，并核对 CAS 号或将其清空'); return }
  if ((matchMode.value === 'existing' && !chemicalId.value) || (matchMode.value === 'new' && (!props.allowCreate || !categoryId.value))) { ElMessage.warning('请选择已有品种或新建品种的分类'); return }
  confirming.value = true; error.value = ''
  closeCamera()
  try {
    let chemical
    if (matchMode.value === 'existing') {
      chemical = await getChemical(chemicalId.value)
      const mismatch = chemicalReviewError(activeReview.value, chemical)
      if (mismatch) { error.value = mismatch; return }
    }
    if (matchMode.value === 'new') {
      const newChemical = { chinese_name: review.chinese_name, cas_no: review.cas_no || null,
        specification: review.specification || null, purity: review.purity || null,
        category_id: categoryId.value, hazard_category_ids: [...hazardCategoryIds.value], min_stock: minStock.value, unit: 'g' }
      chemical = { ...newChemical, id: 'draft', stock: 0,
        category_name: categories.value.find((item) => item.id === categoryId.value)?.name,
        hazard_categories: hazardCategories.value.filter(item => hazardCategoryIds.value.includes(item.id)),
        new_chemical: newChemical }
      // 新品种仍随入库提交，标签核对完成后可释放 OCR 原图。
      cancelInBackground(job.value)
      job.value = null; pendingUpload = null
      manualConfirmed.value = true
    } else if (manualMode.value) {
      manualConfirmed.value = true
    } else {
      if (!job.value || !['pending', 'failed'].includes(job.value.status)) return
      const data = await confirmOcr(job.value.id, {
        review: { ...activeReview.value, cas_no: review.cas_no || null, specification: null, purity: null, cas_source: review.cas_no ? review.cas_source : 'none' },
        chemical_id: matchMode.value === 'existing' ? chemicalId.value : null,
        category_id: matchMode.value === 'new' ? categoryId.value : null,
        min_stock: matchMode.value === 'new' ? minStock.value : 0
      }, terminalVerification)
      job.value = data; chemical = data.confirmed_result.chemical
    }
    clearImage()
    emit('picked', chemical); ElMessage.success('信息已确认，尚未修改库存')
  } catch (exc) { error.value = message(exc) }
  finally { confirming.value = false }
}
function clearLocal() {
  epoch++; candidateRequest++; stopPolling(); closeCamera()
  job.value = null; clearImage()
  manualMode.value = false; manualConfirmed.value = false; correcting.value = false
  initializing.value = false; submitting.value = false; candidateLoading.value = false
  pollPaused.value = false; error.value = ''; candidates.value = []; chemicalId.value = null; candidateError.value = ''; candidateTotal.value = 0
  categoryId.value = null; minStock.value = 0; matchMode.value = 'existing'
  hazardCategoryIds.value = []
  Object.assign(review, { chinese_name: '', cas_no: '', specification: '', purity: '', cas_source: 'none', cas_reviewed: false })
  if (storageKey) sessionStorage.removeItem(storageKey)
}
async function cancel() {
  // Invalidate polling immediately; wait for an in-flight upload so its server task is discarded too.
  epoch++; stopPolling(); closeCamera()
  let uploaded
  try { uploaded = await pendingUpload } catch { /* no accepted upload */ }
  try {
    if (!uploaded && !job.value && requestId) uploaded = await getOcrByRequest(requestId, terminalVerification)
    const records = new Map([uploaded, job.value].filter(Boolean).map((item) => [item.id, item]))
    for (const record of records.values()) {
      if (!['confirmed', 'discarded'].includes(record.status)) await discardOcr(record.id, terminalVerification)
    }
  } catch (exc) {
    if (!verificationExpired(exc)) throw exc
  }
  pendingUpload = null
  clearLocal()
}
function reselect() { useManual() }

defineExpose({
  canProceed: () => !initializing.value && !submitting.value && !confirming.value && !cameraOpen.value && !cameraStarting.value && !!props.initialChemical
    && ((!manualMode.value && !job.value) || !chemicalReviewError(activeReview.value, props.initialChemical)),
  cancel, clearLocal, reselect,
  isConfirming: () => confirming.value,
  hasWork: () => !!(imageData.value || job.value || manualMode.value || cameraOpen.value || submitting.value)
})
watch(() => ({ job: job.value, manualMode: manualMode.value, manualConfirmed: manualConfirmed.value,
  correcting: correcting.value, review: { ...review }, candidates: candidates.value,
  matchMode: matchMode.value, chemicalId: chemicalId.value, categoryId: categoryId.value,
  hazardCategoryIds: [...hazardCategoryIds.value],
  minStock: minStock.value, initializing: initializing.value, requestId, uploading: submitting.value, hasImage: !!imageData.value }), (state) => {
  if (storageKey && !initializing.value && alive) sessionStorage.setItem(storageKey, JSON.stringify(state))
}, { deep: true, flush: 'sync' })
async function initializeRecognition(restore = true) {
  const version = epoch
  const saved = restore && storageKey ? readDraft(storageKey) : null
  initializing.value = true
  try {
    try {
      const config = await getOcrConfig()
      if (!current(version)) return
      enabled.value = config.enabled
    } catch { /* manual selection is independent of OCR */ }
    if (!current(version) || !restore) return
    if (saved && typeof saved === 'object') {
      job.value = saved.job || null
      manualMode.value = saved.manualMode; manualConfirmed.value = saved.manualConfirmed
      correcting.value = saved.correcting; Object.assign(review, saved.review)
      candidates.value = saved.candidates || []; matchMode.value = saved.matchMode || 'existing'
      chemicalId.value = saved.chemicalId; categoryId.value = saved.categoryId
      hazardCategoryIds.value = saved.hazardCategoryIds || []
      minStock.value = saved.minStock || 0; requestId = saved.requestId
      if (saved.hasImage && !['confirmed', 'discarded'].includes(job.value?.status)) {
        const dataUrl = await loadDraftImage(storageKey)
        if (!current(version)) return
        if (dataUrl) { setPreview(dataUrl); imageData.value = dataUrl.split(',')[1] }
      }
      if (!job.value && saved.uploading && requestId) {
        job.value = await getOcrByRequest(requestId)
        if (job.value && ['pending', 'failed'].includes(job.value.status)) loadReview()
        if (!current(version)) return
      }
      if (['pending', 'failed'].includes(job.value?.status) && !manualConfirmed.value) {
        const latest = await getOcr(job.value.id)
        if (!current(version)) return
        if (latest.status === 'discarded') job.value = latest
      }
      if (['confirmed', 'discarded'].includes(job.value?.status)) clearImage()
      if (job.value && !['confirmed', 'discarded'].includes(job.value.status) && !manualConfirmed.value) {
        if (['queued', 'processing'].includes(job.value.status)) poll()
        // Preserve manual corrections when refreshing an already completed OCR job.
      }
      if (props.initialChemical && (manualConfirmed.value || job.value?.status === 'confirmed')) {
        const mismatch = chemicalReviewError(activeReview.value, props.initialChemical)
        if (mismatch) { manualConfirmed.value = false; error.value = mismatch; emit('clear') }
      }
    }
  } catch (exc) { if (current(version)) error.value = message(exc) }
  finally { if (current(version)) initializing.value = false }
}

onMounted(() => {
  if (props.allowCreate) getCategories().then((data) => { if (alive) categories.value = data }).catch(() => {})
  if (props.allowCreate) getHazardCategories().then((data) => { if (alive) hazardCategories.value = data }).catch(() => {})
  initializeRecognition()
})
onUnmounted(() => { alive = false; epoch++; stopPolling(); closeCamera(); setPreview('') })
</script>

<style scoped>
.recognition { margin-bottom: 24px; padding-bottom: 16px; border-bottom: 1px solid #ebeef5; }
.actions { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin: 16px 0; }
.file-label { display: block; margin-bottom: 6px; font-size: 13px; }
.tip { color: #606266; font-size: 12px; line-height: 1.6; }
.search-error { color: #f56c6c; font-size: 12px; }
.preview { display: block; width: 100%; height: 200px; margin-bottom: 16px; background: #f5f7fa; }
.camera-panel { margin: 16px 0; padding: 12px; background: #f5f7fa; border-radius: 6px; }
.camera-video { display: block; width: 100%; max-height: 340px; object-fit: contain; background: #111; }
</style>
