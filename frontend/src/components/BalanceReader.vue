<template>
  <div class="balance-reader">
    <el-alert type="info" title="RS232 天平自动称重（带瓶，g）" :closable="false" show-icon
      description="USB 线需接在运行后端的电脑上。连接后自动读取稳定重量；需要编辑下方数值时，请先点击手工输入。" />
    <el-form inline :disabled="connecting || !!connectionId" class="settings" label-width="100px" @submit.prevent>
      <el-form-item label="串口"><el-select v-model="config.port" placeholder="请选择天平 COM 口" style="width: 250px"><el-option v-for="port in ports" :key="port.port" :value="port.port" :label="`${port.port} · ${port.description}`" /></el-select></el-form-item>
      <el-form-item label="波特率"><el-select v-model="config.baudrate" style="width: 120px"><el-option v-for="rate in [1200, 2400, 4800, 9600]" :key="rate" :value="rate" :label="String(rate)" /></el-select></el-form-item>
      <el-form-item label="发送方式"><el-select v-model="config.mode" style="width: 170px"><el-option label="R 指令自动查询" value="command" /><el-option label="天平主动发送" value="continuous" /></el-select></el-form-item>
      <el-form-item v-if="config.mode === 'command'" label="命令结尾"><el-select v-model="config.command_ending" style="width: 160px"><el-option label="R + 回车换行" value="crlf" /><el-option label="R + 回车" value="cr" /><el-option label="仅 R" value="none" /></el-select></el-form-item>
      <el-form-item label="报文协议"><el-select v-model="config.protocol" style="width: 250px"><el-option label="标准 ASCII（推荐协议 7）" value="ascii" /><el-option label="耀华 A7 倒序（协议 0）" value="a7_reverse" /></el-select></el-form-item>
      <el-form-item label="无单位报文"><el-select v-model="config.default_unit" style="width: 130px"><el-option label="按 kg 解释" value="kg" /><el-option label="按 g 解释" value="g" /><el-option label="按 mg 解释" value="mg" /></el-select></el-form-item>
      <el-form-item><el-checkbox v-model="config.windows_compat">Windows 串口兼容修复</el-checkbox></el-form-item>
      <el-form-item><el-checkbox v-model="config.allow_net_as_gross">输出 NT 时，已确认天平未去皮，显示值就是带瓶重量</el-checkbox></el-form-item>
    </el-form>
    <div class="actions">
      <el-button :disabled="connecting || !!connectionId" @click="refreshPorts">刷新串口</el-button>
      <el-button type="primary" :loading="connecting" :disabled="!!connectionId || !config.port" @click="connect">连接并自动读取</el-button>
      <el-button @click="useManual">手工输入 / 断开天平</el-button>
      <el-checkbox v-model="autoReconnect">下次称重自动连接此端口</el-checkbox>
    </div>
    <div v-if="connectionId" class="actions">
      <el-checkbox v-model="autoFill">稳定后自动填入重量</el-checkbox>
      <el-button :disabled="!canUseReading() || locked" @click="lockWeight">锁定此重量</el-button>
      <el-button v-if="locked" @click="resume">继续自动读取</el-button>
    </div>
    <el-alert v-if="error" type="warning" :title="error" :closable="false" show-icon />
    <p v-if="reading?.compatibility_used" class="tip">已启用代码兼容修复，Windows 当前串口参数已核对。</p>
    <p class="weight">{{ reading?.weight_g == null ? '等待读数' : `${reading.weight_g.toFixed(4)} g` }}
      <el-tag v-if="locked" type="success">已锁定</el-tag>
      <el-tag v-else-if="connectionId" :type="canUseReading() ? 'success' : 'warning'">{{ canUseReading() ? '稳定，可采用' : '等待稳定或新读数' }}</el-tag>
      <el-tag v-else type="info">手工输入模式</el-tag>
    </p>
    <p v-if="reading?.raw_line" class="raw">原始报文：{{ reading.raw_line }}</p>
    <p class="tip">串口固定 8N1；带单位报文按实际单位换算成 g。无稳定标记时，连续 3 次读数差不超过 0.02 g 才采用。</p>
  </div>
</template>

