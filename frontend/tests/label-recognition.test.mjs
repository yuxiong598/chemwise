import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { webcrypto } from 'node:crypto'
import { after, test } from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, defineComponent, h, nextTick } from 'vue'
import { cameraErrorMessage, captureFrame, newRequestId } from '../src/utils/labelCapture.js'

// 编译并实际执行组件，用 Vue 内存渲染器检查事件和生命周期；不访问物理摄像头。
const source = fileURLToPath(new URL('../src/components/LabelRecognition.vue', import.meta.url))
const runtime = fileURLToPath(new URL(`.label-component-${process.pid}.mjs`, import.meta.url))
const { descriptor } = parse(readFileSync(source, 'utf8'))
const script = compileScript(descriptor, { id: 'label-test', inlineTemplate: true }).content
const compiled = script.replace(/^import\s+\{([^}]+)\}\s+from\s+['"]([^'"]+)['"];?/gm, (original, names, specifier) => {
  if (specifier === '@/utils/labelCapture') return `import {${names}} from ${JSON.stringify(new URL('../src/utils/labelCapture.js', import.meta.url).href)}`
  if (specifier.startsWith('@/') || specifier === 'element-plus') return `const {${names}} = globalThis.__labelMocks[${JSON.stringify(specifier)}]`
  return original
})
writeFileSync(runtime, compiled)
after(() => unlinkSync(runtime))

const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b }); return { promise, resolve, reject } }
const flush = async () => { for (let i = 0; i < 8; i++) { await Promise.resolve(); await nextTick() } }
const chemical = { id: 8, chinese_name: '测试试剂', cas_no: null, specification: '500g', purity: null, stock: 0 }
let mountCount = 0

