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
        meta: { title: '首页', icon: 'HomeFilled', terminal: true }
      },
      {
        path: 'ledger',
        name: 'Ledger',
        component: () => import('@/views/ledger/index.vue'),
        meta: { title: '台账查看', icon: 'DataBoard', laboratoryScoped: true, terminal: true }
      },
      {
        path: 'inbound',
        name: 'Inbound',
        component: () => import('@/views/inbound/index.vue'),
        meta: { title: '化学品入库', icon: 'Download', laboratoryManager: true, laboratoryScoped: true }
      },
      {
        path: 'borrow',
        name: 'Borrow',
        component: () => import('@/views/borrow/index.vue'),
        meta: { title: '化学品领用', icon: 'Upload', laboratoryScoped: true, terminal: true }
      },
      {
        path: 'return',
        name: 'Return',
        component: () => import('@/views/return/index.vue'),
        meta: { title: '化学品归还', icon: 'Download', laboratoryScoped: true, terminal: true }
      },
      {
        path: 'outbound',
        redirect: to => ({ path: '/borrow', query: to.query }),
        meta: { hidden: true }
      },
      {
        path: 'records',
        name: 'Records',
        component: () => import('@/views/records/index.vue'),
        meta: { title: '出入库流水', icon: 'Tickets', laboratoryScoped: true }
      },
      {
        path: 'laboratory-members',
        name: 'LaboratoryMembers',
        component: () => import('@/views/laboratory-members/index.vue'),
        meta: { title: '实验室成员管理', icon: 'UserFilled', laboratoryManager: true, laboratoryScoped: true }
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
            meta: { title: '天平设置', icon: 'Setting', adminOnly: true, laboratoryScoped: true }
          },
          {
            path: 'users',
            name: 'UserList',
            component: () => import('@/views/user/index.vue'),
            meta: { title: '用户管理', icon: 'UserFilled', adminOnly: true }
          },
          {
            path: 'laboratories',
            name: 'Laboratories',
            component: () => import('@/views/laboratories/index.vue'),
            meta: { title: '实验室管理', icon: 'Collection', adminOnly: true }
          },
          {
            path: 'chemicals',
            name: 'ChemicalList',
            component: () => import('@/views/ledger/index.vue'),
            props: { manage: true },
            meta: { title: '台账管理', icon: 'Box', adminOnly: true, laboratoryScoped: true }
          },
          {
            path: 'categories',
            name: 'CategoryList',
            redirect: '/system/categories/kinds',
            meta: { title: '分类管理', icon: 'Collection', adminOnly: true },
            children: [
              {
                path: 'kinds', name: 'ChemicalKindCategories',
                component: () => import('@/views/category/index.vue'), props: { kind: 'kind' },
                meta: { title: '化学品种类分类', icon: 'Collection', adminOnly: true }
              },
              {
                path: 'hazards', name: 'ChemicalHazardCategories',
                component: () => import('@/views/category/index.vue'), props: { kind: 'hazard' },
                meta: { title: '化学品危险/管控分类', icon: 'Collection', adminOnly: true }
              }
            ]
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
let initialized = false

// 全局前置守卫：未登录只能访问公开页面
router.beforeEach(async (to) => {
  const userStore = useUserStore()
  document.title = to.meta.title ? `${to.meta.title} - 化学品智能管理系统` : '化学品智能管理系统'

  if (!initialized) {
    initialized = true
    try { await userStore.fetchUserInfo() }
    catch { /* 请求层处理会话失效，断网时保留凭据供重试。 */ }
  }

  // 1. 未登录
  if (!userStore.isLoggedIn) {
    if (to.meta.public) return true
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  // 2. 已登录还访问登录页，直接去首页
  if (to.path === '/login') return userStore.hasSession ? '/dashboard' : true

  // 3. 已登录但没有用户信息（比如刷新了页面），先用 token 拉取一次
  if (!userStore.hasSession) {
    try {
      await userStore.fetchUserInfo()
    } catch {
      // token 无效或过期：request.js 已经提示并清空状态，这里跳回登录页
      return { path: '/login', query: { redirect: to.fullPath } }
    }
  }

  if (userStore.isTerminal && !to.meta.terminal) return '/dashboard'

  // 4. 管理员页面做一层前端拦截；后端接口仍会再校验一次
  if (to.matched.some((record) => record.meta?.adminOnly) && !userStore.isAdmin) {
    return { path: '/dashboard' }
  }
  if (to.meta.laboratoryManager && !userStore.canManageMembers) return '/dashboard'

  // 页面内验证本次操作。个人会话进入业务页前同步人脸录入状态。
  if (!userStore.isTerminal && ['Inbound', 'Borrow', 'Return', 'LaboratoryMembers'].includes(to.name)) {
    try { await userStore.fetchUserInfo() }
    catch { return { path: '/dashboard' } }
    // 页面可进入；页面内验证后才开放操作，后端继续强制校验。
  }

  return true
})

export default router
