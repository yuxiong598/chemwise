/**
 * Axios 封装
 * - baseURL 为 /api/v1，开发环境由 Vite 代理转发到后端
 * - 请求拦截：自动携带 Bearer token
 * - 响应拦截：登录失效时返回登录页
 */
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { getToken } from '@/utils/auth'
import { useUserStore } from '@/store/user'
import router from '@/router'

const service = axios.create({
  baseURL: '/api/v1',
  timeout: 15000
})

// 请求拦截器：有 token 就加到请求头
service.interceptors.request.use(
  (config) => {
    const token = getToken()
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
      const laboratoryId = useUserStore().activeLaboratory?.id
      if (laboratoryId) config.headers['X-Laboratory-Id'] = laboratoryId
    }
    return config
  },
  (error) => Promise.reject(error)
)

// 防止多个请求同时 401 时重复弹窗、重复跳转
let isRelogin = false

/**
 * 从 FastAPI 的错误响应里取出提示文字
 * - HTTPException：{ detail: "用户名或密码错误" }
 * - 参数校验失败 422：{ detail: [ { msg: "...", ... } ] }
 */
function getErrorMessage(error) {
  const detail = error.response?.data?.detail
  if (typeof Blob !== 'undefined' && detail instanceof Blob) return '导出失败，请稍后重试'
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return '请求参数有误，请检查输入'
  if (error.code === 'ECONNABORTED') return '请求超时，请稍后重试'
  if (!error.response) return '网络错误，无法连接服务器'
  return `请求失败（${error.response.status}）`
}

// 响应拦截器
service.interceptors.response.use(
  // 成功：普通接口直接返回后端数据；导出等 blob 请求返回完整响应，便于读取文件名
  (response) => {
    if (response.config?.responseType === 'blob') return response
    return response.data
  },
  (error) => {
    if (axios.isCancel(error)) return Promise.reject(error)
    const config = error.config
    const status = error.response?.status
    const message = getErrorMessage(error)
    const sentAuthorization = config?.headers?.Authorization
    const current = getToken()
    if (sentAuthorization && sentAuthorization !== `Bearer ${current}`) return Promise.reject(error)
    if (status === 401 && !['/auth/login', '/auth/laboratory-login'].includes(config?.url)) {
      const store = useUserStore()
      if (!isRelogin) {
        isRelogin = true
        ElMessage.error(message || '登录已失效，请重新登录')
        store.resetState()
        router
          .replace({ path: '/login', query: { redirect: router.currentRoute.value.fullPath } })
          .finally(() => {
            isRelogin = false
          })
      }
    } else if (status === 403 && error.response?.headers?.['x-face-verification'] === 'required') {
      useUserStore().faceVerified = false
      ElMessage.warning(message)
    } else if (!error.config?.inlineError) {
      ElMessage.error(message)
    }
    return Promise.reject(error)
  }
)

export default service
