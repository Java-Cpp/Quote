<template>
  <div class="deals-page">
    <div class="page-head">
      <div>
        <div class="page-title">成交明细</div>
        <div class="page-sub">
          历史成交逐笔列表：每笔含未税单价、含税单价、未税总价与含税总价，
          支持按供应商、材料、表面处理、形态、数量区间与料号筛选；点击行首箭头可展开计价依据。
        </div>
      </div>
      <div class="head-actions">
        <el-button :loading="loading" @click="load"><el-icon><Refresh /></el-icon> 刷新</el-button>
        <el-button :disabled="!filtered.length" @click="exportCsv"><el-icon><Download /></el-icon> 导出 CSV</el-button>
      </div>
    </div>

    <div class="stat-row">
      <div class="stat-card">
        <div class="stat-label">成交笔数</div>
        <div class="stat-value">{{ summary.count }}<span class="stat-unit">笔</span></div>
        <div class="stat-sub">共 {{ rows.length }} 笔，当前筛选 {{ summary.count }} 笔</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">数量合计</div>
        <div class="stat-value">{{ fmtNum(summary.quantity) }}<span class="stat-unit">件</span></div>
        <div class="stat-sub">当前筛选范围内采购数量之和</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">未税总价合计</div>
        <div class="stat-value">¥{{ fmtMoney(summary.amount) }}</div>
        <div class="stat-sub">未税单价 × 数量的合计</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">含税总价合计</div>
        <div class="stat-value">¥{{ fmtMoney(summary.amountIncl) }}</div>
        <div class="stat-sub">含税单价 × 数量的合计</div>
      </div>
    </div>

    <el-card shadow="never" class="filter-card">
      <el-form :inline="true" class="filters" @submit.prevent>
        <el-form-item label="供应商">
          <el-select v-model="filters.supplier" clearable placeholder="全部" style="width: 132px">
            <el-option v-for="s in supplierOptions" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
        <el-form-item label="材料">
          <el-select v-model="filters.material" clearable placeholder="全部" style="width: 128px">
            <el-option v-for="m in materialOptions" :key="m" :label="m" :value="m" />
          </el-select>
        </el-form-item>
        <el-form-item label="表面处理">
          <el-select v-model="filters.surface" clearable placeholder="全部" style="width: 210px">
            <el-option v-for="s in surfaceOptions" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
        <el-form-item label="形态">
          <el-select v-model="filters.shape" clearable placeholder="全部" style="width: 128px">
            <el-option label="圆" value="圆" />
            <el-option label="方" value="方" />
            <el-option label="钣金" value="__SHEET__" />
          </el-select>
        </el-form-item>
        <el-form-item label="数量区间">
          <el-select v-model="filters.qtyBand" clearable placeholder="全部" style="width: 118px">
            <el-option label="1 件" value="1" />
            <el-option label="2-3 件" value="2-3" />
            <el-option label="4-8 件" value="4-8" />
            <el-option label="9 件及以上" value="9+" />
          </el-select>
        </el-form-item>
        <el-form-item label="料号">
          <el-input v-model="filters.keyword" clearable placeholder="搜索料号，如 S-A26115195F1-001" style="width: 230px" />
        </el-form-item>
        <el-form-item>
          <el-button @click="resetFilters">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never" class="table-card">
      <div class="table-head">
        <div>
          <span class="sec-title">成交明细（{{ filtered.length }} 笔）</span>
          <span class="muted-note">点击行首箭头可展开计价依据（材料计价口径 / 重量口径 / 表面处理口径 / 报价与含税价）</span>
        </div>
        <el-tag v-if="filters.supplier" size="small" type="warning" effect="plain">供应商：{{ filters.supplier }}</el-tag>
      </div>
      <el-table
        :data="paged"
        border
        size="small"
        v-loading="loading"
        row-key="id"
        :default-sort="{ prop: 'ordered_at', order: 'ascending' }"
        @sort-change="onSort"
      >
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="expand-grid">
              <div class="ex-item"><span>报价单价</span><b>{{ row.quote_price != null ? '¥' + fmtMoney(row.quote_price) + ' / 件' : '-' }}</b></div>
              <div class="ex-item"><span>含税单价</span><b>{{ row.price_incl_tax != null ? '¥' + fmtMoney(row.price_incl_tax) + ' / 件' : '-' }}</b></div>
              <div class="ex-item"><span>毛坯重量</span><b>{{ row.material_weight_kg != null ? fmtNum(row.material_weight_kg) + ' kg' : '-' }}</b></div>
              <div class="ex-item"><span>材料计价口径</span><b>{{ row.material_price_basis || '-' }}</b></div>
              <div class="ex-item wide"><span>重量口径</span><b>{{ row.weight_basis || '-' }}</b></div>
              <div class="ex-item wide"><span>表面处理口径</span><b>{{ row.surface_basis || '-' }}</b></div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="ordered_at" label="采购日期" width="92" sortable />
        <el-table-column prop="supplier" label="供应商" width="70" />
        <el-table-column prop="part_no" label="料号" min-width="170" show-overflow-tooltip sortable />
        <el-table-column prop="shape" label="形态" width="86" align="center">
          <template #default="{ row }"><span class="nowrap">{{ row.shape || '钣金' }}</span></template>
        </el-table-column>
        <el-table-column prop="spec" label="规格" min-width="132" show-overflow-tooltip>
          <template #default="{ row }"><span class="nowrap">{{ row.spec || '-' }}</span></template>
        </el-table-column>
        <el-table-column prop="quantity" label="数量" width="52" align="right" sortable />
        <el-table-column prop="material_code" label="材料" width="74" />
        <el-table-column prop="surface_treatment" label="表面处理" min-width="150" show-overflow-tooltip />
        <el-table-column prop="unit_price_excl_tax" label="未税单价" width="86" align="right" sortable>
          <template #default="{ row }"><b>¥{{ fmtMoney(row.unit_price_excl_tax) }}</b></template>
        </el-table-column>
        <el-table-column prop="price_incl_tax" label="含税单价" width="86" align="right" sortable>
          <template #default="{ row }">{{ row.price_incl_tax != null ? '¥' + fmtMoney(row.price_incl_tax) : '-' }}</template>
        </el-table-column>
        <el-table-column prop="amount_excl" label="未税总价" width="94" align="right" sortable>
          <template #default="{ row }">¥{{ fmtMoney(row.amount_excl) }}</template>
        </el-table-column>
        <el-table-column prop="amount_incl" label="含税总价" width="94" align="right" sortable>
          <template #default="{ row }">{{ row.amount_incl != null ? '¥' + fmtMoney(row.amount_incl) : '-' }}</template>
        </el-table-column>
      </el-table>
      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="filtered.length"
          :page-sizes="[20, 50, 100, 200]"
          layout="total, sizes, prev, pager, next, jumper"
          background
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '../api'