async function mount(t, options = {}) {
  const calls = { submissions: [], discards: [], picked: [], creates: [], constraints: [], stops: 0, focus: 0, clear: 0 }
  const memory = new Map()
  const stream = { getTracks: () => [{ stop: () => calls.stops++ }], getVideoTracks: () => [{ getSettings: () => ({ deviceId: 'camera1' }) }] }
  const camera = options.camera || (async (constraints) => { calls.constraints.push(constraints); return stream })
  const savedGlobals = new Map(['navigator', 'sessionStorage', 'FileReader', 'document', 'crypto'].map((key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)]))
  const setGlobal = (key, value) => Object.defineProperty(globalThis, key, { value, writable: true, configurable: true })
  setGlobal('crypto', webcrypto)
  setGlobal('navigator', { mediaDevices: { getUserMedia: camera, enumerateDevices: async () => [{ kind: 'videoinput', deviceId: 'camera1', label: '测试摄像头' }] } })
  setGlobal('sessionStorage', { getItem: (key) => memory.get(key) || null, setItem: (key, value) => memory.set(key, value), removeItem: (key) => memory.delete(key) })
  setGlobal('FileReader', class {
    readAsDataURL(blob) { blob.arrayBuffer().then((buffer) => { this.result = `data:${blob.type};base64,${Buffer.from(buffer).toString('base64')}`; this.onload() }) }
  })
  const canvas = { width: 0, height: 0, getContext: () => ({ drawImage() {} }), toBlob: (callback) => callback(new Blob(['camera jpeg'], { type: 'image/jpeg' })) }
  setGlobal('document', { createElement: (tag) => { assert.equal(tag, 'canvas'); return canvas } })
  globalThis.__labelMocks = {
    'element-plus': { ElMessage: { warning() {}, success() {} } },
    '@/store/user': { useUserStore: () => ({ userInfo: { id: 1 } }) },
    '@/api/category': { getCategories: async () => [{ id: 1, name: '测试分类' }] },
    '@/api/chemical': {
      getChemicals: async () => ({ items: [chemical] }), getChemical: async () => chemical,
      createChemical: async (data) => { calls.creates.push(data); return { ...data, id: 9, stock: 0 } }
    },
    '@/api/ocr': {
      getOcrConfig: options.config || (async () => ({ enabled: true })),
      getActiveOcr: options.active || (async () => null),
      getOcr: options.read || (async (id) => ({ id, status: 'pending', parsed_result: { chinese_name: '测试试剂' } })),
      getOcrImage: async () => ({ data: new Blob(['stored image'], { type: 'image/png' }) }),
      submitOcr: options.submit || (async (data) => { calls.submissions.push(data); return { id: 42, status: 'queued' } }),
      discardOcr: options.discard || (async (id) => { calls.discards.push(id) }),
      confirmOcr: async () => ({ status: 'confirmed', confirmed_result: { chemical } })
    }
  }
  const node = (type, text = '') => ({ type, text, props: {}, children: [], parent: null,
    ...(type === 'video' ? { readyState: 4, videoWidth: 3840, videoHeight: 2160, play: async () => {} } : {}) })
  const renderer = createRenderer({
    createElement: node, createText: (text) => node('#text', text), createComment: (text) => node('#comment', text),
    setText: (item, text) => { item.text = text }, setElementText: (item, text) => { item.text = text; item.children = [] },
    parentNode: (item) => item.parent, nextSibling: (item) => item.parent?.children[item.parent.children.indexOf(item) + 1] || null,
    patchProp: (item, key, _old, value) => { item.props[key] = value },
    insert: (item, parent, anchor = null) => {
      if (item.parent) item.parent.children.splice(item.parent.children.indexOf(item), 1)
      item.parent = parent
      const index = anchor ? parent.children.indexOf(anchor) : -1
      if (index < 0) parent.children.push(item); else parent.children.splice(index, 0, item)
    },
    remove: (item) => { if (item.parent) item.parent.children.splice(item.parent.children.indexOf(item), 1); item.parent = null }
  })
  const component = (await import(pathToFileURL(runtime).href + `?case=${++mountCount}`)).default
  const root = node('root')
  const app = renderer.createApp(component, { allowCreate: options.allowCreate ?? true, onPicked: (item) => calls.picked.push(item), onClear: () => calls.clear++ })
  for (const tag of ['alert', 'button', 'image', 'tag', 'form', 'form-item', 'input', 'checkbox', 'radio-group', 'radio', 'select', 'option', 'input-number']) {
    app.component(`el-${tag}`, defineComponent({ inheritAttrs: false, setup(_props, { attrs, slots, expose }) {
      expose({ focus: () => calls.focus++ })
      return () => h(`el-${tag}`, attrs, slots.default?.())
    } }))
  }
  const vm = app.mount(root)
  t.after(async () => {
    app.unmount(); await flush()
    delete globalThis.__labelMocks
    for (const [key, value] of savedGlobals) { if (value) Object.defineProperty(globalThis, key, value); else delete globalThis[key] }
  })
  const all = (item = root) => [item, ...item.children.flatMap((child) => all(child))]
  const text = (item) => String(item.text || '') + item.children.map(text).join('')
  const find = (predicate) => { const result = all().find(predicate); assert.ok(result, '所需控件应可见'); return result }
  const button = (name) => find((item) => item.type === 'el-button' && text(item).trim() === name)
  const click = async (name) => { const item = button(name); assert.ok(!item.props.disabled, `${name} 应可点击`); await item.props.onClick(); await flush() }
  const input = async (placeholder, value) => {
    const item = find((item) => item.type === 'el-input' && item.props.placeholder === placeholder)
    assert.ok(!item.props.disabled)
    item.props['onUpdate:modelValue'](value); item.props.onInput?.(value); await flush()
  }
  await flush()
  return { calls, root, vm, stream, all, text, find, button, click, input, canvas, memory }
}

