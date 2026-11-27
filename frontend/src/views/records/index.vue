<template>
  <div>
    <el-card shadow="never" class="search-card">
      <el-form :inline="true" :model="query" @submit.prevent>
        <el-form-item label="类型">
          <el-select v-model="query.type" placeholder="全部" clearable style="width: 120px">
            <el-option label="入库" value="in" />
            <el-option label="出库" value="out" />
          </el-select>
        </el-form-item>

        <el-form-item label="化学品">
          <el-select
            v-model="query.chemical_id"
            placeholder="全部品种"
            clearable
            filterable
            style="width: 200px"
          >
            <el-option
              v-for="c in chemicals"
              :key="c.id"
              :label="chemicalLabel(c)"
              :value="c.id"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="操作人">
          <el-input
            v-model.trim="query.operator_keyword"
            placeholder="姓名 / 账号 / 学号工号"
            clearable
            maxlength="50"
            style="width: 210px"
            @keyup.enter="handleSearch"
          />
        </el-form-item>

        <el-form-item label="日期">
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            style="width: 250px"
          />
        </el-form-item>

        <el-form-item label="关键字">
          <el-input
            v-model.trim="query.keyword"
            placeholder="瓶码 / 名称 / CAS"
            clearable
            style="width: 180px"
            @keyup.enter="handleSearch"
          />
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :icon="Search" @click="handleSearch">查询</el-button>
          <el-button :icon="Refresh" @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>出入库流水</span>
          <div>
            <el-button :disabled="!selectedRows.length || exporting || loading" @click="clearSelection">清空选择</el-button>
            <el-button type="primary" :icon="Download" :disabled="!selectedRows.length || loading" :loading="exporting" @click="handleExport(true)">
              导出所选（{{ selectedRows.length }} 条）
            </el-button>
            <el-button :disabled="loading || exporting || !total" @click="handleExport(false)">导出全部筛选结果</el-button>
          </div>
        </div>
      </template>

      <el-table
        ref="tableRef"
        v-loading="loading"
        :data="list"
        row-key="id"
        border
        stripe
        size="small"
        empty-text="暂无出入库流水"
        @selection-change="selectedRows = $event"
      >
        <el-table-column type="selection" width="48" fixed="left" :reserve-selection="true" />
        <el-table-column label="类型" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="row.type === 'in' ? 'success' : 'warning'" effect="light">
              {{ row.type === 'in' ? '入库' : '出库' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="bottle_no" label="瓶码" min-width="150" />
        <el-table-column prop="chemical_name" label="化学品名称" min-width="120" />
        <el-table-column prop="cas_no" label="CAS 号" width="120" />
        <el-table-column prop="operator_name" label="操作人员" width="110" />
        <el-table-column label="入库量（带瓶）" width="120" align="right">
          <template #default="{ row }">
            {{ row.type === 'in' ? formatWeight(row.quantity) : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="出库前（带瓶）" width="120" align="right">
          <template #default="{ row }">
            {{ row.type === 'out' ? formatWeight(row.weight_before) : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="出库后（带瓶）" width="120" align="right">
          <template #default="{ row }">
            {{ row.type === 'out' ? formatWeight(row.weight_after) : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="出库量（差值）" width="110" align="right">
          <template #default="{ row }">
            {{ row.type === 'out' ? formatWeight(row.quantity) : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="未登记损耗" width="110" align="right">
          <template #default="{ row }">
            {{ row.type === 'out' ? formatWeight(row.loss_weight) : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="空瓶残余" width="100" align="right">
          <template #default="{ row }">
            {{ row.type === 'out' ? formatWeight(row.residual_weight) : '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="purpose" label="用途" min-width="140" show-overflow-tooltip />
        <el-table-column label="操作时间" width="170">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="size"
          :page-sizes="[10, 20, 50]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @change="fetchList"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Download, Refresh, Search } from '@element-plus/icons-vue'
import { getChemicals } from '@/api/chemical'
import { exportSelectedStockRecords, exportStockRecords, getStockRecords } from '@/api/stock'
import { downloadBlob } from '@/utils/download'
import { useUserStore } from '@/store/user'
import { formatDateTime, formatWeight } from '@/utils/format'

const loading = ref(false)
const exporting = ref(false)
const list = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(10)
const chemicals = ref([])
const dateRange = ref([])
const tableRef = ref()
const selectedRows = ref([])
const userStore = useUserStore()
let listRequest = 0
let lastFilterKey = null
let appliedFilters = {}

function clearSelection() {
  tableRef.value?.clearSelection()
  selectedRows.value = []
}

const query = reactive({
  type: '',
  chemical_id: null,
  operator_keyword: '',
  keyword: ''
})

function chemicalLabel(chemical) {
  const parts = [chemical.chinese_name]
  if (chemical.cas_no) parts.push(chemical.cas_no)
  return parts.join(' / ')
}

function buildParams() {
  const params = {}
  if (query.type) params.type = query.type
  if (query.chemical_id) params.chemical_id = query.chemical_id
  if (query.operator_keyword) params.operator_keyword = query.operator_keyword
  if (query.keyword) params.keyword = query.keyword
  if (dateRange.value?.length === 2) {
    params.start_date = dateRange.value[0]
    params.end_date = dateRange.value[1]
  }
  return params
}

async function fetchList() {
  const params = buildParams()
  const filterKey = JSON.stringify(params)
  // 筛选范围变化时清空旧选择；单纯翻页或修改每页条数则保留。
  if (lastFilterKey !== filterKey) clearSelection()
  lastFilterKey = filterKey
  const requestId = ++listRequest
  loading.value = true
  try {
    const data = await getStockRecords({ ...params, page: page.value, size: size.value })
    if (requestId !== listRequest) return
    list.value = data.items || []
    total.value = data.total || 0
    appliedFilters = params
  } catch {
    // request.js 已提示
  } finally {
    if (requestId === listRequest) loading.value = false
  }
}

async function fetchChemicals() {
  try {
    const data = await getChemicals({ page: 1, size: 100 })
    chemicals.value = data.items || []
  } catch {
    // request.js 已提示
  }
}

function handleSearch() {
  clearSelection()
  page.value = 1
  fetchList()
}

function handleReset() {
  clearSelection()
  query.type = ''
  query.chemical_id = null
  query.operator_keyword = ''
  query.keyword = ''
  dateRange.value = []
  page.value = 1
  fetchList()
}

async function handleExport(selectedOnly) {
  if (exporting.value) return
  const recordIds = selectedRows.value.map((row) => row.id)
  if (selectedOnly && (!recordIds.length || recordIds.length > 1000)) {
    ElMessage.warning('请选择 1–1000 条日志后导出')
    return
  }
  const params = appliedFilters
  const laboratory = userStore.activeLaboratory
  if (!selectedOnly) {
    try {
      const scope = laboratory ? `「${laboratory.name}」` : '当前范围'
      await ElMessageBox.confirm(`将导出${scope}已应用筛选条件下的全部日志，包含其他分页。是否继续？`, '导出范围确认', {
        confirmButtonText: '导出全部筛选结果', cancelButtonText: '取消', type: 'warning'
      })
    } catch { return }
  }
  if (exporting.value || loading.value || params !== appliedFilters || laboratory?.id !== userStore.activeLaboratory?.id) return
  exporting.value = true
  try {
    const response = selectedOnly
      ? await exportSelectedStockRecords(recordIds)
      : await exportStockRecords(params)
    const stamp = new Date().toISOString().slice(0, 10)
    downloadBlob(response, `出入库记录_${stamp}.xlsx`)
    ElMessage.success('导出已开始')
  } catch {
    // request.js 已提示
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  fetchChemicals()
  fetchList()
})
</script>

<style scoped>
.search-card {
  margin-bottom: 16px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
