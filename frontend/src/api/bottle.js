/**
 * 试剂瓶相关接口
 */
import request from '@/utils/request'

/** 某化学品的瓶列表，可选 status */
export function getChemicalBottles(chemicalId, params) {
  return request.get(`/chemicals/${chemicalId}/bottles`, { params })
}

export function updateBottle(chemicalId, bottleId, data) {
  return request.patch(`/chemicals/${chemicalId}/bottles/${bottleId}`, data)
}

export function deleteBottle(chemicalId, bottleId) {
  return request.delete(`/chemicals/${chemicalId}/bottles/${bottleId}`)
}

/** 按瓶号查询试剂瓶 */
export function getBottle(bottleNo) {
  return request.get(`/bottles/${encodeURIComponent(bottleNo)}`)
}

export function decodeBottleQr(photo, signal) {
  return request.post('/bottles/decode-qr', photo, { headers: { 'Content-Type': 'image/jpeg' }, signal })
}
