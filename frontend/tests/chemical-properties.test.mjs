import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import * as Vue from 'vue'
import { parse, compileScript, compileTemplate } from '@vue/compiler-sfc'
import * as properties from '../src/utils/chemicalProperties.js'

test('existing grade names and specification units refill the controls', () => {
  assert.deepEqual(properties.purityGradeGroups[0].options.map(item => item.value), ['GR', 'AR', 'CP', 'LR'])
  for (const value of ['AR', '分析纯', '分析纯（AR）']) assert.equal(properties.parsePurity(value).grade, 'AR')
  assert.deepEqual(properties.parseSpecification('500mL'), { amount: '500', unit: 'ml', legacy: '' })
  assert.equal(properties.parsePurity('0.1 mol/L').unit, 'mol/L')
  for (const value of ['IND', '指示剂', '指示剂（IND）']) assert.equal(properties.parsePurity(value).grade, 'IND')
  for (const grade of properties.purityGrades) {
    for (const value of [grade.value, grade.label, grade.label.split('（')[0]]) {
      assert.equal(properties.parsePurity(value).grade, grade.value)
      assert.equal(properties.propertyError('purity', value), '')
    }
  }
  assert.equal(properties.parsePurity('未知等级').legacy, '未知等级')
})

test('validate optional fields, numeric boundaries, incomplete custom values and units', () => {
  for (const value of ['', '0.1g', '500mL']) assert.equal(properties.propertyError('specification', value), '')
  for (const value of ['', 'PT', 'GR', 'AR', 'CP', 'IND', '99.7%', '100%', '0.1mol/L', '101mol/L']) assert.equal(properties.propertyError('purity', value), '')
  for (const value of ['0g', '-1g', 'NaNg', '500kg', '500', '1.2.3g']) assert.ok(properties.propertyError('specification', value))
  for (const value of ['%', 'mol/L', '0%', '100.1%', '-1%', '1e2%', '1ppm']) assert.ok(properties.propertyError('purity', value))
})

test('switching purity grades drops custom values and only custom selection enables inputs', async () => {
  const { descriptor } = parse(readFileSync(new URL('../src/components/ChemicalPropertyFields.vue', import.meta.url), 'utf8'))
  const script = compileScript(descriptor, { id: 'property-test' })
  const template = compileTemplate({ source: descriptor.template.content, filename: 'ChemicalPropertyFields.vue', id: 'property-test', compilerOptions: { bindingMetadata: script.bindings } })
  assert.deepEqual(template.errors, [])
  assert.equal((descriptor.template.content.match(/:disabled="purityState.grade !== 'custom'"/g) || []).length, 2)
  const code = script.content.replace(/import\s*\{([^}]+)\}\s*from\s*'([^']+)'/g,
    (_, bindings, path) => `const {${bindings}} = deps[${JSON.stringify(path)}]`).replace('export default', 'return')
  const component = new Function('deps', code)({ vue: Vue, '@/utils/chemicalProperties': properties })
  const props = Vue.reactive({ specification: '500mL', purity: '99.7%' })
  const emitted = []
  const state = component.setup(props, { expose() {}, emit(event, value) { emitted.push([event, value]); props[event.slice(7)] = value } })
  assert.equal(state.purityState.grade, 'custom')
  state.purityState.grade = 'AR'; state.updateGrade(); await Vue.nextTick()
  assert.equal(props.purity, 'AR'); assert.equal(state.purityState.amount, '')
  state.purityState.grade = 'custom'; state.updateGrade(); await Vue.nextTick()
  assert.ok(properties.propertyError('purity', props.purity))
  state.purityState.amount = '0.1'; state.purityState.unit = 'mol/L'; state.updatePurity(); await Vue.nextTick()
  assert.equal(props.purity, '0.1mol/L')
  state.spec.amount = '250'; state.spec.unit = 'g'; state.updateSpecification(); await Vue.nextTick()
  assert.equal(props.specification, '250g')
  for (const grade of properties.purityGrades) {
    state.purityState.grade = grade.value; state.updateGrade(); await Vue.nextTick()
    assert.equal(props.purity, grade.value)
    assert.equal(state.purityState.amount, '')
    assert.equal(properties.parsePurity(props.purity).grade, grade.value)
  }
  assert.ok(emitted.length)
})
