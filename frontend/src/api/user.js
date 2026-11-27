import request from '@/utils/request'

export const getUsers = (params) => request.get('/users', { params })
export const createUser = (data) => request.post('/users', data)
export const deleteUser = (id) => request.delete(`/users/${id}`)
export const updateUser = (id, data) => request.put(`/users/${id}`, data)
export const updateUserStatus = (id, status) => request.put(`/users/${id}/status`, { status })
export const resetUserPassword = (id, password) => request.put(`/users/${id}/password`, { password })
