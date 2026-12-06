import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import * as Vue from 'vue'
import axios from 'axios'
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

function workflow(mode, saved = null, userInfo = null, isTerminal = false) {
  const bottle = { id: 10, bottle_no: 'B10', chemical_id: 1, chemical_name: '试剂', cas_no: '67-66-3', tare_weight: 100, current_weight: 600, status: 'in_stock' }
  const loan = { id: 20, chemical_id: 1, chemical_name: '试剂', cas_no: '67-66-3', bottle_id: 10, bottle_no: 'B10', borrower_name: '学生甲', weight_before: 600, tare_weight: 100 }
  const calls = [], loanChecks = [], warnings = [], navigations = []
  let draftOptions, serial = 0, onBorrow = async body => ({ ...loan, weight_before: body.weight_before, status: 'borrowed' })
  let onGetBottle = async () => bottle
  const route = { query: {} }
  const f = loadComponent('ChemicalLoanWorkflow', {
    'vue-router': { useRoute: () => route, useRouter: () => ({ push: async () => {}, replace: async target => navigations.push(target) }) },
    'element-plus': { ElMessage: { warning: msg => warnings.push(msg), success() {} } },
    '@/components/StockIdentityGate.vue': {}, '@/components/BottleQrCapture.vue': {}, '@/components/BalanceReader.vue': {},
    '@/utils/stockDraft': { useStockDraft: options => {
      draftOptions = options
      if (saved && options.persist) options.restore(saved)
      return { cancel: async () => { options.reset(); return true }, canceling: Vue.ref(false) }
    } },
    '@/utils/labelCapture': { newRequestId: () => `request-${++serial}` },
    '@/api/bottle': { getBottle: code => onGetBottle(code) },
    '@/api/stock': {
      getChemicalLoans: async (params, verification) => {
        loanChecks.push([params, verification])
        const items = params.bottle_no === loan.bottle_no ? [loan] : []
        return { items, total: items.length }
      },
      borrowChemical: async body => { calls.push(['borrow', body]); return onBorrow(body) },
      returnChemical: async body => { calls.push(['return', body]); return { ...loan, quantity: 600 - body.weight_after, status: 'returned', is_empty: body.is_empty } }
    },
    '@/store/user': { useUserStore: () => ({ userInfo, isTerminal, isStudent: isTerminal || userInfo?.role === 'student', logout() {} }) },
    '@/utils/format': { formatDateTime: value => value, formatWeight: value => value }
  }, { mode })
  return { ...f, calls, loanChecks, warnings, navigations, bottle, loan, route, options: () => draftOptions,
    borrowApi: fn => { onBorrow = fn }, bottleApi: fn => { onGetBottle = fn } }
}

async function scanAndWeigh(f) {
  await f.state.lookupBottle(f.bottle.bottle_no)
  f.state.nextStep()
  assert.equal(f.state.currentStep.value, 1)
}

test('an inventory operation requires its own face verification even in a verified login', () => {
  const props = Vue.reactive({ operation: 'borrow', verification: null, completed: false })
  const component = loadComponent('StockIdentityGate', {
    'element-plus': { ElMessage: { success() {} } },
    '@/api/face': { verifyStockFace: async () => ({ verification: 'proof' }) },
    '@/store/user': { useUserStore: () => ({ faceVerified: true }) },
    '@/components/FaceCapture.vue': {}
  }, props)
  assert.ok(!component.state.verified.value)
  props.verification = 'proof'
  assert.ok(component.state.verified.value)
  props.verification = null
  props.completed = true
  assert.ok(component.state.verified.value)
  props.completed = false
  assert.ok(!component.state.verified.value)
})

test('borrow finishes after the first weighing; return later resumes from the server loan', async () => {
  const borrow = workflow('borrow')
  await scanAndWeigh(borrow)
  borrow.state.form.weight = 600
  borrow.state.operationVerification.value = 'verified'
  await borrow.state.submit()
  assert.equal(borrow.state.currentStep.value, 2)
  assert.equal(borrow.state.operationVerification.value, null)
  assert.equal(borrow.options().finished(), true)
  assert.equal(borrow.calls[0][0], 'borrow')
  assert.equal('weight_after' in borrow.calls[0][1], false)
  await borrow.state.cancelOperation()
  assert.equal(borrow.state.currentStep.value, 0)
  assert.equal(borrow.calls.length, 1) // Reset never cancels a submitted server loan.
  borrow.dispose()

  const returned = workflow('return')
  await scanAndWeigh(returned)
  returned.state.form.weight = 580
  assert.equal(returned.state.usage.value, 20)
  await returned.state.submit()
  assert.equal(returned.state.currentStep.value, 2)
  assert.deepEqual(returned.calls[0], ['return', { loan_id: 20, weight_after: 580, is_empty: false, note: null }])
  returned.dispose()
})

