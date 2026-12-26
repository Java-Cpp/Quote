<template>
  <div class="hp-page">
    <div class="page-head">
      <div>
        <div class="page-title">历史价管理</div>
        <div class="page-sub">
          维护 historical_prices 表的历史成交记录（材料 / 形态 / 尺寸 / 重量口径 / 单价）。
          增删改会自动重建相似价检索用的特征向量，确保「历史价建议」召回结果与数据保持一致。
        </div>
      </div>
      <div class="head-actions">
        <el-button :loading="loading" @click="load"><el-icon><Refresh /></el-icon> 刷新</el-button>
        <el-button v-if="canEdit" type="primary" @click="openCreate"><el-icon><Plus /></el-icon> 新增记录</el-button>
      </div>
    </div>

    <!-- 筛选 -->
    <el-card shadow="never" class="sec-card">
      <div class="list-tools">
        <el-input v-model="filters.keyword" clearable placeholder="搜索料号" style="width: 200px" @keyup.enter="load" @clear="load" />
        <el-select v-model="filters.category" clearable placeholder="类别" style="width: 130px" @change="load">
          <el-option label="S" value="S" />
          <el-option label="BJ" value="BJ" />
        </el-select>
        <el-input v-model="filters.material" clearable placeholder="材料编码" style="width: 160px" @keyup.enter="load" @clear="load" />
        <el-button type="primary" plain @click="load"><el-icon><Search /></el-icon> 查询</el-button>
        <el-button @click="resetFilters">重置</el-button>
      </div>

      <el-table :data="items" border size="small" v-loading="loading" style="margin-top: 12px">
        <el-table-column type="index" width="50" label="#" />
        <el-table-column prop="part_no" label="料号" width="150" show-overflow-tooltip />
        <el-table-column prop="category" label="类别" width="70" />
        <el-table-column prop="material_code" label="材料" width="100" show-overflow-tooltip />
        <el-table-column label="形态" width="100">
          <template #default="{ row }">
            <el-tag v-if="row.shape" size="small" :type="shapeTagType(row.shape)">{{ shapeLabel(row.shape) }}</el-tag>
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column label="规格 / 尺寸" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ specText(row) }}</template>
        </el-table-column>
        <el-table-column prop="quantity" label="数量" width="80" align="right" />
        <el-table-column label="未税单价" width="110" align="right">
          <template #default="{ row }">¥{{ fmt(row.unit_price) }}</template>
        </el-table-column>
        <el-table-column prop="tax_basis" label="含税口径" width="110">
          <template #default="{ row }">{{ row.tax_basis === 'TAX_INCLUDED' ? '含税' : '未税' }}</template>
        </el-table-column>
        <el-table-column label="向量" width="80" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.has_embedding" size="small" type="success">已构建</el-tag>
            <el-tag v-else size="small" type="warning">缺失</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right" align="center">
          <template #default="{ row }">
            <template v-if="canEdit">
              <el-button size="small" @click="openEdit(row)">编辑</el-button>
              <el-button size="small" type="danger" @click="openDelete(row)">删除</el-button>
            </template>
            <span v-else class="readonly-hint">只读</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="total, prev, pager, next"
          @current-change="load"
        />
      </div>
    </el-card>

    <!-- 新增 / 编辑弹窗（两层：基础信息 + 特征向量） -->
    <el-dialog v-model="dialogVisible" width="720px" destroy-on-close>
      <template #header>
        <div class="dlg-head">
          <span class="dlg-title">{{ editingId ? '编辑历史价' : '新增历史价' }}</span>
          <span v-if="form.part_no || materialName" class="dlg-id">
            {{ [form.part_no, materialName].filter(Boolean).join(' · ') }}
          </span>
        </div>
      </template>
      <el-tabs v-model="activeTab" class="hp-tabs">
        <!-- 第一层：业务基础字段 -->
        <el-tab-pane label="基础信息" name="basic">
          <el-form :model="form" label-width="110px" class="hp-form">
            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="类别" required>
                  <el-select v-model="form.category" style="width: 100%">
                    <el-option label="S" value="S" />
                    <el-option label="BJ" value="BJ" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="材料编码">
                  <el-select v-model="form.material_code" filterable clearable placeholder="选择材料" style="width: 100%">
                    <el-option v-for="m in materialOptions" :key="m.code" :label="m.name ? `${m.code}（${m.name}）` : m.code" :value="m.code" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="料号" required>
                  <el-input v-model="form.part_no" placeholder="如 S-A26115195F1-054" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="供应商编码">
                  <el-select v-model="form.supplier_code" filterable clearable placeholder="选择供应商" style="width: 100%">
                    <el-option v-for="s in supplierOptions" :key="s.code" :label="s.name ? `${s.code}（${s.name}）` : s.code" :value="s.code" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="数量" required>
                  <el-input-number v-model="form.quantity" :min="0.001" :precision="3" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="未税单价" required>
                  <el-input-number v-model="form.unit_price" :min="0" :precision="4" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="含税口径">
                  <el-select v-model="form.tax_basis" style="width: 100%">
                    <el-option label="含税" value="TAX_INCLUDED" />
                    <el-option label="未税" value="TAX_EXCLUDED" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="质量标记">
                  <el-select v-model="form.quality_flag" style="width: 100%">
                    <el-option label="有效" value="VALID" />
                    <el-option label="存疑" value="SUSPECT" />
                  </el-select>
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>
        </el-tab-pane>

        <!-- 第二层：特征向量字段 -->
        <el-tab-pane label="特征向量" name="vector">
          <el-alert type="info" :closable="false" show-icon class="hp-vector-hint">
            以下字段用于构建相似价检索的 11 维特征向量。修改后保存会自动重建向量与索引。
          </el-alert>

          <!-- 图纸上传识图：带入形态/重量/尺寸/体积/表面积 -->
          <div class="hp-upload">
            <div class="hp-upload-head">上传图纸自动识别（2D + 3D 缺一不可）</div>
            <div class="hp-upload-row">
              <el-upload
                :auto-upload="false"
                :show-file-list="false"
                accept=".pdf,.dwg,.dxf,.png,.jpg,.jpeg,.webp"
                :on-change="onFile2dChange"
              >
                <el-button type="primary" plain :loading="parsing2d" size="small"><el-icon><Upload /></el-icon> 上传 2D 图纸</el-button>
              </el-upload>
              <span v-if="file2dName" class="hp-upload-file">
                {{ file2dName }}
                <el-tag v-if="parse2dResult?.ok" type="success" size="small">2D 完成</el-tag>
                <el-tag v-else-if="parse2dResult" type="warning" size="small">2D 部分识别</el-tag>
              </span>
            </div>
            <div class="hp-upload-row">
              <el-upload
                :auto-upload="false"
                :show-file-list="false"
                accept=".step,.stp"
                :on-change="onFile3dChange"
              >
                <el-button type="primary" plain :loading="parsing3d" size="small"><el-icon><Upload /></el-icon> 上传 3D 图纸</el-button>
              </el-upload>
              <span v-if="file3dName" class="hp-upload-file">
                {{ file3dName }}
                <el-tag v-if="parse3dResult?.ok" type="success" size="small">3D 完成</el-tag>
                <el-tag v-else-if="parse3dResult" type="warning" size="small">3D 部分识别</el-tag>
                <el-tag v-if="aiParsing" type="info" size="small">AI 识图中…</el-tag>
                <el-tag v-else-if="aiDone" type="success" size="small">AI 识图完成</el-tag>
              </span>
            </div>
            <div v-if="parse2dResult?.error || parse3dResult?.error" class="hp-upload-err">{{ parse2dResult?.error || parse3dResult?.error }}</div>
          </div>

          <el-form :model="form" label-width="130px" class="hp-form">
            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="形态">
                  <el-select v-model="form.shape" clearable placeholder="可选" style="width: 100%">
                    <el-option label="方形" value="SQUARE" />
                    <el-option label="圆柱类（圆棒/圆管/型材）" value="CYLINDER" />
                    <el-option label="不规则/未知" value="IRREGULAR" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="单件重量 (kg)">
                  <el-input-number v-model="form.weight_kg" :min="0" :precision="4" :controls="false" placeholder="可选" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="尺寸 X (mm)">
                  <el-input-number v-model="form.dims_mm[0]" :min="0" :precision="4" :controls="false" placeholder="长/直径" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="尺寸 Y (mm)">
                  <el-input-number v-model="form.dims_mm[1]" :min="0" :precision="4" :controls="false" placeholder="宽/长度" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="尺寸 Z (mm)">
                  <el-input-number v-model="form.dims_mm[2]" :min="0" :precision="4" :controls="false" placeholder="高" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="体积 (mm³)">
                  <el-input-number v-model="form.volume_mm3" :min="0" :precision="4" :controls="false" placeholder="可选" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="表面积 (mm²)">
                  <el-input-number v-model="form.surface_area_mm2" :min="0" :precision="4" :controls="false" placeholder="可选" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="公差等级">
                  <el-select v-model="form.tolerance_grade" clearable disabled placeholder="暂未维护" style="width: 100%">
                    <el-option label="无（未标注）" value="none" />
                    <el-option label="中等级" value="m" />
                    <el-option label="精密级" value="precision" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="外观要求">
                  <el-select v-model="form.appearance" clearable disabled placeholder="暂未维护" style="width: 100%">
                    <el-option label="常规外观" value="STANDARD" />
                    <el-option label="无毛刺" value="NO_BURR" />
                    <el-option label="无划伤/无磕碰" value="NO_SCRATCH" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="是否有螺纹">
                  <el-switch v-model="form.thread" disabled />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="是否激光打码">
                  <el-switch v-model="form.laser_mark" disabled />
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="加工工序">
                  <el-select v-model="form.process_names" multiple filterable allow-create default-first-option disabled placeholder="暂未维护" style="width: 100%">
                    <el-option v-for="p in ['车削', '铣削', '钻孔', '攻丝', '线切割', '磨光', '抛光']" :key="p" :label="p" :value="p" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="毛坯规格文本">
                  <el-input v-model="form.weight_basis" type="textarea" :rows="2" disabled placeholder="暂未维护" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>
        </el-tab-pane>
      </el-tabs>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const canEdit = computed(() => auth.isCostAdmin)

