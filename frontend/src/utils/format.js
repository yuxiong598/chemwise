/**
 * 通用格式化工具
 */

/**
 * 把后端返回的 ISO 时间（如 2026-10-21T17:32:02）格式化为 2026-10-21 17:32:02
 * 空值统一显示为 -
 */
export function formatDateTime(value) {
  if (!value) return '-'
  return String(value).replace('T', ' ').slice(0, 19)
}

/**
 * 重量展示：统一保留 2 位小数，单位 g
 * 数据库存 4 位小数，界面默认显示 2 位，称重流程可指定 4 位
 */
export function formatWeight(value, precision = 2) {
  if (value === null || value === undefined || value === '') return '-'
  const num = Number(value)
  if (Number.isNaN(num)) return '-'
  return `${num.toFixed(precision)} g`
}
