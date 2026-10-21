<template>
  <div>
    <el-card shadow="never">
      <template #header>
        <span>欢迎使用化学品智能管理系统</span>
      </template>

      <el-descriptions v-if="userInfo" :column="2" border>
        <el-descriptions-item label="用户名">{{ userInfo.username }}</el-descriptions-item>
        <el-descriptions-item label="姓名">{{ userInfo.real_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="角色">
          <el-tag>{{ userStore.roleLabel }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="人脸录入">
          <el-tag :type="userInfo.face_registered ? 'success' : 'info'">
            {{ userInfo.face_registered ? '已录入' : '未录入' }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="注册时间">{{ userInfo.created_at }}</el-descriptions-item>
      </el-descriptions>
    </el-card>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useUserStore } from '@/store/user'

const userStore = useUserStore()
const userInfo = computed(() => userStore.userInfo)
</script>
