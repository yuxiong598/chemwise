<template>
  <div>
    <el-card shadow="never" class="search-card">
      <el-form :inline="true" :model="query" @submit.prevent>
        <el-form-item label="关键字">
          <el-input
            v-model.trim="query.keyword"
            placeholder="中文名 / 英文名 / CAS 号"
            clearable
            style="width: 240px"
            @keyup.enter="handleSearch"
          />
        </el-form-item>

        <el-form-item label="分类">
          <el-select
            v-model="query.category_id"
            placeholder="全部分类"
            clearable
            style="width: 160px"
          >
            <el-option v-for="c in categories" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
        </el-form-item>

        <el-form-item label="只看低库存">
          <el-switch v-model="query.low_stock" />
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
          <span>化学品信息</span>
          <el-button type="primary" :icon="Plus" @click="openCreate">新增化学品</el-button>
        </div>
      </template>

      <el-table
        v-loading="loading"
        :data="list"
        border
        stripe
        size="small"
        empty-text="暂无化学品，点击右上角新增"
      >
        <el-table-column label="化学品" min-width="180">
          <template #default="{ row }">
            <div class="chem-name">{{ row.chinese_name }}</div>
            <div v-if="row.english_name" class="chem-en">{{ row.english_name }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="cas_no" label="CAS 号" width="110" />
        <el-table-column prop="category_name" label="分类" width="90" />
        <el-table-column label="危险/管控分类" min-width="180">
          <template #default="{ row }">
            <el-space wrap v-if="row.hazard_categories?.length"><el-tag v-for="item in row.hazard_categories" :key="item.id" type="danger" size="small">{{ item.name }}</el-tag></el-space>
            <span v-else>未标注</span>
          </template>
        </el-table-column>
        <el-table-column label="规格 / 纯度" width="120">
          <template #default="{ row }">
            {{ row.specification || '-' }} / {{ row.purity || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="库存（带瓶）" width="120" align="right">
          <template #default="{ row }">{{ formatWeight(row.stock) }}</template>
        </el-table-column>
        <el-table-column label="最低库存（带瓶）" width="140" align="right">
          <template #default="{ row }">{{ formatWeight(row.min_stock) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.is_low_stock" type="danger" effect="light">库存不足</el-tag>
            <el-tag v-else type="success" effect="light">正常</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button link type="danger" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="query.page"
          v-model:page-size="query.size"
          :page-sizes="[10, 20, 50]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @change="fetchList"
        />
      </div>
    </el-card>

    <ChemicalForm
      v-model="dialogVisible"
      :chemical="editingChemical"
      :categories="categories"
      @success="fetchList"
    />
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'
import { deleteChemical, getChemicals } from '@/api/chemical'
import { getCategories } from '@/api/category'
import { formatWeight } from '@/utils/format'
import ChemicalForm from './ChemicalForm.vue'

const loading = ref(false)
const list = ref([])
const total = ref(0)
const categories = ref([])
const dialogVisible = ref(false)
const editingChemical = ref(null)

const query = reactive({
  page: 1,
  size: 10,
  keyword: '',
  category_id: null,
  low_stock: false
})

async function fetchList() {
  loading.value = true
  try {
    // 只把有值的筛选条件传给后端；low_stock 为 false 时不传，避免变成“只看正常库存”
    const params = { page: query.page, size: query.size }
    if (query.keyword) params.keyword = query.keyword
    if (query.category_id) params.category_id = query.category_id
    if (query.low_stock) params.low_stock = true

    const data = await getChemicals(params)
    list.value = data.items || []
    total.value = data.total || 0
  } catch {
    // 错误提示已由 request.js 统一弹出
  } finally {
    loading.value = false
  }
}

async function fetchCategories() {
  try {
    categories.value = await getCategories()
  } catch {
    // 错误提示已由 request.js 统一弹出
  }
}

function handleSearch() {
  query.page = 1
  fetchList()
}

function handleReset() {
  query.keyword = ''
  query.category_id = null
  query.low_stock = false
  query.page = 1
  fetchList()
}

function openCreate() {
  editingChemical.value = null
  dialogVisible.value = true
}

function openEdit(row) {
  editingChemical.value = row
  dialogVisible.value = true
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除「${row.chinese_name}」吗？删除后列表不再显示，历史出入库记录仍保留。`,
      '提示',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return // 点了取消
  }

  try {
    await deleteChemical(row.id)
    ElMessage.success('化学品已删除')
    // 当前页最后一条被删掉时，回到上一页
    if (list.value.length === 1 && query.page > 1) {
      query.page -= 1
    }
    await fetchList()
  } catch {
    // 错误提示已由 request.js 统一弹出
  }
}

onMounted(() => {
  fetchCategories()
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
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.chem-name {
  color: #303133;
}

.chem-en {
  margin-top: 2px;
  color: #909399;
  font-size: 12px;
  line-height: 1.2;
}
</style>