test('初始化未完成时点击人工输入也立即展开表单，迟到恢复不会清空输入', async (t) => {
  const config = deferred()
  const fixture = await mount(t, { config: () => config.promise, active: async () => { throw new Error('不应恢复') } })
  await fixture.click('纯人工输入')
  assert.equal(fixture.vm.canProceed(), true)
  await fixture.input('输入或核对化学品名称', '人工名称')
  config.resolve({ enabled: true }); await flush()
  assert.equal(fixture.find((n) => n.props.placeholder === '输入或核对化学品名称').props.modelValue, '人工名称')
  assert.ok(fixture.calls.focus > 0)
})

test('取消请求失败也不阻塞人工输入，旧轮询结果不会恢复识别模式', async (t) => {
  const read = deferred()
  const fixture = await mount(t, { active: async () => ({ id: 42 }), read: () => read.promise, discard: async () => { throw new Error('offline') } })
  await fixture.click('纯人工输入')
  await fixture.input('输入或核对化学品名称', '人工保留')
  read.resolve({ id: 42, status: 'pending', parsed_result: { chinese_name: '旧结果' } }); await flush()
  assert.equal(fixture.find((n) => n.props.placeholder === '输入或核对化学品名称').props.modelValue, '人工保留')
  assert.equal(fixture.vm.canProceed(), true)
})

test('人工模式可以搜索并确认已有品种，不调用 OCR', async (t) => {
  const fixture = await mount(t, { config: async () => ({ enabled: false }), allowCreate: false })
  await fixture.click('纯人工输入')
  await fixture.input('输入或核对化学品名称', '测试试剂')
  await fixture.click('按名称查找已有品种')
  const select = fixture.find((n) => n.type === 'el-select')
  select.props['onUpdate:modelValue'](8); await flush()
  await fixture.click('确认信息')
  assert.equal(fixture.calls.picked.at(-1).id, 8)
  assert.equal(fixture.calls.submissions.length, 0)
  assert.equal(fixture.calls.creates.length, 0)
})

test('人工新建填写规格纯度，重复确认不会重复新建，编辑后须重新确认', async (t) => {
  const fixture = await mount(t)
  await fixture.click('纯人工输入')
  await fixture.input('输入或核对化学品名称', '人工新品种')
  const radio = fixture.find((n) => n.type === 'el-radio-group')
  radio.props['onUpdate:modelValue']('new'); await flush()
  fixture.find((n) => n.type === 'el-select').props['onUpdate:modelValue'](1)
  await fixture.input('选填，不确定可留空', '500g')
  await fixture.click('确认信息')
  assert.equal(fixture.calls.creates.length, 1)
  assert.equal(fixture.calls.creates[0].specification, '500g')
  assert.equal(fixture.calls.creates[0].unit, 'g')
  assert.equal(fixture.button('已确认').props.disabled, true)
  await fixture.button('已确认').props.onClick(); await flush()
  assert.equal(fixture.calls.creates.length, 1)
  await fixture.input('输入或核对化学品名称', '修改后的名称')
  assert.ok(fixture.calls.clear >= 2)
  assert.equal(fixture.button('确认信息').props.disabled, false)
})

test('摄像头拍照产生 JPEG 预览，再通过原识别队列提交；离开时释放摄像头', async (t) => {
  const fixture = await mount(t)
  await fixture.click('摄像头拍照')
  assert.equal(fixture.vm.canProceed(), false)
  assert.equal(fixture.calls.constraints[0].audio, false)
  assert.equal(fixture.calls.constraints[0].video.facingMode.ideal, 'environment')
  await fixture.click('拍摄照片')
  assert.equal(fixture.canvas.width, 1920)
  assert.equal(fixture.canvas.height, 1080)
  assert.equal(fixture.calls.stops, 1)
  assert.equal(fixture.calls.submissions.length, 0)
  await fixture.click('识别此图片')
  assert.equal(fixture.calls.submissions.length, 1)
  assert.equal(Buffer.from(fixture.calls.submissions[0].image_base64, 'base64').toString(), 'camera jpeg')
  assert.equal(fixture.calls.constraints.length, 1)
})

