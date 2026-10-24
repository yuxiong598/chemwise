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
      },
      {
        path: 'ledger',
        name: 'Ledger',
        component: () => import('@/views/ledger/index.vue'),
        meta: { title: '台账查看', icon: 'DataBoard' }
      },
      {
        path: 'inbound',
        name: 'Inbound',
        component: () => import('@/views/inbound/index.vue'),
        // 需求：仅管理员可入库
        meta: { title: '化学品入库', icon: 'Download', adminOnly: true }
      },
      {
        path: 'outbound',
        name: 'Outbound',
        component: () => import('@/views/outbound/index.vue'),
        meta: { title: '化学品出库', icon: 'Upload' }
      },
      {
        path: 'records',
        name: 'Records',
        component: () => import('@/views/records/index.vue'),
        meta: { title: '出入库管理', icon: 'Tickets' }
      },
      {
        // 系统管理：仅管理员可见，子页面负责基础数据维护
        path: 'system',
        name: 'System',
        redirect: '/system/chemicals',
        meta: { title: '系统管理', icon: 'Setting', adminOnly: true },
        children: [
          {
            path: 'balance',
            name: 'BalanceSettings',
            component: () => import('@/views/balance/index.vue'),
            meta: { title: '天平设置', icon: 'Setting', adminOnly: true }
          },
          {
            path: 'users',
            name: 'UserList',
            component: () => import('@/views/user/index.vue'),
            meta: { title: '用户管理', icon: 'UserFilled', adminOnly: true }
          },
          {
            path: 'chemicals',
            name: 'ChemicalList',
            component: () => import('@/views/chemical/index.vue'),
            meta: { title: '化学品信息', icon: 'Box', adminOnly: true }
          },
          {
            path: 'categories',
            name: 'CategoryList',
            component: () => import('@/views/category/index.vue'),
            meta: { title: '分类管理', icon: 'Collection', adminOnly: true }
          }
        ]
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

  // 4. 管理员页面做一层前端拦截；后端接口仍会再校验一次
  if (to.matched.some((record) => record.meta?.adminOnly) && !userStore.isAdmin) {
    return { path: '/dashboard' }
  }

  // 出入库前向后端确认本次登录已验脸；模板删除/重录后也会失效。
  if (['Inbound', 'Outbound'].includes(to.name)) {
    try { await userStore.fetchUserInfo() }
    catch { return { path: '/dashboard' } }
    if (!userStore.faceVerified) return { path: '/dashboard', query: { verify: '1' } }
  }

  return true
})

export default router
