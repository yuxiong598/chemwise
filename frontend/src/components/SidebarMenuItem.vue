<template>
  <el-sub-menu v-if="item.children?.length" :index="item.path">
    <template #title><el-icon><component :is="icons[item.icon]" /></el-icon><span>{{ item.title }}</span></template>
    <SidebarMenuItem v-for="child in item.children" :key="child.path" :item="child" :icons="icons" />
  </el-sub-menu>
  <el-menu-item v-else :index="item.path">
    <el-icon><component :is="icons[item.icon]" /></el-icon><template #title><span class="menu-label" :title="item.title">{{ item.title }}</span></template>
  </el-menu-item>
</template>
<script setup>
defineProps({ item: { type: Object, required: true }, icons: { type: Object, required: true } })
</script>
<style scoped>
.menu-label { white-space: normal; line-height: 1.5; min-width: 0; }
</style>
