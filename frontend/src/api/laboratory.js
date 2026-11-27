import request from '@/utils/request'

export const getLaboratories = () => request.get('/laboratories')
export const createLaboratory = data => request.post('/laboratories', data)
export const deleteLaboratory = id => request.delete(`/laboratories/${id}`)
export const getLaboratoryAccount = id => request.get(`/laboratories/${id}/account`)
export const saveLaboratoryAccount = (id, data) => request.put(`/laboratories/${id}/account`, data)
export const resetLaboratoryPassword = (id, password) => request.patch(`/laboratories/${id}/account/password`, { password })
export const setLaboratoryAccountStatus = (id, enabled) => request.patch(`/laboratories/${id}/account/status`, { enabled })
export const searchLaboratoryMemberCandidates = (id, name) =>
  request.get(`/laboratories/${id}/member-candidates`, { params: { name }, inlineError: true })
export const getLaboratoryMembers = id => request.get(`/laboratories/${id}/members`)
export const setLaboratoryMember = (id, userId, role, image_base64) =>
  request.put(`/laboratories/${id}/members/${userId}`, { role, image_base64 }, { inlineError: !!image_base64, timeout: 30000 })
export const removeLaboratoryMember = (id, userId, image_base64) =>
  request.delete(`/laboratories/${id}/members/${userId}`, {
    data: { image_base64 }, inlineError: !!image_base64, timeout: 30000
  })
