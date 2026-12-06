<template>
  <el-button :disabled="disabled" @click="start">摄像头扫码</el-button>
  <el-dialog v-model="open" title="扫描学校瓶号二维码" width="min(560px, 92vw)" @close="close">
    <p class="scan-tip">将单瓶标签的二维码完整放入画面，再点击「识别二维码」。</p>
    <video v-if="open" ref="video" class="scan-video" autoplay muted playsinline @loadeddata="ready = true" />
    <el-alert v-if="error" type="warning" :title="error" :closable="false" />
    <template #footer>
      <el-button @click="close">关闭</el-button>
      <el-button type="primary" :disabled="!ready" :loading="busy" @click="scan">识别二维码</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { nextTick, onBeforeUnmount, ref } from 'vue'
import { decodeBottleQr } from '@/api/bottle'
import { cameraErrorMessage, captureFrame, stopStream } from '@/utils/labelCapture'

const props = defineProps({ disabled: Boolean, fallback: { type: String, default: '扫码枪' } })
const emit = defineEmits(['decoded'])
const open = ref(false), ready = ref(false), busy = ref(false), error = ref(''), video = ref(null)
let stream, controller, session = 0

function close() {
  session++
  controller?.abort()
  controller = null
  stopStream(stream)
  stream = null
  if (video.value) video.value.srcObject = null
  open.value = false
  ready.value = false
  busy.value = false
}

async function start() {
  open.value = true
  error.value = ''
  const version = ++session
  if (!navigator.mediaDevices?.getUserMedia) {
    error.value = `摄像头需通过 HTTPS 或 localhost 使用。也可以使用${props.fallback}。`
    return
  }
  try {
    const incoming = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } }
    })
    if (version !== session || !open.value) {
      stopStream(incoming)
      return
    }
    stream = incoming
    await nextTick()
    if (version !== session || !open.value) return
    video.value.srcObject = stream
    await video.value.play()
  } catch (err) {
    if (version !== session || !open.value) return
    stopStream(stream)
    stream = null
    ready.value = false
    error.value = cameraErrorMessage(err, props.fallback)
  }
}

async function scan() {
  if (!open.value || !ready.value || busy.value) return
  const version = session
  busy.value = true
  error.value = ''
  try {
    const photo = await captureFrame(video.value)
    if (version !== session || !open.value) return
    controller = new AbortController()
    const result = await decodeBottleQr(photo, controller.signal)
    if (version !== session || !open.value) return
    close()
    emit('decoded', result.bottle_no)
  } catch (err) {
    if (version === session && open.value && !err.config) error.value = '拍摄失败，请确认二维码完整入镜后重试。'
  } finally {
    if (version === session) {
      controller = null
      busy.value = false
    }
  }
}

onBeforeUnmount(close)
</script>

<style scoped>
.scan-tip { margin: 0 0 12px; color: #606266; }
.scan-video { display: block; width: 100%; max-height: 65vh; background: #111; border-radius: 6px; }
.scan-video + .el-alert { margin-top: 12px; }
</style>
