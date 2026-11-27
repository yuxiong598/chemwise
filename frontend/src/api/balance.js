import request from '@/utils/request'

export const getBalanceSettings = laboratoryId =>
  request.get('/balance/settings', { params: { laboratory_id: laboratoryId } })
export const saveBalanceSettings = (data, laboratoryId) =>
  request.put('/balance/settings', data, { params: { laboratory_id: laboratoryId } })
