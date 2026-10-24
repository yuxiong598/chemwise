import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { after, test } from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, defineComponent, h, nextTick, reactive } from 'vue'

const runtimes = {}
for (const [name, source] of Object.entries({ capture: '../src/components/FaceCapture.vue', login: '../src/views/login/index.vue', dashboard: '../src/views/dashboard/index.vue', inbound: '../src/views/inbound/index.vue', outbound: '../src/views/outbound/index.vue' })) {
  const path = fileURLToPath(new URL(`.face-ui-${name}-${process.pid}.mjs`, import.meta.url))
  const { descriptor } = parse(readFileSync(new URL(source, import.meta.url), 'utf8'))
  let script = compileScript(descriptor, { id: `face-${name}`, inlineTemplate: true }).content
  script = script.replace(/^import\s+\{([^}]+)\}\s+from\s+['"]([^'"]+)['"];?/gm, (original, names, specifier) => {
    if (specifier.startsWith('@/') || ['element-plus', 'vue-router', '@element-plus/icons-vue'].includes(specifier)) return `const {${names.replace(/\s+as\s+/g, ': ')}} = globalThis.__faceMocks[${JSON.stringify(specifier)}]`
    return original
  }).replace(/^import (\w+) from ['"]@\/components\/[^'"]+['"];?/gm, (_original, name) => `const ${name} = globalThis.__faceChildren.${name}`)
  writeFileSync(path, script); runtimes[name] = path; after(() => unlinkSync(path))
}
const flush = async () => { for (let i = 0; i < 10; i++) { await Promise.resolve(); await nextTick() } }
const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r }); return { resolve, promise } }
let count = 0

