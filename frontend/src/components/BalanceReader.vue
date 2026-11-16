<template>
  <div class="balance-reader">
    <div class="weight">
      {{ (locked ? lockedWeight : reading?.weight_g) == null ? '等待读数' : `${(locked ? lockedWeight : reading.weight_g).toFixed(4)} g` }}
      <el-tag v-if="connecting" type="info">正在连接天平</el-tag>
      <el-tag v-else-if="manual" type="info">手工输入</el-tag>
      <el-tag v-else-if="locked" type="success">已锁定</el-tag>
      <el-tag v-else :type="canUseReading() ? 'success' : 'warning'">{{ canUseReading() ? '稳定' : '等待稳定读数' }}</el-tag>
    </div>
    <div class="actions">
      <el-button v-if="!manual && !locked" :disabled="!canUseReading()" @click="lockWeight">锁定此重量</el-button>
      <el-button v-if="locked" @click="resume">继续自动读取</el-button>
      <el-button v-if="!manual" @click="useManual">手工输入</el-button>
      <el-button v-if="!connecting" type="primary" @click="connect(true)">{{ session ? "重新选择天平" : "连接天平" }}</el-button>
    </div>
    <el-alert v-if="error" type="warning" :title="error" :closable="false" show-icon />
    <p v-if="diagnostics && reading?.raw_line" class="detail">原始报文：{{ reading.raw_line }}</p>
    <p class="detail">使用电脑端 Edge 或 Chrome，首次点击连接并授权串口。重量在确认出入库后保存到服务器，无需安装采集程序。</p>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { getBalanceSettings } from '@/api/balance'
import { BrowserBalance, serialAvailability, serialError, releaseBalance, waitForBalanceRelease } from '@/utils/browserBalance'

const props = defineProps({ diagnostics: Boolean, initialManual: Boolean })
const emit = defineEmits(['weight', 'automatic'])
const connecting = ref(false), reading = ref(null), error = ref(''), session = shallowRef(null)
const manual = ref(false), locked = ref(false), lockedWeight = ref(null)
let alive = true, epoch = 0, observedAt = 0, appliedSequence = 0

function canUseReading() {
  return !!reading.value?.usable && Date.now() - observedAt + (reading.value.age_seconds || 0) * 1000 <= 2000
}
function canProceed() { return !connecting.value && (manual.value || locked.value || (canUseReading() && appliedSequence === reading.value.sequence)) }
function useManual() {
  epoch++; releaseBalance(session.value); session.value = null
  connecting.value = false; reading.value = null; locked.value = false; error.value = ''; manual.value = true
  appliedSequence = 0; emit('automatic', false)
}
function applyWeight() {
  if (!canUseReading()) return
  appliedSequence = reading.value.sequence
  emit('weight', reading.value.weight_g)
}
function lockWeight() { if (canUseReading()) { applyWeight(); lockedWeight.value = reading.value.weight_g; locked.value = true } }
function resume() { locked.value = false; applyWeight() }
async function connect(choose = false) {
  if (connecting.value) return
  const version = ++epoch
  releaseBalance(session.value); session.value = null
  connecting.value = true; manual.value = false; reading.value = null; locked.value = false; error.value = ''; appliedSequence = 0
  emit('automatic', true)
  try {
    const unavailable = serialAvailability()
    // Permission must be requested in the click handler before any await.
    const portPromise = unavailable ? Promise.reject(Error(unavailable)) : choose ? navigator.serial.requestPort() : navigator.serial.getPorts().then(ports => ports.length === 1 ? ports[0] : null)
    const [portResult, settingsResult] = await Promise.allSettled([portPromise, getBalanceSettings()])
    if (!alive || version !== epoch) return
    if (settingsResult.status === 'rejected') throw settingsResult.reason
    const settings = settingsResult.value
    if (!settings.enabled) { useManual(); return }
    if (portResult.status === 'rejected') throw portResult.reason
    const port = portResult.value
    if (!port) { error.value = '请点击连接天平，在浏览器弹窗中选择天平串口'; return }
    await waitForBalanceRelease()
    if (!alive || version !== epoch) return
    const device = new BrowserBalance(port, settings, data => {
      if (!alive || version !== epoch) return
      reading.value = data; observedAt = Date.now()
      error.value = data.error || (data.fresh ? '' : '读数已过期，等待天平更新')
      if (!locked.value) applyWeight()
    })
    session.value = device
    await device.start()
    if (!alive || version !== epoch) releaseBalance(device)
  } catch (exc) {
    if (alive && version === epoch) {
      error.value = exc?.response?.data?.detail || serialError(exc)
      releaseBalance(session.value); session.value = null; reading.value = null
    }
  } finally { if (alive && version === epoch) connecting.value = false }
}
onMounted(() => props.initialManual ? useManual() : connect())
onUnmounted(() => { alive = false; useManual() })
defineExpose({ canProceed, useManual })
</script>

<style scoped>
.balance-reader { margin-bottom: 20px; padding: 16px; border: 1px solid #dcdfe6; border-radius: 6px; }
.actions { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin: 12px 0; }
.weight { font-size: 24px; font-weight: 600; }
.detail { color: #606266; font-size: 13px; overflow-wrap: anywhere; }
</style>
