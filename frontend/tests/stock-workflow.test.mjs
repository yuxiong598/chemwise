import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import * as Vue from 'vue'
import { parse, compileScript } from '@vue/compiler-sfc'

// Run the real SFC setup with deterministic APIs, without camera or physical balance hardware.
const source = readFileSync(new URL('../src/components/LabelRecognition.vue', import.meta.url), 'utf8')
const { descriptor } = parse(source)
const script = compileScript(descriptor, { id: 'stock-test' }).content
function importsFrom(code) {
  return code.replace(/import\s*\{([^}]+)\}\s*from\s*'([^']+)'/g,
    (_, bindings, path) => `const {${bindings}} = deps[${JSON.stringify(path)}]`)
}
const evaluate = new Function('deps', importsFrom(script).replace('export default', 'return'))
const tick = async () => { await Promise.resolve(); await Vue.nextTick(); await Promise.resolve() }

function recognition(saved = null) {
  const storage = new Map(saved ? [['test_recognition', JSON.stringify(saved)]] : [])
  globalThis.sessionStorage = { getItem: (key) => storage.get(key) || null, setItem: (key, value) => storage.set(key, value), removeItem: (key) => storage.delete(key) }
  const mounts = [], unmounts = [], discarded = [], emitted = []
  let uploadResolve
  const chemical = { id: 3, chinese_name: '乙醇', stock: 100 }
  const props = Vue.reactive({ allowCreate: true, initialChemical: null })
  const apis = {
    getOcrConfig: async () => ({ enabled: true }),
    getOcr: async () => ({ id: 9, status: 'pending', parsed_result: { chinese_name: '乙醇' } }),
    getOcrByRequest: async () => null,
    submitOcr: () => new Promise((resolve) => { uploadResolve = resolve }),
    confirmOcr: async () => ({ id: 9, status: 'confirmed', confirmed_result: { chemical } }),
    discardOcr: async (id) => { discarded.push(id) }
  }
  const component = evaluate({
    vue: { ...Vue, onMounted: (fn) => mounts.push(fn), onUnmounted: (fn) => unmounts.push(fn) },
    'element-plus': { ElMessage: { success() {}, warning() {} } },
    '@/api/chemical': { getChemical: async () => chemical, getChemicals: async () => ({ items: [chemical] }) },
    '@/api/category': { getCategories: async () => [{ id: 1, name: '试剂' }] },
    '@/api/ocr': apis,
    '@/utils/stockDraft': {
      draftKey: () => 'test', readDraft: (key) => JSON.parse(storage.get(key) || 'null'),
      loadDraftImage: async () => 'data:image/png;base64,ABC', saveDraftImage: async () => {}, deleteDraftImage: async () => {}
    },
    '@/utils/labelCapture': { cameraErrorMessage: () => '', captureFrame() {}, newRequestId: () => 'request-1', stopStream() {} }
  })
  let exposed
  const state = component.setup(props, { expose: (value) => { exposed = value }, emit: (event, value) => {
    emitted.push([event, value]); props.initialChemical = event === 'picked' ? value : null
  } })
  return { state, exposed, props, discarded, emitted, storage, apis,
    mount: async () => { mounts.forEach((fn) => fn()); await tick(); await tick() },
    upload: (value) => uploadResolve(value), dispose: () => unmounts.forEach((fn) => fn()) }
}

test('refresh restores confirmed manual variety, image, and review without resubmitting OCR', async () => {
  const fixture = recognition({ manualMode: true, manualConfirmed: true, review: { chinese_name: '乙醇' },
    matchMode: 'existing', chemicalId: 3, hasImage: true, requestId: 'original' })
  fixture.props.initialChemical = { id: 3 }
  await fixture.mount()
  assert.equal(fixture.state.manualConfirmed.value, true)
  assert.equal(fixture.state.review.chinese_name, '乙醇')
  assert.equal(fixture.state.imageData.value, 'ABC')
  assert.equal(fixture.exposed.canProceed(), true)
  fixture.dispose()
})

test('new variety confirmation stays a local draft until final stock submission', async () => {
  const fixture = recognition()
  await fixture.mount()
  fixture.state.useManual()
  await tick()
  fixture.state.matchMode.value = 'new'
  fixture.state.review.chinese_name = '新试剂'
  fixture.state.categoryId.value = 1
  await fixture.state.confirmInformation()
  assert.equal(fixture.props.initialChemical.id, 'draft')
  assert.equal(fixture.props.initialChemical.new_chemical.chinese_name, '新试剂')
  assert.equal(fixture.exposed.canProceed(), true)
  await fixture.exposed.cancel()
  assert.equal(fixture.state.imageData.value, '')
  assert.equal(fixture.state.manualConfirmed.value, false)
  fixture.dispose()
})