// 编辑弹窗标题栏显示的材料名（按 form.material_code 从选项里查）
const materialName = computed(() => {
  if (!form.material_code) return ''
  const m = materialOptions.value.find((x) => x.code === form.material_code)
  return m?.name || form.material_code
})

const loading = ref(false)
const saving = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 50

const materialOptions = ref([])
const supplierOptions = ref([])

const filters = reactive({ keyword: '', category: '', material: '' })

const dialogVisible = ref(false)
const editingId = ref(null)
const activeTab = ref('basic')
const form = reactive(defaultForm())

// 图纸上传识图状态（新增时带入特征向量字段）
const file2d = ref(null)
const file2dName = ref('')
const parsing2d = ref(false)
const parse2dResult = ref(null)
const file3d = ref(null)
const file3dName = ref('')
const parsing3d = ref(false)
const parse3dResult = ref(null)
const aiParsing = ref(false)
const aiDone = ref(false)
const dims3d = ref({}) // 仅记录 3D 包围盒实测尺寸，作为尺寸/形态的权威来源

function defaultForm() {
  return {
    category: 'S',
    material_code: '',
    part_no: '',
    supplier_code: '',
    quantity: 1,
    unit_price: 0,
    currency: 'CNY',
    tax_basis: 'TAX_INCLUDED',
    quality_flag: 'VALID',
    shape: '',
    weight_kg: null,
    dims_mm: [null, null, null],
    volume_mm3: null,
    surface_area_mm2: null,
    tolerance_grade: '',
    appearance: '',
    thread: false,
    laser_mark: false,
    process_names: [],
    weight_basis: '',
  }
}

