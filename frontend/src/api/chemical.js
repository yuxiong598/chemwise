/**
 * 化学品相关接口
 */
import request from '@/utils/request'

/** 化学品分页查询：page、size、keyword、category_id、low_stock */
export function getChemicals(params) {
  return request.get('/chemicals', { params })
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
