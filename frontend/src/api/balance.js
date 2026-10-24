import request from '@/utils/request'

export const getBalancePorts = () => request.get('/balance/ports')
export const connectBalance = (data) => request.post('/balance/connect', data)
export const getBalanceReading = (connectionId) => request.get('/balance/reading', { params: { connection_id: connectionId } })
export const disconnectBalance = (connectionId) => request.post('/balance/disconnect', { connection_id: connectionId })
