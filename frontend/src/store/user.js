/**
 * 用户状态：token + 当前用户信息
 * token 同时保存在 Pinia 和 localStorage（刷新页面后从 localStorage 恢复）
 */
import { defineStore } from 'pinia'
import { login as loginApi, loginLaboratory, getSession } from '@/api/auth'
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
    isTerminal: false,
    faceVerified: false,
    loginMethod: 'password',
    laboratories: [],
    selectedLaboratoryId: null
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    hasSession: (state) => !!state.userInfo || state.isTerminal,
    isAdmin: (state) => state.userInfo?.role === 'admin',
    isTeacher() { return this.activeLaboratory?.role === 'teacher' },
    isStudent() { return (this.activeLaboratory?.role || this.userInfo?.role) === 'student' },
    canManageMembers() { return this.isAdmin || this.isTeacher },
    activeLaboratory: (state) => state.laboratories.find(lab => lab.id === state.selectedLaboratoryId) || null,
    roleLabel() {
      if (this.isTerminal) return '实验室账号'
      return ROLE_LABELS[this.activeLaboratory?.role || this.userInfo?.role] || ''
    }
  },

  actions: {
    /** 登录：调用接口，保存 token 和用户信息 */
    async login(username, password, asLaboratory = false) {
      const res = await (asLaboratory ? loginLaboratory : loginApi)({ username, password })
      this.acceptSession(res)
    },

    setLaboratory(id) {
      if (this.isTerminal) return
      if (!this.laboratories.some(lab => lab.id === id)) return
      this.selectedLaboratoryId = id
      sessionStorage.setItem(`chem_laboratory_${this.userInfo.id}`, String(id))
      void balanceSession.disconnect().catch(error => console.warn('切换实验室时释放天平失败', error))
    },

    acceptUser(res) {
      this.isTerminal = !!res.laboratory
      if (this.isTerminal) {
        this.userInfo = null
        this.faceVerified = false
        this.loginMethod = 'laboratory'
        this.laboratories = [res.laboratory]
        this.selectedLaboratoryId = res.laboratory.id
        return
      }
      this.userInfo = res.user
      this.faceVerified = res.face_verified === true
      this.loginMethod = res.login_method || 'password'
      this.laboratories = res.context?.laboratories ?? []
      const saved = Number(sessionStorage.getItem(`chem_laboratory_${res.user.id}`))
      this.selectedLaboratoryId = this.laboratories.some(lab => lab.id === saved)
        ? saved
        : this.laboratories.length === 1 ? this.laboratories[0].id : null
    },

    /** 验证状态只接受后端响应；前端状态不能替代库存接口校验。 */
    acceptSession(res) {
      this.token = res.access_token
      this.acceptUser(res)
      setToken(res.access_token)
    },

    /** 拉取当前用户信息（刷新页面后，用 token 恢复用户信息） */
    async fetchUserInfo() {
      const token = getToken()
      if (this.token !== token) {
        this.token = token
        this.userInfo = null
        this.isTerminal = false
        this.faceVerified = false
        this.laboratories = []
        this.selectedLaboratoryId = null
      }
      if (!token) return null
      const res = await getSession()
      if (token !== this.token || token !== getToken()) return this.userInfo
      this.acceptUser(res)
      return this.userInfo
    },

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
      this.isTerminal = false
      this.faceVerified = false
      this.loginMethod = 'password'
      this.laboratories = []
      this.selectedLaboratoryId = null
      removeToken()
    }
  }
})
