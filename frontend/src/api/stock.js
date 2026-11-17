/**
 * 出入库相关接口
 */
import request from '@/utils/request'

export function borrowChemical(data) {
  return request.post('/stock/borrow', data)
}

export function returnChemical(data) {
  return request.post('/stock/return', data)
}

export function getChemicalLoans(params) {
  return request.get('/stock/loans', { params })
}

/** 入库（仅管理员） */
export function stockIn(data) {
  return request.post('/stock/in', data)
}

/** 出库（登录用户，学生可出库） */
export function stockOut(data) {
  return request.post('/stock/out', data)
}

/** 出入库记录分页查询 */
export function getStockRecords(params) {
  return request.get('/stock/records', { params })
}

/** 导出记录：返回完整响应（blob + Content-Disposition） */
export function exportStockRecords(params) {
  return request.get('/stock/records/export', { params, responseType: 'blob' })
}

/** 仅导出指定日志，使用请求体避免跨页选择时 URL 过长。 */
export function exportSelectedStockRecords(recordIds) {
  return request.post('/stock/records/export', { record_ids: recordIds }, { responseType: 'blob' })
}
