import request from '@/utils/request'

export const faceLogin = image_base64 => request.post('/auth/face-login', { image_base64 }, { timeout: 30000, inlineError: true })
export const verifyFace = (image_base64) => request.post('/auth/face-verify', { image_base64 }, { timeout: 30000 })
export const verifyStockFace = (operation, image_base64) =>
  request.post('/auth/stock-face', { operation, image_base64 }, { timeout: 30000, inlineError: true })
export const enrollFace = (id, images) => request.post(`/faces/users/${id}`, { images }, { timeout: 30000 })
export const removeFace = (id) => request.delete(`/faces/users/${id}`)
