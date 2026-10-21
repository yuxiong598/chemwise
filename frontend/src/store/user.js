/**
 * 用户状态：token + 当前用户信息
 * token 同时保存在 Pinia 和 localStorage（刷新页面后从 localStorage 恢复）
 */
import { defineStore } from 'pinia'
import { login as loginApi, getMe } from '@/api/auth'
import { getToken, setToken, removeToken } from '@/utils/auth'

// 角色中文名
export const ROLE_LABELS = {
  admin: '管理员',
  teacher: '教师',
  student: '学生'
}

export const useUserStore = defineStore('user', {
  state: () => ({
    token: getToken(),
    userInfo: null
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    isAdmin: (state) => state.userInfo?.role === 'admin',
    roleLabel: (state) => ROLE_LABELS[state.userInfo?.role] || ''
  },

  actions: {
    /** 登录：调用接口，保存 token 和用户信息 */
    async login(username, password) {
      const res = await loginApi({ username, password })
      this.token = res.access_token
      this.userInfo = res.user
      setToken(res.access_token)
    },

    /** 拉取当前用户信息（刷新页面后，用 token 恢复用户信息） */
    async fetchUserInfo() {
      this.userInfo = await getMe()
      return this.userInfo
    },

    /** 退出登录（后端 JWT 无状态，前端清掉 token 即可） */
    logout() {
      this.resetState()
    },

    /** 清空登录状态 */
    resetState() {
      this.token = ''
      this.userInfo = null
      removeToken()
    }
  }
})
