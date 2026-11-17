// 名称用于最终确认，不能用搜索关键词、子串或相同 CAS 替代完整名称。
export function chemicalReviewError(review, chemical) {
  const name = String(review.chinese_name || '').trim().toLowerCase()
  if (!name) return '请填写或核对化学品名称'
  const names = [chemical.chinese_name, chemical.english_name]
    .filter(Boolean).map(value => value.trim().toLowerCase())
  if (!names.includes(name)) return '填写的名称与所选品种不一致，请核对完整中文名或英文名后重新选择'
  for (const [field, label] of [['cas_no', 'CAS 号'], ['specification', '规格'], ['purity', '纯度']]) {
    if (review[field] && review[field] !== chemical[field]) return `人工填写的${label}与所选品种不一致，请重新选择品种`
  }
  return ''
}
