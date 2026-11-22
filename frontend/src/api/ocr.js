import request from '@/utils/request'

export const getOcrConfig = () => request.get('/ocr/config')
export const matchHazardCatalog = (name) => request.get('/ocr/catalog-match', { params: { name }, inlineError: true })
export const submitOcr = (data) => request.post('/ocr', data)
export const getOcr = (id) => request.get(`/ocr/${id}`)
export const getActiveOcr = () => request.get('/ocr/active')
export const getOcrImage = (id) => request.get(`/ocr/${id}/image`, { responseType: 'blob' })
export const confirmOcr = (id, data) => request.post(`/ocr/${id}/confirm`, data)
export const discardOcr = (id) => request.post(`/ocr/${id}/discard`)

export const getOcrByRequest = (id) => request.get(`/ocr/by-request/${id}`)
