import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import * as Vue from 'vue'
import { parse, compileScript } from '@vue/compiler-sfc'
import * as chemicalProperties from '../src/utils/chemicalProperties.js'
import * as chemicalIdentity from '../src/utils/chemicalIdentity.js'

// Run the real SFC setup with deterministic APIs, without camera or physical balance hardware.
const source = readFileSync(new URL('../src/components/LabelRecognition.vue', import.meta.url), 'utf8')
const { descriptor } = parse(source)
const script = compileScript(descriptor, { id: 'stock-test' }).content
function importsFrom(code) {
  return code.replace(/import\s+(\w+)\s+from\s*'([^']+)'/g,
    (_, binding, path) => `const ${binding} = deps[${JSON.stringify(path)}]`)
    .replace(/import\s*\{([^}]+)\}\s*from\s*'([^']+)'/g,
    (_, bindings, path) => `const {${bindings.replaceAll(' as ', ': ')}} = deps[${JSON.stringify(path)}]`)
}
const evaluate = new Function('deps', importsFrom(script).replace('export default', 'return'))
const tick = async () => { await Promise.resolve(); await Vue.nextTick(); await Promise.resolve() }

function inboundPage(query = {}, saved = null, getChemical = async id => ({ id, chinese_name: '试剂' })) {
  const inbound = parse(readFileSync(new URL('../src/views/inbound/index.vue', import.meta.url), 'utf8')).descriptor
  const code = importsFrom(compileScript(inbound, { id: 'inbound-test' }).content).replace('export default', 'return')
  const mounts = [], calls = [], stockCalls = []
  const component = new Function('deps', code)({
    vue: { ...Vue, onMounted: fn => mounts.push(fn), onUnmounted() {} },
    'vue-router': { useRoute: () => ({ query }), useRouter: () => ({}) },
    'element-plus': { ElMessage: { warning() {}, success() {} } },
    '@/components/StockIdentityGate.vue': {}, '@/components/LabelRecognition.vue': {},
    '@/components/BalanceReader.vue': {}, '@/components/BottleQrCapture.vue': {},
    '@/utils/labelCapture': { newRequestId: () => 'request-1' },
    '@/utils/stockDraft': { useStockDraft: options => {
      if (saved) options.restore(saved)
      return { cancel: options.reset, canceling: Vue.ref(false) }
    } },
    '@/api/chemical': {
      getChemical: id => { calls.push(id); return getChemical(id) },
      getChemicals: () => { calls.push('catalog'); return { items: [], total: 0 } }
    },
    '@/api/stock': { stockIn: async body => {
      stockCalls.push(body)
      return { record: { chemical_id: 7 }, chemical_stock: 125 }
    } },
    '@/utils/format': { formatWeight: value => value }
  })
  return { state: component.setup({}, { expose() {} }), calls, stockCalls,
    mount: async () => { for (const fn of mounts) await fn() } }
}

test('inbound uses a draft or loads only a preset chemical by ID', async () => {
  const blank = inboundPage()
  await blank.mount()
  assert.deepEqual(blank.calls, [])
  assert.equal(blank.state.selectedChemical.value, null)

  const preset = inboundPage({ chemical_id: '7' })
  await preset.mount()
  assert.deepEqual(preset.calls, [7])
  assert.equal(preset.state.selectedChemical.value.id, 7)

  const draft = { id: 'draft', new_chemical: { chinese_name: '新试剂' }, stock: 0 }
  const restored = inboundPage({ chemical_id: '7' }, {
    form: { chemical_id: 'draft', gross_weight: 125, bottle_no: 'B01' }, currentStep: 3, chemical: draft
  })
  await restored.mount()
  assert.deepEqual(restored.calls, [])
  assert.equal(restored.state.currentStep.value, 3)
  await restored.state.submitInbound()
  assert.deepEqual(restored.stockCalls[0].new_chemical, draft.new_chemical)
  restored.state.continueSame()
  assert.equal(restored.state.currentStep.value, 1)
  assert.equal(restored.state.selectedChemical.value.id, 7)
})

test('a pending preset lookup cannot overwrite a confirmed recognition result', async () => {
  let resolvePreset
  const page = inboundPage({ chemical_id: '7' }, null, () => new Promise(resolve => { resolvePreset = resolve }))
  const pending = page.mount()
  page.state.acceptRecognized({ id: 8, chinese_name: '另一试剂' })
  resolvePreset({ id: 7, chinese_name: '试剂' })
  await pending
  assert.deepEqual(page.calls, [7])
  assert.equal(page.state.form.chemical_id, 8)
  assert.equal(page.state.selectedChemical.value.id, 8)
})

