/**
 * 出入库相关接口
 */
import request from '@/utils/request'

function stockVerification(verification) {
  return { headers: { 'X-Stock-Face-Verification': verification } }
}

export function borrowChemical(data, verification) {
  return request.post('/stock/borrow', data, stockVerification(verification))
}

export function returnChemical(data, verification) {
  return request.post('/stock/return', data, stockVerification(verification))
}

export function getChemicalLoans(params, verification) {
  const path = params?.laboratory_id ? '/stock/laboratory-pending' : '/stock/loans'
  return request.get(path, { params, ...stockVerification(verification) })
}

/** 入库（管理员和老师） */
export function stockIn(data, verification) {
  return request.post('/stock/in', data, stockVerification(verification))
}

/** 出库（登录用户，学生可出库） */
export function stockOut(data, verification) {
  return request.post('/stock/out', data, stockVerification(verification))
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
