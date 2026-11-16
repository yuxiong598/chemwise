// All serial access stays in the user's browser; stock APIs persist confirmed weights.
export function serialAvailability(scope = globalThis) {
  if (!scope.isSecureContext) return '自动称重需要 HTTPS，请通过安全网站地址访问'
  if (!scope.navigator?.serial) return '此浏览器不支持串口称重，请使用电脑端最新版 Edge 或 Chrome'
  return ''
}

export function serialError(error) {
  if (error?.name === 'NotFoundError') return '未选择天平，请点击连接天平并选择设备'
  if (error?.name === 'SecurityError' || error?.name === 'NotAllowedError') return '串口授权被拒绝，请允许此网站访问天平串口'
  if (error?.name === 'NetworkError' || error?.name === 'InvalidStateError') return '无法打开或读取串口，请关闭其他称重页面、串口助手，检查 USB 连接和驱动后重试'
  return error?.message || '天平读取失败，请检查设备连接后重试'
}

export function parseWeight(raw, config) {
  let text = raw.trim()
  if (!text) return null
  if (/[\x00\x02\ufffd]/.test(text)) throw Error('无法识别报文，请核对波特率并使用带单位 ASCII 协议')
  if (/^(NO\.|T\.W\.|N\.W\.|U\.W\.|Total\b)/i.test(text)) return null
  if (/^(OL|OVER|OVERLOAD|ERROR|ERR)$/i.test(text)) throw Error('天平超载或返回错误，请检查秤台')
  let stable = null, kind = 'unknown'
  if (config.protocol === 'a7_reverse') {
    if (!/^=[0-9.+-]+$/.test(text)) throw Error('倒序协议报文应以 = 开头，请核对协议')
    text = text.slice(1).split('').reverse().join('')
  } else {
    text = text.replaceAll('\x1benter.', '').trim()
    if (/^G\.W\.:/i.test(text)) { kind = 'gross'; text = text.slice(5).trim() }
    const status = /^(ST|US)[,\s]+/i.exec(text)
    if (status) { stable = status[1].toUpperCase() === 'ST'; text = text.slice(status[0].length) }
    const prefix = /^(NT|NW|GS|GW)(?:[,\s]+|(?=[+-]))/i.exec(text)
    if (prefix) { kind = /^N/i.test(prefix[1]) ? 'net' : 'gross'; text = text.slice(prefix[0].length) }
    text = text.replace(/^=+/, '')
  }
  const match = /^([+-]?\s*(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))\s*(kg|mg|g)?$/i.exec(text)
  if (!match) throw Error('无法识别重量格式，请核对协议、波特率和原始报文')
  // Integer arithmetic preserves decimal half-up rounding to 0.0001 g.
  const value = match[1].replace(/\s/g, ''), negative = value.startsWith('-')
  const [whole, fraction = ''] = value.replace(/^[+-]/, '').split('.')
  const unit = (match[2] || config.default_unit || 'kg').toLowerCase()
  const shift = { kg: 7, g: 4, mg: 1 }[unit]
  const digits = BigInt((whole || '0') + fraction)
  const divisor = 10n ** BigInt(Math.max(0, fraction.length - shift))
  const scaled = fraction.length > shift ? (digits + divisor / 2n) / divisor : digits * 10n ** BigInt(shift - fraction.length)
  if (scaled > 9999999999n) throw Error('读数超出系统重量范围，请核对单位和协议')
  return { weight_g: Number(scaled) / 10000 * (negative ? -1 : 1), stable, kind }
}

