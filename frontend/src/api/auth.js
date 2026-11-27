/**
 * 认证与当前用户相关接口
 */
import request from '@/utils/request'

/**
 * 登录
 * @param {{ username: string, password: string }} data
 * @returns {Promise<{ access_token: string, token_type: string, user: object }>}
 */
export function login(data) {
  return request.post('/auth/login', data)
}

export const loginLaboratory = data => request.post('/auth/laboratory-login', data)

/**
 * 获取当前登录用户信息（需要 token）
 */
export function getMe() {
  return request.get('/users/me')
}

export const getSession = () => request.get('/auth/session')