const route = useRoute()

const rows = ref([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const sort = reactive({ prop: 'ordered_at', order: 'ascending' })

const filters = reactive({
  supplier: typeof route.query.supplier === 'string' ? route.query.supplier : '',
  material: '',
  surface: '',
  shape: '',
  qtyBand: '',
  keyword: '',
})

const supplierOptions = computed(() => [...new Set(rows.value.map((r) => r.supplier).filter(Boolean))])
const materialOptions = computed(() => [...new Set(rows.value.map((r) => r.material_code).filter(Boolean))].sort())
const surfaceOptions = computed(() => [...new Set(rows.value.map((r) => r.surface_treatment).filter(Boolean))].sort())

function matchQtyBand(q, band) {
  const n = Number(q || 0)
  if (band === '1') return n === 1
  if (band === '2-3') return n >= 2 && n <= 3
  if (band === '4-8') return n >= 4 && n <= 8
  if (band === '9+') return n >= 9
  return true
}

const filtered = computed(() => {
  const kw = filters.keyword.trim().toLowerCase()
  return rows.value.filter((r) => {
    if (filters.supplier && r.supplier !== filters.supplier) return false
    if (filters.material && r.material_code !== filters.material) return false
    if (filters.surface && r.surface_treatment !== filters.surface) return false
    if (filters.shape) {
      if (filters.shape === '__SHEET__') {
        if (r.shape) return false
      } else if (r.shape !== filters.shape) return false
    }
    if (filters.qtyBand && !matchQtyBand(r.quantity, filters.qtyBand)) return false
    if (kw && !(r.part_no || '').toLowerCase().includes(kw)) return false
    return true
  })
})

const sorted = computed(() => {
  if (!sort.prop || !sort.order) return filtered.value
  const dir = sort.order === 'descending' ? -1 : 1
  const prop = sort.prop
  const list = [...filtered.value]
  list.sort((a, b) => {
    const va = a[prop]
    const vb = b[prop]
    if (va == null && vb == null) return 0
    if (va == null) return 1
    if (vb == null) return -1
    if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir
    return String(va).localeCompare(String(vb), 'zh-CN') * dir
  })
  return list
})

const paged = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return sorted.value.slice(start, start + pageSize.value)
})

const summary = computed(() => {
  const list = filtered.value
  const total = list.reduce((s, r) => s + (Number(r.unit_price_excl_tax) || 0), 0)
  const quantity = list.reduce((s, r) => s + (Number(r.quantity) || 0), 0)
  const amount = list.reduce((s, r) => s + (Number(r.amount_excl) || 0), 0)
  const amountIncl = list.reduce((s, r) => s + (Number(r.amount_incl) || 0), 0)
  return {
    count: list.length,
    quantity,
    total,
    amount,
    amountIncl,
  }
})

