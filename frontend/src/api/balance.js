import request from '@/utils/request'

export const getBalancePorts = () => request.get('/balance/ports')
export const getBalanceSettings = () => request.get('/balance/settings')
export const saveBalanceSettings = (data) => request.put('/balance/settings', data)
export const connectBalance = () => request.post('/balance/connect')
export const getBalanceReading = (connectionId) => request.get('/balance/reading', { params: { connection_id: connectionId } })
export const disconnectBalance = (connectionId) => request.post('/balance/disconnect', { connection_id: connectionId })
