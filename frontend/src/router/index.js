/**
 * 路由配置 + 登录守卫
 */
import { createRouter, createWebHistory } from 'vue-router'
import MainLayout from '@/layout/MainLayout.vue'
import { useUserStore } from '@/store/user'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/login/index.vue'),
    meta: { title: '登录', public: true }
  },
  {
    path: '/',
    component: MainLayout,
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/index.vue'),
        // icon 对应 @element-plus/icons-vue 里的图标组件名，侧边栏菜单会用到
        meta: { title: '首页', icon: 'HomeFilled' }
      }
    ]
  },
  // 未匹配的地址统一跳到首页
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

// 全局前置守卫：未登录只能访问公开页面
router.beforeEach(async (to) => {
  const userStore = useUserStore()
  document.title = to.meta.title ? `${to.meta.title} - 化学品智能管理系统` : '化学品智能管理系统'

  // 1. 未登录
  if (!userStore.isLoggedIn) {
    if (to.meta.public) return true
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  // 2. 已登录还访问登录页，直接去首页
  if (to.path === '/login') return '/dashboard'

  // 3. 已登录但没有用户信息（比如刷新了页面），先用 token 拉取一次
  if (!userStore.userInfo) {
    try {
      await userStore.fetchUserInfo()
    } catch {
      // token 无效或过期：request.js 已经提示并清空状态，这里跳回登录页
      userStore.resetState()
      return { path: '/login', query: { redirect: to.fullPath } }
    }
  }
  return true
})

export default router
