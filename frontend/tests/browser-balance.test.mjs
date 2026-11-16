import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'
import * as Vue from 'vue'
import { parse, compileScript } from '@vue/compiler-sfc'
import * as balance from '../src/utils/browserBalance.js'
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

function component() {
  const mounts = [], unmounts = [], emitted = [], devices = []
  let settings = { ...config, enabled: true }, settingsCalls = 0, authorized = [], permission, requesting = false
  Object.defineProperty(globalThis, 'isSecureContext', { configurable: true, value: true })
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { serial: {
    getPorts: async () => authorized,
    requestPort: () => { requesting = true; return new Promise(resolve => { permission = resolve }) }
  } } })
  class FakeDevice {
    constructor(port, config, callback) { this.port = port; this.config = config; this.callback = callback; this.closed = false; devices.push(this) }
    async start() { this.started = true }
    async close() { this.closed = true }
  }
  const module = evaluate({
    vue: { ...Vue, onMounted: fn => mounts.push(fn), onUnmounted: fn => unmounts.push(fn) },
    '@/api/balance': { getBalanceSettings: async () => { settingsCalls++; return settings } },
    '@/utils/browserBalance': { ...balance, BrowserBalance: FakeDevice }
  })
  let exposed
  const state = module.setup({ diagnostics: true, initialManual: false }, {
    expose(value) { exposed = value }, emit(...args) { emitted.push(args) }
  })
  return { state, exposed, emitted, devices,
    get requesting() { return requesting }, get settingsCalls() { return settingsCalls },
    authorize(port = {}) { permission(port) }, setPorts(ports) { authorized = ports }, disable() { settings.enabled = false },
    async mount() { mounts.forEach(fn => fn()); await flush() },
    async dispose() { unmounts.forEach(fn => fn()); await balance.waitForBalanceRelease() }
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
  assert.equal(f.emitted.length, count); assert.equal(d.closed, true)
  await f.dispose()
})

test('disabled weighing uses manual entry; unmount releases authorized device', async () => {
  const disabled = component(); disabled.disable(); await disabled.mount()
  assert.equal(disabled.state.manual.value, true); assert.equal(disabled.exposed.canProceed(), true)
  await disabled.dispose()
  const f = component(); f.setPorts([{}]); await f.mount(); await f.dispose()
  assert.equal(f.devices[0].closed, true)
})
