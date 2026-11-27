import request from '@/utils/request'

export const getOcrConfig = () => request.get('/ocr/config')
export const matchHazardCatalog = (name) => request.get('/ocr/catalog-match', { params: { name }, inlineError: true })
const stockVerification = verification => verification ? { headers: { 'X-Stock-Face-Verification': verification } } : undefined
export const submitOcr = (data, verification) => request.post('/ocr', data, stockVerification(verification))
export const getOcr = (id, verification) => request.get(`/ocr/${id}`, stockVerification(verification))
export const getActiveOcr = () => request.get('/ocr/active')
export const getOcrImage = (id) => request.get(`/ocr/${id}/image`, { responseType: 'blob' })
export const confirmOcr = (id, data, verification) => request.post(`/ocr/${id}/confirm`, data, stockVerification(verification))
export const discardOcr = (id, verification) => request.post(`/ocr/${id}/discard`, undefined, stockVerification(verification))

export const getOcrByRequest = (id, verification) => request.get(`/ocr/by-request/${id}`, stockVerification(verification))
