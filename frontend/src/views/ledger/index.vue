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

        <el-form-item label="种类分类">
          <el-select v-model="query.category_id" placeholder="全部分类" clearable style="width: 160px">
            <el-option v-for="c in categories" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
        </el-form-item>

        <el-form-item label="危险/管控分类">
          <el-select v-model="query.hazard_category_ids" multiple clearable collapse-tags collapse-tags-tooltip placeholder="全部（多选任一匹配）" style="width: 240px">
            <el-option v-for="item in hazardCategories" :key="item.id" :label="item.name" :value="item.id" />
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
          <span>{{ canManage ? '台账管理' : '化学品台账' }}</span>
          <el-button v-if="canManage" type="primary" :icon="Plus" @click="openChemicalForm()">
            新增化学品
          </el-button>
        </div>
      </template>

      <el-table
        v-loading="loading"
        :data="list"
        row-key="id"
        border
        stripe
        size="small"
        empty-text="暂无化学品"
        @expand-change="handleExpand"
      >
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="bottle-panel">
              <div v-if="stockCheckLoading[row.id]" class="bottle-loading">
                <el-icon class="is-loading"><Loading /></el-icon>
                正在核对库存…
              </div>

              <el-alert
                v-else-if="stockCheckMap[row.id]"
                class="stock-check"
                :type="Math.abs(stockCheckMap[row.id].diff) < 0.0001 ? 'success' : 'warning'"
                :closable="false"
                show-icon
              >
                <template #title>
                  <span v-if="userStore.activeLaboratory">
                    当前实验室按瓶汇总 {{ formatWeight(stockCheckMap[row.id].stock_bottles) }}
                  </span>
                  <span v-else>
                    库存对账：缓存 {{ formatWeight(stockCheckMap[row.id].stock_cached) }}
                    / 按瓶汇总 {{ formatWeight(stockCheckMap[row.id].stock_bottles) }}
                    / 差异 {{ signedWeight(stockCheckMap[row.id].diff) }}
                  </span>
                  <el-button
                    v-if="!userStore.activeLaboratory && userStore.isAdmin && Math.abs(stockCheckMap[row.id].diff) >= 0.0001"
                    link
                    type="primary"
                    :loading="recalcLoading[row.id]"
                    @click="handleRecalc(row.id)"
                  >
                    按瓶重算
                  </el-button>
                </template>
              </el-alert>

              <div v-if="bottleLoading[row.id]" class="bottle-loading">
                <el-icon class="is-loading"><Loading /></el-icon>
                正在加载瓶信息…
              </div>

              <template v-else>
                <el-table
                  v-if="(bottleMap[row.id] || []).length"
                  :data="bottleMap[row.id]"
                  size="small"
                  border
                >
                  <el-table-column prop="bottle_no" label="瓶号" min-width="150" />
                  <el-table-column label="皮重（参考）" width="110" align="right">
                    <template #default="{ row: bottle }">{{ formatWeight(bottle.tare_weight) }}</template>
                  </el-table-column>
                  <el-table-column label="当前毛重（带瓶）" width="140" align="right">
                    <template #default="{ row: bottle }">{{ formatWeight(bottle.current_weight) }}</template>
                  </el-table-column>
                  <el-table-column label="参考净量" width="110" align="right">
                    <template #default="{ row: bottle }">{{ formatWeight(bottle.net_weight) }}</template>
                  </el-table-column>
                  <el-table-column label="状态" width="100" align="center">
                    <template #default="{ row: bottle }">
                      <el-tag :type="bottleStatusType[bottle.status]" effect="light">
                        {{ bottleStatusLabel[bottle.status] }}
                      </el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column label="最近更新" min-width="170">
                    <template #default="{ row: bottle }">{{ formatDateTime(bottle.updated_at) }}</template>
                  </el-table-column>
                  <el-table-column v-if="canManage" label="操作" width="130" fixed="right">
                    <template #default="{ row: bottle }">
                      <span v-if="bottle.status === 'borrowed'" class="chem-en">归还后可操作</span>
                      <template v-else>
                        <el-button link type="primary" @click="openBottleForm(bottle)">编辑</el-button>
                        <el-button link type="danger" @click="removeBottle(bottle)">删除</el-button>
                      </template>
                    </template>
                  </el-table-column>
                </el-table>

                <el-empty v-else description="该品种暂无瓶记录，先做一次入库" :image-size="60" />
              </template>
            </div>
          </template>
        </el-table-column>

        <el-table-column prop="cas_no" label="CAS 号" width="120" />
        <el-table-column label="化学品" min-width="180">
          <template #default="{ row }">
            <div class="chem-name">{{ row.chinese_name }}</div>
            <div v-if="row.english_name" class="chem-en">{{ row.english_name }}</div>
          </template>
        </el-table-column>
        <el-table-column label="危险/管控分类" min-width="180">
          <template #default="{ row }">
            <div class="hazard-tags" v-if="row.hazard_categories?.length"><el-tag v-for="item in row.hazard_categories" :key="item.id" type="danger" size="small">{{ item.name }}</el-tag></div>
            <span v-else class="chem-en">未标注</span>
          </template>
        </el-table-column>
        <el-table-column prop="category_name" label="种类分类" width="100" />
        <el-table-column label="规格 / 纯度" width="130">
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
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.is_low_stock" type="danger" effect="light">库存不足</el-tag>
            <el-tag v-else type="success" effect="light">正常</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <template v-if="canManage">
              <el-button link type="primary" @click="openChemicalForm(row)">编辑</el-button>
              <el-button link type="danger" @click="removeChemical(row)">删除</el-button>
            </template>
            <template v-else>
              <el-button v-if="userStore.isAdmin" link type="primary" @click="goInbound(row)">入库</el-button>
              <el-button link type="primary" @click="goOutbound(row)">领用</el-button>
            </template>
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

    <template v-if="canManage">
      <ChemicalForm
        v-model="chemicalFormVisible"
        :chemical="editingChemical"
        :categories="categories"
        :hazard-categories="hazardCategories"
        @success="refreshChemical"
      />
      <BottleForm
        v-model="bottleFormVisible"
        :bottle="editingBottle"
        :status-labels="bottleStatusLabel"
        @success="refreshChemical"
      />
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Loading, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { deleteChemical, getChemicals, getStockCheck, recalcStock } from '@/api/chemical'
import { getCategories } from '@/api/category'
import { getHazardCategories } from '@/api/hazardCategory'
import { deleteBottle, getChemicalBottles } from '@/api/bottle'
import { useUserStore } from '@/store/user'
import { formatDateTime, formatWeight } from '@/utils/format'
import ChemicalForm from '@/views/chemical/ChemicalForm.vue'
import BottleForm from './BottleForm.vue'

