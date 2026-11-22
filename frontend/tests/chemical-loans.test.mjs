import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import * as Vue from 'vue'
import { parse, compileScript, compileTemplate } from '@vue/compiler-sfc'

function loadComponent(name, deps, props = {}) {
  const { descriptor } = parse(readFileSync(new URL(`../src/components/${name}.vue`, import.meta.url), 'utf8'))
  const script = compileScript(descriptor, { id: 'loan-test' })
  const template = compileTemplate({ source: descriptor.template.content, filename: `${name}.vue`, id: 'loan-test', compilerOptions: { bindingMetadata: script.bindings } })
  assert.deepEqual(template.errors, [])
  const code = script.content
    .replace(/import\s+(\w+)\s+from\s*'([^']+)'/g, (_, binding, path) => `const ${binding} = deps[${JSON.stringify(path)}]`)
    .replace(/import\s*\{([^}]+)\}\s*from\s*'([^']+)'/g, (_, bindings, path) => `const {${bindings.replaceAll(' as ', ': ')}} = deps[${JSON.stringify(path)}]`)
    .replace('export default', 'return')
  const mounted = [], unmounted = []
  const component = new Function('deps', code)({
    vue: { ...Vue, onMounted: fn => mounted.push(fn), onUnmounted: fn => unmounted.push(fn) }, ...deps
  })
  const state = component.setup(props, { expose() {} })
  return { state, dispose: () => unmounted.forEach(fn => fn()), mount: async () => { for (const fn of mounted) await fn() } }
}

function workflow(mode, saved = null, userInfo = null) {
  const chemical = { id: 1, chinese_name: '试剂' }
  const bottle = { id: 10, bottle_no: 'B10', chemical_id: 1, tare_weight: 100, current_weight: 600, status: 'in_stock' }
  const loan = { id: 20, chemical_id: 1, bottle_id: 10, bottle_no: 'B10', borrower_name: '学生甲', weight_before: 600, tare_weight: 100 }
  const calls = [], warnings = []
  let draftOptions, serial = 0, onBorrow = async body => ({ ...loan, weight_before: body.weight_before, status: 'borrowed' })
  const route = { query: {} }
  const f = loadComponent('ChemicalLoanWorkflow', {
    'vue-router': { useRoute: () => route, useRouter: () => ({ push: async () => {}, replace: async () => {} }) },
    'element-plus': { ElMessage: { warning: msg => warnings.push(msg), success() {} } },
    '@/components/StockIdentityGate.vue': {}, '@/components/LabelRecognition.vue': {}, '@/components/BalanceReader.vue': {},
    '@/utils/stockDraft': { useStockDraft: options => {
      draftOptions = options
      if (saved) options.restore(saved)
      return { cancel: async () => options.reset(), canceling: Vue.ref(false) }
    } },
    '@/utils/labelCapture': { newRequestId: () => `request-${++serial}` },
    '@/api/chemical': { getChemical: async () => chemical },
    '@/api/bottle': { getBottle: async () => bottle, getChemicalBottles: async () => [bottle] },
    '@/api/stock': {
      getChemicalLoans: async () => ({ items: [loan], total: 1 }),
      borrowChemical: async body => { calls.push(['borrow', body]); return onBorrow(body) },
      returnChemical: async body => { calls.push(['return', body]); return { ...loan, quantity: 600 - body.weight_after, status: 'returned', is_empty: body.is_empty } }
    },
    '@/store/user': { useUserStore: () => ({ userInfo, isStudent: userInfo?.role === 'student', logout() {} }) },
    '@/utils/format': { formatDateTime: value => value, formatWeight: value => value }
  }, { mode })
  return { ...f, calls, warnings, chemical, bottle, loan, route, options: () => draftOptions, borrowApi: fn => { onBorrow = fn } }
}