test('a terminal return uses the current face proof and clears all student state for the next operation', async () => {
  const saved = { currentStep: 1, selection: { id: 20, borrower_id: 2, bottle_no: 'B10' } }
  const f = workflow('return', saved, null, true)
  try {
    await f.mount()
    assert.equal(f.options().persist, false)
    assert.equal(f.state.currentStep.value, 0)
    assert.deepEqual(f.loanChecks, [])
    f.state.acceptVerification('student-a-proof', '学生甲')
    f.route.name = 'Return'
    f.route.query = { chemical_id: 1, loan_id: 20, bottle_no: 'B10' }
    await scanAndWeigh(f)
    assert.deepEqual(f.loanChecks, [[{ bottle_no: 'B10', active_only: true, size: 1 }, 'student-a-proof']])
    assert.equal(f.state.operatorName.value, '学生甲')
    f.state.form.weight = 580
    await f.state.submit()
    await f.state.startNextOperation()
    assert.equal(f.state.operationVerification.value, null)
    assert.equal(f.state.operatorName.value, '')
    assert.equal(f.state.selection.value, null)
    assert.equal(f.state.manualEntryOpen.value, false)
    assert.equal(f.state.manualBottleNo.value, '')
    assert.equal(f.state.result.value, null)
    assert.equal(f.state.currentStep.value, 0)
    assert.deepEqual(f.navigations, [{ name: 'Return' }])
  } finally { f.dispose() }
})

test('invalid weights and stale scale readings do not submit; unchanged and empty bottles can return', async () => {
  const f = workflow('return'); await scanAndWeigh(f)
  for (const value of [null, 601, 99]) { f.state.form.weight = value; await f.state.submit() }
  assert.equal(f.calls.length, 0)
  f.state.form.weight = 600; f.state.balanceRef.value = { canProceed: () => false }
  await f.state.submit(); assert.equal(f.calls.length, 0)
  f.state.balanceRef.value = { canProceed: () => true }
  await f.state.submit(); assert.equal(f.calls[0][1].weight_after, 600)
  await f.state.startNextOperation(); await scanAndWeigh(f)
  f.state.form.weight = 100; f.state.form.is_empty = true
  await f.state.submit(); assert.equal(f.calls[1][1].is_empty, true)
  f.dispose()
})

test('retry preserves request identity, double click submits once, and refresh restores the draft', async () => {
  const f = workflow('borrow'); await scanAndWeigh(f); f.state.form.weight = 600
  f.borrowApi(async () => { throw Error('response lost') })
  await f.state.submit()
  assert.equal(f.state.currentStep.value, 1)
  const saved = f.options().snapshot()
  const restored = workflow('borrow', saved)
  assert.equal(restored.state.restoredDraft.value, true)
  assert.equal(restored.state.form.request_id, f.calls[0][1].request_id)
  let finish
  restored.borrowApi(() => new Promise(resolve => { finish = resolve }))
  const pending = restored.state.submit(); await restored.state.submit()
  assert.equal(restored.calls.length, 1)
  finish({ ...restored.loan, status: 'borrowed' }); await pending
  assert.equal(restored.state.currentStep.value, 2)
  f.dispose(); restored.dispose()
})

test('choosing another bottle clears the weighing and cancel ignores an in-flight lookup', async () => {
  const f = workflow('borrow')
  try {
    await scanAndWeigh(f)
    f.state.form.weight = 600
    f.state.previous()
    f.state.clearSelection()
    assert.equal(f.state.selection.value, null)
    assert.equal(f.state.form.weight, null)

    let completeLookup
    f.bottleApi(() => new Promise(resolve => { completeLookup = resolve }))
    const lookup = f.state.lookupBottle('B10')
    await f.state.cancelOperation()
    completeLookup(f.bottle)
    await lookup
    assert.equal(f.state.selection.value, null)
    assert.equal(f.state.lookupPending.value, false)
  } finally { f.dispose() }
})

test('the scanned bottle can proceed to weighing without re-entering its number', async () => {
  const bottleNo = '0123456789abcdef01234567'
  for (const mode of ['borrow', 'return']) {
    const f = workflow(mode)
    try {
      f.bottle.bottle_no = bottleNo
      f.loan.bottle_no = bottleNo
      f.state.nextStep()
      assert.equal(f.state.currentStep.value, 0)

      await f.state.lookupBottle(bottleNo)
      assert.equal(f.state.selection.value.id, mode === 'borrow' ? f.bottle.id : f.loan.id)
      assert.equal(f.state.selection.value.chemical_name, '试剂')
      assert.equal(f.state.selection.value.cas_no, '67-66-3')
      assert.equal(f.state.selection.value.bottle_no, bottleNo)
      assert.equal(f.state.manualEntryOpen.value, false)
      assert.equal(f.state.manualBottleNo.value, '')
      f.state.nextStep()
      assert.equal(f.state.currentStep.value, 1)
    } finally { f.dispose() }
  }
})

