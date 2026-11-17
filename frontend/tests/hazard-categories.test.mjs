import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import * as Vue from 'vue'
import { parse, compileScript, compileTemplate } from '@vue/compiler-sfc'

function view(path, deps, props = {}) {
  const { descriptor } = parse(readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8'))
  const script = compileScript(descriptor, { id: 'hazard-test' })
  const template = compileTemplate({ source: descriptor.template.content, filename: path, id: 'hazard-test', compilerOptions: { bindingMetadata: script.bindings } })
  assert.deepEqual(template.errors, [])
  const code = script.content.replace(/import\s+(\w+)\s+from\s*'([^']+)'/g, (_, name, source) => `const ${name} = deps[${JSON.stringify(source)}]`)
    .replace(/import\s*\{([^}]+)\}\s*from\s*'([^']+)'/g, (_, names, source) => `const {${names.replaceAll(' as ', ': ')}} = deps[${JSON.stringify(source)}]`)
    .replace('export default', 'return')
  const mounted = []
  const component = new Function('deps', code)({
    vue: { ...Vue, onMounted: fn => mounted.push(fn) },
    'element-plus': { ElMessage: { success() {} }, ElMessageBox: { confirm: async () => {} } },
    '@element-plus/icons-vue': {}, '@/utils/format': { formatDateTime() {}, formatWeight() {} }, ...deps
  })
  return { state: component.setup(props, { expose() {}, emit() {} }), mount: async () => { for (const fn of mounted) await fn(); await Vue.nextTick() } }
}

test('the same category page saves to the correct dictionary after switching menu sections', async () => {
  const calls = [], props = Vue.reactive({ kind: 'hazard' })
  const api = name => ({ list: async () => [{ id: 1, name }], create: async data => calls.push([name, data]), update() {}, remove() {} })
  const hazards = api('hazard'), kinds = api('kind')
  const f = view('views/category/index.vue', {
    '@/api/category': { getCategories: kinds.list, createCategory: kinds.create, updateCategory: kinds.update, deleteCategory: kinds.remove },
    '@/api/hazardCategory': { getHazardCategories: hazards.list, createHazardCategory: hazards.create, updateHazardCategory: hazards.update, deleteHazardCategory: hazards.remove }
  }, props)
  f.state.formRef.value = { validate: async () => true, clearValidate() {} }
  await f.mount()
  f.state.openCreate(); f.state.form.name = '易燃'; await f.state.handleSubmit()
  assert.equal(calls[0][0], 'hazard')
  assert.deepEqual(calls[0][1], { name: '易燃' })
  props.kind = 'kind'; await Vue.nextTick(); await Promise.resolve()
  f.state.openCreate(); f.state.form.name = '无机酸'; await f.state.handleSubmit()
  assert.equal(calls[1][0], 'kind')
  assert.equal(f.state.categoryTitle.value, '化学品种类分类')
})

function sortableCategory(kind = 'hazard') {
  const props = Vue.reactive({ kind }), calls = []
  let rows = [{ id: 1, name: '甲' }, { id: 2, name: '乙' }, { id: 3, name: '丙' }]
  let reorder = async data => data.ordered_ids.map(id => rows.find(row => row.id === id))
  const list = async () => [...rows]
  const f = view('views/category/index.vue', {
    '@/components/DragOrderHandle.vue': {},
    '@/api/category': { getCategories: list, reorderCategories: data => { calls.push(['kind', data]); return reorder(data) } },
    '@/api/hazardCategory': { getHazardCategories: list, reorderHazardCategories: data => { calls.push(['hazard', data]); return reorder(data) } }
  }, props)
  return { ...f, props, calls, setReorder: fn => { reorder = fn }, setRows: value => { rows = value } }
}