test('borrow finishes after the first weighing; return later resumes from the server loan', async () => {
  const borrow = workflow('borrow')
  borrow.state.acceptChemical(borrow.chemical)
  await borrow.state.nextStep(); assert.equal(borrow.state.currentStep.value, 1)
  await borrow.state.nextStep(); assert.equal(borrow.state.currentStep.value, 2)
  borrow.state.form.weight = 600
  await borrow.state.submit()
  assert.equal(borrow.state.currentStep.value, 3)
  assert.equal(borrow.options().finished(), true)
  assert.equal(borrow.calls[0][0], 'borrow')
  assert.equal('weight_after' in borrow.calls[0][1], false)
  await borrow.state.cancelOperation()
  assert.equal(borrow.state.currentStep.value, 0)
  assert.equal(borrow.calls.length, 1) // Reset never cancels a submitted server loan.
  borrow.dispose()

  const returned = workflow('return')
  returned.state.acceptChemical(returned.chemical)
  await returned.state.nextStep(); await returned.state.nextStep()
  returned.state.form.weight = 580
  assert.equal(returned.state.usage.value, 20)
  await returned.state.submit()
  assert.equal(returned.state.currentStep.value, 3)
  assert.deepEqual(returned.calls[0], ['return', { loan_id: 20, weight_after: 580, is_empty: false, note: null }])
  returned.dispose()
})

test('invalid weights and stale scale readings do not submit; unchanged and empty bottles can return', async () => {
  const f = workflow('return'); f.state.acceptChemical(f.chemical)
  await f.state.nextStep(); await f.state.nextStep()
  for (const value of [null, 601, 99]) { f.state.form.weight = value; await f.state.submit() }
  assert.equal(f.calls.length, 0)
  f.state.form.weight = 600; f.state.balanceRef.value = { canProceed: () => false }
  await f.state.submit(); assert.equal(f.calls.length, 0)
  f.state.balanceRef.value = { canProceed: () => true }
  await f.state.submit(); assert.equal(f.calls[0][1].weight_after, 600)
  f.state.selectBottle(f.loan); f.state.form.weight = 100; f.state.form.is_empty = true
  await f.state.submit(); assert.equal(f.calls[1][1].is_empty, true)
  f.dispose()
})

test('retry preserves request identity, double click submits once, and refresh restores the draft', async () => {
  const f = workflow('borrow'); f.state.acceptChemical(f.chemical)
  await f.state.nextStep(); await f.state.nextStep(); f.state.form.weight = 600
  f.borrowApi(async () => { throw Error('response lost') })
  await f.state.submit()
  assert.equal(f.state.currentStep.value, 2)
  const saved = f.options().snapshot()
  const restored = workflow('borrow', saved)
  assert.equal(restored.state.restoredDraft.value, true)
  assert.equal(restored.state.form.request_id, f.calls[0][1].request_id)
  let finish
  restored.borrowApi(() => new Promise(resolve => { finish = resolve }))
  const pending = restored.state.submit(); await restored.state.submit()
  assert.equal(restored.calls.length, 1)
  finish({ ...restored.loan, status: 'borrowed' }); await pending
  assert.equal(restored.state.currentStep.value, 3)
  f.dispose(); restored.dispose()
})

test('scanning a different bottle clears the previous selection and weight', async () => {
  const f = workflow('return'); f.state.acceptChemical(f.chemical); await f.state.nextStep()
  f.state.form.weight = 580; f.state.form.bottle_no = 'another'; f.state.scanChanged()
  assert.equal(f.state.selectedBottle.value, null); assert.equal(f.state.selectedLoan.value, null)
  await f.state.locateBottle(); await f.state.nextStep()
  assert.equal(f.state.currentStep.value, 1)
  f.dispose()
})

test('decoded school QR selects the exact bottle in both loan workflows', async () => {
  const bottleNo = '0123456789abcdef01234567'
  for (const mode of ['borrow', 'return']) {
    const f = workflow(mode)
    try {
      f.bottle.bottle_no = bottleNo
      f.loan.bottle_no = bottleNo
      f.state.acceptChemical(f.chemical)
      await f.state.nextStep()
      await f.state.selectScannedBottle(bottleNo)
      assert.equal(f.state.form.bottle_no, bottleNo)
      assert.equal(f.state.selectedBottle.value.id, f.bottle.id)
      if (mode === 'return') assert.equal(f.state.selectedLoan.value.id, f.loan.id)
    } finally { f.dispose() }
  }
})

