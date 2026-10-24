import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { after, test } from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, defineComponent, h, nextTick } from 'vue'

// 实际编译称重组件，模拟 API 和时钟，不打开串口或访问业务数据。
const runtimes = {}
for (const [name, source] of Object.entries({ reader: '../src/components/BalanceReader.vue', settings: '../src/views/balance/index.vue' })) {
  const runtime = fileURLToPath(new URL(`.balance-${name}-${process.pid}.mjs`, import.meta.url))
  const { descriptor } = parse(readFileSync(new URL(source, import.meta.url), 'utf8'))
  const script = compileScript(descriptor, { id: `balance-${name}`, inlineTemplate: true }).content
  writeFileSync(runtime, script.replace(/^import\s+\{([^}]+)\}\s+from\s+['"](@\/[^'"]+|element-plus)['"];?/gm,
    (_original, names, specifier) => `const {${names}} = globalThis.__balanceMocks[${JSON.stringify(specifier)}]`)
    .replace(/^import BalanceReader from ['"]@\/components\/BalanceReader.vue['"];?/gm, 'const BalanceReader = globalThis.__balanceTestChild'))
  runtimes[name] = runtime
  after(() => unlinkSync(runtime))
}
const flush = async () => { for (let i = 0; i < 8; i++) { await Promise.resolve(); await nextTick() } }
const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r }); return { resolve, promise } }
const stable = (sequence = 1, weight_g = 1000) => ({ connection_id: 'session', connected: true, sequence, weight_g, fresh: true, stable: true, usable: true, raw_line: 'ST,GW,1kg' })
let mountCount = 0

async function mount(t, options = {}) {
  const calls = { weights: [], automatic: [], releases: [], connects: [], saves: [], messages: [] }, timers = new Map()
  const saved = { setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout, now: Date.now }
  let timerId = 0, now = 10000, state = stable()
  globalThis.setTimeout = (callback) => { timers.set(++timerId, callback); return timerId }
  globalThis.clearTimeout = (id) => timers.delete(id)
  Date.now = () => now
  globalThis.__balanceMocks = {
    'element-plus': { ElMessage: { warning: (v) => calls.messages.push(v), success: (v) => calls.messages.push(v) } },
    '@/api/balance': {
      getBalancePorts: options.ports || (async () => [{ port: 'COM3', description: 'Test balance' }]),
      getBalanceSettings: options.settings || (async () => ({ enabled: true, port: 'COM3', baudrate: 9600 })),
      saveBalanceSettings: async (data) => { calls.saves.push(data); return options.save ? options.save(data) : data },
      connectBalance: async (data) => { calls.connects.push(data); return options.connect ? options.connect() : { connection_id: 'session', connected: true } },
      getBalanceReading: () => options.read ? options.read() : Promise.resolve(state),
      disconnectBalance: async (id) => { calls.releases.push(id) }
    }
  }
  const node = (type, text = '') => ({ type, text, props: {}, children: [], parent: null })
  const renderer = createRenderer({
    createElement: node, createText: (text) => node('#text', text), createComment: (text) => node('#comment', text),
    setText: (n, text) => { n.text = text }, setElementText: (n, text) => { n.text = text; n.children = [] },
    parentNode: (n) => n.parent, nextSibling: (n) => n.parent?.children[n.parent.children.indexOf(n) + 1] || null,
    patchProp: (n, key, _old, value) => { n.props[key] = value },
    insert: (n, parent, anchor = null) => {
      if (n.parent) n.parent.children.splice(n.parent.children.indexOf(n), 1)
      n.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1
      if (index < 0) parent.children.push(n); else parent.children.splice(index, 0, n)
    },
    remove: (n) => { if (n.parent) n.parent.children.splice(n.parent.children.indexOf(n), 1); n.parent = null }
  })
  globalThis.__balanceTestChild = defineComponent({ setup: () => () => h('test-reader') })
  const component = (await import(pathToFileURL(runtimes[options.component || 'reader']).href + `?case=${++mountCount}`)).default
  const root = node('root'), app = renderer.createApp(component, { onWeight: (v) => calls.weights.push(v), onAutomatic: (v) => calls.automatic.push(v) })
  for (const tag of ['alert', 'button', 'tag', 'form', 'form-item', 'checkbox', 'select', 'option', 'card', 'switch', 'divider']) {
    app.component(`el-${tag}`, defineComponent({ inheritAttrs: false, setup(_props, { attrs, slots }) { return () => h(`el-${tag}`, attrs, slots.default?.()) } }))
  }
  const vm = app.mount(root)
  const all = (n = root) => [n, ...n.children.flatMap((child) => all(child))]
  const text = (n) => String(n.text || '') + n.children.map(text).join('')
  const find = (predicate) => { const result = all().find(predicate); assert.ok(result); return result }
  const button = (label) => find((n) => n.type === 'el-button' && text(n).trim() === label)
  const click = async (label) => { const n = button(label); assert.ok(!n.props.disabled); await n.props.onClick(); await flush() }
  const checkbox = async (label, value) => { find((n) => n.type === 'el-checkbox' && text(n) === label).props['onUpdate:modelValue'](value); await flush() }
  let mounted = true
  const unmount = () => { if (mounted) { app.unmount(); mounted = false } }
  t.after(async () => { unmount(); await flush(); globalThis.setTimeout = saved.setTimeout; globalThis.clearTimeout = saved.clearTimeout; Date.now = saved.now; delete globalThis.__balanceMocks; delete globalThis.__balanceTestChild })
  await flush()
  return { vm, calls, unmount, button, click, checkbox, all, find, text,
    tick: async (value) => { if (value) state = value; const first = timers.entries().next().value; assert.ok(first); timers.delete(first[0]); first[1](); await flush() },
    age: (milliseconds) => { now += milliseconds }
  }
}

