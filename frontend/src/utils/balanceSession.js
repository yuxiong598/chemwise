import { BrowserBalance } from './browserBalance.js'

const preferenceKey = 'chem_balance_device'
function fingerprint(port) {
  const info = port.getInfo?.() || {}
  const keys = ['usbVendorId', 'usbProductId', 'bluetoothServiceClassId']
  const identity = keys.filter(key => info[key] !== undefined).map(key => [key, info[key]])
  return identity.length ? JSON.stringify(identity) : null
}
function remembered() {
  try { return localStorage.getItem(preferenceKey) } catch { return null }
}
function remember(port) {
  try {
    const value = fingerprint(port)
    if (value) localStorage.setItem(preferenceKey, value)
    else localStorage.removeItem(preferenceKey)
  } catch { /* Browser storage can be disabled. */ }
}
const configKey = config => JSON.stringify(['baudrate', 'mode', 'command_ending', 'protocol', 'default_unit', 'allow_net_as_gross'].map(key => config[key]))

export class BalanceSession {
  constructor(Device = BrowserBalance) {
    this.Device = Device; this.current = null; this.selected = null
    this.pending = Promise.resolve(); this.generation = 0
  }
  async preferredPort(serial) {
    const ports = await serial.getPorts()
    if (this.selected) return ports.includes(this.selected) ? this.selected : null
    const saved = remembered()
    if (saved) {
      const matches = ports.filter(port => fingerprint(port) === saved)
      // USB IDs describe a model, not an individual device. Never guess among twins.
      return matches.length === 1 ? matches[0] : null
    }
    return ports.length === 1 ? ports[0] : null
  }
  enqueue(operation) {
    const result = this.pending.then(operation)
    this.pending = result.catch(() => {})
    return result
  }
  connect(port, config) {
    const generation = this.generation
    return this.enqueue(async () => {
      if (generation !== this.generation) throw Error('称重连接已取消')
      const current = this.current
      if (current && current.port === port && !current.stopped && configKey(current.config) === configKey(config)) return current
      if (current) await this.closeCurrent()
      if (generation !== this.generation) throw Error('称重连接已取消')
      const device = new this.Device(port, { ...config }, () => {})
      this.current = device
      try { await device.start() }
      catch (error) { device.stopped = true; throw error }
      if (generation !== this.generation) {
        await this.closeCurrent()
        throw Error('称重连接已取消')
      }
      this.selected = port; remember(port)
      return device
    })
  }
  subscribe(device, listener) {
    device.resetWeighing()
    device.onReading = listener
    device.publish()
    return () => { if (device.onReading === listener) device.onReading = () => {} }
  }
  async closeCurrent() {
    const device = this.current
    if (!device) return
    device.onReading = () => {}
    let timer
    try {
      await Promise.race([device.close(), new Promise((_, reject) => {
        timer = setTimeout(() => reject(Error('串口关闭超时，请关闭其他称重页面，检查设备后重试')), 4000)
      })])
      this.current = null
    } finally { clearTimeout(timer) }
  }
  disconnect() {
    this.generation++
    // Stop delivering data immediately, including while an open is pending.
    if (this.current) this.current.onReading = () => {}
    return this.enqueue(() => this.closeCurrent())
  }
}

export const balanceSession = new BalanceSession()
if (typeof window !== 'undefined') {
  window.addEventListener('pagehide', () => { void balanceSession.disconnect().catch(() => {}) })
  window.addEventListener('storage', event => {
    if (event.key === 'chem_token' || event.key === null) void balanceSession.disconnect().catch(() => {})
  })
}