function fmt(v) {
  if (v === null || v === undefined) return '—'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 4 })
}

// 匹配语义层形态只有三类：SQUARE（方件）/ CYLINDER（圆柱类）/ IRREGULAR（不规则）。
// 旧枚举 ROD / TUBE / LENGTH（2D 解析、历史数据）一律归一为 CYLINDER。
function toMatchShape(v) {
  const code = String(v || '').trim().toUpperCase()
  if (code === 'ROD' || code === 'TUBE' || code === 'LENGTH') return 'CYLINDER'
  return code
}

// 将图纸识别的几何量带入特征向量字段（形态/重量/尺寸/体积/表面积）
function applySuggestedVector(suggested, { is3d }) {
  // 几何量：仅 3D（STEP）来源可信
  if (is3d) {
    form.volume_mm3 = Number(suggested.volume_mm3) > 0 ? Number(suggested.volume_mm3) : null
    form.surface_area_mm2 = Number(suggested.surface_area_mm2) > 0 ? Number(suggested.surface_area_mm2) : null
    const parsedWeight = Number(suggested.weight_kg ?? suggested.material_weight_kg)
    if (parsedWeight > 0) form.weight_kg = parsedWeight
    const nextDims = {}
    for (const key of ['length_mm', 'width_mm', 'height_mm']) {
      const value = Number(suggested[key])
      if (Number.isFinite(value) && value > 0) nextDims[key] = value
    }
    if (Object.keys(nextDims).length) {
      dims3d.value = { ...nextDims }
      form.dims_mm = [
        nextDims.length_mm ?? null,
        nextDims.width_mm ?? null,
        nextDims.height_mm ?? null,
      ]
    }
    // 形态：优先 3D 包围盒「两短一长」判断（与后端 infer_effective_shape 同规则）
    const sorted3 = ['length_mm', 'width_mm', 'height_mm']
      .map((k) => Number(suggested[k]))
      .filter((v) => Number.isFinite(v) && v > 0)
      .sort((x, y) => x - y)
    if (sorted3.length === 3) {
      const [a, b, c] = sorted3
      if (b / a <= 1.111 && a / c < 0.8) {
        form.shape = 'CYLINDER'
      }
    }
    if (!form.shape && suggested.blank_shape) {
      form.shape = toMatchShape(suggested.blank_shape)
    }
  } else {
    // 2D 来源：重量（标题栏）、形态标注（blank_shape）
    const parsedWeight = Number(suggested.weight_kg ?? suggested.material_weight_kg)
    if (parsedWeight > 0) form.weight_kg = parsedWeight
    if (suggested.blank_shape && !form.shape) {
      form.shape = toMatchShape(suggested.blank_shape)
    }
  }
}