test('dragging persists the full order for both dictionaries; keyboard uses the same save path', async () => {
  for (const kind of ['kind', 'hazard']) {
    const f = sortableCategory(kind); await f.mount()
    const dataTransfer = { setData() {} }
    f.state.startDrag({ dataTransfer, preventDefault() {} }, 1)
    const target = { closest: () => ({ querySelector: () => ({ dataset: { rowId: '3' } }) }) }
    await f.state.dropRow({ target, preventDefault() {} })
    assert.deepEqual(f.calls[0], [kind, { ordered_ids: [2, 3, 1], previous_ids: [1, 2, 3] }])
    assert.deepEqual(f.state.list.value.map(row => row.id), [2, 3, 1])
    await f.state.moveRow(1, -1)
    assert.deepEqual(f.state.list.value.map(row => row.id), [2, 1, 3])
    assert.equal(f.state.savingOrder.value, false)
  }
})

test('failed saves restore the server order and moving to the same row makes no request', async () => {
  const f = sortableCategory(); await f.mount()
  await f.state.saveOrder(1, 1); assert.equal(f.calls.length, 0)
  f.setReorder(async () => { throw Error('conflict') })
  await f.state.saveOrder(1, 3)
  assert.deepEqual(f.state.list.value.map(row => row.id), [1, 2, 3])
  assert.equal(f.state.savingOrder.value, false)
})

test('an in-flight order save never overwrites a different dictionary after navigation', async () => {
  const f = sortableCategory(); await f.mount()
  let finish
  f.setReorder(() => new Promise(resolve => { finish = resolve }))
  const pending = f.state.saveOrder(1, 3)
  await f.state.saveOrder(2, 3); assert.equal(f.calls.length, 1)
  f.setRows([{ id: 10, name: '种类' }]); f.props.kind = 'kind'
  await Vue.nextTick(); await Promise.resolve()
  finish([{ id: 2 }, { id: 3 }, { id: 1 }]); await pending
  assert.deepEqual(f.state.list.value.map(row => row.id), [10])
})

test('editing a chemical preserves, replaces and clears multiple hazard IDs in the saved payload', async () => {
  const calls = [], props = Vue.reactive({ modelValue: false, chemical: { id: 7, chinese_name: '试剂', category_id: 1, hazard_category_ids: [1, 2], min_stock: 0 }, categories: [] })
  const f = view('views/chemical/ChemicalForm.vue', {
    '@/api/chemical': { createChemical() {}, updateChemical: async (id, payload) => calls.push([id, payload]) },
    '@/api/hazardCategory': { getHazardCategories: async () => [{ id: 1, name: '易燃' }, { id: 2, name: '有毒' }] },
    '@/components/ChemicalPropertyFields.vue': {}, '@/utils/chemicalProperties': { propertyError: () => '' }
  }, props)
  f.state.formRef.value = { validate: async () => true, clearValidate() {} }
  await f.mount(); props.modelValue = true; await Vue.nextTick()
  assert.deepEqual(f.state.form.hazard_category_ids, [1, 2])
  await f.state.handleSubmit(); assert.deepEqual(calls[0][1].hazard_category_ids, [1, 2])
  f.state.form.hazard_category_ids = []; await f.state.handleSubmit()
  assert.deepEqual(calls[1][1].hazard_category_ids, [])
  assert.deepEqual(props.chemical.hazard_category_ids, [1, 2])
})

test('ledger sends multiple selected hazard IDs and reset clears the filter', async () => {
  const calls = []
  const f = view('views/ledger/index.vue', {
    'vue-router': { useRouter: () => ({}) },
    '@/api/chemical': { getChemicals: async params => { calls.push(params); return { items: [], total: 0 } }, getStockCheck() {}, recalcStock() {} },
    '@/api/category': { getCategories: async () => [] },
    '@/api/hazardCategory': { getHazardCategories: async () => [] },
    '@/api/bottle': { getChemicalBottles() {} }, '@/store/user': { useUserStore: () => ({ isAdmin: false }) }
  })
  f.state.query.hazard_category_ids = [1, 2]
  await f.state.fetchList(); assert.deepEqual(calls[0].hazard_category_ids, [1, 2])
  f.state.handleReset(); await Promise.resolve()
  assert.deepEqual(f.state.query.hazard_category_ids, [])
  assert.equal('hazard_category_ids' in calls[1], false)
})
