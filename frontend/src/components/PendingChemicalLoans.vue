<template>
  <el-card shadow="never" class="pending-card">
    <template #header>
      <div class="pending-header"><span>化学品领用状态 <el-tag type="danger">未归还 {{ total }} 瓶</el-tag></span><el-button :loading="loading" @click="refresh">刷新</el-button></div>
    </template>
    <el-alert v-if="failed" type="warning" :closable="false" show-icon title="领用状态更新失败，当前显示的是上次结果，请刷新重试。" />
    <el-table v-loading="loading" :data="items" :max-height="360" border row-class-name="pending-row" empty-text="当前没有未归还的化学品">
      <el-table-column label="状态" width="100"><template #default><el-tag type="danger" effect="dark">未归还</el-tag></template></el-table-column>
      <el-table-column prop="chemical_name" label="化学品" min-width="150" />
      <el-table-column prop="bottle_no" label="瓶号" min-width="150" />
      <el-table-column prop="specification" label="规格" min-width="100" />
      <el-table-column prop="purity" label="纯度" min-width="100" />
      <el-table-column prop="borrower_name" label="领用人" min-width="100" />
      <el-table-column label="领用时间" min-width="170"><template #default="{ row }">{{ formatDateTime(row.borrowed_at) }}</template></el-table-column>
      <el-table-column label="操作" width="90" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="goReturn(row)">办理归还</el-button></template></el-table-column>
    </el-table>
    <el-pagination v-if="total > 20" v-model:current-page="page" :page-size="20" :total="total" layout="total, prev, pager, next" class="pagination" @current-change="refresh" />
  </el-card>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getChemicalLoans } from '@/api/stock'
import { formatDateTime } from '@/utils/format'

const router = useRouter()
const items = ref([]), total = ref(0), page = ref(1), loading = ref(false), failed = ref(false)
let timer, alive = true, epoch = 0
async function refresh() {
  clearTimeout(timer)
  const version = ++epoch
  loading.value = true
  try {
    const data = await getChemicalLoans({ active_only: true, page: page.value, size: 20 })
    if (!alive || version !== epoch) return
    const lastPage = Math.max(1, Math.ceil(data.total / 20))
    if (page.value > lastPage) { page.value = lastPage; return await refresh() }
    items.value = data.items; total.value = data.total; failed.value = false
  } catch { if (alive && version === epoch) failed.value = true }
  finally {
    if (alive && version === epoch) {
      loading.value = false
      timer = setTimeout(refresh, 15000)
    }
  }
}
function goReturn(row) { router.push({ path: '/return', query: { chemical_id: row.chemical_id, bottle_no: row.bottle_no, loan_id: row.id } }) }
onMounted(refresh)
onUnmounted(() => { alive = false; epoch++; clearTimeout(timer) })
</script>

<style scoped>
.pending-card { margin-top: 20px; }
.pending-header { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.pagination { margin-top: 16px; justify-content: flex-end; }
:deep(.pending-row td.el-table__cell) { background: #fef0f0; color: #b42318; }
</style>