async function onFile2dChange(uploadFile) {
  const file = uploadFile.raw
  if (!file) return
  file2d.value = file
  parsing2d.value = true
  parse2dResult.value = null
  aiDone.value = false
  file2dName.value = file.name
  const fd = new FormData()
  fd.append('file', file)
  try {
    const { data } = await api.post('/drawings/preview-parse', fd, { timeout: 180000 })
    parse2dResult.value = data
    applySuggestedVector(data.suggested || {}, { is3d: false })
    ElMessage[data.ok ? 'success' : 'warning'](data.ok ? '2D 图纸解析完成' : (data.error || '2D 图纸未能完整解析'))
    await tryRunAiParse()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '2D 图纸解析失败')
  } finally {
    parsing2d.value = false
  }
}

async function onFile3dChange(uploadFile) {
  const file = uploadFile.raw
  if (!file) return
  file3d.value = file
  parsing3d.value = true
  parse3dResult.value = null
  aiDone.value = false
  file3dName.value = file.name
  const fd = new FormData()
  fd.append('file', file)
  try {
    const { data } = await api.post('/drawings/preview-parse', fd, { timeout: 180000 })
    parse3dResult.value = data
    applySuggestedVector(data.suggested || {}, { is3d: true })
    ElMessage[data.ok ? 'success' : 'warning'](data.ok ? '3D 图纸解析完成' : (data.error || '3D 图纸未能完整解析'))
    await tryRunAiParse()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '3D 图纸解析失败')
  } finally {
    parsing3d.value = false
  }
}