const props = defineProps({ manage: Boolean })
const router = useRouter()
const userStore = useUserStore()
const canManage = computed(() => props.manage && userStore.isAdmin)

const loading = ref(false)
const list = ref([])
const total = ref(0)
const categories = ref([])
const hazardCategories = ref([])
const chemicalFormVisible = ref(false)
const editingChemical = ref(null)
const bottleFormVisible = ref(false)
const editingBottle = ref(null)
let listRequest = 0

const bottleMap = reactive({})
const bottleLoading = reactive({})
const stockCheckMap = reactive({})
const stockCheckLoading = reactive({})
const recalcLoading = reactive({})

const bottleStatusLabel = {
  in_stock: '在库',
  borrowed: '领用中',
  empty: '已用完',
  scrapped: '已报废'
}
const bottleStatusType = {
  in_stock: 'success',
  borrowed: 'danger',
  empty: 'info',
  scrapped: 'danger'
}

const query = reactive({
  page: 1,
  size: 10,
  keyword: '',
  category_id: null,
  hazard_category_ids: [],
  low_stock: false
})

async function fetchList() {
  const requestId = ++listRequest
  loading.value = true
  try {
    const params = { page: query.page, size: query.size }
    if (query.keyword) params.keyword = query.keyword
    if (query.category_id) params.category_id = query.category_id
    if (query.hazard_category_ids.length) params.hazard_category_ids = query.hazard_category_ids
    if (query.low_stock) params.low_stock = true
    if (userStore.activeLaboratory && !props.manage) params.inventory_only = true

    const data = await getChemicals(params)
    if (requestId !== listRequest) return
    list.value = data.items || []
    total.value = data.total || 0
    const lastPage = Math.max(1, Math.ceil(total.value / query.size))
    if (query.page > lastPage) query.page = lastPage
  } catch {
    // request.js 已提示
  } finally {
    if (requestId === listRequest) loading.value = false
  }
}

