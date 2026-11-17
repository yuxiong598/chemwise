/**
 * 化学品相关接口
 */
import request from '@/utils/request'

/** 化学品分页查询：page、size、keyword、category_id、low_stock */
export function getChemicals(params) {
  return request.get('/chemicals', { params, paramsSerializer: { indexes: null } })
}

/** 化学品详情 */
export function getChemical(id) {
  return request.get(`/chemicals/${id}`)
}

/** 新增化学品（后端固定库存为 0，不能传 stock） */
export function createChemical(data) {
  return request.post('/chemicals', data)
}

/** 修改化学品（部分更新，不能改库存） */
export function updateChemical(id, data) {
  return request.put(`/chemicals/${id}`, data)
}

/** 删除化学品（软删除） */
export function deleteChemical(id) {
  return request.delete(`/chemicals/${id}`)
}

/** 库存对账：缓存库存 vs 按瓶汇总 */
export function getStockCheck(id) {
  return request.get(`/chemicals/${id}/stock-check`)
}

/** 按在库瓶重算单个品种库存（admin） */
export function recalcStock(id) {
  return request.post(`/chemicals/${id}/recalc-stock`)
}

/** 按在库瓶重算全部品种库存（admin） */
export function recalcAllStocks() {
  return request.post('/chemicals/recalc-stock')
}