async function tryRunAiParse() {
  if (!file2d.value || !file3d.value || !parse2dResult.value || !parse3dResult.value) return
  aiParsing.value = true
  aiDone.value = false
  try {
    const fd = new FormData()
    fd.append('file_2d', file2d.value)
    fd.append('file_3d', file3d.value)
    fd.append('context', JSON.stringify({
      suggested_2d: parse2dResult.value.suggested || {},
      annotations: (parse2dResult.value.annotations || []).slice(0, 120),
      features: (parse2dResult.value.features || []).slice(0, 40),
      suggested_3d: parse3dResult.value.suggested || {},
    }))
    const { data } = await api.post('/history/ai-parse', fd, { timeout: 180000 })
    const s = data.suggestions || {}
    // 形态：AI 结果覆盖（仅 SQUARE/CYLINDER/IRREGULAR）
    if (s.shape?.value) {
      const aiShape = toMatchShape(s.shape.value)
      if (['SQUARE', 'CYLINDER', 'IRREGULAR'].includes(aiShape)) form.shape = aiShape
    }
    // 尺寸：3D 包围盒是权威来源，AI 尺寸仅在无 3D 时兜底
    const aiDims = s.dims?.value || {}
    const aiShape = toMatchShape(s.shape?.value)
    const d3 = dims3d.value || {}
    const has3d = ['length_mm', 'width_mm', 'height_mm'].every((k) => Number(d3[k]) > 0)
    if (!has3d) {
      if (aiShape === 'CYLINDER' && Number(aiDims.diameter) > 0 && Number(aiDims.length) > 0) {
        form.dims_mm = [Number(aiDims.diameter), Number(aiDims.diameter), Number(aiDims.length)]
      } else if (aiShape === 'SQUARE' && ['length', 'width', 'height'].every((k) => Number(aiDims[k]) > 0)) {
        form.dims_mm = [Number(aiDims.length), Number(aiDims.width), Number(aiDims.height)]
      }
    }
    if (data.warnings?.length) {
      ElMessage.warning(`AI 识图部分字段已忽略：${data.warnings.join('；')}`)
    }
  } catch (e) {
    ElMessage.warning(e.response?.data?.detail || 'AI 识图未完成，已保留规则解析结果')
  } finally {
    aiParsing.value = false
    aiDone.value = true
  }
}

function shapeLabel(shape) {
  return { SQUARE: '方形', CYLINDER: '圆柱类', IRREGULAR: '不规则' }[shape] || shape || '—'
}
function shapeTagType(shape) {
  return { SQUARE: 'primary', CYLINDER: 'success', IRREGULAR: 'info' }[shape] || 'info'
}

function specText(row) {
  if (row.dims_mm && row.dims_mm.length) {
    return row.dims_mm.join(' × ') + ' mm'
  }
  if (row.weight_basis) return row.weight_basis
  return '—'
}

