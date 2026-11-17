// 只有常规等级按顺序展示；基准及专用等级不表示纯度高低。
export const purityGradeGroups = [
  {
    label: '常规等级',
    options: [
      { value: 'GR', label: '优级纯（GR）' },
      { value: 'AR', label: '分析纯（AR）' },
      { value: 'CP', label: '化学纯（CP）' },
      { value: 'LR', label: '实验纯（LR）' }
    ]
  },
  {
    label: '基准及专用等级',
    options: [
      { value: 'PT', label: '基准试剂（PT）' },
      { value: 'IND', label: '指示剂（IND）' },
      { value: 'HPLC', label: '液相色谱级（HPLC）' },
      { value: 'GC', label: '气相色谱级（GC）' },
      { value: '分子生物学级', label: '分子生物学级' }
    ]
  }
]
export const purityGrades = purityGradeGroups.flatMap(group => group.options)
export const specificationUnits = ['g', 'ml']
export const purityUnits = ['%', 'mol/L']
const numberPattern = /^(?:\d+(?:\.\d*)?|\.\d+)$/

export function parseSpecification(value = '') {
  const text = String(value || '').trim()
  if (!text) return { amount: '', unit: 'g', legacy: '' }
  const match = text.match(/^([\d.]*)\s*(g|ml)$/i)
  return match
    ? { amount: match[1], unit: match[2].toLowerCase(), legacy: '' }
    : { amount: '', unit: 'g', legacy: text }
}

export function parsePurity(value = '') {
  const text = String(value || '').trim()
  if (!text) return { grade: '', amount: '', unit: '%', legacy: '' }
  const grade = purityGrades.find(item => item.value === text.toUpperCase() || item.label === text || item.label.split('（')[0] === text)
  if (grade) return { grade: grade.value, amount: '', unit: '%', legacy: '' }
  const match = text.match(/^([\d.]*)\s*(%|mol\/L)$/i)
  return match
    ? { grade: 'custom', amount: match[1], unit: match[2] === '%' ? '%' : 'mol/L', legacy: '' }
    : { grade: 'custom', amount: '', unit: '%', legacy: text }
}

export function propertyError(field, value) {
  if (!value) return '' // 两项继续保持选填。
  const parsed = field === 'specification' ? parseSpecification(value) : parsePurity(value)
  if (parsed.legacy) return field === 'specification' ? '请将规格改为数字，并选择 g 或 ml' : '请选择纯度等级，或填写自定义数值和单位'
  if (field === 'purity' && parsed.grade !== 'custom') return ''
  const amount = Number(parsed.amount)
  if (!numberPattern.test(parsed.amount) || !Number.isFinite(amount) || amount <= 0) {
    return field === 'specification' ? '规格数量必须为大于 0 的数字' : '自定义纯度数值必须为大于 0 的数字'
  }
  if (field === 'purity' && parsed.unit === '%' && amount > 100) return '百分比不能超过 100%'
  if (String(value).length > (field === 'specification' ? 50 : 30)) return '输入内容过长，请缩短数值'
  return ''
}