test('摄像头授权迟到时已切换人工输入，必须关闭返回的视频流', async (t) => {
  const permission = deferred()
  const fixture = await mount(t, { camera: () => permission.promise })
  const opening = fixture.button('摄像头拍照').props.onClick()
  await flush(); await fixture.click('纯人工输入')
  permission.resolve(fixture.stream); await opening; await flush()
  assert.equal(fixture.calls.stops, 1)
  assert.equal(fixture.vm.canProceed(), true)
})

test('摄像头拒绝授权后仍保留图片上传入口并可识别', async (t) => {
  const fixture = await mount(t, { camera: async () => { throw Object.assign(new Error(), { name: 'NotAllowedError' }) } })
  await fixture.click('摄像头拍照')
  assert.ok(fixture.all().some((n) => String(n.props.title).includes('摄像头权限未获允许')))
  const upload = fixture.find((n) => n.type === 'input' && n.props.type === 'file')
  await upload.props.onChange({ target: { files: [new Blob(['upload image'], { type: 'image/png' })], value: 'label.png' } }); await flush()
  await fixture.click('识别此图片')
  assert.equal(Buffer.from(fixture.calls.submissions[0].image_base64, 'base64').toString(), 'upload image')
})

test('重新识别使用新的请求编号；切换人工输入会关闭已打开的摄像头', async (t) => {
  const fixture = await mount(t)
  const upload = fixture.find((n) => n.type === 'input' && n.props.type === 'file')
  await upload.props.onChange({ target: { files: [new Blob(['label'], { type: 'image/png' })] } }); await flush()
  await fixture.click('识别此图片')
  await fixture.click('重新识别')
  assert.notEqual(fixture.calls.submissions[0].request_id, fixture.calls.submissions[1].request_id)
  await fixture.click('摄像头拍照'); await fixture.click('纯人工输入')
  assert.equal(fixture.calls.stops, 1)
})

test('画面未就绪时拒绝空白照片，HTTP 上传的 UUID 回退有效', async () => {
  await assert.rejects(captureFrame({ readyState: 0 }), /尚未就绪/)
  assert.match(cameraErrorMessage({ name: 'NotFoundError' }), /没有检测到摄像头/)
  const original = Object.getOwnPropertyDescriptor(globalThis, 'crypto')
  Object.defineProperty(globalThis, 'crypto', { value: { getRandomValues: webcrypto.getRandomValues.bind(webcrypto) }, configurable: true })
  try { assert.match(newRequestId(), /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/) }
  finally { if (original) Object.defineProperty(globalThis, 'crypto', original); else delete globalThis.crypto }
})

test('上传请求尚未返回也能立即人工输入，迟到的任务会被取消', async (t) => {
  const submission = deferred()
  const fixture = await mount(t, { submit: () => submission.promise })
  const upload = fixture.find((n) => n.type === 'input' && n.props.type === 'file')
  await upload.props.onChange({ target: { files: [new Blob(['label'], { type: 'image/png' })] } }); await flush()
  const starting = fixture.button('识别此图片').props.onClick()
  await flush(); await fixture.click('纯人工输入')
  await fixture.input('输入或核对化学品名称', '不得被覆盖')
  submission.resolve({ id: 88, status: 'queued' }); await starting; await flush()
  assert.ok(fixture.calls.discards.includes(88))
  assert.equal(fixture.memory.size, 0)
  assert.equal(fixture.find((n) => n.props.placeholder === '输入或核对化学品名称').props.modelValue, '不得被覆盖')
})

test('关闭摄像头按钮释放设备，重新打开后组件卸载也释放设备', async (t) => {
  const fixture = await mount(t)
  await fixture.click('摄像头拍照'); await fixture.click('关闭摄像头')
  assert.equal(fixture.calls.stops, 1)
  await fixture.click('摄像头拍照')
  // mount 的清理钩子先卸载组件；随后检查第二个流已停止。
  t.after(() => assert.equal(fixture.calls.stops, 2))
})
