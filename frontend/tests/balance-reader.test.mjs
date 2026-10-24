import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { after, test } from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, defineComponent, h, nextTick } from 'vue'

// 实际编译称重组件，模拟 API 和时钟，不打开串口或访问业务数据。
const runtime = fileURLToPath(new URL(`.balance-component-${process.pid}.mjs`, import.meta.url))
const { descriptor } = parse(readFileSync(new URL('../src/components/BalanceReader.vue', import.meta.url), 'utf8'))
const script = compileScript(descriptor, { id: 'balance-test', inlineTemplate: true }).content
writeFileSync(runtime, script.replace(/^import\s+\{([^}]+)\}\s+from\s+['"](@\/[^'"]+)['"];?/gm,
  (_original, names, specifier) => `const {${names}} = globalThis.__balanceMocks[${JSON.stringify(specifier)}]`))
after(() => unlinkSync(runtime))
const flush = async () => { for (let i = 0; i < 8; i++) { await Promise.resolve(); await nextTick() } }
const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r }); return { resolve, promise } }
const stable = (sequence = 1, weight_g = 1000) => ({ connection_id: 'session', connected: true, sequence, weight_g, fresh: true, stable: true, usable: true, raw_line: 'ST,GW,1kg' })
let mountCount = 0

async function mount(t, options = {}) {
  const memory = new Map(options.saved ? [['balance_settings_1', JSON.stringify(options.saved)]] : [])
  const calls = { weights: [], automatic: [], releases: [], connects: [] }, timers = new Map()
  const saved = { setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout, localStorage: globalThis.localStorage, now: Date.now }
  let timerId = 0, now = 10000, state = stable()
  globalThis.setTimeout = (callback) => { timers.set(++timerId, callback); return timerId }
  globalThis.clearTimeout = (id) => timers.delete(id)
  Date.now = () => now
  globalThis.localStorage = { getItem: (key) => memory.get(key) || null, setItem: (key, value) => { if (options.storageFails) throw new Error('denied'); memory.set(key, value) } }
  globalThis.__balanceMocks = {
    '@/store/user': { useUserStore: () => ({ userInfo: { id: 1 } }) },
    '@/api/balance': {
      getBalancePorts: async () => [{ port: 'COM3', description: 'Test balance' }],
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
  const component = (await import(pathToFileURL(runtime).href + `?case=${++mountCount}`)).default
  const root = node('root'), app = renderer.createApp(component, { onWeight: (v) => calls.weights.push(v), onAutomatic: (v) => calls.automatic.push(v) })
  for (const tag of ['alert', 'button', 'tag', 'form', 'form-item', 'checkbox', 'select', 'option']) {
    app.component(`el-${tag}`, defineComponent({ inheritAttrs: false, setup(_props, { attrs, slots }) { return () => h(`el-${tag}`, attrs, slots.default?.()) } }))
  }
  const vm = app.mount(root)
  const all = (n = root) => [n, ...n.children.flatMap((child) => all(child))]
  const text = (n) => String(n.text || '') + n.children.map(text).join('')
  const find = (predicate) => { const result = all().find(predicate); assert.ok(result); return result }
  const button = (label) => find((n) => n.type === 'el-button' && text(n).trim() === label)
  const click = async (label) => { const n = button(label); assert.ok(!n.props.disabled); await n.props.onClick(); await flush() }
  const checkbox = async (label, value) => { find((n) => n.type === 'el-checkbox' && text(n) === label).props['onUpdate:modelValue'](value); await flush() }
  t.after(async () => { app.unmount(); await flush(); globalThis.setTimeout = saved.setTimeout; globalThis.clearTimeout = saved.clearTimeout; globalThis.localStorage = saved.localStorage; Date.now = saved.now; delete globalThis.__balanceMocks })
  await flush()
  return { vm, calls, memory, app, button, click, checkbox,
    selectPort: async () => { find((n) => n.type === 'el-select' && n.props.placeholder).props['onUpdate:modelValue']('COM3'); await flush() },
    tick: async (value) => { if (value) state = value; const first = timers.entries().next().value; assert.ok(first); timers.delete(first[0]); first[1](); await flush() },
    age: (milliseconds) => { now += milliseconds }
  }
}

test('稳定重量自动填入，过期或不稳定读数不能继续，锁定后保留本次重量', async (t) => {
  const f = await mount(t)
  await f.selectPort(); await f.click('连接并自动读取')
  assert.equal(f.calls.weights.at(-1), 1000); assert.equal(f.vm.canProceed(), true)
  f.age(1900); assert.equal(f.vm.canProceed(), false)
  await f.tick({ ...stable(2), age_seconds: 1.9 }); f.age(200)
  assert.equal(f.vm.canProceed(), false, '缓存中已经较旧的重量不能因接口刚响应而延长有效期')
  await f.tick({ ...stable(2), stable: false, usable: false }); assert.equal(f.vm.canProceed(), false)
  await f.tick(stable(3, 980)); await f.click('锁定此重量')
  await f.tick(stable(4, 500)); f.age(2000)
  assert.equal(f.calls.weights.at(-1), 980); assert.equal(f.vm.canProceed(), true)
})

test('关闭自动填入后须明确锁定才能采用新读数', async (t) => {
  const f = await mount(t)
  await f.selectPort(); await f.click('连接并自动读取')
  await f.checkbox('稳定后自动填入重量', false)
  await f.tick(stable(2, 750)); assert.equal(f.vm.canProceed(), false)
  await f.click('锁定此重量'); assert.equal(f.calls.weights.at(-1), 750); assert.equal(f.vm.canProceed(), true)
})

test('连接尚未返回时切换人工输入，迟到会话会释放且不覆盖人工模式', async (t) => {
  const pending = deferred(), f = await mount(t, { connect: () => pending.promise })
  await f.selectPort(); const connecting = f.button('连接并自动读取').props.onClick(); await flush()
  assert.equal(f.vm.canProceed(), false)
  await f.click('手工输入 / 断开天平'); assert.equal(f.vm.canProceed(), true)
  pending.resolve({ connection_id: 'late' }); await connecting; await flush()
  assert.deepEqual(f.calls.releases, ['late']); assert.equal(f.calls.automatic.at(-1), false); assert.equal(f.calls.weights.length, 0)
})

test('人工输入时忽略迟到的轮询结果，断线后阻止使用旧重量', async (t) => {
  const pending = deferred(), f = await mount(t, { read: () => pending.promise })
  await f.selectPort(); await f.click('连接并自动读取'); await f.click('手工输入 / 断开天平')
  pending.resolve(stable()); await flush()
  assert.equal(f.calls.weights.length, 0); assert.equal(f.vm.canProceed(), true); assert.deepEqual(f.calls.releases, ['session'])
})

test('断线后不能继续提交，人工模式可恢复输入', async (t) => {
  const f = await mount(t)
  await f.selectPort(); await f.click('连接并自动读取')
  await f.tick({ ...stable(2), connected: false, usable: false, error: '串口读取失败' })
  assert.equal(f.vm.canProceed(), false)
  await f.click('手工输入 / 断开天平'); assert.equal(f.vm.canProceed(), true); assert.equal(f.calls.automatic.at(-1), false)
})

test('保存端口后下次称重自动连接，关闭选项会保存，卸载释放会话', async (t) => {
  const f = await mount(t, { saved: { config: { port: 'COM3' }, autoReconnect: true } })
  assert.equal(f.calls.connects.length, 1); assert.equal(f.calls.weights.at(-1), 1000)
  await f.checkbox('下次称重自动连接此端口', false)
  assert.equal(JSON.parse(f.memory.get('balance_settings_1')).autoReconnect, false)
  f.app.unmount(); await flush(); assert.deepEqual(f.calls.releases, ['session'])
})

test('浏览器禁止本地存储时本次称重仍正常工作', async (t) => {
  const f = await mount(t, { storageFails: true })
  await f.selectPort(); await f.click('连接并自动读取')
  assert.equal(f.calls.weights.at(-1), 1000); assert.equal(f.vm.canProceed(), true)
})
