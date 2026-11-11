<template>
  <el-container class="layout">
    <!-- 侧边栏 -->
    <el-aside :width="collapsed ? '64px' : '210px'" class="aside">
      <div class="logo">
        <el-icon :size="22"><Histogram /></el-icon>
        <span v-show="!collapsed" class="logo-text">化学品管理系统</span>
      </div>

      <!-- 导航完成后同步高亮；取消离开时仍高亮原页面 -->
      <el-menu
        ref="menuRef"
        :default-active="route.path"
        @select="navigateMenu"
        :collapse="collapsed"
        :collapse-transition="false"
        background-color="#001529"
        text-color="#bfcbd9"
        active-text-color="#409eff"
      >
        <template v-for="item in menuList" :key="item.path">
          <!-- 有子菜单的分组（如系统管理） -->
          <el-sub-menu v-if="item.children && item.children.length" :index="item.path">
            <template #title>
              <el-icon><component :is="icons[item.icon]" /></el-icon>
              <span>{{ item.title }}</span>
            </template>
            <el-menu-item v-for="child in item.children" :key="child.path" :index="child.path">
              <el-icon><component :is="icons[child.icon]" /></el-icon>
              <template #title>{{ child.title }}</template>
            </el-menu-item>
          </el-sub-menu>

          <!-- 普通菜单项 -->
          <el-menu-item v-else :index="item.path">
            <el-icon><component :is="icons[item.icon]" /></el-icon>
            <template #title>{{ item.title }}</template>
          </el-menu-item>
        </template>
      </el-menu>
    </el-aside>

    <el-container>
      <!-- 顶部栏 -->
      <el-header class="header">
        <div class="header-left">
          <el-icon class="collapse-btn" :size="20" @click="collapsed = !collapsed">
            <Expand v-if="collapsed" />
            <Fold v-else />
          </el-icon>
          <el-breadcrumb separator="/">
            <el-breadcrumb-item v-for="item in breadcrumbs" :key="item.path">
              {{ item.title }}
            </el-breadcrumb-item>
          </el-breadcrumb>
        </div>

        <el-dropdown trigger="click" @command="handleCommand">
          <span class="user-info">
            <el-avatar :size="30" :icon="UserFilled" />
            <span class="user-name">{{ userStore.userInfo?.real_name || userStore.userInfo?.username }}</span>
            <el-tag size="small" effect="plain">{{ userStore.roleLabel }}</el-tag>
            <el-icon><ArrowDown /></el-icon>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="logout" :icon="SwitchButton">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>

      <!-- 主内容区 -->
      <el-main class="main">
        <router-view />
      </el-main>
      <SiteFooter />
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowDown,
  Box,
  Collection,
  DataBoard,
  Download,
  Expand,
  Fold,
  Histogram,
  HomeFilled,
  Setting,
  SwitchButton,
  Tickets,
  Upload,
  UserFilled
} from '@element-plus/icons-vue'
import { useUserStore } from '@/store/user'
import SiteFooter from '@/components/SiteFooter.vue'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const collapsed = ref(false)
const menuRef = ref()
let navigating = false
async function navigateMenu(path) {
  if (!navigating) {
    navigating = true
    try { await router.push(path) } finally { navigating = false }
  }
  await nextTick()
  menuRef.value?.updateActiveIndex(route.path)
}

// 菜单里用到的图标，按路由 meta.icon 的名字取
const icons = { HomeFilled, DataBoard, Download, Upload, Tickets, Setting, Box, Collection, UserFilled }

// 侧边栏菜单：取 MainLayout 下的子路由自动生成，支持一级菜单 + 分组（系统管理）
const menuList = computed(() => {
  const layoutRoute = router.options.routes.find((r) => r.path === '/')
  const children = layoutRoute?.children || []

  return children
    .filter((child) => !child.meta?.adminOnly || userStore.isAdmin)
    .map((child) => {
      // 有 children 的路由渲染成 el-sub-menu
      if (child.children?.length) {
        return {
          path: `/${child.path}`,
          title: child.meta?.title,
          icon: child.meta?.icon,
          children: child.children
            .filter((sub) => !sub.meta?.adminOnly || userStore.isAdmin)
            .map((sub) => ({
              path: `/${child.path}/${sub.path}`,
              title: sub.meta?.title,
              icon: sub.meta?.icon
            }))
        }
      }
      return {
        path: `/${child.path}`,
        title: child.meta?.title,
        icon: child.meta?.icon
      }
    })
})

// 面包屑：取当前匹配到的路由里带 title 的部分（首页 / 系统管理 / 化学品信息）
const breadcrumbs = computed(() =>
  route.matched
    .filter((record) => record.meta?.title)
    .map((record) => ({ path: record.path, title: record.meta.title }))
)

async function handleCommand(command) {
  if (command !== 'logout') return
  try {
    await ElMessageBox.confirm('确定要退出登录吗？', '提示', {
      type: 'warning',
      confirmButtonText: '退出',
      cancelButtonText: '取消'
    })
  } catch {
    return // 点了取消
  }
  if (['Inbound', 'Outbound'].includes(route.name)) {
    const failure = await router.push('/dashboard')
    if (failure) return
  }
  userStore.logout()
  ElMessage.success('已退出登录')
  router.replace('/login')
}
</script>

<style scoped>
.layout {
  height: 100%;
}

.aside {
  background-color: #001529;
  transition: width 0.2s;
  overflow-x: hidden;
}

.aside .el-menu {
  border-right: none;
}

.logo {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #fff;
  font-weight: 600;
  white-space: nowrap;
}

.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background-color: #fff;
  box-shadow: 0 1px 4px rgba(0, 21, 41, 0.08);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
}

.collapse-btn {
  cursor: pointer;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  outline: none;
}

.user-name {
  font-size: 14px;
  color: #303133;
}

.main {
  padding: 20px;
}
</style>