function fmtMoney(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '-'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
function fmtNum(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '-'
  const n = Number(v)
  return Number.isInteger(n) ? n.toLocaleString('zh-CN') : n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}

watch(
  () => [filters.supplier, filters.material, filters.surface, filters.shape, filters.qtyBand, filters.keyword, pageSize.value],
  () => {
    page.value = 1
  }
)

function resetFilters() {
  filters.supplier = ''
  filters.material = ''
  filters.surface = ''
  filters.shape = ''
  filters.qtyBand = ''
  filters.keyword = ''
}

function onSort({ prop, order }) {
  sort.prop = order ? prop : null
  sort.order = order || null
  page.value = 1
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/history/deals')
    rows.value = (data || []).map((r) => ({
      ...r,
      amount_excl:
        r.amount_excl != null
          ? Number(r.amount_excl)
          : r.unit_price_excl_tax != null && r.quantity != null
            ? Math.round(Number(r.unit_price_excl_tax) * Number(r.quantity) * 100) / 100
            : null,
      amount_incl:
        r.amount_incl != null
          ? Number(r.amount_incl)
          : r.price_incl_tax != null && r.quantity != null
            ? Math.round(Number(r.price_incl_tax) * Number(r.quantity) * 100) / 100
            : null,
    }))
    if (route.query.supplier && !supplierOptions.value.includes(filters.supplier)) {
      // 供应商名不在数据中时也保留筛选，结果为空并提示
      ElMessage.warning(`未找到供应商「${filters.supplier}」的成交记录`)
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载成交明细失败')
  } finally {
    loading.value = false
  }
}

function exportCsv() {
  const list = sorted.value
  if (!list.length) return
  const header = [
    '采购日期', '供应商', '料号', '形态', '规格', '数量', '材料', '表面处理',
    '未税单价', '含税单价', '未税总价', '含税总价',
  ]
  const esc = (v) => {
    const s = v === null || v === undefined ? '' : String(v)
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const lines = [header.join(',')]
  for (const r of list) {
    lines.push(
      [
        r.ordered_at || '',
        r.supplier || '',
        r.part_no || '',
        r.shape || '钣金',
        r.spec || '',
        r.quantity ?? '',
        r.material_code || '',
        r.surface_treatment || '',
        r.unit_price_excl_tax ?? '',
        r.price_incl_tax ?? '',
        r.amount_excl ?? '',
        r.amount_incl ?? '',
      ]
        .map(esc)
        .join(',')
    )
  }
  const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `成交明细-${new Date().toISOString().slice(0, 10)}.csv`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

onMounted(load)
</script>

<style scoped>
.deals-page {
  width: 100%;
  min-width: 0;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 14px;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
  color: #1f2d3d;
}
.page-sub {
  margin-top: 6px;
  font-size: 12px;
  color: #909399;
  line-height: 1.7;
  max-width: 820px;
}
.head-actions {
  display: flex;
  gap: 8px;
  flex: 0 0 auto;
}
.stat-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}
.stat-card {
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  padding: 14px 16px;
}
.stat-label {
  font-size: 12px;
  color: #909399;
}
.stat-value {
  margin-top: 4px;
  font-size: 21px;
  font-weight: 600;
  color: #1f2d3d;
}
.stat-unit {
  font-size: 12px;
  font-weight: 400;
  color: #909399;
  margin-left: 3px;
}
.stat-sub {
  margin-top: 4px;
  font-size: 12px;
  color: #c0c4cc;
}
.filter-card {
  margin-bottom: 12px;
}
.filter-card :deep(.el-card__body) {
  padding: 12px 16px 0;
}
.filters :deep(.el-form-item) {
  margin-bottom: 12px;
  margin-right: 14px;
}
.table-card :deep(.el-table__expanded-cell) {
  padding: 10px 16px;
  background: #fafcff;
}
.nowrap {
  white-space: nowrap;
}
.table-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.sec-title {
  font-size: 14px;
  font-weight: 600;
  color: #1f2d3d;
}
.muted-note {
  margin-left: 10px;
  font-size: 12px;
  color: #b1b3b8;
}
.pct-line {
  font-size: 11px;
  color: #a8abb2;
  line-height: 1.4;
}
.expand-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px 16px;
  font-size: 12px;
}
.ex-item {
  display: flex;
  gap: 8px;
  line-height: 1.6;
}
.ex-item.wide {
  grid-column: span 2;
}
.ex-item span {
  flex: 0 0 78px;
  color: #909399;
}
.ex-item b {
  color: #303133;
  font-weight: 500;
  word-break: break-word;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
@media (max-width: 1120px) {
  .stat-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .expand-grid {
    grid-template-columns: 1fr;
  }
  .ex-item.wide {
    grid-column: span 1;
  }
}
</style>