async function fetchCategories() {
  try {
    categories.value = await getCategories()
  } catch {
    // request.js 已提示
  }
}

async function loadBottles(chemicalId) {
  bottleLoading[chemicalId] = true
  try {
    bottleMap[chemicalId] = await getChemicalBottles(chemicalId)
  } catch {
    bottleMap[chemicalId] = []
  } finally {
    bottleLoading[chemicalId] = false
  }
}

async function loadStockCheck(chemicalId) {
  stockCheckLoading[chemicalId] = true
  try {
    stockCheckMap[chemicalId] = await getStockCheck(chemicalId)
  } catch {
    // request.js 已提示
  } finally {
    stockCheckLoading[chemicalId] = false
  }
}

function handleExpand(row, expandedRows) {
  if (expandedRows.includes(row)) {
    loadBottles(row.id)
    loadStockCheck(row.id)
  }
}

async function handleRecalc(chemicalId) {
  if (recalcLoading[chemicalId]) return
  recalcLoading[chemicalId] = true
  try {
    const data = await recalcStock(chemicalId)
    ElMessage.success(`库存已按瓶重算，差异 ${signedWeight(data.diff)}`)
    await refreshChemical(chemicalId)
  } catch {
    // request.js 已提示
  } finally {
    recalcLoading[chemicalId] = false
  }
}

function openChemicalForm(chemical = null) {
  editingChemical.value = chemical
  chemicalFormVisible.value = true
}

function openBottleForm(bottle) {
  editingBottle.value = bottle
  bottleFormVisible.value = true
}

async function refreshChemical(chemicalId) {
  const requests = [fetchList()]
  if (chemicalId != null && chemicalId in stockCheckMap) {
    requests.push(loadStockCheck(chemicalId))
  }
  if (chemicalId != null && chemicalId in bottleMap) {
    requests.push(loadBottles(chemicalId))
  }
  await Promise.all(requests)
}

async function removeChemical(chemical) {
  if (!await confirmDelete(
    `确定删除「${chemical.chinese_name}」吗？该品种及其试剂瓶将从所有实验室的台账移除，历史记录仍保留。`
  )) return

  try {
    await deleteChemical(chemical.id)
    delete bottleMap[chemical.id]
    delete stockCheckMap[chemical.id]
    ElMessage.success('化学品已删除')
    await fetchList()
  } catch {
    // request.js 已提示
  }
}

async function removeBottle(bottle) {
  if (!await confirmDelete(
    `确定删除试剂瓶「${bottle.bottle_no}」吗？删除后会重新汇总该品种的库存，历史记录仍保留。`
  )) return

  try {
    await deleteBottle(bottle.chemical_id, bottle.id)
    ElMessage.success('试剂瓶已删除')
    await refreshChemical(bottle.chemical_id)
  } catch {
    // request.js 已提示
  }
}

function confirmDelete(message) {
  return ElMessageBox.confirm(message, '确认删除', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).then(() => true, () => false)
}

function signedWeight(value) {
  const num = Number(value) || 0
  return `${num > 0 ? '+' : ''}${formatWeight(num)}`
}

function handleSearch() {
  query.page = 1
  fetchList()
}

function handleReset() {
  query.keyword = ''
  query.category_id = null
  query.hazard_category_ids = []
  query.low_stock = false
  query.page = 1
  fetchList()
}

function goInbound(row) {
  router.push({ path: '/inbound', query: { chemical_id: row.id } })
}

function goOutbound(row) {
  router.push({ path: '/borrow', query: { chemical_id: row.id } })
}

onMounted(() => {
  fetchCategories()
  getHazardCategories().then(items => { hazardCategories.value = items }).catch(() => {})
  fetchList()
})
</script>

<style scoped>
.hazard-tags { display: flex; flex-wrap: wrap; gap: 4px; }
.search-card {
  margin-bottom: 16px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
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

.bottle-panel {
  padding: 8px 24px 12px 48px;
  background: #fafafa;
}

.bottle-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #909399;
  font-size: 13px;
  padding: 12px 0;
}

.stock-check {
  margin-bottom: 10px;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