async function mount(t, name, options = {}) {
  const calls = { stops: 0, success: [], verify: [], login: [], enroll: [], stockIn: [], stockOut: [], routes: [], password: [] }
  const chemical = { id: 1, chinese_name: '试剂', stock: 500 }, bottle = { id: 1, chemical_id: 1, bottle_no: 'B-1', current_weight: 500, tare_weight: 100, status: 'in_stock' }
  let token = 'current-token'
  const user = { id: 1, username: 'admin', real_name: '管理员', role: 'admin', face_registered: true }
  const session = { user, face_verified: true, login_method: 'face', access_token: 'verified' }
  const store = reactive({ userInfo: user, isAdmin: true, roleLabel: '管理员', faceVerified: false, loginMethod: 'password',
    acceptSession: (res) => { store.userInfo = res.user; store.faceVerified = res.face_verified; store.loginMethod = res.login_method },
    login: async (...args) => { calls.password.push(args); store.faceVerified = false }
  })
  const globals = new Map(['navigator', 'document', 'FileReader'].map((key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)]))
  const setGlobal = (key, value) => Object.defineProperty(globalThis, key, { value, configurable: true, writable: true })
  const stream = { getTracks: () => [{ stop: () => calls.stops++ }] }
  setGlobal('navigator', { mediaDevices: { getUserMedia: options.camera || (async () => stream) } })
  setGlobal('document', { createElement: () => ({ getContext: () => ({ drawImage() {} }), toBlob: (callback) => callback(new Blob(['jpeg'.repeat(30)], { type: 'image/jpeg' })) }) })
  setGlobal('FileReader', class { readAsDataURL(blob) { blob.arrayBuffer().then((bytes) => { this.result = `data:image/jpeg;base64,${Buffer.from(bytes).toString('base64')}`; this.onload() }) } })
  const { captureFrame, stopStream } = await import('../src/utils/labelCapture.js')
  globalThis.__faceMocks = {
    'element-plus': { ElMessage: { warning() {}, success() {} } },
    'vue-router': { useRoute: () => ({ query: {} }), useRouter: () => ({ push: (path) => calls.routes.push(path), replace: (path) => calls.routes.push(path) }) },
    '@element-plus/icons-vue': { User: null, Lock: null },
    '@/store/user': { useUserStore: () => store },
    '@/utils/auth': { getToken: () => token },
    '@/utils/labelCapture': { captureFrame, stopStream },
    '@/api/face': {
      verifyFace: async (image) => { calls.verify.push(image); return options.verify ? options.verify() : session },
      faceLogin: async (image) => { calls.login.push(image); return session },
      enrollFace: async (id, images) => { calls.enroll.push({ id, images }); return { registered: true } }
    },
    '@/api/chemical': { getChemicals: async () => ({ items: [chemical], total: 1 }) },
    '@/api/bottle': { getBottle: async () => bottle, getChemicalBottles: async () => [bottle] },
    '@/api/stock': {
      stockIn: async (data) => { calls.stockIn.push(data); return { record: { chemical_name: '试剂', quantity: 500 }, bottle, chemical_stock: 500 } },
      stockOut: async (data) => { calls.stockOut.push(data); return { record: { chemical_name: '试剂', quantity: 20 }, bottle, chemical_stock: 480 } }
    },
    '@/utils/format': { formatWeight: String, formatDateTime: String }
  }
  globalThis.__faceChildren = {
    FaceCapture: defineComponent({ emits: ['success'], setup(_props, { emit }) { return () => h('test-face', { onClick: () => emit('success', session) }) } }),
    LabelRecognition: defineComponent({ emits: ['picked'], setup(_props, { emit, expose }) { expose({ canProceed: () => true }); return () => h('test-label', { onClick: () => emit('picked', chemical) }) } }),
    BalanceReader: defineComponent({ setup(_props, { expose }) { expose({ canProceed: () => true }); return () => h('test-balance') } })
  }
  const node = (type, text = '') => ({ type, text, props: {}, children: [], parent: null, ...(type === 'video' ? { readyState: 4, videoWidth: 640, videoHeight: 480, play: async () => {} } : {}) })
  const renderer = createRenderer({
    createElement: node, createText: (text) => node('#text', text), createComment: (text) => node('#comment', text),
    setText: (n, text) => { n.text = text }, setElementText: (n, text) => { n.text = text; n.children = [] },
    parentNode: (n) => n.parent, nextSibling: (n) => n.parent?.children[n.parent.children.indexOf(n) + 1] || null,
    patchProp: (n, key, _old, value) => { n.props[key] = value },
    insert: (n, parent, anchor = null) => { if (n.parent) n.parent.children.splice(n.parent.children.indexOf(n), 1); n.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; if (index < 0) parent.children.push(n); else parent.children.splice(index, 0, n) },
    remove: (n) => { if (n.parent) n.parent.children.splice(n.parent.children.indexOf(n), 1); n.parent = null }
  })
  const component = (await import(pathToFileURL(runtimes[name]).href + `?case=${++count}`)).default
  const root = node('root'), app = renderer.createApp(component, { mode: options.mode || 'verify', userId: 9, onSuccess: (value) => calls.success.push(value) })
  app.directive('loading', {})
  for (const tag of ['card', 'form', 'form-item', 'input', 'button', 'alert', 'radio-group', 'radio-button', 'descriptions', 'descriptions-item', 'tag', 'steps', 'step', 'select', 'option', 'empty', 'input-number', 'result', 'table', 'table-column']) {
    app.component(`el-${tag}`, defineComponent({ inheritAttrs: false, setup(_props, { attrs, slots, expose }) {
      expose({ validate: async () => true, focus() {} })
      return () => h(`el-${tag}`, attrs, tag === 'table-column' ? [] : [slots.header?.(), slots['sub-title']?.(), slots.default?.()])
    } }))
  }
  app.mount(root)
  let mounted = true
  const unmount = () => { if (mounted) { app.unmount(); mounted = false } }
  t.after(async () => { unmount(); await flush(); delete globalThis.__faceMocks; delete globalThis.__faceChildren; for (const [key, value] of globals) { if (value) Object.defineProperty(globalThis, key, value); else delete globalThis[key] } })
  const all = (n = root) => [n, ...n.children.flatMap((child) => all(child))], text = (n) => String(n.text || '') + n.children.map(text).join('')
  const find = (predicate) => { const result = all().find(predicate); assert.ok(result, '所需控件应存在'); return result }
  const button = (label) => find((n) => n.type === 'el-button' && text(n).trim() === label)
  const click = async (label) => { const n = button(label); assert.ok(!n.props.disabled, label); await n.props.onClick(); await flush() }
  await flush()
  return { calls, stream, store, all, find, button, click, unmount, text: () => text(root), setToken: (value) => { token = value } }
}

