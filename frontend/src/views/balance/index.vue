<template>
  <el-card shadow="never">
    <template #header>天平设置</template>
    <el-alert type="info" title="设置一次，出入库时自动称重" :closable="false" show-icon
      description="参数对所有账号共用，保存后从下次称重连接生效。USB 线接正在使用网站的电脑，通过电脑端 Edge 或 Chrome 授权读取，无需安装采集程序。" />
    <el-form :disabled="loading || saving" label-width="150px" class="settings" @submit.prevent>
      <el-form-item label="自动称重"><el-switch v-model="config.enabled" /><span class="tip">开启后尝试连接已授权设备，首次使用需点击授权；关闭时使用人工输入</span></el-form-item>
      <el-form-item label="天平设备"><span>在下方测试中选择一次，作为本机默认天平；出入库自动复用</span></el-form-item>
      <el-form-item label="波特率"><el-select v-model="config.baudrate"><el-option v-for="rate in [1200, 2400, 4800, 9600]" :key="rate" :value="rate" :label="String(rate)" /></el-select></el-form-item>
      <el-form-item label="数据格式"><span>8 位数据位 / 无校验 / 1 位停止位（8N1）</span></el-form-item>
      <el-form-item label="发送方式"><el-select v-model="config.mode"><el-option label="R 指令自动查询" value="command" /><el-option label="天平主动发送" value="continuous" /></el-select></el-form-item>
      <el-form-item v-if="config.mode === 'command'" label="命令结尾"><el-select v-model="config.command_ending"><el-option label="R + 回车换行" value="crlf" /><el-option label="R + 回车" value="cr" /><el-option label="仅 R" value="none" /></el-select></el-form-item>
      <el-form-item label="报文协议"><el-select v-model="config.protocol" style="width: 300px"><el-option label="标准 ASCII（推荐协议 7）" value="ascii" /><el-option label="耀华 A7 倒序（协议 0）" value="a7_reverse" /></el-select></el-form-item>
      <el-form-item label="无单位报文"><el-select v-model="config.default_unit"><el-option label="按 kg 解释" value="kg" /><el-option label="按 g 解释" value="g" /><el-option label="按 mg 解释" value="mg" /></el-select><span class="tip">带单位的报文按实际单位换算，系统统一使用 g</span></el-form-item>
      <el-form-item label="净重 NT 输出"><el-checkbox v-model="config.allow_net_as_gross">已确认天平未去皮，显示值就是带瓶重量</el-checkbox></el-form-item>
      <el-form-item><el-button type="primary" :loading="saving" :disabled="loading" @click="save">保存设置</el-button></el-form-item>
    </el-form>
    <el-alert v-if="error" type="warning" :title="error" :closable="false" show-icon />
    <el-divider />
    <el-button :disabled="loading || saving" @click="testing = !testing">{{ testing ? '收起读数（保持连接）' : '设置本机默认天平 / 测试' }}</el-button>
    <p class="tip">测试使用已保存的设置；修改参数后请先保存。天平未连接时可直接保存，稍后再测试。首次在下方选择天平并授权；收起测试或进入出入库会保持串口连接。</p>
    <BalanceReader v-if="testing" diagnostics />
  </el-card>
</template>

<script setup>
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getBalanceSettings, saveBalanceSettings } from '@/api/balance'
import BalanceReader from '@/components/BalanceReader.vue'

const config = reactive({ enabled: true, port: 'COM3', baudrate: 9600, mode: 'command', command_ending: 'crlf', protocol: 'ascii', default_unit: 'kg', allow_net_as_gross: false, windows_compat: true })
const loading = ref(true), saving = ref(false), testing = ref(false), error = ref('')
let alive = true
function message(exc) { return exc?.response?.data?.detail || '天平设置操作失败，请重试' }
async function save() {
  if (loading.value || saving.value) return
  saving.value = true; testing.value = false; error.value = ''
  try {
    const saved = await saveBalanceSettings({ ...config, port: config.port.trim() })
    if (alive) { Object.assign(config, saved); ElMessage.success('天平设置已保存，下次称重自动使用') }
  } catch (exc) { if (alive) error.value = message(exc) }
  finally { if (alive) saving.value = false }
}
onMounted(async () => {
  try { const saved = await getBalanceSettings(); if (alive) Object.assign(config, saved) }
  catch (exc) { if (alive) error.value = message(exc) }
  finally { if (alive) loading.value = false }
})
onUnmounted(() => { alive = false })
</script>

<style scoped>
.settings { margin-top: 24px; }
.tip { color: #606266; font-size: 13px; margin-left: 12px; }
.el-select { width: 230px; margin-right: 12px; }
</style>
