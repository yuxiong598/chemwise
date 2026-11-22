/**
 * 用户状态：token + 当前用户信息
 * token 同时保存在 Pinia 和 localStorage（刷新页面后从 localStorage 恢复）
 */
import { defineStore } from 'pinia'
import { login as loginApi, getSession } from '@/api/auth'
import { getToken, setToken, removeToken } from '@/utils/auth'
import { balanceSession } from '@/utils/balanceSession'

// 角色中文名
export const ROLE_LABELS = {
  admin: '管理员',
  teacher: '教师',
  student: '学生'
}

export const useUserStore = defineStore('user', {
  state: () => ({
    token: getToken(),
    userInfo: null,
    faceVerified: false,
    loginMethod: 'password'
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    isAdmin: (state) => state.userInfo?.role === 'admin',
    isStudent: (state) => state.userInfo?.role === 'student',
    roleLabel: (state) => ROLE_LABELS[state.userInfo?.role] || ''
  },

  actions: {
    /** 登录：调用接口，保存 token 和用户信息 */
    async login(username, password) {
      const res = await loginApi({ username, password })
      this.acceptSession(res)
    },

    /** 验证状态只接受后端响应；前端状态不能替代库存接口校验。 */
    acceptSession(res) {
      this.token = res.access_token
      this.userInfo = res.user
      this.faceVerified = res.face_verified === true
      this.loginMethod = res.login_method || 'password'
      setToken(res.access_token)
    },

    /** 拉取当前用户信息（刷新页面后，用 token 恢复用户信息） */
    async fetchUserInfo() {
      const token = getToken()
      if (this.token !== token) { this.token = token; this.userInfo = null; this.faceVerified = false }
      const res = await getSession()
      if (token !== this.token || token !== getToken()) return this.userInfo
      this.userInfo = res.user
      this.faceVerified = res.face_verified === true
      this.loginMethod = res.login_method || 'password'
      return this.userInfo
    },

    /** 退出登录（后端 JWT 无状态，前端清掉 token 即可） */
    logout() {
      this.resetState()
    },

    /** 清空登录状态 */
    resetState() {
      void balanceSession.disconnect().catch(error => console.warn('退出登录时释放天平失败', error))
      for (const key of Object.keys(sessionStorage)) {
        if (key.startsWith('stock_draft_') || key.startsWith('ocr_active_')) sessionStorage.removeItem(key)
      }
      this.token = ''
      this.userInfo = null
      this.faceVerified = false
      this.loginMethod = 'password'
      removeToken()
    }
  }
})
