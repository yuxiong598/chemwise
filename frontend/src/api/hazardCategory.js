import request from '@/utils/request'

export function getHazardCategories() { return request.get('/hazard-categories') }
export function reorderHazardCategories(data) { return request.put('/hazard-categories/order', data) }
export function createHazardCategory(data) { return request.post('/hazard-categories', data) }
export function updateHazardCategory(id, data) { return request.put(`/hazard-categories/${id}`, data) }
export function deleteHazardCategory(id) { return request.delete(`/hazard-categories/${id}`) }