<script setup>
import { nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { connectBalance, disconnectBalance, getBalancePorts, getBalanceReading } from '@/api/balance'
import { useUserStore } from '@/store/user'

const emit = defineEmits(['weight', 'automatic'])
const key = `balance_settings_${useUserStore().userInfo?.id}`
const config = reactive({ port: '', baudrate: 9600, mode: 'command', command_ending: 'crlf', protocol: 'ascii', default_unit: 'kg', allow_net_as_gross: false, windows_compat: true })
const ports = ref([]), connectionId = ref(null), connecting = ref(false), reading = ref(null), error = ref('')
const autoReconnect = ref(true), autoFill = ref(true), locked = ref(false)
let timer, alive = true, epoch = 0, observedAt = 0, appliedSequence = 0, remembered = false

function canUseReading() {
  const elapsed = Date.now() - observedAt
  return !!reading.value?.usable && elapsed < 1800 && elapsed + (reading.value.age_seconds || 0) * 1000 <= 2000
}
function canProceed() { return !connecting.value && (!connectionId.value || locked.value || (canUseReading() && appliedSequence === reading.value.sequence)) }
function message(exc) { return typeof exc?.response?.data?.detail === 'string' ? exc.response.data.detail : '天平连接失败，可切换手工输入' }
function release(id) { if (id) disconnectBalance(id).catch(() => {}) }
function useManual() {
  epoch++; clearTimeout(timer)
  const old = connectionId.value
  connectionId.value = null; connecting.value = false; reading.value = null; locked.value = false; error.value = ''
  appliedSequence = 0; emit('automatic', false); release(old)
}
async function refreshPorts() {
  try { const result = await getBalancePorts(); if (alive) ports.value = result }
  catch (exc) { if (alive) error.value = message(exc) }
}
async function poll(version) {
  if (!alive || version !== epoch || !connectionId.value) return
  try {
    const data = await getBalanceReading(connectionId.value)
    if (!alive || version !== epoch) return
    reading.value = data; observedAt = Date.now(); error.value = data.error || (data.fresh ? '' : '尚无新读数，请确认天平处于指令或连续发送模式')
    if (!data.connected) { error.value = data.error || '天平已断开，请切换手工输入或重新连接'; return }
    if (autoFill.value && !locked.value && data.usable) applyWeight()
    timer = setTimeout(() => poll(version), 500)
  } catch (exc) { if (alive && version === epoch) { error.value = message(exc); reading.value = null } }
}
function applyWeight() {
  if (!canUseReading()) return
  appliedSequence = reading.value.sequence
  emit('weight', reading.value.weight_g)
}
function lockWeight() { if (canUseReading()) { applyWeight(); locked.value = true } }
function resume() { locked.value = false; if (autoFill.value) applyWeight() }
watch(autoFill, (value) => { if (value && !locked.value) applyWeight() })
function rememberSettings() {
  try { localStorage.setItem(key, JSON.stringify({ config: { ...config }, autoReconnect: autoReconnect.value })) }
  catch { /* 浏览器禁止本地存储时仍允许本次称重 */ }
}
watch(autoReconnect, () => { if (remembered) rememberSettings() })
async function connect() {
  if (connecting.value || connectionId.value || !config.port) return
  const version = ++epoch
  connecting.value = true; reading.value = null; locked.value = false; error.value = ''; appliedSequence = 0
  emit('automatic', true)
  try {
    const data = await connectBalance({ ...config })
    if (!alive || version !== epoch) { release(data.connection_id); return }
    connectionId.value = data.connection_id; reading.value = data; observedAt = Date.now()
    remembered = true; rememberSettings()
    await nextTick(); poll(version)
  } catch (exc) { if (alive && version === epoch) { error.value = message(exc); emit('automatic', false) } }
  finally { if (alive && version === epoch) connecting.value = false }
}
onMounted(async () => {
  const version = epoch
  try {
    const saved = JSON.parse(localStorage.getItem(key) || 'null')
    if (saved?.config) {
      for (const field of Object.keys(config)) if (field in saved.config) config[field] = saved.config[field]
      autoReconnect.value = !!saved.autoReconnect; remembered = true
    }
  } catch { /* 缓存失效时使用默认参数 */ }
  await refreshPorts()
  if (alive && version === epoch && remembered && autoReconnect.value && ports.value.some((port) => port.port === config.port)) connect()
})
onUnmounted(() => { alive = false; useManual() })
defineExpose({ canProceed, useManual })
</script>

<style scoped>
.balance-reader { margin-bottom: 20px; padding: 12px; border: 1px solid #dcdfe6; border-radius: 6px; }
.settings { margin-top: 16px; }
.actions { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin: 12px 0; }
.weight { font-size: 22px; font-weight: 600; }
.tip, .raw { font-size: 12px; color: #606266; overflow-wrap: anywhere; }
</style>
