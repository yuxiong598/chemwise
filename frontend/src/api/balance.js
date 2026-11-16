import request from '@/utils/request'

export const getBalanceSettings = () => request.get('/balance/settings')
export const saveBalanceSettings = (data) => request.put('/balance/settings', data)
