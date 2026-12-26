<template>
  <div class="sup-page">
    <div class="page-head">
      <div>
        <div class="page-title">供应商数据</div>
        <div class="page-sub">
          多供应商管理：供应商档案与历史成交成本拆分（材料费 / 表面处理费 / 加工费）集中维护。
          列表支持任意数量供应商的检索、状态筛选与对比；成本结构同时给出金额与占比，逐笔明细可在「成交明细」列表页查看。
        </div>
      </div>
      <div class="head-actions">
        <el-button :loading="loading" @click="load"><el-icon><Refresh /></el-icon> 刷新</el-button>
        <el-button v-if="canEdit" type="primary" @click="openCreate"><el-icon><Plus /></el-icon> 新增供应商</el-button>
        <el-button @click="goDeals()"><el-icon><List /></el-icon> 成交明细列表</el-button>
      </div>
    </div>

    <div v-if="data" class="stat-row">
      <div class="stat-card">
        <div class="stat-label">供应商</div>
        <div class="stat-value">{{ data.summary.supplier_count }}<span class="stat-unit">家</span></div>
        <div class="stat-sub">启用 {{ data.summary.active_supplier_count ?? '-' }} 家 · 停用 {{ data.summary.inactive_supplier_count ?? 0 }} 家</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">历史成交</div>
        <div class="stat-value">{{ data.summary.deal_count }}<span class="stat-unit">笔</span></div>
        <div class="stat-sub">已拆分为材料 / 表面 / 加工</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">成交未税合计</div>
        <div class="stat-value">¥{{ fmtMoney(data.summary.total_excl_tax) }}</div>
        <div class="stat-sub">各笔未税单价加总（成本占比口径）</div>
      </div>
    </div>

    <!-- ============ 供应商列表（多供应商对比 / 管理） ============ -->
    <el-card shadow="never" class="sec-card">
      <div class="sec-head">
        <div>
          <div class="sec-title">供应商列表（{{ supplierRows.length }} / {{ data?.suppliers.length || 0 }} 家）</div>
          <div class="sec-desc">点击行可切换下方详情；「编辑」可维护供应商档案；存在历史成交的供应商不可删除，可停用。</div>
        </div>
        <div class="list-tools">
          <el-input v-model="keyword" clearable placeholder="搜索名称 / 编码 / 地区" style="width: 220px" />
          <el-radio-group v-model="statusFilter" size="default">
            <el-radio-button value="all">全部</el-radio-button>
            <el-radio-button value="active">启用</el-radio-button>
            <el-radio-button value="inactive">停用</el-radio-button>
          </el-radio-group>
        </div>
      </div>

      <el-table
        v-if="supplierRows.length"
        :data="supplierRows"
        border
        size="small"
        v-loading="loading"
        highlight-current-row
        :row-class-name="rowClassName"
        style="margin-top: 10px"
        @current-change="onRowSelect"
      >
        <el-table-column label="供应商" min-width="230">
          <template #default="{ row }">
            <div class="sup-cell">
              <div class="sup-cell-name">
                <span class="link-like" @click.stop="selectSupplier(row, true)">{{ row.name }}</span>
                <el-tag size="small" effect="plain">{{ row.supplier_code }}</el-tag>
                <el-tag v-if="row.region" size="small" type="info" effect="plain">{{ row.region }}</el-tag>
              </div>
              <div v-if="(row.capabilities || []).length" class="sup-cell-caps">
                <el-tag v-for="c in row.capabilities" :key="c" size="small" type="info" effect="plain" class="cap-tag">{{ c }}</el-tag>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="stats.count" label="成交笔数" width="76" align="right" sortable />
        <el-table-column prop="stats.total_excl_tax" label="未税合计" width="100" align="right" sortable>
          <template #default="{ row }">¥{{ fmtMoney(row.stats.total_excl_tax) }}</template>
        </el-table-column>
        <el-table-column prop="stats.avg_unit_price" label="平均单价" width="92" align="right" sortable>
          <template #default="{ row }">{{ row.stats.avg_unit_price != null ? '¥' + fmtMoney(row.stats.avg_unit_price) : '-' }}</template>
        </el-table-column>
        <el-table-column prop="stats.material_cost" label="材料费" width="98" align="right" sortable>
          <template #default="{ row }">
            <div>¥{{ fmtMoney(row.stats.material_cost) }}</div>
            <div class="pct-line">{{ pct(row.stats.material_share) }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="stats.surface_cost" label="表面处理费" width="98" align="right" sortable>
          <template #default="{ row }">
            <div>¥{{ fmtMoney(row.stats.surface_cost) }}</div>
            <div class="pct-line">{{ pct(row.stats.surface_share) }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="stats.processing_cost" label="加工费" width="98" align="right" sortable>
          <template #default="{ row }">
            <div>¥{{ fmtMoney(row.stats.processing_cost) }}</div>
            <div class="pct-line">{{ pct(row.stats.processing_share) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="66" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.is_active ? 'success' : 'info'" effect="plain">{{ row.is_active ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="176" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button link type="primary" size="small" @click.stop="selectSupplier(row, true)">详情</el-button>
              <el-button link type="primary" size="small" @click.stop="goDeals(row.name)">成交明细</el-button>
              <template v-if="canEdit">
                <el-button link type="primary" size="small" @click.stop="openEdit(row)">编辑</el-button>
                <el-button link type="danger" size="small" @click.stop="removeSupplier(row)">删除</el-button>
              </template>
            </div>
          </template>
        </el-table-column>
      </el-table>
      <div v-else-if="!loading" class="empty-wrap">
        <el-empty :description="data?.suppliers.length ? '没有符合筛选条件的供应商' : '还没有供应商，先新增一家吧'">
          <el-button v-if="canEdit && !data?.suppliers.length" type="primary" @click="openCreate">新增供应商</el-button>
        </el-empty>
      </div>
    </el-card>

    <!-- ============ 选中供应商详情 ============ -->
    <div v-if="selectedSupplier" id="supplier-detail" ref="detailRef" class="detail-wrap">
      <el-card shadow="never" class="sup-card">
        <div class="sup-head">
          <div>
            <div class="sup-name">
              {{ selectedSupplier.name }}
              <el-tag size="small" effect="plain">{{ selectedSupplier.supplier_code }}</el-tag>
              <el-tag v-if="selectedSupplier.region" size="small" type="info" effect="plain">{{ selectedSupplier.region }}</el-tag>
              <el-tag size="small" :type="selectedSupplier.is_active ? 'success' : 'info'" effect="plain">{{ selectedSupplier.is_active ? '启用' : '停用' }}</el-tag>
            </div>
          </div>
          <div class="sup-actions">
            <el-select
              :model-value="selectedSupplier.id"
              size="small"
              style="width: 148px"
              @change="(id) => { selectedId = id }"
            >
              <el-option v-for="s in (data?.suppliers || [])" :key="s.id" :label="s.name" :value="s.id" />
            </el-select>
            <el-button size="small" @click="openDeals(selectedSupplier.name)">成交明细</el-button>
            <el-button v-if="canEdit" size="small" @click="openEdit(selectedSupplier)">编辑</el-button>
          </div>
        </div>

        <div class="metric-row">
          <div class="metric">
            <div class="m-label">成交笔数</div>
            <div class="m-value">{{ selectedSupplier.stats.count }}</div>
          </div>
          <div class="metric">
            <div class="m-label">未税合计</div>
            <div class="m-value">¥{{ fmtMoney(selectedSupplier.stats.total_excl_tax) }}</div>
          </div>
          <div class="metric">
            <div class="m-label">平均未税单价</div>
            <div class="m-value">{{ selectedSupplier.stats.avg_unit_price != null ? '¥' + fmtMoney(selectedSupplier.stats.avg_unit_price) : '—' }}</div>
          </div>
          <div class="metric">
            <div class="m-label">中位单价</div>
            <div class="m-value">{{ selectedSupplier.stats.median_unit_price != null ? '¥' + fmtMoney(selectedSupplier.stats.median_unit_price) : '—' }}</div>
          </div>
          <div class="metric">
            <div class="m-label">价格区间</div>
            <div class="m-value small">
              <template v-if="selectedSupplier.stats.count">¥{{ fmtMoney(selectedSupplier.stats.min_unit_price) }} ~ ¥{{ fmtMoney(selectedSupplier.stats.max_unit_price) }}</template>
              <template v-else>—</template>
            </div>
          </div>
        </div>

        <template v-if="selectedSupplier.stats.count">
          <div class="block-title">成本结构（按未税金额）</div>
          <div class="stack-bar" v-if="selectedSupplier.stats.total_excl_tax">
            <div v-if="selectedSupplier.stats.material_share != null" class="seg mat" :style="{ width: pctW(selectedSupplier.stats.material_share) }" :title="`材料费 ¥${fmtMoney(selectedSupplier.stats.material_cost)}（${pct(selectedSupplier.stats.material_share)}）`"></div>
            <div v-if="selectedSupplier.stats.surface_share != null" class="seg surf" :style="{ width: pctW(selectedSupplier.stats.surface_share) }" :title="`表面处理费 ¥${fmtMoney(selectedSupplier.stats.surface_cost)}（${pct(selectedSupplier.stats.surface_share)}）`"></div>
            <div v-if="selectedSupplier.stats.processing_share != null" class="seg proc" :style="{ width: pctW(selectedSupplier.stats.processing_share) }" :title="`加工费 ¥${fmtMoney(selectedSupplier.stats.processing_cost)}（${pct(selectedSupplier.stats.processing_share)}）`"></div>
          </div>
          <div class="legend-row">
            <span class="lg"><i class="dot mat"></i>材料费 <b>¥{{ fmtMoney(selectedSupplier.stats.material_cost) }}</b>（{{ pct(selectedSupplier.stats.material_share) }}）</span>
            <span class="lg"><i class="dot surf"></i>表面处理费 <b>¥{{ fmtMoney(selectedSupplier.stats.surface_cost) }}</b>（{{ pct(selectedSupplier.stats.surface_share) }}）</span>
            <span class="lg"><i class="dot proc"></i>加工费（含管理/利润）<b>¥{{ fmtMoney(selectedSupplier.stats.processing_cost) }}</b>（{{ pct(selectedSupplier.stats.processing_share) }}）</span>
          </div>

          <div class="two-col">
            <div>
              <div class="block-title">材料分布（笔数 · 占比 · 材料费金额）</div>
              <div v-for="m in selectedSupplier.stats.materials.slice(0, 6)" :key="m.code" class="hbar-row">
                <span class="hb-label" :title="m.code">{{ m.code }}</span>
                <div class="hb-track"><div class="hb-fill mat" :style="{ width: barW(m.count, maxCount(selectedSupplier.stats.materials)) }"></div></div>
                <span class="hb-value">{{ m.count }} 笔 · {{ pct(m.share) }} · ¥{{ fmtMoney(m.cost) }}</span>
              </div>
              <div v-if="!selectedSupplier.stats.materials.length" class="muted">暂无数据</div>
            </div>
            <div>
              <div class="block-title">表面处理分布（笔数 · 占比 · 表面处理费金额）</div>
              <div v-for="m in selectedSupplier.stats.surfaces.slice(0, 6)" :key="m.name" class="hbar-row">
                <span class="hb-label" :title="m.name">{{ m.name }}</span>
                <div class="hb-track"><div class="hb-fill surf" :style="{ width: barW(m.count, maxCount(selectedSupplier.stats.surfaces)) }"></div></div>
                <span class="hb-value">{{ m.count }} 笔 · {{ pct(m.share) }} · ¥{{ fmtMoney(m.cost) }}</span>
              </div>
              <div v-if="!selectedSupplier.stats.surfaces.length" class="muted">暂无数据</div>
            </div>
          </div>

          <div class="block-title">批量效应：不同采购数量区间的平均未税单价</div>
          <div class="qty-chart">
            <div v-for="b in selectedSupplier.stats.qty_bands" :key="b.band" class="qty-col">
              <div class="qty-val">{{ b.avg_unit_price != null ? '¥' + fmtMoney(b.avg_unit_price) : '—' }}</div>
              <div class="qty-bar-wrap">
                <div class="qty-bar" :style="{ height: qtyH(b.avg_unit_price, maxBandAvg(selectedSupplier.stats.qty_bands)) }"></div>
              </div>
              <div class="qty-band">{{ b.band }}</div>
              <div class="qty-cnt">{{ b.count }} 笔</div>
            </div>
          </div>
        </template>
        <el-alert
          v-else
          type="info"
          :closable="false"
          show-icon
          title="该供应商暂无历史成交记录，成交笔数与成本结构统计为空；补录成交后可在此看到对比。"
          style="margin-top: 12px"
        />

      </el-card>
    </div>

    <!-- ============ 供应商新增 / 编辑弹窗 ============ -->
    <el-dialog v-model="supDialogVisible" :title="supMode === 'create' ? '新增供应商' : '编辑供应商'" width="580px" :close-on-click-modal="false">
      <el-form label-width="96px" class="sup-form">
        <el-form-item label="供应商编码" required>
          <el-input v-model="supForm.supplier_code" placeholder="如 SUP-XY（唯一，忽略大小写）" maxlength="80" />
        </el-form-item>
        <el-form-item label="供应商名称" required>
          <el-input v-model="supForm.name" placeholder="如 XX精密机械有限公司" maxlength="200" />
        </el-form-item>
        <el-form-item label="地区">
          <el-input v-model="supForm.region" placeholder="如 华南 / 东莞" maxlength="100" />
        </el-form-item>
        <el-form-item label="加工能力">
          <el-input v-model="supForm.capabilitiesText" placeholder="逗号分隔，如 CNC加工, 车床, 钣金, 表面处理" />
          <div class="form-tip">用于标识供应商擅长的工艺，便于多供应商对比筛选。</div>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="supForm.notes" type="textarea" :rows="2" maxlength="500" show-word-limit placeholder="如主营工艺、结算方式、历史校准说明等" />
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="supForm.is_active" active-text="启用" inactive-text="停用" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="supDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="supSaving" @click="submitSupplier">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="dealVisible" :title="`成交明细 - ${dealSupplier}`" width="1120px">
      <el-table :data="deals" border size="small" v-loading="dealsLoading" max-height="520">
        <el-table-column prop="part_no" label="料号" min-width="160" show-overflow-tooltip />
        <el-table-column prop="shape" label="形态" width="86" align="center">
          <template #default="{ row }">{{ row.shape || '钣金' }}</template>
        </el-table-column>
        <el-table-column prop="quantity" label="数量" width="64" align="right" />
        <el-table-column prop="material_code" label="材料" width="90" />
        <el-table-column prop="surface_treatment" label="表面处理" min-width="150" show-overflow-tooltip />
        <el-table-column label="未税单价" width="96" align="right">
          <template #default="{ row }">¥{{ fmtMoney(row.unit_price_excl_tax) }}</template>
        </el-table-column>
        <el-table-column label="材料费" width="84" align="right">
          <template #default="{ row }">¥{{ fmtMoney(row.material_cost) }}</template>
        </el-table-column>
        <el-table-column label="表面处理费" width="96" align="right">
          <template #default="{ row }">¥{{ fmtMoney(row.surface_cost) }}</template>
        </el-table-column>
        <el-table-column label="加工费" width="90" align="right">
          <template #default="{ row }">¥{{ fmtMoney(row.processing_cost) }}</template>
        </el-table-column>
        <el-table-column prop="ordered_at" label="采购日期" width="104" align="center" />
      </el-table>
      <div class="dialog-foot">
        <span>共 {{ deals.length }} 笔；加工费 = 未税单价 − 材料费 − 表面处理费（含供应商管理费与利润）</span>
        <el-button link type="primary" @click="goDeals(dealSupplier)">在成交明细列表中筛选查看 →</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()
const canEdit = computed(() => auth.isCostAdmin)

const data = ref(null)
const loading = ref(false)
const detailRef = ref(null)

const keyword = ref('')
const statusFilter = ref('all')
const selectedId = ref(null)

const supplierRows = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return (data.value?.suppliers || []).filter((s) => {
    if (statusFilter.value === 'active' && !s.is_active) return false
    if (statusFilter.value === 'inactive' && s.is_active) return false
    if (!kw) return true
    const hay = [s.name, s.supplier_code, s.region, ...(s.capabilities || [])].filter(Boolean).join(' ').toLowerCase()
    return hay.includes(kw)
  })
})

const selectedSupplier = computed(() => {
  const list = data.value?.suppliers || []
  return list.find((s) => s.id === selectedId.value) || list[0] || null
})

function rowClassName({ row }) {
  return selectedSupplier.value && row.id === selectedSupplier.value.id ? 'current-supplier-row' : ''
}
function onRowSelect(row) {
  if (row) selectedId.value = row.id
}
function selectSupplier(row, scroll = false) {
  selectedId.value = row.id
  if (scroll) {
    setTimeout(() => document.getElementById('supplier-detail')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
  }
}
function fmtMoney(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '-'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
function pct(v) {
  if (v === null || v === undefined) return '-'
  return (Number(v) * 100).toFixed(1) + '%'
}
function pctW(share) {
  return `${Math.max(0, Number(share || 0) * 100)}%`
}
function barW(n, max) {
  if (!max) return '4%'
  return `${Math.max(4, Math.round((Number(n) / max) * 100))}%`
}
function maxCount(list) {
  return (list || []).reduce((m, x) => Math.max(m, x.count || 0), 0)
}
function maxBandAvg(bands) {
  return (bands || []).reduce((m, b) => Math.max(m, b.avg_unit_price || 0), 0)
}
function qtyH(v, max) {
  if (v === null || v === undefined || !max) return '2px'
  return `${Math.max(6, Math.round((Number(v) / max) * 96))}px`
}

async function load() {
  loading.value = true
  try {
    const { data: res } = await api.get('/suppliers/overview')
    data.value = res
    const list = res.suppliers || []
    if (!list.some((s) => s.id === selectedId.value)) {
      selectedId.value = list.length ? list[0].id : null
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载供应商数据失败')
  } finally {
    loading.value = false
  }
}

// ---- 成交明细弹窗 ----
const dealVisible = ref(false)
const dealSupplier = ref('')
const deals = ref([])
const dealsLoading = ref(false)
async function openDeals(name) {
  dealVisible.value = true
  dealSupplier.value = name
  deals.value = []
  dealsLoading.value = true
  try {
    const { data: rows } = await api.get('/history/deals', { params: { supplier: name } })
    deals.value = rows
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载成交明细失败')
  } finally {
    dealsLoading.value = false
  }
}

// ---- 供应商新增 / 编辑 ----
const supDialogVisible = ref(false)
const supMode = ref('create')
const supSaving = ref(false)
const supForm = reactive({
  id: '',
  supplier_code: '',
  name: '',
  region: '',
  capabilitiesText: '',
  notes: '',
  is_active: true,
})

function resetSupForm() {
  Object.assign(supForm, {
    id: '',
    supplier_code: '',
    name: '',
    region: '',
    capabilitiesText: '',
    notes: '',
    is_active: true,
  })
}
function openCreate() {
  supMode.value = 'create'
  resetSupForm()
  supDialogVisible.value = true
}
function openEdit(row) {
  supMode.value = 'edit'
  resetSupForm()
  Object.assign(supForm, {
    id: row.id,
    supplier_code: row.supplier_code || '',
    name: row.name || '',
    region: row.region || '',
    capabilitiesText: (row.capabilities || []).join(', '),
    notes: row.notes || '',
    is_active: !!row.is_active,
  })
  supDialogVisible.value = true
}

function parseCapabilities() {
  return supForm.capabilitiesText
    .split(/[,，、\n]/)
    .map((x) => x.trim())
    .filter(Boolean)
}

async function submitSupplier() {
  if (!supForm.supplier_code.trim()) {
    ElMessage.warning('请填写供应商编码')
    return
  }
  if (!supForm.name.trim()) {
    ElMessage.warning('请填写供应商名称')
    return
  }
  supSaving.value = true
  try {
    const payload = {
      supplier_code: supForm.supplier_code.trim(),
      name: supForm.name.trim(),
      region: supForm.region.trim(),
      capabilities: parseCapabilities(),
      notes: supForm.notes.trim(),
      is_active: supForm.is_active,
    }
    let supplierId = supForm.id
    const isCreate = supMode.value === 'create'
    if (isCreate) {
      const { data: created } = await api.post('/suppliers', payload)
      supplierId = created.id
    } else {
      await api.patch(`/suppliers/${supplierId}`, payload)
    }

    ElMessage.success(isCreate ? '供应商已新增' : '供应商已保存')
    supDialogVisible.value = false
    selectedId.value = supplierId
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存供应商失败')
  } finally {
    supSaving.value = false
  }
}

async function removeSupplier(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除供应商「${row.name}」（${row.supplier_code}）吗？存在历史成交时将无法删除。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await api.delete(`/suppliers/${row.id}`)
    ElMessage.success('供应商已删除')
    if (selectedId.value === row.id) selectedId.value = null
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除供应商失败')
  }
}

function goDeals(supplier) {
  dealVisible.value = false
  router.push({ path: '/deals', query: supplier ? { supplier } : {} })
}

onMounted(load)
</script>

<style scoped>
.sup-page {
  max-width: 1360px;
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
  flex-wrap: wrap;
  justify-content: flex-end;
}
.stat-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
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
  font-size: 22px;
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
.sec-card {
  margin-bottom: 12px;
}
.sec-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
}
.list-tools {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.sec-title {
  font-size: 14px;
  font-weight: 600;
  color: #1f2d3d;
}
.sec-desc {
  margin-top: 5px;
  font-size: 12px;
  color: #909399;
  line-height: 1.7;
}
.sup-cell-name {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-weight: 600;
  color: #303133;
}
.link-like {
  color: #409eff;
  cursor: pointer;
}
.link-like:hover {
  text-decoration: underline;
}
.sup-cell-caps {
  margin-top: 4px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.cap-tag {
  height: 20px;
  line-height: 18px;
}
.pct-line {
  font-size: 11px;
  color: #a8abb2;
  line-height: 1.4;
}
.row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 4px;
}
.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
.muted {
  color: #b1b3b8;
}
.empty-wrap {
  padding: 12px 0;
}
.detail-wrap {
  margin-bottom: 12px;
  scroll-margin-top: 12px;
}
.sup-card :deep(.el-card__body) {
  padding: 16px 18px;
}
.sup-head {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.sup-name {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 16px;
  font-weight: 600;
  color: #1f2d3d;
}
.sup-actions {
  display: flex;
  gap: 6px;
  flex: 0 0 auto;
  align-items: flex-start;
  flex-wrap: wrap;
}
.metric-row {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  margin: 12px 0 6px;
  padding: 10px 0;
  border-top: 1px solid #f0f2f5;
  border-bottom: 1px solid #f0f2f5;
}
.m-label {
  font-size: 12px;
  color: #909399;
}
.m-value {
  margin-top: 2px;
  font-size: 16px;
  font-weight: 600;
  color: #303133;
}
.m-value.small {
  font-size: 12px;
  font-weight: 500;
  line-height: 1.6;
}
.block-title {
  font-size: 12px;
  font-weight: 600;
  color: #606266;
  margin: 12px 0 6px;
}
.stack-bar {
  display: flex;
  height: 16px;
  border-radius: 4px;
  overflow: hidden;
  background: #f5f7fa;
}
.seg.mat {
  background: #409eff;
}
.seg.surf {
  background: #e6a23c;
}
.seg.proc {
  background: #67c23a;
}
.legend-row {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin-top: 6px;
  font-size: 12px;
  color: #606266;
}
.legend-row b {
  color: #1f2d3d;
}
.lg {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
}
.dot.mat {
  background: #409eff;
}
.dot.surf {
  background: #e6a23c;
}
.dot.proc {
  background: #67c23a;
}
.two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.hbar-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 5px;
  font-size: 12px;
}
.hb-label {
  flex: 0 0 78px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #606266;
}
.hb-track {
  flex: 1;
  height: 8px;
  border-radius: 4px;
  background: #f0f2f5;
  overflow: hidden;
}
.hb-fill {
  height: 100%;
  border-radius: 4px;
}
.hb-fill.mat {
  background: #409eff;
}
.hb-fill.surf {
  background: #e6a23c;
}
.hb-value {
  flex: 0 0 auto;
  color: #909399;
  font-size: 11px;
  white-space: nowrap;
}
.qty-chart {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 4px 2px 2px;
}
.qty-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
}
.qty-val {
  font-size: 11px;
  color: #606266;
  white-space: nowrap;
}
.qty-bar-wrap {
  height: 100px;
  display: flex;
  align-items: flex-end;
}
.qty-bar {
  width: 34px;
  background: #409eff;
  border-radius: 3px 3px 0 0;
  min-height: 2px;
}
.qty-band {
  font-size: 12px;
  color: #303133;
}
.qty-cnt {
  font-size: 11px;
  color: #909399;
}
.param-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px 12px;
}
.param {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  padding: 4px 8px;
  background: #f7f9fc;
  border-radius: 4px;
  color: #606266;
}
.param b {
  color: #303133;
  font-weight: 600;
}
.pf-name {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.form-tip {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
}
.dialog-foot {
  margin-top: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: #909399;
}
:deep(.current-supplier-row) {
  --el-table-tr-bg-color: #f0f7ff;
}
@media (max-width: 1080px) {
  .two-col {
    grid-template-columns: 1fr;
  }
  .stat-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .metric-row {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .param-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
