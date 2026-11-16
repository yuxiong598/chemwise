import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'
import * as Vue from 'vue'
import { parse, compileScript } from '@vue/compiler-sfc'
import * as balance from '../src/utils/browserBalance.js'
import { BalanceSession } from '../src/utils/balanceSession.js'
import { BrowserBalance, parseWeight, serialAvailability, releaseBalance, waitForBalanceRelease } from '../src/utils/browserBalance.js'

const config = { baudrate: 9600, protocol: 'ascii', default_unit: 'kg', mode: 'command', command_ending: 'crlf' }
const flush = async () => { for (let i = 0; i < 12; i++) await Promise.resolve() }

function fixture(settings = config) {
  let time = 0, input, closed = 0
  const readings = [], commands = []
  const port = {
    async open(options) {
      this.options = options
      this.readable = new ReadableStream({ start(controller) { input = controller } })
      this.writable = new WritableStream({ write(bytes) { commands.push(new TextDecoder().decode(bytes)) } })
    },
    async close() { closed++ }
  }
  const device = new BrowserBalance(port, settings, data => readings.push(data), () => time)
  return { device, port, commands, readings, get closed() { return closed },
    advance(ms) { time += ms; device.tick() },
    async send(text) { input.enqueue(new TextEncoder().encode(text)); await flush() },
    async unplug() { input.error(new DOMException('unplugged', 'NetworkError')); await flush() },
    last: () => readings.at(-1) }
}

test('vendor formats, exact unit conversion, half-up rounding and invalid ticket fields', () => {
  for (const [text, expected] of [['ST,NT,+ 2.625kg', 2625], ['ST,NT+ 1.000kg', 1000], ['G.W.:4.660kg', 4660], ['250mg', .25], ['0.00005g', .0001], ['=005.000', 5000]]) {
    assert.equal(parseWeight(text, config).weight_g, expected)
  }
  assert.equal(parseWeight('=526.200', { ...config, protocol: 'a7_reverse' }).weight_g, 2625)
  for (const text of ['NO.:12345', 'N.W.:2kg', 'Total: 300 pcs']) assert.equal(parseWeight(text, config), null)
  for (const text of ['abc123', '1 2 3', '2mL', 'OL', '9999999kg', '\x02+001000']) assert.throws(() => parseWeight(text, config))
})

test('split CRLF frames, repeated reads, queries and stale data use one serial handle', async t => {
  const f = fixture(); t.after(() => f.device.close()); await f.device.start()
  await f.send('ST,GW,+1.'); await f.send('000kg\r\nST,GW,+0.980kg\r\n')
  assert.equal(f.last().weight_g, 980); assert.equal(f.last().usable, true)
  assert.equal(f.last().sequence, 2)
  f.advance(300); await flush(); assert.deepEqual(f.commands, ['R\r\n'])
  f.advance(2100); assert.equal(f.last().usable, false)
  assert.equal(f.port.options.baudRate, 9600)
  await f.device.close(); assert.equal(f.closed, 1)
  assert.equal(f.port.readable.locked, false); assert.equal(f.port.writable.locked, false)
})

test('stability, invalid data, negative and net weights cannot silently enter stock', async t => {
  const f = fixture({ ...config, mode: 'continuous' }); t.after(() => f.device.close()); await f.device.start()
  await f.send('1g\r1g\r'); assert.equal(f.last().usable, false)
  await f.send('1g\r'); assert.equal(f.last().usable, true)
  await f.send('bad123\r'); assert.equal(f.last().weight_g, null)
  await f.send('1g\r'); assert.equal(f.last().usable, false)
  await f.send('US,GW,1g\r'); assert.equal(f.last().usable, false)
  await f.send('ST,GW,-1g\r'); assert.equal(f.last().usable, false)
  await f.send('ST,NT,1g\r'); assert.equal(f.last().usable, false)
  f.advance(3000); assert.deepEqual(f.commands, [])
})

test('no-newline reverse protocol and explicit net confirmation', async t => {
  const f = fixture({ ...config, protocol: 'a7_reverse' }); t.after(() => f.device.close()); await f.device.start()
  await f.send('=526.'); await f.send('200=526.200=526.200')
  f.advance(151); assert.equal(f.last().weight_g, 2625); assert.equal(f.last().usable, true)
  const net = fixture({ ...config, allow_net_as_gross: true }); t.after(() => net.device.close()); await net.device.start()
  await net.send('ST,NT,1g\r'); assert.equal(net.last().usable, true)
})

test('unplug invalidates data and releases stream locks', async () => {
  const f = fixture(); await f.device.start(); await f.send('ST,GW,1g\r')
  await f.unplug(); await f.device.close()
  assert.equal(f.last().usable, false); assert.equal(f.last().connected, false); assert.equal(f.closed, 1)
})