test('稳定重量自动填入，过期或不稳定读数不能继续，锁定后保留本次重量', async (t) => {
  const f = await mount(t)
  assert.equal(f.calls.connects.length, 1)
  assert.equal(f.calls.connects[0], undefined, '称重页面不提交设备参数')
  assert.equal(f.all().some((n) => n.type === 'el-select' || n.type === 'el-checkbox'), false)
  assert.equal(f.text(f.find((n) => n.type === 'div' && n.props.class === 'balance-reader')).includes('ST,GW,1kg'), false, '业务称重不展示原始通讯报文')
  assert.equal(f.calls.weights.at(-1), 1000); assert.equal(f.vm.canProceed(), true)
  f.age(1900); assert.equal(f.vm.canProceed(), false)
  await f.tick({ ...stable(2), age_seconds: 1.9 }); f.age(200)
  assert.equal(f.vm.canProceed(), false, '缓存中已经较旧的重量不能因接口刚响应而延长有效期')
  await f.tick({ ...stable(2), stable: false, usable: false }); assert.equal(f.vm.canProceed(), false)
  await f.tick(stable(3, 980)); await f.click('锁定此重量')
  await f.tick(stable(4, 500)); f.age(2000)
  assert.equal(f.calls.weights.at(-1), 980); assert.equal(f.vm.canProceed(), true)
})

test('锁定后继续自动读取，恢复采用新的稳定重量', async (t) => {
  const f = await mount(t)
  await f.click('锁定此重量')
  await f.tick(stable(2, 750)); assert.equal(f.calls.weights.at(-1), 1000)
  await f.click('继续自动读取'); assert.equal(f.calls.weights.at(-1), 750); assert.equal(f.vm.canProceed(), true)
})

test('连接尚未返回时切换人工输入，迟到会话会释放且不覆盖人工模式', async (t) => {
  const pending = deferred(), f = await mount(t, { connect: () => pending.promise })
  assert.equal(f.vm.canProceed(), false)
  await f.click('手工输入'); assert.equal(f.vm.canProceed(), true)
  pending.resolve({ connection_id: 'late' }); await flush()
  assert.deepEqual(f.calls.releases, ['late']); assert.equal(f.calls.automatic.at(-1), false); assert.equal(f.calls.weights.length, 0)
})

