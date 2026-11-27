<template>
  <el-card shadow="never" class="pending-card">
    <template #header>
      <div class="pending-header">
        <div class="pending-title">
          <h2>{{ laboratoryId ? '当前实验室待归还' : userStore.isStudent ? '我的待归还' : '待归还' }}</h2>
          <el-tag v-if="hasLoaded" :type="total > 0 ? 'danger' : 'info'" class="pending-count">{{ total }} 瓶</el-tag>
        </div>
        <el-button
          v-if="total > 0 || expanded"
          :aria-expanded="expanded"
          aria-controls="pending-loan-list"
          @click="toggleExpanded"
        >
          {{ expanded ? '收起' : '查看全部' }}
        </el-button>
      </div>
    </template>
    <div id="pending-loan-list">
      <div v-if="failed" class="load-error" role="status">
        <span>{{ hasLoaded ? '待归还记录更新失败' : '暂时无法加载待归还记录' }}</span>
        <el-button link type="primary" :loading="loading" @click="refresh()">重试</el-button>
      </div>
      <el-table
        v-if="!failed || items.length"
        v-loading="loading"
        :data="items"
        border
        row-class-name="pending-row"
        :max-height="expanded ? 440 : undefined"
        :empty-text="hasLoaded ? '暂无待归还的试剂瓶' : '正在加载…'"
        class="pending-table"
      >
        <el-table-column prop="chemical_name" label="化学品" min-width="135" show-overflow-tooltip />
        <el-table-column prop="bottle_no" label="瓶号" min-width="210" show-overflow-tooltip />
        <el-table-column v-if="expanded" prop="specification" label="规格" min-width="90" show-overflow-tooltip />
        <el-table-column v-if="expanded" prop="purity" label="纯度" min-width="85" show-overflow-tooltip />
        <el-table-column v-if="laboratoryId || !userStore.isStudent" prop="borrower_name" label="领用人" min-width="90" show-overflow-tooltip />
        <el-table-column label="领用时间" min-width="155">
          <template #default="{ row }">{{ formatDateTime(row.borrowed_at).slice(0, 16) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="100" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="goReturn(row)">办理归还</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-if="expanded && total > pageSize"
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        class="pagination"
        @current-change="refresh()"
      />
    </div>
  </el-card>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getChemicalLoans } from '@/api/stock'
import { useUserStore } from '@/store/user'
import { formatDateTime } from '@/utils/format'

const router = useRouter()
const userStore = useUserStore()
const laboratoryId = computed(() => userStore.activeLaboratory?.id)
const previewSize = 5
const items = ref([]), total = ref(0), page = ref(1), loading = ref(false), failed = ref(false)
const hasLoaded = ref(false)
const expanded = ref(false)
const pageSize = computed(() => expanded.value ? 20 : previewSize)
let timer, alive = true, epoch = 0

async function refresh(showLoading = true) {
  clearTimeout(timer)
  const version = ++epoch
  if (showLoading) loading.value = true
  try {
    const query = laboratoryId.value ? { laboratory_id: laboratoryId.value } : { active_only: true }
    const data = await getChemicalLoans({ ...query, page: page.value, size: pageSize.value })
    if (!alive || version !== epoch) return
    const lastPage = Math.max(1, Math.ceil(data.total / pageSize.value))
    if (page.value > lastPage) {
      page.value = lastPage
      return await refresh(showLoading)
    }
    items.value = data.items
    total.value = data.total
    hasLoaded.value = true
    failed.value = false
  } catch { if (alive && version === epoch) failed.value = true }
  finally {
    if (alive && version === epoch) {
      loading.value = false
      timer = setTimeout(() => refresh(false), 15000)
    }
  }
}

function toggleExpanded() {
  if (expanded.value) items.value = page.value === 1 ? items.value.slice(0, previewSize) : []
  expanded.value = !expanded.value
  page.value = 1
  return refresh()
}

function goReturn(row) { router.push({ path: '/return', query: { chemical_id: row.chemical_id, bottle_no: row.bottle_no, loan_id: row.id } }) }
onMounted(refresh)
onUnmounted(() => { alive = false; epoch++; clearTimeout(timer) })
</script>

<style scoped>
.pending-card { min-width: 0; }
.pending-header { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.pending-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.pending-title h2 { margin: 0; font-size: inherit; font-weight: inherit; }
.pending-table :deep(.pending-row > .el-table__cell) {
  background-color: var(--el-color-danger-light-9);
  color: #b42318;
  --el-table-row-hover-bg-color: var(--el-color-danger-light-8);
}
.load-error { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; color: #80511e; }
.pagination { margin-top: 16px; justify-content: flex-end; }
</style>