test('leaving during a pending open waits for close before the next weighing', async () => {
  const f = fixture(); const open = f.port.open.bind(f.port)
  let resume
  f.port.open = async options => { await new Promise(resolve => { resume = resolve }); await open(options) }
  const starting = f.device.start()
  releaseBalance(f.device)
  let released = false
  const pending = waitForBalanceRelease().then(() => { released = true })
  await flush(); assert.equal(released, false)
  resume(); await starting; await pending
  assert.equal(f.closed, 1); assert.equal(f.readings.length, 0)
})

test('browser capability and HTTPS failures have actionable messages', () => {
  assert.match(serialAvailability({ isSecureContext: false }), /HTTPS/)
  assert.match(serialAvailability({ isSecureContext: true, navigator: {} }), /Edge/)
  assert.equal(serialAvailability({ isSecureContext: true, navigator: { serial: {} } }), '')
})

const source = readFileSync(new URL('../src/components/BalanceReader.vue', import.meta.url), 'utf8')
const script = compileScript(parse(source).descriptor, { id: 'balance-test' }).content
const evaluate = new Function('deps', script.replace(/import\s*\{([^}]+)\}\s*from\s*'([^']+)'/g,
  (_, bindings, path) => `const {${bindings}} = deps[${JSON.stringify(path)}]`).replace('export default', 'return'))

function component(sharedManager = null) {
  const mounts = [], unmounts = [], emitted = [], devices = []
  let settings = { ...config, enabled: true }, settingsCalls = 0, authorized = [], permission, requesting = false
  Object.defineProperty(globalThis, 'isSecureContext', { configurable: true, value: true })
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { serial: {
    getPorts: async () => authorized,
    requestPort: () => { requesting = true; return new Promise(resolve => { permission = resolve }) }
  } } })
  class FakeDevice {
    constructor(port, config, callback) { this.port = port; this.config = config; this.onReading = callback; this.callback = data => this.onReading(data); this.closed = false; this.stopped = false; devices.push(this) }
    resetWeighing() { this.resets = (this.resets || 0) + 1 }
    publish() {}
    async start() { this.started = true }
    async close() { this.closed = true; this.stopped = true }
  }
  const manager = sharedManager || new BalanceSession(FakeDevice)
  const module = evaluate({
    vue: { ...Vue, onMounted: fn => mounts.push(fn), onUnmounted: fn => unmounts.push(fn) },
    '@/api/balance': { getBalanceSettings: async () => { settingsCalls++; return settings } },
    '@/utils/browserBalance': balance,
    '@/utils/balanceSession': { balanceSession: manager }
  })
  let exposed
  const state = module.setup({ diagnostics: true, initialManual: false }, {
    expose(value) { exposed = value }, emit(...args) { emitted.push(args) }
  })
  return { state, exposed, emitted, devices, manager,
    get requesting() { return requesting }, get settingsCalls() { return settingsCalls },
    authorize(port = {}) { permission(port) }, setPorts(ports) { authorized = ports }, disable() { settings.enabled = false },
    async mount() { mounts.forEach(fn => fn()); await flush() },
    async dispose() { unmounts.forEach(fn => fn()); await manager.pending }
  }
}

const usable = (weight, sequence = 1) => ({ weight_g: weight, sequence, age_seconds: 0, usable: true, fresh: true, connected: true, error: '' })

test('first visit waits for explicit permission, requests in click, and cancellation ignores late permission', async () => {
  const f = component(); await f.mount()
  assert.equal(f.requesting, false); assert.equal(f.devices.length, 0); assert.equal(f.exposed.canProceed(), false)
  const connecting = f.state.connect(true)
  assert.equal(f.requesting, true) // synchronous before settings response
  f.state.useManual(); f.authorize(); await connecting
  assert.equal(f.devices.length, 0); assert.equal(f.exposed.canProceed(), true)
  assert.equal(f.settingsCalls, 2)
  await f.dispose()
})

test('authorized device updates form, locks the chosen weight, and manual switch rejects late data', async () => {
  const f = component(); f.setPorts([{}]); await f.mount()
  const d = f.devices[0]; assert.equal(d.started, true)
  d.callback(usable(100)); assert.deepEqual(f.emitted.at(-1), ['weight', 100]); assert.equal(f.exposed.canProceed(), true)
  f.state.lockWeight(); d.callback(usable(90, 2))
  assert.equal(f.state.lockedWeight.value, 100); assert.deepEqual(f.emitted.at(-1), ['weight', 100])
  f.state.resume(); assert.deepEqual(f.emitted.at(-1), ['weight', 90])
  d.callback({ ...usable(90, 2), usable: false, fresh: false })
  assert.equal(f.exposed.canProceed(), false)
  f.state.useManual(); const count = f.emitted.length; d.callback(usable(123, 3))
  assert.equal(f.emitted.length, count); assert.equal(d.closed, false)
  await f.dispose()
})