test('人工输入时忽略迟到的轮询结果，断线后阻止使用旧重量', async (t) => {
  const pending = deferred(), f = await mount(t, { read: () => pending.promise })
  await f.click('手工输入')
  pending.resolve(stable()); await flush()
  assert.equal(f.calls.weights.length, 0); assert.equal(f.vm.canProceed(), true); assert.deepEqual(f.calls.releases, ['session'])
})

test('断线后不能继续提交，人工模式可恢复输入', async (t) => {
  const f = await mount(t)
  await f.tick({ ...stable(2), connected: false, usable: false, error: '串口读取失败' })
  assert.equal(f.vm.canProceed(), false)
  await f.click('手工输入'); assert.equal(f.vm.canProceed(), true); assert.equal(f.calls.automatic.at(-1), false)
})

test('无需选择端口即自动连接，离开称重释放会话', async (t) => {
  const f = await mount(t)
  assert.equal(f.calls.connects.length, 1); assert.equal(f.calls.weights.at(-1), 1000)
  f.unmount(); await flush(); assert.deepEqual(f.calls.releases, ['session'])
})

test('系统关闭自动称重时使用人工输入，不打开串口', async (t) => {
  const f = await mount(t, { settings: async () => ({ enabled: false }) })
  assert.equal(f.calls.connects.length, 0); assert.equal(f.calls.automatic.at(-1), false); assert.equal(f.vm.canProceed(), true)
})

test('设置加载迟到时切换人工，不再发出连接请求', async (t) => {
  const pending = deferred(), f = await mount(t, { settings: () => pending.promise })
  assert.equal(f.vm.canProceed(), false)
  await f.click('手工输入'); pending.resolve({ enabled: true }); await flush()
  assert.equal(f.calls.connects.length, 0); assert.equal(f.vm.canProceed(), true)
})

test('自动连接失败时阻止提交旧重量，重试成功后继续', async (t) => {
  let tries = 0
  const f = await mount(t, { connect: async () => { if (++tries === 1) throw new Error('offline'); return { connection_id: 'retry' } } })
  assert.equal(f.vm.canProceed(), false); assert.equal(f.calls.automatic.at(-1), true)
  await f.click('重新读取天平'); assert.equal(f.calls.weights.at(-1), 1000); assert.equal(f.vm.canProceed(), true)
})

test('设置页可在没有天平时保存 COM3/9600，不自动打开设备', async (t) => {
  const f = await mount(t, { component: 'settings', ports: async () => [] })
  await f.click('保存设置')
  assert.equal(f.calls.saves.length, 1); assert.equal(f.calls.saves[0].port, 'COM3'); assert.equal(f.calls.saves[0].baudrate, 9600)
  assert.equal(f.calls.connects.length, 0)
  await f.click('测试已保存配置'); assert.ok(f.all().some((n) => n.type === 'test-reader'))
  await f.click('保存设置'); assert.equal(f.all().some((n) => n.type === 'test-reader'), false)
})

test('设置页加载已有参数并保存修改，重复点击不会重复提交', async (t) => {
  const pending = deferred()
  const f = await mount(t, { component: 'settings', settings: async () => ({ enabled: true, port: 'COM8', baudrate: 4800 }), save: () => pending.promise })
  const port = f.find((n) => n.type === 'el-select' && n.props.placeholder)
  assert.equal(port.props.modelValue, 'COM8')
  port.props['onUpdate:modelValue']('COM9'); await flush()
  const saving = f.button('保存设置').props.onClick(); await flush()
  await f.button('保存设置').props.onClick(); assert.equal(f.calls.saves.length, 1)
  assert.equal(f.calls.saves[0].port, 'COM9'); assert.equal(f.calls.saves[0].baudrate, 4800)
  pending.resolve(f.calls.saves[0]); await saving
})