async function load() {
  loading.value = true
  try {
    const params = { limit: pageSize, offset: (page.value - 1) * pageSize }
    if (filters.keyword) params.keyword = filters.keyword
    if (filters.category) params.category = filters.category
    if (filters.material) params.material = filters.material
    const { data } = await api.get('/historical-prices', { params })
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error('加载失败：' + (e.response?.data?.detail || e.message))
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  filters.keyword = ''
  filters.category = ''
  filters.material = ''
  page.value = 1
  load()
}

async function loadOptions() {
  try {
    const [matRes, supRes] = await Promise.all([
      api.get('/materials', { params: { include_inactive: true } }),
      api.get('/suppliers'),
    ])
    materialOptions.value = (matRes.data || []).map((m) => ({ code: m.code, name: m.name }))
    supplierOptions.value = (supRes.data || []).map((s) => ({ code: s.supplier_code, name: s.name }))
  } catch (e) {
    // 下拉选项加载失败不阻断主流程
    console.warn('加载材料/供应商选项失败', e)
  }
}

function resetDrawing() {
  file2d.value = null
  file2dName.value = ''
  parse2dResult.value = null
  file3d.value = null
  file3dName.value = ''
  parse3dResult.value = null
  parsing2d.value = false
  parsing3d.value = false
  aiParsing.value = false
  aiDone.value = false
  dims3d.value = {}
}

function openCreate() {
  editingId.value = null
  activeTab.value = 'basic'
  Object.assign(form, defaultForm())
  resetDrawing()
  dialogVisible.value = true
}

function openEdit(row) {
  editingId.value = row.id
  activeTab.value = 'basic'
  const dims = row.dims_mm || []
  Object.assign(form, {
    category: row.category,
    material_code: row.material_code || '',
    part_no: row.part_no || '',
    supplier_code: row.supplier_code || '',
    quantity: row.quantity ?? 1,
    unit_price: row.unit_price ?? 0,
    currency: row.currency || 'CNY',
    tax_basis: row.tax_basis || 'TAX_INCLUDED',
    quality_flag: row.quality_flag || 'VALID',
    shape: row.shape || '',
    weight_kg: row.weight_kg ?? null,
    dims_mm: [dims[0] ?? null, dims[1] ?? null, dims[2] ?? null],
    volume_mm3: row.volume_mm3 ?? null,
    surface_area_mm2: row.surface_area_mm2 ?? null,
    tolerance_grade: row.tolerance_grade || '',
    appearance: row.appearance || '',
    thread: !!row.thread,
    laser_mark: !!row.laser_mark,
    process_names: row.process_names || [],
    weight_basis: row.weight_basis || '',
  })
  dialogVisible.value = true
}

async function save() {
  if (!form.category) {
    ElMessage.warning('请选择类别')
    return
  }
  if (!form.part_no || !form.part_no.trim()) {
    ElMessage.warning('请填写料号（全局唯一）')
    return
  }
  if (!form.quantity || form.quantity <= 0) {
    ElMessage.warning('数量必须大于 0')
    return
  }
  saving.value = true
  try {
    const payload = {
      supplier_code: form.supplier_code || null,
      part_no: form.part_no,
      category: form.category,
      material_code: form.material_code || null,
      quantity: form.quantity,
      unit_price: form.unit_price,
      currency: form.currency,
      tax_basis: form.tax_basis,
      quality_flag: form.quality_flag,
      shape: form.shape || null,
      weight_kg: form.weight_kg ?? null,
      dims_mm: form.dims_mm.filter((v) => v !== null && v !== undefined && v !== ''),
      volume_mm3: form.volume_mm3 ?? null,
      surface_area_mm2: form.surface_area_mm2 ?? null,
      tolerance_grade: form.tolerance_grade || null,
      appearance: form.appearance || null,
      thread: form.thread,
      laser_mark: form.laser_mark,
      process_names: form.process_names || [],
      weight_basis: form.weight_basis || null,
    }
    if (editingId.value) {
      await api.put(`/historical-prices/${editingId.value}`, payload)
      ElMessage.success('已保存')
    } else {
      await api.post('/historical-prices', payload)
      ElMessage.success('已新增')
    }
    dialogVisible.value = false
    load()
  } catch (e) {
    ElMessage.error('保存失败：' + (e.response?.data?.detail || e.message))
  } finally {
    saving.value = false
  }
}

async function openDelete(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除该历史价记录吗？\n料号：${row.part_no || '—'}\n单价：¥${fmt(row.unit_price)}\n\n删除后该记录将不再参与相似价检索。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await api.delete(`/historical-prices/${row.id}`)
    ElMessage.success('已删除')
    load()
  } catch (e) {
    ElMessage.error('删除失败：' + (e.response?.data?.detail || e.message))
  }
}

onMounted(() => {
  load()
  loadOptions()
})
</script>

<style scoped>
.hp-page { padding: 20px; }
.page-head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 18px; }
.page-title { font-size: 20px; font-weight: 600; color: #303133; }
.page-sub { margin-top: 6px; color: #909399; font-size: 13px; line-height: 1.6; max-width: 760px; }
.head-actions { display: flex; gap: 8px; }
.sec-card { margin-bottom: 16px; }
.list-tools { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.pager { display: flex; justify-content: flex-end; margin-top: 14px; }
.hp-form { max-height: 60vh; overflow-y: auto; padding-right: 6px; }
.hp-tabs { margin-top: -4px; }
.hp-vector-hint { margin-bottom: 14px; }
.hp-upload { margin-bottom: 14px; padding: 12px 14px; background: #fafafa; border: 1px solid #ebeef5; border-radius: 6px; }
.hp-upload-head { font-size: 13px; font-weight: 600; color: #303133; margin-bottom: 10px; }
.hp-upload-row { display: flex; align-items: center; gap: 12px; margin-bottom: 8px; }
.hp-upload-file { display: flex; align-items: center; gap: 6px; font-size: 12px; color: #606266; }
.hp-upload-err { margin-top: 4px; font-size: 12px; color: #e6a23c; }
.readonly-hint { color: #c0c4cc; font-size: 12px; }
.dlg-head { display: flex; align-items: center; gap: 10px; }
.dlg-title { font-size: 16px; font-weight: 600; color: #303133; }
.dlg-id { font-size: 13px; color: #909399; font-weight: 400; }
</style>