test('disabled weighing uses manual entry; unmount retains connection until explicit disconnect', async () => {
  const disabled = component(); disabled.disable(); await disabled.mount()
  assert.equal(disabled.state.manual.value, true); assert.equal(disabled.exposed.canProceed(), true)
  await disabled.dispose()
  const f = component(); f.setPorts([{}]); await f.mount(); await f.dispose()
  assert.equal(f.devices[0].closed, false)
  await f.manager.disconnect()
  assert.equal(f.devices[0].closed, true)
})


test('settings and successive stock steps reuse the chosen port among multiple authorized devices', async () => {
  const chosen = {}, other = {}
  const settings = component(); settings.setPorts([chosen, other]); await settings.mount()
  const connecting = settings.state.connect(true); settings.authorize(chosen); await connecting
  const device = settings.devices[0]
  device.callback(usable(500))
  await settings.dispose()
  for (let i = 0; i < 20; i++) {
    const stock = component(settings.manager); stock.setPorts([other, chosen]); await stock.mount()
    assert.equal(stock.requesting, false)
    assert.equal(stock.state.session.value, device)
    assert.equal(stock.state.reading.value, null)
    assert.equal(stock.exposed.canProceed(), false)
    device.callback(usable(400 + i, i + 2))
    assert.deepEqual(stock.emitted.at(-1), ['weight', 400 + i])
    await stock.dispose()
  }
  assert.equal(settings.devices.length, 1); assert.equal(device.closed, false)
  await settings.manager.disconnect(); assert.equal(device.closed, true)
})

test('remembered USB identity survives a new manager, but duplicate models require selection', async () => {
  const storage = new Map()
  globalThis.localStorage = { getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key) }
  const chosen = { getInfo: () => ({ usbVendorId: 1234, usbProductId: 5678 }) }, other = { getInfo: () => ({ usbVendorId: 55, usbProductId: 66 }) }
  const f = component(); f.setPorts([chosen, other]); await f.mount()
  const connecting = f.state.connect(true); f.authorize(chosen); await connecting
  await f.dispose(); await f.manager.disconnect()
  const next = new BalanceSession()
  assert.equal(await next.preferredPort({ getPorts: async () => [other, chosen] }), chosen)
  assert.equal(await next.preferredPort({ getPorts: async () => [chosen, { getInfo: chosen.getInfo }] }), null)
  assert.equal(await next.preferredPort({ getPorts: async () => [other] }), null)
  delete globalThis.localStorage
})

test('each weighing clears samples, partial frame and cached weight without closing the stream', async t => {
  const f = fixture({ ...config, mode: 'continuous' }); t.after(() => f.device.close()); await f.device.start()
  await f.send('1g\r1g\r1g\rST,GW,999')
  assert.equal(f.last().usable, true)
  f.device.resetWeighing(); f.device.publish()
  assert.equal(f.last().weight_g, null); assert.equal(f.last().usable, false)
  assert.equal(f.device.buffer, ''); assert.equal(f.closed, 0)
  await f.send('2g\r2g\r'); assert.equal(f.last().usable, false)
  await f.send('2g\r'); assert.equal(f.last().usable, true)
})

test('missing remembered port is not silently replaced by another authorized port', async () => {
  const manager = new BalanceSession(), chosen = {}, other = {}
  manager.selected = chosen
  assert.equal(await manager.preferredPort({ getPorts: async () => [other] }), null)
})

test('failed open is never reused as a healthy connection', async () => {
  let attempts = 0
  class Device {
    constructor(port, config) { this.port = port; this.config = config }
    async start() { if (++attempts === 1) throw Error('open failed') }
    async close() { this.stopped = true }
  }
  const manager = new BalanceSession(Device), port = {}
  await assert.rejects(manager.connect(port, config), /open failed/)
  const next = await manager.connect(port, config)
  assert.equal(attempts, 2); assert.equal(next.stopped, undefined)
  await manager.disconnect()
})

test('logout during a pending open closes it and cancels queued connections', async () => {
  let resume, closed = 0
  class Device {
    constructor(port, config) { this.port = port; this.config = config }
    start() { return new Promise(resolve => { resume = resolve }) }
    async close() { closed++; this.stopped = true }
  }
  const manager = new BalanceSession(Device)
  const starting = manager.connect({}, config)
  await flush()
  const disconnected = manager.disconnect()
  const rejected = assert.rejects(starting, /取消/)
  resume(); await rejected; await disconnected
  assert.equal(closed, 1); assert.equal(manager.current, null)
})

test('configuration changes reopen once; close failures prevent opening another port', async () => {
  const f = component(), port = {}, other = {}
  f.setPorts([port]); await f.mount()
  const first = f.devices[0]
  const next = await f.manager.connect(port, { ...config, baudrate: 4800 })
  assert.equal(first.closed, true); assert.equal(f.devices.length, 2)
  next.close = async () => { throw Error('close failed') }
  await assert.rejects(f.manager.connect(other, config), /close failed/)
  assert.equal(f.devices.length, 2)
  next.close = async () => { next.closed = true }
  await f.dispose(); await f.manager.disconnect()
})
