<template>
  <div class="balance-reader">
    <div class="weight">
      {{ reading?.weight_g == null ? '等待读数' : `${reading.weight_g.toFixed(4)} g` }}
      <el-tag v-if="connecting" type="info">正在连接天平</el-tag>
      <el-tag v-else-if="manual" type="info">手工输入</el-tag>
      <el-tag v-else-if="locked" type="success">已锁定</el-tag>
      <el-tag v-else :type="canUseReading() ? 'success' : 'warning'">{{ canUseReading() ? '稳定' : '等待稳定读数' }}</el-tag>
    </div>
    <div class="actions">
      <el-button v-if="!manual && !locked" :disabled="!canUseReading()" @click="lockWeight">锁定此重量</el-button>
      <el-button v-if="locked" @click="resume">继续自动读取</el-button>
      <el-button v-if="!manual" @click="useManual">手工输入</el-button>
      <el-button v-if="!connecting && (manual || error)" @click="connect">重新读取天平</el-button>
    </div>
    <el-alert v-if="error" type="warning" :title="error" :closable="false" show-icon />
    <p v-if="diagnostics && reading?.raw_line" class="detail">原始报文：{{ reading.raw_line }}</p>
    <p v-if="diagnostics && reading?.compatibility_used" class="detail">已启用代码兼容修复，Windows 当前串口参数已核对。</p>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { connectBalance, disconnectBalance, getBalanceSettings, getBalanceReading } from '@/api/balance'

const props = defineProps({ diagnostics: Boolean, initialManual: Boolean })
const emit = defineEmits(['weight', 'automatic'])
const connectionId = ref(null), connecting = ref(true), reading = ref(null), error = ref('')
const manual = ref(false), locked = ref(false)
let timer, alive = true, epoch = 0, observedAt = 0, appliedSequence = 0

function canUseReading() {
  const elapsed = Date.now() - observedAt
  return !!reading.value?.usable && elapsed < 1800 && elapsed + (reading.value.age_seconds || 0) * 1000 <= 2000
}
function canProceed() { return !connecting.value && (manual.value || locked.value || (canUseReading() && appliedSequence === reading.value.sequence)) }
function message(exc) { return typeof exc?.response?.data?.detail === 'string' ? exc.response.data.detail : '天平读取失败，请重试或切换手工输入；设备参数由管理员在系统管理中设置' }
function release(id) { if (id) disconnectBalance(id).catch(() => {}) }
function useManual() {
  epoch++; clearTimeout(timer)
  const old = connectionId.value
  connectionId.value = null; connecting.value = false; reading.value = null; locked.value = false; error.value = ''; manual.value = true
  appliedSequence = 0; emit('automatic', false); release(old)
}
async function poll(version) {
  if (!alive || version !== epoch || !connectionId.value) return
  try {
    const data = await getBalanceReading(connectionId.value)
    if (!alive || version !== epoch) return
    reading.value = data; observedAt = Date.now(); error.value = data.error || (data.fresh ? '' : '尚无新读数，请检查天平连接')
    if (!data.connected) { error.value = data.error || '天平已断开，请重试或切换手工输入'; return }
    if (!locked.value) applyWeight()
    timer = setTimeout(() => poll(version), 500)
  } catch (exc) { if (alive && version === epoch) { error.value = message(exc); reading.value = null } }
}
function applyWeight() {
  if (!canUseReading()) return
  appliedSequence = reading.value.sequence
  emit('weight', reading.value.weight_g)
}
function lockWeight() { if (canUseReading()) { applyWeight(); locked.value = true } }
function resume() { locked.value = false; applyWeight() }
async function connect() {
  const version = ++epoch
  clearTimeout(timer); const old = connectionId.value; connectionId.value = null; release(old)
  connecting.value = true; manual.value = false; reading.value = null; locked.value = false; error.value = ''; appliedSequence = 0
  emit('automatic', true)
  try {
    const settings = await getBalanceSettings()
    if (!alive || version !== epoch) return
    if (!settings.enabled) { useManual(); return }
    // 串口参数完全由后端保存的系统设置决定，业务页面只负责称重。
    const data = await connectBalance()
    if (!alive || version !== epoch) { release(data.connection_id); return }
    connectionId.value = data.connection_id; reading.value = data; observedAt = Date.now()
    poll(version)
  } catch (exc) { if (alive && version === epoch) error.value = message(exc) }
  finally { if (alive && version === epoch) connecting.value = false }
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