test('cancel waits for upload and discards it; late result cannot repopulate the form', async () => {
  const fixture = recognition()
  await fixture.mount()
  fixture.state.imageData.value = 'ABC'
  const upload = fixture.state.startRecognition()
  const cancel = fixture.exposed.cancel()
  fixture.upload({ id: 9, status: 'queued' })
  await Promise.all([upload, cancel])
  assert.ok(fixture.discarded.includes(9))
  assert.equal(fixture.state.job.value, null)
  assert.equal(fixture.state.imageData.value, '')
  fixture.dispose()
})

test('cancel after confirmed OCR does not try to discard the older queued upload response', async () => {
  const fixture = recognition()
  await fixture.mount()
  fixture.state.imageData.value = 'ABC'
  const upload = fixture.state.startRecognition()
  fixture.upload({ id: 9, status: 'queued' })
  await upload
  await tick()
  fixture.state.job.value = { id: 9, status: 'confirmed' }
  await fixture.exposed.cancel()
  assert.deepEqual(fixture.discarded, [])
  assert.equal(fixture.state.job.value, null)
  fixture.dispose()
})

test('draft restores the current step; rejected navigation keeps it; confirmed navigation clears it', async () => {
  const storage = new Map()
  globalThis.sessionStorage = { getItem: (key) => storage.get(key) || null, setItem: (key, value) => storage.set(key, value), removeItem: (key) => storage.delete(key) }
  const helperSource = readFileSync(new URL('../src/utils/stockDraft.js', import.meta.url), 'utf8')
  let guard, rejectNavigation = true, canceled = 0
  const create = new Function('deps', importsFrom(helperSource).replaceAll('export ', '') + '\nreturn useStockDraft')
  const useDraft = create({
    vue: Vue,
    'vue-router': { onBeforeRouteLeave: (fn) => { guard = fn } },
    'element-plus': { ElMessage: { warning() {}, error() {} }, ElMessageBox: {
      confirm: async () => { if (rejectNavigation) throw new Error('stay') }
    } },
    '@/store/user': { useUserStore: () => ({ userInfo: { id: 1 } }) },
    '@/api/ocr': { discardOcr() {}, getOcrByRequest() {} }
  })
  let state = Vue.reactive({ form: { chemical_id: 3, gross_weight: 50 }, currentStep: 2 })
  const options = () => ({ mode: 'inbound', snapshot: () => ({ form: { ...state.form }, currentStep: state.currentStep }),
    restore: (saved) => { Object.assign(state.form, saved.form); state.currentStep = saved.currentStep },
    reset: () => { state.form.chemical_id = null; state.form.gross_weight = 0; state.currentStep = 0 },
    labelRef: Vue.ref({ cancel: async () => { canceled++ }, hasWork: () => true, isConfirming: () => false }),
    submitting: Vue.ref(false), finished: () => false
  })
  const scope = Vue.effectScope()
  scope.run(() => useDraft(options()))
  state.form.gross_weight = 75
  scope.stop() // Browser refresh destroys the current component, not its draft.
  state = Vue.reactive({ form: { chemical_id: null, gross_weight: 0 }, currentStep: 0 })
  const restored = Vue.effectScope()
  restored.run(() => useDraft(options()))
  assert.equal(state.form.gross_weight, 75)
  assert.equal(state.currentStep, 2)
  assert.equal(await guard({ name: 'Outbound' }), false)
  assert.equal(state.currentStep, 2)
  assert.equal(canceled, 0)
  rejectNavigation = false
  assert.equal(await guard({ name: 'Outbound' }), true)
  assert.equal(canceled, 1)
  assert.equal(state.currentStep, 0)
  assert.equal(storage.has('stock_draft_1_inbound'), false)
  restored.stop()

  // Empty pages must switch freely, including an initialized but empty recognition draft.
  rejectNavigation = true
  for (const mode of ['inbound', 'outbound']) {
    state = Vue.reactive({ form: { chemical_id: null, gross_weight: 0 }, currentStep: 0 })
    storage.set(`stock_draft_1_${mode}_recognition`, JSON.stringify({ job: null, hasImage: false, manualMode: false }))
    const emptyScope = Vue.effectScope()
    emptyScope.run(() => useDraft({ ...options(), mode,
      labelRef: Vue.ref({ cancel: async () => {}, hasWork: () => false, isConfirming: () => false })
    }))
    assert.equal(await guard({ name: mode === 'inbound' ? 'Outbound' : 'Inbound' }), true)
    emptyScope.stop()
  }
})
