<template>
  <div class="face-capture">
    <p>{{ mode === 'enroll' ? '请管理员核对账号与本人身份，采集正面、稍向左、稍向右的三张照片；只保存人脸特征，不保存原照片。' : '请本人正对摄像头，保持光线均匀，画面中只保留一人。' }}</p>
    <p v-if="mode === 'enroll'"><strong>正在录入：{{ userLabel }}</strong> · 已采集 {{ photos.length }}/3</p>
    <video v-if="active" ref="videoRef" autoplay playsinline muted class="video" />
    <div class="actions">
      <el-button v-if="!active" type="primary" :loading="starting" @click="start">开启摄像头</el-button>
      <el-button v-if="active" type="primary" :loading="busy" :disabled="starting" @click="capture">{{ mode === 'enroll' ? '采集人脸' : (mode === 'login' ? '拍摄并登录' : '拍摄并验证') }}</el-button>
      <el-button v-if="active || starting" @click="close">关闭摄像头</el-button>
    </div>
    <el-alert v-if="error" type="warning" :title="error" :closable="false" />
    <p v-if="mode !== 'login'" class="tip">当前版本不含活体检测，需本人到场操作；摄像头请通过 localhost 或 HTTPS 使用。</p>
  </div>
</template>

<script setup>
import { nextTick, onUnmounted, ref, watch } from 'vue'
import { enrollFace, faceLogin, verifyFace } from '@/api/face'
import { getToken } from '@/utils/auth'
import { captureFrame, stopStream } from '@/utils/labelCapture'

const props = defineProps({ mode: { type: String, default: 'verify' }, userId: Number, userLabel: String })
const emit = defineEmits(['success'])
const videoRef = ref(), active = ref(false), starting = ref(false), busy = ref(false), photos = ref([]), error = ref('')
let stream, epoch = 0, alive = true
function close() {
  epoch++; stopStream(stream); stream = null
  if (videoRef.value) videoRef.value.srcObject = null
  active.value = false; starting.value = false; busy.value = false; photos.value = []
}
async function start() {
  close(); error.value = ''
  const version = epoch
  starting.value = true
  let incoming
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('当前环境无法使用摄像头，请通过 localhost 或 HTTPS 访问并连接摄像头')
    incoming = await navigator.mediaDevices.getUserMedia({ audio: false, video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' } })
    if (!alive || version !== epoch) { stopStream(incoming); return }
    stream = incoming; active.value = true
    await nextTick()
    if (!alive || version !== epoch || !videoRef.value) { stopStream(incoming); return }
    videoRef.value.srcObject = stream
    await videoRef.value.play()
  } catch (exc) {
    stopStream(incoming)
    if (alive && version === epoch) {
      close()
      error.value = ({ NotAllowedError: '摄像头权限未获允许，请在浏览器中允许后重试', NotFoundError: '未检测到摄像头，请连接设备', NotReadableError: '摄像头被占用，请关闭其他程序后重试' })[exc.name] || exc.message || '摄像头启动失败'
    }
  } finally { if (alive && version === epoch) starting.value = false }
}
async function capture() {
  if (busy.value || starting.value || !active.value) return
  const version = epoch, token = getToken()
  busy.value = true; error.value = ''
  try {
    const photo = await captureFrame(videoRef.value)
    if (photo.size > 2 * 1024 * 1024) throw new Error('照片超过 2 MB，请调整摄像头后重拍')
    const encoded = await new Promise((resolve, reject) => {
      const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(',')[1]); reader.onerror = reject; reader.readAsDataURL(photo)
    })
    if (!alive || version !== epoch || token !== getToken()) return
    let result
    if (props.mode === 'enroll') {
      photos.value.push(encoded)
      if (photos.value.length < 3) return
      result = await enrollFace(props.userId, [...photos.value])
    } else result = props.mode === 'login' ? await faceLogin(encoded) : await verifyFace(encoded)
    if (!alive || version !== epoch || token !== getToken()) return
    close(); emit('success', result)
  } catch (exc) {
    if (alive && version === epoch) { error.value = typeof exc?.response?.data?.detail === 'string' ? exc.response.data.detail : (exc.message || '人脸识别失败，请重试'); photos.value = [] }
  } finally { if (alive && version === epoch) busy.value = false }
}
watch(() => [props.mode, props.userId], close)
onUnmounted(() => { alive = false; close() })
</script>

<style scoped>
.video { width: 100%; max-width: 640px; max-height: 360px; background: #111; transform: scaleX(-1); border-radius: 6px; }
.actions { display: flex; gap: 12px; margin: 12px 0; }
.tip { color: #909399; font-size: 12px; }
</style>