function recognition(saved = null) {
  const storage = new Map(saved ? [['test_recognition', JSON.stringify(saved)]] : [])
  globalThis.sessionStorage = { getItem: (key) => storage.get(key) || null, setItem: (key, value) => storage.set(key, value), removeItem: (key) => storage.delete(key) }
  const mounts = [], unmounts = [], discarded = [], emitted = []
  let uploadResolve
  const chemical = { id: 3, chinese_name: '乙醇', stock: 100 }
  const chemicalApis = { getChemical: async () => chemical, getChemicals: async () => ({ items: [chemical] }) }
  const props = Vue.reactive({ allowCreate: true, initialChemical: null })
  const apis = {
    getOcrConfig: async () => ({ enabled: true }),
    matchHazardCatalog: async () => [],
    getOcr: async () => ({ id: 9, status: 'pending', parsed_result: { chinese_name: '乙醇' } }),
    getOcrByRequest: async () => null,
    submitOcr: () => new Promise((resolve) => { uploadResolve = resolve }),
    confirmOcr: async () => ({ id: 9, status: 'confirmed', confirmed_result: { chemical } }),
    discardOcr: async (id) => { discarded.push(id) }
  }
  const component = evaluate({
    '@/components/ChemicalPropertyFields.vue': {},
    '@/utils/chemicalProperties': chemicalProperties,
    '@/utils/chemicalIdentity': chemicalIdentity,
    vue: { ...Vue, onMounted: (fn) => mounts.push(fn), onUnmounted: (fn) => unmounts.push(fn) },
    'element-plus': { ElMessage: { success() {}, warning() {} } },
    '@/api/chemical': { getChemical: (...args) => chemicalApis.getChemical(...args), getChemicals: (...args) => chemicalApis.getChemicals(...args) },
    '@/api/category': { getCategories: async () => [{ id: 1, name: '试剂' }] },
    '@/api/hazardCategory': { getHazardCategories: async () => [{ id: 1, name: '易燃' }, { id: 2, name: '有毒' }] },
    '@/api/ocr': {
      ...apis,
      getOcr: (...args) => apis.getOcr(...args),
      confirmOcr: (...args) => apis.confirmOcr(...args),
      matchHazardCatalog: (...args) => apis.matchHazardCatalog(...args)
    },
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
  return { state, exposed, props, discarded, emitted, storage, apis, chemicalApis,
    mount: async () => { mounts.forEach((fn) => fn()); await tick(); await tick() },
    upload: (value) => uploadResolve(value), dispose: () => unmounts.forEach((fn) => fn()) }
}

test('inbound and outbound search the select by keyword and retain the picked variety after refresh', async () => {
  for (const allowCreate of [true, false]) {
    const f = recognition(); f.props.allowCreate = allowCreate; await f.mount()
    f.state.useManual(); await tick()
    const calls = [], result = { id: 8, chinese_name: '无水乙醇', cas_no: '64-17-5', specification: '500mL' }
    f.chemicalApis.getChemicals = async params => { calls.push(params); return { items: [result], total: 1 } }
    f.chemicalApis.getChemical = async id => { assert.equal(id, 8); return result }
    await f.state.searchCandidates('  乙醇  ')
    assert.deepEqual(calls[0], { page: 1, size: 100, keyword: '乙醇' })
    assert.equal(f.state.candidates.value[0].id, 8)
    f.state.chemicalId.value = 8
    await f.state.searchCandidates('') // Element select clears its query after a pick.
    assert.equal(f.state.chemicalId.value, 8)
    f.state.review.chinese_name = result.chinese_name
    f.state.nameChanged()
    assert.equal(f.state.chemicalId.value, 8)
    await f.state.confirmInformation()
    assert.equal(f.props.initialChemical.id, 8); assert.equal(f.exposed.canProceed(), true)
    f.dispose()
  }
})

test('opening an empty variety dropdown loads candidates using the recognized name', async () => {
  const f = recognition(); await f.mount()
  f.state.review.chinese_name = '乙醇'
  let query
  f.chemicalApis.getChemicals = async params => { query = params.keyword; return { items: [{ id: 3, chinese_name: '乙醇' }], total: 1 } }
  await f.state.openCandidates(true)
  assert.equal(query, '乙醇'); assert.equal(f.state.candidates.value.length, 1)
  f.dispose()
})

test('inbound, borrow and return reject mismatched names even when CAS is empty', async () => {
  for (const mode of ['inbound', 'borrow', 'return']) {
    const f = recognition(); f.props.allowCreate = mode === 'inbound'; f.props.draftMode = mode
    await f.mount(); f.state.useManual(); await tick()
    f.state.review.chinese_name = '酚酞'; f.state.chemicalId.value = 3
    await f.state.confirmInformation()
    assert.match(f.state.error.value, /名称与所选品种不一致/)
    assert.equal(f.state.manualConfirmed.value, false)
    assert.equal(f.props.initialChemical, null)
    assert.equal(f.exposed.canProceed(), false)
    f.state.review.chinese_name = '乙醇'
    await f.state.confirmInformation()
    assert.equal(f.props.initialChemical.id, 3)
    assert.equal(f.exposed.canProceed(), true)
    f.state.review.chinese_name = '酚酞'
    assert.equal(f.exposed.canProceed(), false)
    f.dispose()
  }
})

test('OCR matching validates the name and ignores hidden new-variety fields', async () => {
  const f = recognition(); await f.mount()
  const confirmations = []
  f.apis.confirmOcr = async (_, body) => {
    confirmations.push(body)
    return { status: 'confirmed', confirmed_result: { chemical: { id: 3, chinese_name: '乙醇' } } }
  }
  f.state.job.value = { id: 9, status: 'pending' }
  f.state.chemicalId.value = 3; f.state.review.chinese_name = '酚酞'
  await f.state.confirmInformation()
  assert.equal(confirmations.length, 0); assert.equal(f.exposed.canProceed(), false)
  f.state.matchMode.value = 'new'
  f.state.review.specification = '250mL'
  f.state.review.purity = '101%'
  f.state.matchMode.value = 'existing'
  f.state.review.chinese_name = '乙醇'
  await f.state.confirmInformation()
  assert.equal(confirmations.length, 1); assert.equal(f.exposed.canProceed(), true)
  assert.equal(confirmations[0].review.specification, null)
  assert.equal(confirmations[0].review.purity, null)
  assert.equal(f.state.review.specification, '250mL')
  assert.equal(f.state.review.purity, '101%')
  f.dispose()
})

test('local catalog preview follows the latest checked chemical name', async () => {
  const f = recognition()
  try {
    await f.mount()
    const pending = new Map()
    f.apis.matchHazardCatalog = (name) => new Promise(resolve => pending.set(name, resolve))
    f.state.job.value = { id: 9, status: 'pending', parsed_result: { chinese_name: '高锰酸钾' } }
    f.state.loadReview()
    await new Promise(resolve => setTimeout(resolve, 275))
    f.state.review.chinese_name = '硝酸钾'
    f.state.nameChanged()
    assert.equal(f.state.catalogMatches.value, null)
    await new Promise(resolve => setTimeout(resolve, 275))
    pending.get('硝酸钾')(['易制爆'])
    pending.get('高锰酸钾')(['易制爆', '易制毒'])
    await tick()
    assert.deepEqual(f.state.catalogMatches.value, ['易制爆'])
  } finally { f.dispose() }
})

test('manual sulfuric acid lookup exposes endpoint errors and can retry with CAS blank', async () => {
  const f = recognition()
  try {
    await f.mount()
    f.state.useManual()
    f.state.review.chinese_name = '硫酸'
    f.state.nameChanged()
    assert.equal(f.state.catalogName.value, '硫酸')
    assert.equal(f.state.catalogMatches.value, null)
    assert.equal(f.state.review.cas_no, '')
    f.apis.matchHazardCatalog = async () => {
      throw { response: { status: 422, data: { detail: [{ loc: ['path', 'record_id'] }] } } }
    }
    await f.state.lookupCatalog()
    assert.match(f.state.catalogError.value, /后端已更新/)
    assert.equal(f.state.catalogMatches.value, null)
    f.apis.matchHazardCatalog = async (name) => {
      assert.equal(name, '硫酸')
      return ['易制毒']
    }
    await f.state.lookupCatalog()
    assert.equal(f.state.catalogError.value, '')
    assert.deepEqual(f.state.catalogMatches.value, ['易制毒'])
  } finally { f.dispose() }
})

test('name matching accepts complete English names but rejects partial names and matching CAS alone', () => {
  const chemical = { chinese_name: '无水乙醇', english_name: 'Ethanol, absolute', cas_no: '64-17-5' }
  assert.equal(chemicalIdentity.chemicalReviewError({ chinese_name: '  ETHANOL, ABSOLUTE  ' }, chemical), '')
  for (const chinese_name of ['乙醇', '酚酞', '']) {
    assert.ok(chemicalIdentity.chemicalReviewError({ chinese_name, cas_no: '64-17-5' }, chemical))
  }
})

test('refresh invalidates an old confirmed draft whose name mismatches its selected chemical', async () => {
  const f = recognition({ manualMode: true, manualConfirmed: true, review: { chinese_name: '酚酞' }, matchMode: 'existing', chemicalId: 3 })
  f.props.initialChemical = { id: 3, chinese_name: '乙醇' }
  await f.mount()
  assert.equal(f.exposed.canProceed(), false)
  assert.equal(f.state.manualConfirmed.value, false)
  assert.equal(f.props.initialChemical, null)
  assert.match(f.state.error.value, /名称与所选品种不一致/)
  f.dispose()
})

test('latest search wins, and empty/error results are visible without stale candidates', async () => {
  const f = recognition(); await f.mount()
  const pending = new Map()
  f.chemicalApis.getChemicals = params => new Promise(resolve => pending.set(params.keyword, resolve))
  const old = f.state.searchCandidates('乙'), latest = f.state.searchCandidates('乙醇')
  pending.get('乙醇')({ items: [{ id: 3, chinese_name: '乙醇' }], total: 1 }); await latest
  pending.get('乙')({ items: [{ id: 9, chinese_name: '乙酸' }], total: 1 }); await old
  assert.equal(f.state.candidates.value[0].id, 3)
  f.chemicalApis.getChemicals = async () => ({ items: [], total: 0 })
  await f.state.searchCandidates('不存在')
  assert.equal(f.state.candidates.value.length, 0); assert.equal(f.state.candidateLoading.value, false)
  f.chemicalApis.getChemicals = async () => { throw { response: { data: { detail: '查询暂时失败' } } } }
  await f.state.searchCandidates('乙醇')
  assert.equal(f.state.candidateError.value, '查询暂时失败'); assert.equal(f.state.candidates.value.length, 0)
  f.dispose()
})

test('refresh restores confirmed manual variety, image, and review without resubmitting OCR', async () => {
  const fixture = recognition({ manualMode: true, manualConfirmed: true, review: { chinese_name: '乙醇' },
    matchMode: 'existing', chemicalId: 3, hasImage: true, requestId: 'original' })
  fixture.props.initialChemical = { id: 3, chinese_name: '乙醇' }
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
  fixture.state.hazardCategoryIds.value = [1, 2]
  await fixture.state.confirmInformation()
  assert.equal(fixture.props.initialChemical.id, 'draft')
  assert.equal(fixture.props.initialChemical.new_chemical.chinese_name, '新试剂')
  assert.deepEqual(fixture.props.initialChemical.new_chemical.hazard_category_ids, [1, 2])
  assert.equal(fixture.exposed.canProceed(), true)
  await fixture.exposed.cancel()
  assert.equal(fixture.state.imageData.value, '')
  assert.equal(fixture.state.manualConfirmed.value, false)
  fixture.dispose()
})

test('confirming a new variety draft releases its uploaded label photo', async () => {
  const fixture = recognition()
  await fixture.mount()
  fixture.state.job.value = { id: 9, status: 'pending' }
  fixture.state.imageData.value = 'ABC'
  fixture.state.matchMode.value = 'new'
  fixture.state.review.chinese_name = '新试剂'
  fixture.state.categoryId.value = 1
  await fixture.state.confirmInformation()
  assert.deepEqual(fixture.discarded, [9])
  assert.equal(fixture.state.imageData.value, '')
  assert.equal(fixture.props.initialChemical.id, 'draft')
  assert.equal(fixture.exposed.canProceed(), true)
  fixture.dispose()
})

test('an expired OCR draft clears its local photo and lets the user take a new one', async () => {
  const fixture = recognition({ job: { id: 9, status: 'pending' }, hasImage: true, requestId: 'old-request' })
  fixture.apis.getOcr = async () => ({ id: 9, status: 'discarded', error_msg: '标签图片已过期' })
  await fixture.mount()
  assert.equal(fixture.state.job.value.status, 'discarded')
  assert.equal(fixture.state.imageData.value, '')
  assert.equal(fixture.state.showReview.value, false)
  fixture.dispose()
})

test('new variety rejects invalid property values and retains the composed values in the stock draft', async () => {
  const fixture = recognition(); await fixture.mount(); fixture.state.useManual(); await tick()
  fixture.state.matchMode.value = 'new'; fixture.state.review.chinese_name = '新试剂'; fixture.state.categoryId.value = 1
  fixture.state.review.specification = '500mL'; fixture.state.review.purity = '%'
  await fixture.state.confirmInformation()
  assert.equal(fixture.props.initialChemical, null)
  fixture.state.review.purity = '100.1%'
  await fixture.state.confirmInformation()
  assert.equal(fixture.props.initialChemical, null)
  fixture.state.review.purity = '0.1mol/L'
  await fixture.state.confirmInformation()
  assert.equal(fixture.props.initialChemical.new_chemical.specification, '500mL')
  assert.equal(fixture.props.initialChemical.new_chemical.purity, '0.1mol/L')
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
