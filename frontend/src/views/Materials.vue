<template>
  <div class="materials-page">
    <!-- 页头 -->
    <div class="page-head">
      <div>
        <div class="title">原材料费管理</div>
        <div class="subtitle">
          维护材料分类、牌号、密度、基础单价与损耗率，并按「材料 + 形态 + 规格档」维护规格价目：方件填长×宽×高、圆件填高/直径、圆管填高/外直径/内直径（按重量元/kg），按长度填直径（元/mm）；新增零件估价时优先命中规格档，未命中回退基础价
        </div>
      </div>
      <div class="head-actions">
        <el-tag v-if="!canEdit" type="info" effect="plain">只读：仅成本管理员 / 系统管理员可维护</el-tag>
        <el-button v-if="canEdit" type="primary" size="large" @click="openCreate">
          <el-icon><Plus /></el-icon> 新增材料
        </el-button>
      </div>
    </div>

    <!-- 统计卡片 -->
    <el-row :gutter="14" class="stat-row">
      <el-col :span="6">
        <div class="stat-card">
          <div class="stat-icon blue"><el-icon><Coin /></el-icon></div>
          <div>
            <div class="stat-num">{{ allMaterials.length }}</div>
            <div class="stat-label">材料牌号总数</div>
          </div>
        </div>
      </el-col>
      <el-col :span="6">
        <div class="stat-card">
          <div class="stat-icon green"><el-icon><CircleCheck /></el-icon></div>
          <div>
            <div class="stat-num">{{ activeCount }}</div>
            <div class="stat-label">启用中（可用于估价）</div>
          </div>
        </div>
      </el-col>
      <el-col :span="6">
        <div class="stat-card">
          <div class="stat-icon purple"><el-icon><Collection /></el-icon></div>
          <div>
            <div class="stat-num">{{ groupNames.length }}</div>
            <div class="stat-label">材料分类</div>
          </div>
        </div>
      </el-col>
      <el-col :span="6">
        <div class="stat-card">
          <div class="stat-icon orange"><el-icon><PriceTag /></el-icon></div>
          <div>
            <div class="stat-num">¥{{ avgPrice }}</div>
            <div class="stat-label">启用材料平均单价（元/kg）</div>
          </div>
        </div>
      </el-col>
    </el-row>

    <!-- 筛选 -->
    <div class="card filter-card">
      <div class="group-tabs">
        <button type="button" class="group-tab" :class="{ active: activeGroup === 'ALL' }" @click="activeGroup = 'ALL'">
          全部 <span>{{ allMaterials.length }}</span>
        </button>
        <button
          v-for="g in groupNames"
          :key="g"
          type="button"
          class="group-tab"
          :class="{ active: activeGroup === g }"
          @click="activeGroup = g"
        >
          {{ g }} <span>{{ groupCount(g) }}</span>
        </button>
      </div>
      <div class="filter-right">
        <el-select v-model="statusFilter" style="width: 120px">
          <el-option label="全部状态" value="all" />
          <el-option label="启用中" value="active" />
          <el-option label="已停用" value="inactive" />
        </el-select>
        <el-input
          v-model="keyword"
          placeholder="搜索牌号 / 名称 / 备注"
          clearable
          style="width: 220px"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button @click="load" :loading="loading"><el-icon><Refresh /></el-icon> 刷新</el-button>
      </div>
    </div>

    <!-- 材料表格 -->
    <div class="card table-card">
      <el-table :data="filteredMaterials" v-loading="loading" row-key="id" border class="mat-table">
        <el-table-column label="分类" width="96" align="center">
          <template #default="{ row }">
            <el-tag size="small" effect="plain" :type="groupTag(row.material_group)">{{ row.material_group || '未分类' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="材料牌号" width="128">
          <template #default="{ row }">
            <span class="code">{{ row.code }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="材料名称" min-width="170" show-overflow-tooltip />
        <el-table-column label="密度(kg/m³)" width="116" align="right">
          <template #default="{ row }">{{ fmtNum(row.density_kg_m3) }}</template>
        </el-table-column>
        <el-table-column label="基础单价(元/kg)" width="156" align="right">
          <template #default="{ row }">
            <span v-if="row.price_per_kg != null" class="price">¥{{ fmtMoney(row.price_per_kg) }}</span>
            <span v-else class="missing">未维护</span>
            <div v-if="row.spec_tiers?.length" class="tier-count">{{ row.spec_tiers.length }} 个规格档</div>
          </template>
        </el-table-column>
        <el-table-column label="损耗率" width="84" align="center">
          <template #default="{ row }">
            <span>{{ row.scrap_rate != null ? (row.scrap_rate * 100).toFixed(1) + '%' : '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="86" align="center">
          <template #default="{ row }">
            <el-switch
              v-model="row.is_active"
              :disabled="!canEdit"
              @change="toggleActive(row)"
            />
          </template>
        </el-table-column>
        <el-table-column label="价格更新时间" width="150">
          <template #default="{ row }">
            <span class="time">{{ formatTime(row.price_updated_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="notes" label="备注" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ row.notes || '-' }}</template>
        </el-table-column>
        <el-table-column v-if="canEdit" label="操作" width="236" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openTiers(row)">规格档位</el-button>
            <el-button link type="primary" @click="openPrice(row)">调价</el-button>
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button link type="danger" @click="deleteMaterial(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="!filteredMaterials.length && !loading" class="empty">没有符合条件的材料</div>
      <div class="foot-tip">
        <el-icon><InfoFilled /></el-icon>
        估价材料费取价顺序：命中启用的规格档 → 未命中回退基础单价（元/kg）；「按长度」档按计费长度 × 元/mm 计算、不回退元/kg，重量仅辅助校验。修改后立即生效于「新增零件 / 零件编辑」的预估价，并写入审计日志。
      </div>
    </div>

    <!-- 新增 / 编辑材料 -->
    <el-dialog v-model="formVisible" :title="editId ? '编辑材料' : '新增材料'" width="580px" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="118px">
        <el-form-item label="材料分类" prop="material_group">
          <el-select
            v-model="form.material_group"
            filterable
            allow-create
            default-first-option
            placeholder="选择或输入分类"
            style="width: 100%"
          >
            <el-option v-for="g in groupNames" :key="g" :label="g" :value="g" />
          </el-select>
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="材料牌号" prop="code">
              <el-input v-model="form.code" placeholder="如 6061-T6 / Q235" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="计量单位" prop="unit">
              <el-select v-model="form.unit" style="width: 100%">
                <el-option label="kg" value="kg" />
                <el-option label="件" value="件" />
                <el-option label="m²" value="m²" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="材料名称" prop="name">
          <el-input v-model="form.name" placeholder="如 铝合金 6061-T6" />
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="密度(kg/m³)" prop="density_kg_m3" label-width="110px">
              <el-input-number v-model="form.density_kg_m3" :min="1" :max="30000" :precision="2" :controls="false" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="基础单价(元/kg)" label-width="120px">
              <el-input-number v-model="form.price_per_kg" :min="0.01" :precision="2" :step="0.5" :value-on-clear="null" controls-position="right" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="损耗率(%)" prop="scrap_percent" label-width="110px">
              <el-input-number v-model="form.scrap_percent" :min="0" :max="95" :precision="2" :step="0.5" controls-position="right" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="状态" label-width="100px">
              <el-switch v-model="form.is_active" active-text="启用" inactive-text="停用" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="备注">
          <el-input v-model="form.notes" type="textarea" :rows="2" maxlength="200" show-word-limit placeholder="如价格口径、供应商、适用说明（选填）" />
        </el-form-item>
        <div class="form-tip">
          基础单价用于「未命中规格档 / 未指定毛坯规格」时的兜底；仅按长度计价的材料可留空基础单价，改由「规格档位」维护元/mm 单价。损耗率为下料 / 夹持余量系数。
        </div>
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveMaterial">保存</el-button>
      </template>
    </el-dialog>

    <!-- 快速调价 -->
    <el-dialog v-model="priceVisible" title="调整原材料单价" width="460px" :close-on-click-modal="false">
      <template v-if="priceItem">
        <div class="price-head">
          <div class="ph-code">{{ priceItem.code }}</div>
          <div class="ph-name">{{ priceItem.name }} · {{ priceItem.material_group }}</div>
        </div>
        <div class="price-compare">
          <div class="pc-box">
            <div class="pc-label">当前单价</div>
            <div class="pc-val">¥{{ fmtMoney(priceItem.price_per_kg) }}<span>/kg</span></div>
          </div>
          <el-icon class="pc-arrow"><Right /></el-icon>
          <div class="pc-box new">
            <div class="pc-label">调整后单价</div>
            <div class="pc-val blue">¥{{ fmtMoney(priceForm.new_price) }}<span>/kg</span></div>
          </div>
        </div>
        <el-form label-width="96px" style="margin-top: 16px">
          <el-form-item label="新单价" required>
            <el-input-number v-model="priceForm.new_price" :min="0.01" :precision="2" :step="0.5" controls-position="right" style="width: 200px" />
            <span class="unit">元/kg</span>
          </el-form-item>
          <el-form-item label="涨跌幅">
            <span v-if="priceDiffPct !== null" class="diff" :class="priceDiffPct > 0 ? 'up' : priceDiffPct < 0 ? 'down' : ''">
              {{ priceDiffPct > 0 ? '+' : '' }}{{ priceDiffPct.toFixed(2) }}%
            </span>
            <span v-else class="muted">-</span>
          </el-form-item>
          <el-form-item label="损耗率">
            <span>{{ priceItem.scrap_rate != null ? (priceItem.scrap_rate * 100).toFixed(1) + '%' : '-' }}（如需调整请用「编辑」）</span>
          </el-form-item>
        </el-form>
        <el-alert type="info" :closable="false" show-icon title="确认后立即生效于新建零件估价，并写入审计日志（调价前后值、操作人、时间）" />
      </template>
      <template #footer>
        <el-button @click="priceVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingPrice" @click="savePrice">确认调价</el-button>
      </template>
    </el-dialog>

    <!-- 规格/厚度档位管理 -->
    <el-dialog v-model="tierVisible" :title="`规格档位 · ${tierMaterial?.code || ''} ${tierMaterial?.name || ''}`" width="1080px" :close-on-click-modal="false">
      <template v-if="tierMaterial">
        <div class="tier-head">
          <div class="tier-head-info">
            <span>基础单价：<b v-if="tierMaterial.price_per_kg != null">¥{{ fmtMoney(tierMaterial.price_per_kg) }}/kg</b><span v-else class="missing">未维护</span></span>
            <span class="muted">· 规格档按各维度确定尺寸维护；估价时毛坯各维度与档位一致才命中，未命中回退基础价（旧区间档位仍兼容）</span>
          </div>
          <el-button v-if="canEdit" type="primary" @click="openTierForm()"><el-icon><Plus /></el-icon> 新增档位</el-button>
        </div>
        <el-table :data="tierRows" border size="small">
          <el-table-column label="形态" width="104" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="row.shape === 'LENGTH' ? 'warning' : row.shape === 'SQUARE' ? 'info' : 'success'" effect="plain">
                {{ shapeMeta(row.shape).label }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="规格尺寸" min-width="260">
            <template #default="{ row }">{{ tierSpecRange(row) }}</template>
          </el-table-column>
          <el-table-column label="计费方式" width="104" align="center">
            <template #default="{ row }">{{ shapeMeta(row.shape).billing === 'LENGTH' ? '按长度' : '按重量' }}</template>
          </el-table-column>
          <el-table-column label="单价" width="130" align="right">
            <template #default="{ row }"><span class="price">{{ tierPriceText(row) }}</span></template>
          </el-table-column>
          <el-table-column label="启用" width="76" align="center">
            <template #default="{ row }">
              <el-switch v-model="row.is_active" :disabled="!canEdit" @change="toggleTier(row)" />
            </template>
          </el-table-column>
          <el-table-column prop="note" label="备注" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">{{ row.note || '-' }}</template>
          </el-table-column>
          <el-table-column v-if="canEdit" label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openTierForm(row)">编辑</el-button>
              <el-button link type="danger" @click="deleteTier(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="!tierRows.length" class="empty" style="padding: 18px 0">该材料尚未配置规格档位，估价将按基础单价计算</div>
        <div class="tier-foot-tip">
          方件：长 × 宽 × 高(mm)；圆件：高、直径(mm)；圆管：高、外直径、内直径(mm)，每个维度填一个确定规格，以上均按重量计费（元/kg）。按长度：直径(mm)，按计费长度(元/mm)计费，重量仅作辅助校验。估价时零件毛坯各维度需与档位规格一致才命中；同一形态的档位规格不能重复。
        </div>
      </template>
    </el-dialog>

    <!-- 新增 / 编辑规格档位 -->
    <el-dialog v-model="tierFormVisible" :title="tierEditId ? '编辑规格档位' : '新增规格档位'" width="620px" :close-on-click-modal="false" append-to-body>
      <el-form ref="tierFormRef" :model="tierForm" label-width="112px">
        <el-form-item label="形态" required>
          <el-select v-model="tierForm.shape" style="width: 100%" @change="onTierShapeChange">
            <el-option
              v-for="s in TIER_SHAPE_OPTIONS"
              :key="s.code"
              :label="`${s.label}（规格=${s.specLabel} mm，${s.priceUnit}）`"
              :value="s.code"
            />
          </el-select>
          <div class="tier-form-hint">{{ tierFormShape.hint }}</div>
        </el-form-item>
        <el-form-item label="规格尺寸" required>
          <div class="tier-dims">
            <div v-for="dim in tierFormShape.dims" :key="dim.key" class="tier-dim-row">
              <span class="tier-dim-label">{{ dim.label }}</span>
              <el-input-number
                v-model="tierForm.dims[dim.key]"
                :min="0"
                :precision="2"
                :step="1"
                controls-position="right"
                placeholder="填写规格值"
                style="width: 190px"
              />
              <span class="tier-dim-unit">mm</span>
            </div>
          </div>
          <div class="tier-form-hint">
            按「{{ tierFormShape.dims.map((d) => d.label).join(tierFormShape.sep) }}」填写确定的规格值（mm），每个维度一个固定尺寸；估价时零件毛坯各维度需与该档位一致才命中。
          </div>
        </el-form-item>
        <el-form-item :label="`单价(${tierFormShape.priceUnit})`" required>
          <el-input-number v-model="tierForm.price" :min="0.0001" :precision="tierFormShape.billing === 'LENGTH' ? 4 : 2" :step="tierFormShape.billing === 'LENGTH' ? 0.001 : 0.5" controls-position="right" style="width: 200px" />
          <span class="unit">{{ tierFormShape.priceUnit }}</span>
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="排序">
              <el-input-number v-model="tierForm.sort_order" :min="0" :max="9999" :precision="0" controls-position="right" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="状态" label-width="80px">
              <el-switch v-model="tierForm.is_active" active-text="启用" inactive-text="停用" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="备注">
          <el-input v-model="tierForm.note" type="textarea" :rows="2" maxlength="200" show-word-limit placeholder="如依据价目表、适用说明（选填）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="tierFormVisible = false">取消</el-button>
        <el-button type="primary" :loading="tierSaving" @click="saveTier">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'
import { useAuthStore } from '../stores/auth'
import { TIER_SHAPE_OPTIONS, shapeMeta, tierLabel, tierSpecRange, tierPriceText, tierDims } from '../utils/materialSpec'

const auth = useAuthStore()
const canEdit = computed(() => auth.isCostAdmin)

const allMaterials = ref([])
const loading = ref(false)
const activeGroup = ref('ALL')
const statusFilter = ref('all')
const keyword = ref('')

const GROUP_ORDER = ['铝合金', '合金钢', '不锈钢', '铜合金', '塑料']

const groupNames = computed(() => {
  const set = new Set()
  for (const m of allMaterials.value) set.add(m.material_group || '未分类')
  return [...set].sort((a, b) => {
    const ia = GROUP_ORDER.indexOf(a)
    const ib = GROUP_ORDER.indexOf(b)
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib)
  })
})

const groupCount = (g) => allMaterials.value.filter((m) => (m.material_group || '未分类') === g).length
const activeCount = computed(() => allMaterials.value.filter((m) => m.is_active).length)
const avgPrice = computed(() => {
  const list = allMaterials.value.filter((m) => m.is_active && m.price_per_kg != null)
  if (!list.length) return '--'
  const avg = list.reduce((n, m) => n + Number(m.price_per_kg), 0) / list.length
  return avg.toFixed(2)
})

const filteredMaterials = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return allMaterials.value.filter((m) => {
    if (activeGroup.value !== 'ALL' && (m.material_group || '未分类') !== activeGroup.value) return false
    if (statusFilter.value === 'active' && !m.is_active) return false
    if (statusFilter.value === 'inactive' && m.is_active) return false
    if (kw) {
      const text = `${m.code} ${m.name} ${m.notes || ''}`.toLowerCase()
      if (!text.includes(kw)) return false
    }
    return true
  })
})

const groupTag = (g) => {
  return { 铝合金: 'primary', 合金钢: 'info', 不锈钢: 'success', 铜合金: 'warning', 塑料: 'danger' }[g] || ''
}
const fmtNum = (v) => (v == null ? '-' : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 }))
const fmtMoney = (v) => (v == null ? '--' : Number(v).toFixed(2))
function formatTime(v) {
  if (!v) return '-'
  const d = new Date(v)
  if (Number.isNaN(d.getTime())) return '-'
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/materials', { params: { include_inactive: true } })
    allMaterials.value = data || []
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载原材料数据失败')
  } finally {
    loading.value = false
  }
}

// ---- 新增 / 编辑 ----
const formVisible = ref(false)
const editId = ref('')
const saving = ref(false)
const formRef = ref(null)
const defaultForm = () => ({
  material_group: '铝合金',
  code: '',
  name: '',
  density_kg_m3: null,
  price_per_kg: null,
  scrap_percent: 8,
  unit: 'kg',
  is_active: true,
  notes: '',
})
const form = reactive(defaultForm())

const rules = {
  material_group: [{ required: true, message: '请选择或输入材料分类', trigger: 'change' }],
  code: [{ required: true, message: '请输入材料牌号', trigger: 'blur' }],
  name: [{ required: true, message: '请输入材料名称', trigger: 'blur' }],
  density_kg_m3: [{ required: true, message: '请输入密度', trigger: 'blur' }],
}

function resetForm(data) {
  Object.assign(form, defaultForm(), data || {})
}
function openCreate() {
  editId.value = ''
  resetForm()
  if (formRef.value) formRef.value.clearValidate()
  formVisible.value = true
}
function openEdit(row) {
  editId.value = row.id
  resetForm({
    material_group: row.material_group || '未分类',
    code: row.code,
    name: row.name,
    density_kg_m3: row.density_kg_m3 != null ? Number(row.density_kg_m3) : null,
    price_per_kg: row.price_per_kg != null ? Number(row.price_per_kg) : null,
    scrap_percent: row.scrap_rate != null ? +(Number(row.scrap_rate) * 100).toFixed(2) : 8,
    unit: row.unit || 'kg',
    is_active: !!row.is_active,
    notes: row.notes || '',
  })
  if (formRef.value) formRef.value.clearValidate()
  formVisible.value = true
}

async function saveMaterial() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  saving.value = true
  const payload = {
    code: form.code.trim(),
    name: form.name.trim(),
    material_group: form.material_group,
    density_kg_m3: Number(form.density_kg_m3),
    price_per_kg: form.price_per_kg != null && form.price_per_kg !== '' ? Number(form.price_per_kg) : null,
    scrap_rate: +(Number(form.scrap_percent) / 100).toFixed(5),
    unit: form.unit,
    is_active: !!form.is_active,
    notes: form.notes || null,
  }
  try {
    if (editId.value) {
      await api.patch(`/materials/${editId.value}`, payload)
      ElMessage.success('材料信息已更新')
    } else {
      await api.post('/materials', payload)
      ElMessage.success('材料已新增')
    }
    formVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

async function toggleActive(row) {
  const target = row.is_active
  try {
    await api.patch(`/materials/${row.id}`, { is_active: target })
    ElMessage.success(target ? `已启用 ${row.code}` : `已停用 ${row.code}`)
    await load()
  } catch (e) {
    row.is_active = !target
    ElMessage.error(e.response?.data?.detail || '状态更新失败')
  }
}

// ---- 快速调价 ----
const priceVisible = ref(false)
const priceItem = ref(null)
const savingPrice = ref(false)
const priceForm = reactive({ new_price: null })

const priceDiffPct = computed(() => {
  const oldP = Number(priceItem.value?.price_per_kg)
  const newP = Number(priceForm.new_price)
  if (!priceItem.value || priceItem.value.price_per_kg == null || !oldP || Number.isNaN(newP)) return null
  return ((newP - oldP) / oldP) * 100
})

function openPrice(row) {
  priceItem.value = row
  priceForm.new_price = row.price_per_kg != null ? Number(row.price_per_kg) : null
  priceVisible.value = true
}
async function savePrice() {
  if (!priceItem.value) return
  if (priceForm.new_price == null || Number(priceForm.new_price) <= 0) {
    ElMessage.warning('请输入大于 0 的新单价')
    return
  }
  savingPrice.value = true
  try {
    await api.patch(`/materials/${priceItem.value.id}`, { price_per_kg: Number(priceForm.new_price) })
    ElMessage.success(`${priceItem.value.code} 单价已调整为 ¥${fmtMoney(priceForm.new_price)}/kg`)
    priceVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '调价失败')
  } finally {
    savingPrice.value = false
  }
}

async function deleteMaterial(row) {
  try {
    await ElMessageBox.confirm(
      `删除材料「${row.code} - ${row.name}」？删除后不可恢复（已被零件引用的材料需先解除引用，或改为停用）。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' }
    )
  } catch {
    return
  }
  try {
    await api.delete(`/materials/${row.id}`)
    ElMessage.success(`材料 ${row.code} 已删除`)
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

// ---- 规格档位管理 ----
const tierVisible = ref(false)
const tierMaterial = ref(null)
const tierRows = computed(() => tierMaterial.value?.spec_tiers || [])
const tierFormVisible = ref(false)
const tierEditId = ref('')
const tierSaving = ref(false)
const tierFormRef = ref(null)
const tierForm = reactive({
  shape: 'SQUARE', dims: {}, price: null, sort_order: 0, is_active: true, note: '',
})
const tierFormShape = computed(() => shapeMeta(tierForm.shape))

// 规格档位改为各维度「确定规格值」：旧区间数据（若为精确点取该值；否则取旧下限；不限取空）
function buildFormDims(shape, srcDims = null) {
  const out = {}
  shapeMeta(shape).dims.forEach((d) => {
    const rng = srcDims?.[d.key]
    let val = null
    if (typeof rng === 'number') {
      val = Number.isFinite(rng) && rng > 0 ? rng : null
    } else if (Array.isArray(rng) && rng.length === 2) {
      const lo = Number(rng[0])
      const hi = Number(rng[1])
      if (Number.isFinite(lo) && Number.isFinite(hi)) {
        if (lo === hi && lo > 0) val = lo
        else if (lo > 0 && hi < 100000) val = lo
      }
    }
    out[d.key] = val
  })
  return out
}

function syncTierMaterial() {
  if (!tierMaterial.value) return
  tierMaterial.value = allMaterials.value.find((m) => m.id === tierMaterial.value.id) || null
}
function openTiers(row) {
  tierMaterial.value = row
  tierVisible.value = true
}
function openTierForm(row = null) {
  tierEditId.value = row?.id || ''
  const shape = row?.shape || 'SQUARE'
  Object.assign(tierForm, {
    shape,
    dims: buildFormDims(shape, row ? tierDims(row) : null),
    price: row ? Number(row.price) : null,
    sort_order: row?.sort_order ?? 0,
    is_active: row ? !!row.is_active : true,
    note: row?.note || '',
  })
  tierFormVisible.value = true
}
function onTierShapeChange(shape) {
  // 形态切换时保留同名维度已填的规格值（如直径），其余维度重置
  const prev = tierForm.dims || {}
  tierForm.dims = buildFormDims(shape, prev)
}
async function saveTier() {
  if (!tierMaterial.value) return
  const specDims = {}
  for (const dim of tierFormShape.value.dims) {
    const cur = tierForm.dims?.[dim.key]
    if (cur == null || cur === '') {
      ElMessage.warning(`请填写「${dim.label}」的规格值（mm）`)
      return
    }
    const val = Number(cur)
    if (!Number.isFinite(val)) {
      ElMessage.warning(`「${dim.label}」规格值必须为数字`)
      return
    }
    if (val <= 0) {
      ElMessage.warning(`「${dim.label}」规格值必须大于 0`)
      return
    }
    specDims[dim.key] = [val, val]
  }
  if (tierForm.price == null || Number(tierForm.price) <= 0) {
    ElMessage.warning('请输入大于 0 的档位单价')
    return
  }
  const payload = {
    shape: tierForm.shape,
    spec_dims: specDims,
    price: Number(tierForm.price),
    sort_order: Number(tierForm.sort_order) || 0,
    is_active: !!tierForm.is_active,
    note: tierForm.note?.trim() || null,
  }
  tierSaving.value = true
  try {
    const mid = tierMaterial.value.id
    if (tierEditId.value) await api.patch(`/materials/${mid}/tiers/${tierEditId.value}`, payload)
    else await api.post(`/materials/${mid}/tiers`, payload)
    ElMessage.success('规格档位已保存')
    tierFormVisible.value = false
    await load()
    syncTierMaterial()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    tierSaving.value = false
  }
}
async function toggleTier(row) {
  if (!tierMaterial.value) return
  const target = row.is_active
  try {
    await api.patch(`/materials/${tierMaterial.value.id}/tiers/${row.id}`, { is_active: target })
    ElMessage.success(target ? '档位已启用' : '档位已停用')
    await load()
    syncTierMaterial()
  } catch (e) {
    row.is_active = !target
    ElMessage.error(e.response?.data?.detail || '状态更新失败')
  }
}
async function deleteTier(row) {
  if (!tierMaterial.value) return
  try {
    await ElMessageBox.confirm(`删除规格档位「${tierLabel(row)}」？删除后估价将不再命中该档位。`, '删除确认', {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger',
    })
  } catch {
    return
  }
  try {
    await api.delete(`/materials/${tierMaterial.value.id}/tiers/${row.id}`)
    ElMessage.success('规格档位已删除')
    await load()
    syncTierMaterial()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

onMounted(load)
</script>

<style scoped>
.materials-page {
  max-width: 1440px;
  margin: 0 auto;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 16px;
}
.page-head .title {
  font-size: 20px;
  font-weight: 700;
  color: #1f2d3d;
}
.page-head .subtitle {
  margin-top: 6px;
  font-size: 13px;
  color: #909399;
  line-height: 1.5;
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
.stat-row {
  margin-bottom: 14px;
}
.stat-card {
  display: flex;
  align-items: center;
  gap: 14px;
  background: #fff;
  border-radius: 8px;
  padding: 16px 18px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.05);
}
.stat-icon {
  width: 46px;
  height: 46px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 22px;
  flex-shrink: 0;
}
.stat-icon.blue {
  background: #eef4ff;
  color: #1769ff;
}
.stat-icon.green {
  background: #eefaf1;
  color: #13a34f;
}
.stat-icon.purple {
  background: #f3efff;
  color: #7a5af8;
}
.stat-icon.orange {
  background: #fff4ec;
  color: #ff7a2f;
}
.stat-num {
  font-size: 22px;
  font-weight: 700;
  color: #1f2d3d;
  line-height: 1.2;
}
.stat-label {
  margin-top: 3px;
  font-size: 12px;
  color: #909399;
}
.card {
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.05);
}
.filter-card {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}
.group-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.group-tab {
  border: 1px solid transparent;
  background: #f4f6f9;
  color: #606266;
  padding: 7px 14px;
  border-radius: 6px;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.15s;
}
.group-tab span {
  color: #a0a8b4;
  font-size: 12px;
  margin-left: 2px;
}
.group-tab:hover {
  color: #1769ff;
}
.group-tab.active {
  background: #fff;
  border-color: #1769ff;
  color: #1769ff;
  font-weight: 700;
  box-shadow: 0 0 0 1px #1769ff inset;
}
.group-tab.active span {
  color: #1769ff;
}
.filter-right {
  display: flex;
  gap: 8px;
  align-items: center;
}
.table-card {
  padding: 14px 16px 16px;
}
.mat-table :deep(th.el-table__cell) {
  background: #f5f7fa;
  color: #303133;
  font-weight: 600;
}
.mat-table :deep(.el-table__cell) {
  padding: 9px 0;
}
.code {
  font-weight: 700;
  color: #1f2d3d;
  font-family: Consolas, 'Courier New', monospace;
}
.price {
  font-size: 15px;
  font-weight: 700;
  color: #ff5722;
}
.missing {
  color: #e6a23c;
  font-size: 12px;
}
.time {
  font-size: 12px;
  color: #606266;
}
.empty {
  padding: 36px 0;
  text-align: center;
  color: #909399;
  font-size: 13px;
}
.foot-tip {
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #909399;
}
.form-tip {
  margin-left: 118px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
  background: #fafbfc;
  border-radius: 4px;
  padding: 8px 10px;
}
/* 调价弹窗 */
.price-head {
  background: #f6f8fb;
  border-radius: 6px;
  padding: 12px 14px;
}
.ph-code {
  font-size: 18px;
  font-weight: 700;
  color: #1f2d3d;
}
.ph-name {
  margin-top: 3px;
  font-size: 12px;
  color: #909399;
}
.price-compare {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
}
.pc-box {
  flex: 1;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 10px 12px;
  text-align: center;
}
.pc-box.new {
  border-color: #bfd4ff;
  background: #f5f9ff;
}
.pc-label {
  font-size: 12px;
  color: #909399;
}
.pc-val {
  margin-top: 4px;
  font-size: 20px;
  font-weight: 700;
  color: #303133;
}
.pc-val span {
  font-size: 12px;
  font-weight: 400;
  color: #909399;
  margin-left: 2px;
}
.pc-val.blue {
  color: #1769ff;
}
.pc-arrow {
  color: #c0c4cc;
  font-size: 18px;
}
.unit {
  margin-left: 8px;
  font-size: 12px;
  color: #909399;
}
.diff {
  font-weight: 700;
  font-size: 14px;
  color: #606266;
}
.diff.up {
  color: #f56c6c;
}
.diff.down {
  color: #13a34f;
}
.muted {
  color: #909399;
  font-size: 12px;
}

.tier-count {
  margin-top: 2px;
  font-size: 11px;
  color: #1769ff;
}
.tier-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.tier-head-info {
  font-size: 13px;
  color: #303133;
  line-height: 1.6;
}
.tier-head-info .muted {
  color: #909399;
  font-size: 12px;
}
.tier-foot-tip {
  margin-top: 10px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
}
.tier-form-hint {
  margin-top: 2px;
  font-size: 12px;
  color: #909399;
  line-height: 1.5;
}
.tier-dims {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}
.tier-dim-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.tier-dim-label {
  width: 48px;
  text-align: right;
  color: #606266;
  font-size: 13px;
}
.tier-dim-sep,
.tier-dim-unit {
  color: #909399;
  font-size: 13px;
}
</style>
