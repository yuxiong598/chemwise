/**
 * 化学品分类相关接口
 */
import request from '@/utils/request'

/** 分类列表（按 sort、id 升序） */
export function getCategories() {
  return request.get('/categories')
}

export function reorderCategories(data) { return request.put('/categories/order', data) }

/** 新增分类 */
export function createCategory(data) {
  return request.post('/categories', data)
}

/** 修改分类 */
export function updateCategory(id, data) {
  return request.put(`/categories/${id}`, data)
}

/** 删除分类（分类下有化学品时后端返回 400） */
export function deleteCategory(id) {
  return request.delete(`/categories/${id}`)
}