test('the manual fallback finds a registered bottle without a QR code and permits retry', async () => {
  for (const mode of ['borrow', 'return']) {
    const f = workflow(mode)
    try {
      assert.equal(f.state.manualEntryOpen.value, false)
      f.state.openManualEntry()
      assert.equal(f.state.manualEntryOpen.value, true)
      await f.state.lookupBottle(f.state.manualBottleNo.value)
      assert.equal(f.state.selection.value, null)
      f.state.manualBottleNo.value = 'missing'
      await f.state.lookupBottle(f.state.manualBottleNo.value)
      assert.equal(f.state.manualEntryOpen.value, true)
      assert.equal(f.state.selection.value, null)

      f.state.manualBottleNo.value = ' B10 '
      await f.state.lookupBottle(f.state.manualBottleNo.value)
      assert.equal(f.state.manualEntryOpen.value, false)
      assert.equal(f.state.selection.value.bottle_no, 'B10')
      f.state.nextStep()
      assert.equal(f.state.currentStep.value, 1)
    } finally { f.dispose() }
  }
})

test('an unavailable bottle or a different pending return cannot be selected', async () => {
  const borrow = workflow('borrow'), returned = workflow('return')
  try {
    await borrow.state.lookupBottle('different-code')
    assert.equal(borrow.state.selection.value, null)
    borrow.bottle.status = 'borrowed'
    await borrow.state.lookupBottle('B10')
    assert.equal(borrow.state.selection.value, null)

    await returned.state.lookupBottle('no-loan')
    assert.equal(returned.state.selection.value, null)
    returned.route.query = { chemical_id: 1, loan_id: 19, bottle_no: 'B10' }
    await returned.state.lookupBottle('B10')
    assert.equal(returned.state.selection.value, null)
    assert.match(returned.warnings.at(-1), /所选待归还记录/)
  } finally { borrow.dispose(); returned.dispose() }
})

test('a student cannot restore another student’s return draft or result', () => {
  const draft = { form: { manual_bottle_no: 'B10' }, currentStep: 1, selection: { id: 20, borrower_id: 2, bottle_no: 'B10' } }
  const completed = { currentStep: 2, result: { id: 20, borrower_id: 2 } }
  for (const saved of [draft, completed]) {
    const otherStudent = workflow('return', saved, { id: 1, role: 'student' })
    const borrower = workflow('return', saved, { id: 2, role: 'student' })
    const teacher = workflow('return', saved, { id: 3, role: 'teacher' })
    try {
      assert.equal(otherStudent.state.currentStep.value, 0)
      assert.equal(otherStudent.state.selection.value, null)
      assert.equal(otherStudent.state.result.value, null)
      assert.equal(borrower.state.currentStep.value, saved.currentStep)
      assert.equal(teacher.state.currentStep.value, saved.currentStep)
      assert.equal('manual_bottle_no' in borrower.state.form, false)
    } finally {
      otherStudent.dispose()
      borrower.dispose()
      teacher.dispose()
    }
  }
})

test('an unfinished draft from the old workflow starts at the scan step', () => {
  const f = workflow('borrow', { form: { bottle_no: 'B10', weight: 600 }, currentStep: 2, selectedBottle: { bottle_no: 'B10' } })
  try {
    assert.equal(f.state.currentStep.value, 0)
    assert.equal(f.state.selection.value, null)
    assert.equal(f.state.form.weight, null)
  } finally { f.dispose() }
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

test('pending list requests only the selected laboratory', async () => {
  const calls = []
  const f = loadComponent('PendingChemicalLoans', {
    'vue-router': { useRouter: () => ({ push() {} }) },
    '@/api/stock': { getChemicalLoans: async params => {
      calls.push(params)
      return { items: [], total: 0 }
    } },
    '@/store/user': { useUserStore: () => ({ isStudent: true, activeLaboratory: { id: 7 } }) },
    '@/utils/format': { formatDateTime: value => value }
  })
  try {
    await f.state.refresh()
    assert.deepEqual(calls, [{ laboratory_id: 7, page: 1, size: 5 }])
  } finally { f.dispose() }
})

test('requests use the currently selected laboratory of the signed-in account', async () => {
  const attempts = []
  const store = { activeLaboratory: { id: 3 } }
  const client = { ...axios, create: options => axios.create({
    ...options,
    adapter: async config => {
      attempts.push([config.headers.get('Authorization'), config.headers.get('X-Laboratory-Id')])
      return { status: 200, data: { url: config.url }, config }
    }
  }) }
  const source = readFileSync(new URL('../src/utils/request.js', import.meta.url), 'utf8')
    .replace(/^import .*$/gm, '')
    .replace('export default service', 'return service')
  const request = new Function('axios', 'ElMessage', 'getToken', 'useUserStore', 'router', source)(
    client, { error: message => assert.fail(message) }, () => 'access-token', () => store, {}
  )
  await request.get('/stock/records')
  store.activeLaboratory = { id: 5 }
  await request.get('/stock/records')
  assert.deepEqual(attempts, [['Bearer access-token', '3'], ['Bearer access-token', '5']])
})