test('a student cannot restore another student’s return draft or result', () => {
  const draft = { form: { chemical_id: 1 }, currentStep: 2, selectedLoan: { id: 20, borrower_id: 2 } }
  const completed = { form: { chemical_id: 1 }, currentStep: 3, result: { id: 20, borrower_id: 2 } }
  for (const saved of [draft, completed]) {
    const otherStudent = workflow('return', saved, { id: 1, role: 'student' })
    const borrower = workflow('return', saved, { id: 2, role: 'student' })
    const teacher = workflow('return', saved, { id: 3, role: 'teacher' })
    try {
      assert.equal(otherStudent.state.currentStep.value, 0)
      assert.equal(otherStudent.state.selectedLoan.value, null)
      assert.equal(otherStudent.state.result.value, null)
      assert.equal(borrower.state.currentStep.value, saved.currentStep)
      assert.equal(teacher.state.currentStep.value, saved.currentStep)
    } finally {
      otherStudent.dispose()
      borrower.dispose()
      teacher.dispose()
    }
  }
})

test('dashboard previews five loans, expands with pagination, and resets to the first page on collapse', async () => {
  const calls = [], navigations = []
  const loans = Array.from({ length: 22 }, (_, index) => ({
    id: index + 1, chemical_id: 3, bottle_no: `B${index + 1}`
  }))
  const f = loadComponent('PendingChemicalLoans', {
    'vue-router': { useRouter: () => ({ push: target => navigations.push(target) }) },
    '@/api/stock': { getChemicalLoans: async (params) => {
      calls.push(params)
      const start = (params.page - 1) * params.size
      return { items: loans.slice(start, start + params.size), total: loans.length }
    } },
    '@/store/user': { useUserStore: () => ({ isStudent: true }) },
    '@/utils/format': { formatDateTime: value => value }
  })
  try {
    await f.state.refresh()
    assert.equal(f.state.total.value, 22)
    assert.deepEqual(f.state.items.value, loans.slice(0, 5))
    await f.state.toggleExpanded()
    assert.deepEqual(f.state.items.value, loans.slice(0, 20))

    f.state.page.value = 2
    await f.state.refresh()
    f.state.goReturn(f.state.items.value[0])
    assert.deepEqual(navigations, [{ path: '/return', query: { chemical_id: 3, bottle_no: 'B21', loan_id: 21 } }])

    await f.state.toggleExpanded()
    assert.deepEqual(f.state.items.value, loans.slice(0, 5))
    assert.deepEqual(calls, [
      { active_only: true, page: 1, size: 5 },
      { active_only: true, page: 1, size: 20 },
      { active_only: true, page: 2, size: 20 },
      { active_only: true, page: 1, size: 5 }
    ])
  } finally { f.dispose() }
})

test('dashboard removes returned loans on refresh and ignores older responses', async () => {
  let response = { items: [{ id: 1 }], total: 1 }, api = async () => response
  const f = loadComponent('PendingChemicalLoans', {
    'vue-router': { useRouter: () => ({ push() {} }) },
    '@/api/stock': { getChemicalLoans: (...args) => api(...args) },
    '@/store/user': { useUserStore: () => ({ isStudent: true }) },
    '@/utils/format': { formatDateTime: value => value }
  })
  try {
    await f.state.refresh(); assert.equal(f.state.total.value, 1)
    response = { items: [], total: 0 }; await f.state.refresh()
    assert.deepEqual(f.state.items.value, []); assert.equal(f.state.total.value, 0)
    const pending = []
    api = () => new Promise(resolve => pending.push(resolve))
    const old = f.state.refresh(), latest = f.state.refresh()
    pending[1]({ items: [], total: 0 }); await latest
    pending[0]({ items: [{ id: 1 }], total: 1 }); await old
    assert.equal(f.state.total.value, 0)
  } finally { f.dispose() }
})