export class BrowserBalance {
  constructor(port, config, onReading, clock = () => performance.now()) {
    this.port = port; this.config = config; this.onReading = onReading; this.clock = clock
    this.samples = []; this.buffer = ''; this.sequence = 0; this.received = null
    this.stopped = false; this.opened = false; this.reader = null; this.writer = null
    this.reading = { connected: false, weight_g: null, stable: false, usable: false, raw_line: '', error: '' }
  }
  resetWeighing() {
    this.samples = []; this.buffer = ''; this.received = null
    this.decoder = new TextDecoder('utf-8')
    this.reading = { connected: this.opened && !this.stopped, weight_g: null, stable: false, usable: false, raw_line: '', error: '等待本次称重的新读数' }
  }
  publish() {
    if (this.stopped) return
    const age = this.received === null ? null : (this.clock() - this.received) / 1000
    const fresh = age !== null && age <= 2
    this.onReading({ ...this.reading, sequence: this.sequence, age_seconds: age, fresh,
      usable: !!(this.reading.connected && fresh && this.reading.stable && !this.reading.error && this.reading.weight_g >= 0 && this.reading.weight_g !== null) })
  }
  frame(text) {
    if (!text.trim() || this.stopped) return
    try {
      const packet = parseWeight(text, this.config)
      if (!packet) return
      this.samples.push(packet.weight_g); this.samples = this.samples.slice(-3)
      const stable = packet.stable ?? (this.samples.length === 3 && Math.max(...this.samples) - Math.min(...this.samples) <= 0.020000001)
      if (packet.stable === false) this.samples = []
      const error = packet.weight_g < 0 ? '天平读数为负，请检查归零与秤台' :
        packet.kind === 'net' && !this.config.allow_net_as_gross ? '天平输出净重 NT，请切换毛重，或由管理员确认天平未去皮' : ''
      this.sequence++; this.received = this.clock()
      this.reading = { connected: true, ...packet, stable, error, raw_line: text.slice(0, 200) }
    } catch (error) {
      this.samples = []
      this.reading = { ...this.reading, weight_g: null, stable: false, error: error.message, raw_line: text.slice(0, 200) }
    }
    this.publish()
  }
  feed(bytes) {
    this.buffer += this.decoder.decode(bytes, { stream: true }); this.lastByte = this.clock()
    if (this.buffer.length > 4096) {
      this.buffer = ''; this.samples = []
      this.reading = { ...this.reading, weight_g: null, stable: false, error: '报文过长，请核对协议并使用带回车的报文' }
      this.publish(); return
    }
    let index
    while ((index = this.buffer.search(/[\r\n]/)) >= 0) {
      this.frame(this.buffer.slice(0, index)); this.buffer = this.buffer.slice(index + 1)
    }
    if (this.config.protocol === 'a7_reverse') {
      while ((index = this.buffer.indexOf('=', 1)) >= 0) {
        this.frame(this.buffer.slice(0, index)); this.buffer = this.buffer.slice(index)
      }
    }
  }
  start() {
    this.starting = this.open()
    return this.starting
  }
  async open() {
    try {
      await this.port.open({ baudRate: this.config.baudrate, dataBits: 8, stopBits: 1, parity: 'none', flowControl: 'none' })
      this.opened = true
      if (this.stopped) { await this.dispose(); return }
      this.decoder = new TextDecoder('utf-8')
      this.reader = this.port.readable.getReader()
      if (this.config.mode === 'command') this.writer = this.port.writable.getWriter()
      this.reading.connected = true; this.reading.error = '等待天平返回数据'
      this.nextCommand = this.clock() + 300
      this.timer = setInterval(() => this.tick(), 100)
      this.publish()
      this.task = this.readLoop()
    } catch (error) { await this.dispose(); throw error }
  }
  tick() {
    if (this.stopped) return
    if (this.buffer && this.clock() - this.lastByte >= 150) {
      const text = this.buffer; this.buffer = ''; this.frame(text)
    }
    if (this.writer && !this.writing && this.clock() >= this.nextCommand) {
      this.nextCommand = this.clock() + 700
      const command = 'R' + ({ crlf: '\r\n', cr: '\r', none: '' }[this.config.command_ending] ?? '\r\n')
      this.writing = this.writer.write(new TextEncoder().encode(command))
        .catch((error) => this.fail(error)).finally(() => { this.writing = null })
    }
    this.publish()
  }
  async readLoop() {
    try {
      while (!this.stopped) {
        const { value, done } = await this.reader.read()
        if (done) { if (!this.stopped) this.fail(Error('天平已断开，请检查 USB 连接后重新连接')); break }
        if (value && !this.stopped) this.feed(value)
      }
    } catch (error) { if (!this.stopped) this.fail(error) }
  }
  fail(error) {
    this.reading = { ...this.reading, connected: false, stable: false, error: serialError(error) }
    this.publish(); void this.close().catch(error => console.warn('天平串口关闭失败', error))
  }
  async dispose() {
    try { this.reader?.releaseLock() } catch { /* Already released. */ }
    try { this.writer?.releaseLock() } catch { /* Already released. */ }
    if (this.opened) await this.port.close()
    this.opened = false
  }
  close() {
    if (this.closing) return this.closing
    this.stopped = true; clearInterval(this.timer)
    this.closing = (async () => {
      try { await this.starting } catch { /* Open may have failed. */ }
      try { await this.reader?.cancel() } catch { /* Device may be unplugged. */ }
      try { await this.writer?.abort() } catch { /* Device may be unplugged. */ }
      await this.task
      await this.writing
      await this.dispose()
    })()
    return this.closing
  }
}

// Serialize teardown across components (e.g. before/after outbound weighing).
let releasePending = Promise.resolve()
export function releaseBalance(session) {
  if (session) releasePending = Promise.allSettled([releasePending, session.close()])
  return releasePending
}
export function waitForBalanceRelease() { return releasePending }