test('首页密码会话需验脸，验证成功后放行；登录页可切换刷脸登录', async (t) => {
  const f = await mount(t, 'dashboard')
  assert.equal(f.button('化学品出库').props.disabled, true)
  f.find((n) => n.type === 'test-face').props.onClick(); await flush()
  assert.equal(f.store.faceVerified, true); assert.equal(f.button('化学品出库').props.disabled, false)
  assert.equal(f.all().some((n) => n.type === 'test-face'), false)
})

test('密码登录进入首页，刷脸登录响应直接标记已验证', async (t) => {
  const f = await mount(t, 'login')
  await f.click('登 录'); assert.deepEqual(f.calls.routes, ['/dashboard']); assert.equal(f.store.faceVerified, false)
  f.find((n) => n.type === 'el-radio-group').props['onUpdate:modelValue']('face'); await flush()
  f.find((n) => n.type === 'test-face').props.onClick(); await flush()
  assert.equal(f.store.faceVerified, true); assert.equal(f.store.loginMethod, 'face')
})

test('人脸摄像头提交当前照片，成功后释放设备；录入需采集三次才提交', async (t) => {
  const f = await mount(t, 'capture', { mode: 'enroll' })
  await f.click('开启摄像头'); await f.click('采集人脸'); await f.click('采集人脸')
  assert.equal(f.calls.enroll.length, 0)
  await f.click('采集人脸'); assert.equal(f.calls.enroll.length, 1); assert.equal(f.calls.enroll[0].images.length, 3)
  assert.equal(f.calls.enroll[0].id, 9); assert.equal(f.calls.stops, 1); assert.equal(f.calls.success.length, 1)
})

test('摄像头授权迟到时离开页面会释放设备，不发出刷脸请求', async (t) => {
  const permission = deferred(), f = await mount(t, 'capture', { camera: () => permission.promise })
  const starting = f.button('开启摄像头').props.onClick(); await flush(); f.unmount()
  permission.resolve(f.stream); await starting; assert.equal(f.calls.stops, 1); assert.equal(f.calls.verify.length, 0)
})

test('切换账号后忽略旧的刷脸响应，关闭摄像头后也不应用迟到结果', async (t) => {
  const pending = deferred(), f = await mount(t, 'capture', { verify: () => pending.promise })
  await f.click('开启摄像头'); const verifying = f.button('拍摄并验证').props.onClick(); await flush()
  f.setToken('another-account'); pending.resolve({ face_verified: true }); await verifying
  assert.equal(f.calls.success.length, 0)
  await f.click('关闭摄像头'); assert.equal(f.calls.stops, 1)
})

test('移除人脸步骤后入库从识别开始，称重、瓶号、确认及继续入库顺序正确', async (t) => {
  const f = await mount(t, 'inbound')
  assert.equal(f.text().includes('人脸核验'), false)
  f.find((n) => n.type === 'test-label').props.onClick(); await flush(); await f.click('下一步')
  f.find((n) => n.type === 'el-input-number').props['onUpdate:modelValue'](500); await f.click('下一步')
  f.find((n) => n.type === 'el-input' && n.props.placeholder?.startsWith('扫描瓶身条码')).props['onUpdate:modelValue']('B-NEW')
  await f.click('下一步'); await f.click('确认入库')
  assert.equal(f.calls.stockIn[0].gross_weight, 500); assert.equal(f.calls.stockIn[0].bottle_no, 'B-NEW')
  await f.click('继续入库同款'); assert.ok(f.all().some((n) => n.type === 'test-balance'))
})

test('移除人脸步骤后出库前后重量分别采集，领用步骤和提交差值不变', async (t) => {
  const f = await mount(t, 'outbound')
  assert.equal(f.text().includes('人脸核验'), false)
  f.find((n) => n.type === 'test-label').props.onClick(); await flush(); await f.click('下一步'); await f.click('下一步')
  f.find((n) => n.type === 'el-input-number').props['onUpdate:modelValue'](500); await f.click('下一步')
  assert.ok(f.find((n) => n.type === 'el-result' && n.props.title === '请取用试剂')); await f.click('下一步')
  f.find((n) => n.type === 'el-input-number').props['onUpdate:modelValue'](480); await f.click('确认出库')
  assert.equal(f.calls.stockOut[0].weight_before, 500); assert.equal(f.calls.stockOut[0].weight_after, 480)
})
