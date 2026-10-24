import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { after, test } from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, defineComponent, h, nextTick } from 'vue'

// 实际执行页面事件，验证查询、分页、重置和导出共用同一筛选范围。
const runtime = fileURLToPath(new URL(`.records-component-${process.pid}.mjs`, import.meta.url))
const { descriptor } = parse(readFileSync(new URL('../src/views/records/index.vue', import.meta.url), 'utf8'))
const script = compileScript(descriptor, { id: 'records-test', inlineTemplate: true }).content
writeFileSync(runtime, script.replace(/^import\s+\{([^}]+)\}\s+from\s+['"]([^'"]+)['"];?/gm, (original, names, specifier) => {
  return specifier.startsWith('@/') || specifier === 'element-plus' || specifier === '@element-plus/icons-vue'
    ? `const {${names}} = globalThis.__recordsMocks[${JSON.stringify(specifier)}]` : original
}))
after(() => unlinkSync(runtime))
const flush = async () => { for (let i = 0; i < 8; i++) { await Promise.resolve(); await nextTick() } }
let mountCount = 0

async function mount(t) {
  const calls = { queries: [], exports: [], selected: [], downloads: [], clears: 0 }
  globalThis.__recordsMocks = {
    'element-plus': { ElMessage: { warning() {}, success() {} }, ElMessageBox: { confirm: async () => {} } },
    '@element-plus/icons-vue': { Search: null, Refresh: null, Download: null },
    '@/api/chemical': { getChemicals: async () => ({ items: [] }) },
    '@/api/stock': {
      getStockRecords: async (params) => { calls.queries.push(params); return { items: [{ id: 1 }], total: 1 } },
      exportStockRecords: async (params) => { calls.exports.push(params); return 'excel' },
      exportSelectedStockRecords: async (ids) => { calls.selected.push(ids); return 'selected-excel' }
    },
    '@/utils/download': { downloadBlob: (response) => calls.downloads.push(response) },
    '@/utils/format': { formatWeight: String, formatDateTime: String }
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
  const root = node('root'), app = renderer.createApp(component)
  app.directive('loading', {})
  for (const tag of ['card', 'form', 'form-item', 'select', 'option', 'date-picker', 'input', 'button', 'table', 'table-column', 'pagination', 'tag']) {
    app.component(`el-${tag}`, defineComponent({ inheritAttrs: false, setup(_props, { attrs, slots, expose }) {
      expose({ clearSelection: () => calls.clears++ })
      return () => h(`el-${tag}`, attrs, tag === 'table-column' ? [] : [slots.header?.(), slots.default?.()])
    } }))
  }
  app.mount(root)
  t.after(() => { app.unmount(); delete globalThis.__recordsMocks })
  const all = (n = root) => [n, ...n.children.flatMap((child) => all(child))]
  const text = (n) => String(n.text || '') + n.children.map(text).join('')
  const find = (predicate) => { const item = all().find(predicate); assert.ok(item); return item }
  const button = (label) => find((n) => n.type === 'el-button' && text(n).trim() === label)
  const click = async (label) => { const n = button(label); assert.ok(!n.props.disabled); await n.props.onClick(); await flush() }
  const input = find((n) => n.type === 'el-input' && n.props.placeholder === '姓名 / 账号 / 学号工号')
  const operator = async (name) => { input.props['onUpdate:modelValue'](name); await flush() }
  await flush()
  return { calls, find, button, click, operator, input }
}

test('按操作人回车查询会重置页码，翻页与全部导出保留条件，重置清空条件', async (t) => {
  const f = await mount(t)
  f.find((n) => n.type === 'el-pagination').props['onUpdate:currentPage'](4)
  f.find((n) => n.type === 'el-select' && n.props.placeholder === '全部').props['onUpdate:modelValue']('out')
  await f.operator('张老师'); f.input.props.onKeyup({ key: 'Enter' }); await flush()
  assert.deepEqual(f.calls.queries.at(-1), { type: 'out', operator_keyword: '张老师', page: 1, size: 10 })
  const pagination = f.find((n) => n.type === 'el-pagination')
  pagination.props['onUpdate:currentPage'](2); await pagination.props.onChange(); await flush()
  assert.equal(f.calls.queries.at(-1).operator_keyword, '张老师'); assert.equal(f.calls.queries.at(-1).page, 2)
  await f.click('导出全部筛选结果')
  assert.deepEqual(f.calls.exports, [{ type: 'out', operator_keyword: '张老师' }]); assert.deepEqual(f.calls.downloads, ['excel'])
  await f.click('重置'); assert.deepEqual(f.calls.queries.at(-1), { page: 1, size: 10 }); assert.equal(f.input.props.modelValue, '')
})

test('所选导出仍只发送日志 ID，按操作人重新查询后清空旧选择', async (t) => {
  const f = await mount(t)
  f.find((n) => n.type === 'el-table').props.onSelectionChange([{ id: 1 }, { id: 8 }]); await flush()
  await f.click('导出所选（2 条）'); assert.deepEqual(f.calls.selected, [[1, 8]])
  await f.operator('20261234'); await f.click('查询')
  assert.equal(f.calls.queries.at(-1).operator_keyword, '20261234')
  assert.equal(f.button('导出所选（0 条）').props.disabled, true)
  await f.operator(''); await f.click('查询'); assert.equal('operator_keyword' in f.calls.queries.at(-1), false)
})
