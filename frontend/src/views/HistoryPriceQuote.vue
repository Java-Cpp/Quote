<template>
  <div class="page">
    <el-alert
      title="历史采购价建议"
      description="上传图纸提取可用参数，再按历史实际成交价查找相似件。结果是未税采购价参考，不会创建或改写原报价单。"
      type="info"
      show-icon
      :closable="false"
      class="intro"
    />

    <el-card header="图纸与报价条件" class="section-card">
      <el-alert
        title="请分别上传 2D 图纸与 3D 图纸（缺一不可）"
        description="2D 图纸（PDF/DWG/DXF）读取材料、公差、螺纹、表面处理等标注；3D 图纸（STEP）读取长宽高、体积、表面积、重量、形态。两图都解析完成、AI 识图返回结果后才可查询历史相似价。"
        type="warning"
        show-icon
        :closable="false"
        class="upload-hint"
      />
      <div class="upload-duo">
        <div class="upload-box">
          <div class="upload-box-title">2D 图纸 <span class="req">必填</span></div>
          <el-upload
            :auto-upload="false"
            :show-file-list="false"
            accept=".pdf,.dwg,.dxf,.png,.jpg,.jpeg,.webp"
            :on-change="onFile2dChange"
          >
            <el-button type="primary" plain :loading="parsing2d"><el-icon><Upload /></el-icon> 上传 2D 图纸</el-button>
          </el-upload>
          <div v-if="file2dName" class="file-line">
            <span>{{ file2dName }}</span>
            <el-tag v-if="parse2dResult?.ok" type="success">2D 解析完成</el-tag>
            <el-tag v-else-if="parse2dResult" type="warning">2D 部分识别</el-tag>
            <el-tag v-if="aiParsing" type="info">AI 识图中…</el-tag>
            <el-tag v-else-if="aiResult?.confidence != null" type="success">AI 识图完成</el-tag>
          </div>
          <div v-if="parse2dResult" class="parse-summary">
            <span>识别标注 {{ parse2dResult.annotations?.length || 0 }} 项</span>
            <span>识别特征 {{ parse2dResult.features?.length || 0 }} 项</span>
          </div>
        </div>
        <div class="upload-box">
          <div class="upload-box-title">3D 图纸 <span class="req">必填</span></div>
          <el-upload
            :auto-upload="false"
            :show-file-list="false"
            accept=".step,.stp"
            :on-change="onFile3dChange"
          >
            <el-button type="primary" plain :loading="parsing3d"><el-icon><Upload /></el-icon> 上传 3D 图纸</el-button>
          </el-upload>
          <div v-if="file3dName" class="file-line">
            <span>{{ file3dName }}</span>
            <el-tag v-if="parse3dResult?.ok" type="success">3D 解析完成</el-tag>
            <el-tag v-else-if="parse3dResult" type="warning">3D 部分识别</el-tag>
          </div>
          <div v-if="parse3dResult" class="parse-summary">
            <span v-if="volumeMm3">体积 {{ fmt(volumeMm3) }} mm³</span>
            <span v-if="surfaceAreaMm2">表面积 {{ fmt(surfaceAreaMm2) }} mm²</span>
            <span v-if="Object.keys(dims).length">外形尺寸 {{ dimsText }}</span>
          </div>
        </div>
      </div>
      <el-alert v-if="parse2dResult?.error || parse3dResult?.error" :title="parse2dResult?.error || parse3dResult?.error" type="warning" :closable="false" show-icon class="parse-alert" />
      <div v-if="aiResult?.summary" class="ai-summary">
        <el-icon><MagicStick /></el-icon>
        <span>{{ aiResult.summary }}</span>
        <span v-if="aiResult.confidence != null" class="ai-conf">置信度 {{ Math.round(aiResult.confidence * 100) }}%</span>
      </div>

      <el-form :model="form" label-width="112px" class="quote-form">
        <el-row :gutter="18">
          <el-col :xs="24" :md="8">
            <el-form-item label="历史类别" required>
              <el-select v-model="form.history_category" style="width:100%">
                <el-option label="机加件（S）" value="S" />
                <el-option label="钣金件（BJ）" value="BJ" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="材料牌号">
              <el-select v-model="form.material_code" filterable clearable placeholder="选择材料" style="width:100%">
                <el-option v-for="m in materials" :key="m.id" :label="`${m.code} · ${m.name}`" :value="m.code" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="表面处理">
              <el-select v-model="form.surface_treatment" clearable style="width:100%">
                <el-option label="无" value="NONE" />
                <el-option v-for="s in surfaces" :key="s.code" :label="s.name" :value="s.code" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="单件重量 (kg)">
              <el-input-number v-model="form.weight_kg" :min="0" :precision="4" :controls="false" placeholder="STEP 有体积时可留空" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="毛坯形态">
              <el-select v-model="form.shape" clearable placeholder="可选" style="width:100%">
                <template v-if="form.history_category === 'BJ'">
                  <el-option label="不规则/未知" value="IRREGULAR" />
                </template>
                <template v-else>
                  <el-option label="方形" value="SQUARE" />
                  <el-option label="圆柱类（圆棒/圆管/型材）" value="CYLINDER" />
                  <el-option label="不规则/未知" value="IRREGULAR" />
                </template>
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-button type="primary" :loading="loading" :disabled="!canRecommend" @click="recommend">
          {{ recommendDisabledText }}
        </el-button>
      </el-form>
    </el-card>

    <template v-if="result">
      <el-card v-if="result.matched_count" class="result-card">
        <div class="result-head">
          <div>
            <div class="eyebrow">建议单价 · 未税</div>
            <div class="range">¥{{ money(result.unit_price_excl_tax) }} <small>/ 件</small></div>
            <div class="total">历史参考单价区间：¥{{ money(result.unit_price_low) }} – ¥{{ money(result.unit_price_high) }} / 件</div>
          </div>
          <div class="confidence">
            <span>参考置信度</span>
            <el-tag :type="confidenceType(result.confidence)">{{ confidenceName(result.confidence) }}</el-tag>
            <small>{{ result.matched_count }} 个相似成交 / {{ result.sample_count }} 笔同类历史</small>
          </div>
        </div>
        <el-divider />
        <div class="cost-hints">
          <span>当前材料费估算：¥{{ money(result.current_material_cost) }}/件</span>
          <span>当前表面处理费估算：¥{{ money(result.current_surface_cost) }}/件</span>
        </div>
        <p class="method-note">{{ result.message }}</p>
      </el-card>
      <el-alert v-else :title="result.message" type="warning" show-icon :closable="false" class="result-card" />

      <el-card v-if="result.comparables?.length" header="相似历史成交" class="section-card">
        <el-table :data="result.comparables" border stripe>
          <el-table-column prop="part_no" label="历史料号" min-width="150" />
          <el-table-column prop="part_name" label="品名" min-width="120" />
          <el-table-column prop="supplier" label="供应商" min-width="110" />
          <el-table-column prop="ordered_at" label="采购日期" width="120" />
          <el-table-column prop="quantity" label="历史数量" width="95" align="right" />
          <el-table-column label="历史未税单价" width="125" align="right">
            <template #default="{ row }">¥{{ money(row.unit_price_excl_tax) }}</template>
          </el-table-column>
          <el-table-column label="历史含税单价" width="125" align="right">
            <template #default="{ row }">¥{{ money(row.unit_price_incl_tax) }}</template>
          </el-table-column>
          <el-table-column label="历史含税总价" width="125" align="right">
            <template #default="{ row }">¥{{ money(row.total_price_incl_tax) }}</template>
          </el-table-column>
          <el-table-column label="相似度" width="105" align="center">
            <template #default="{ row }">{{ fmtSimilarity(row.similarity_percent) }}%</template>
          </el-table-column>
          <el-table-column label="匹配依据" min-width="150">
            <template #default="{ row }">{{ row.match_reasons?.join('、') || '类别及基础字段' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="80" align="center" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openDetail(row)">详情</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div class="footnote">历史成交单价来自采购记录；含税总价按含税单价 × 历史采购数量计算，供采购参考。</div>
      </el-card>
    </template>

    <el-dialog v-model="detailVisible" title="零件参数详情" width="720px">
      <template v-if="detailRow">
        <el-descriptions :column="2" border size="small" class="detail-desc">
          <el-descriptions-item label="历史料号">{{ detailRow.part_no }}</el-descriptions-item>
          <el-descriptions-item label="品名">{{ detailRow.part_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="材料牌号">{{ detailRow.material_code || '-' }}</el-descriptions-item>
          <el-descriptions-item label="毛坯形态">{{ shapeName(detailRow.shape) }}</el-descriptions-item>
          <el-descriptions-item label="毛坯备注">{{ detailRow.blank_shape || '-' }}</el-descriptions-item>
          <el-descriptions-item label="三边尺寸 (mm)">{{ fmtDims(detailRow.dims) }}</el-descriptions-item>
          <el-descriptions-item label="重量 (kg)">{{ fmt(detailRow.weight_kg) }}</el-descriptions-item>
          <el-descriptions-item label="体积 (mm³)">{{ fmt(detailRow.volume_mm3) }}</el-descriptions-item>
          <el-descriptions-item label="表面积 (mm²)">{{ fmt(detailRow.surface_area_mm2) }}</el-descriptions-item>
          <el-descriptions-item label="公差等级">{{ toleranceName(detailRow.tolerance_grade) }}</el-descriptions-item>
          <el-descriptions-item label="外观要求">{{ appearanceName(detailRow.appearance) }}</el-descriptions-item>
          <el-descriptions-item label="螺纹">{{ detailRow.thread ? '有' : '无' }}</el-descriptions-item>
          <el-descriptions-item label="激光打码">{{ detailRow.laser_mark ? '有' : '无' }}</el-descriptions-item>
          <el-descriptions-item label="表面处理">{{ surfaceName(detailRow.surface_treatment) }}</el-descriptions-item>
          <el-descriptions-item label="加工工序" :span="2">{{ (detailRow.processes || []).join('、') || '-' }}</el-descriptions-item>
        </el-descriptions>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'

const materials = ref([])
const surfaces = ref([])
const loading = ref(false)
const aiParsing = ref(false)
const aiDone = ref(false)
const aiResult = ref(null)
const volumeMm3 = ref(null)
const surfaceAreaMm2 = ref(null)
const dims = ref({})
const dims3d = ref({}) // 仅记录 3D（STEP）包围盒实测尺寸，作为尺寸/形态的权威来源
const result = ref(null)
const detailVisible = ref(false)
const detailRow = ref(null)

// 2D 图纸状态
const file2dName = ref('')
const parsing2d = ref(false)
const parse2dResult = ref(null)
const file2d = ref(null)

// 3D 图纸状态
const file3dName = ref('')
const parsing3d = ref(false)
const parse3dResult = ref(null)
const file3d = ref(null)

// 缺一不可：2D 和 3D 都解析完成才可查询
const bothReady = computed(() => !!(parse2dResult.value && parse3dResult.value))

// 查询按钮解锁条件：2D + 3D 都解析完成，且 AI 识图流程已结束（返回结果或明确失败）
const canRecommend = computed(() => bothReady.value && aiDone.value)

// 查询按钮禁用时的提示文案
const recommendDisabledText = computed(() => {
  if (!bothReady.value) return '请先上传并解析 2D + 3D 图纸'
  if (aiParsing.value) return 'AI 识图中，请稍候…'
  if (!aiDone.value) return '等待 AI 识图完成…'
  return '查询历史相似价'
})

// 匹配语义层形态只有三类：SQUARE（方件）/ CYLINDER（圆柱类）/ IRREGULAR（不规则）。
// 旧枚举 ROD / TUBE / LENGTH（2D 解析、历史数据）一律归一为 CYLINDER。
function toMatchShape(v) {
  const code = String(v || '').trim().toUpperCase()
  if (code === 'ROD' || code === 'TUBE' || code === 'LENGTH') return 'CYLINDER'
  return code
}

const form = reactive({
  history_category: 'S',
  material_code: '',
  quantity: 1,
  surface_treatment: 'NONE',
  surface_color: '',
  weight_kg: null,
  shape: '',
  tolerance_grade: '',
  appearance: '',
  thread: false,
  laser_mark: false,
  processes: [],
})

// 钣金件（BJ）只允许「不规则/未知」一种形态；
// 切换到钣金件时，若已选了不允许的形态则自动清空，避免残留非法值。
const _SHAPE_ALLOWED = { BJ: ['IRREGULAR'] }
watch(
  () => form.history_category,
  (cat) => {
    const allowed = _SHAPE_ALLOWED[cat]
    if (allowed && form.shape && !allowed.includes(form.shape)) {
      form.shape = ''
    }
  }
)

const dimsText = computed(() => Object.values(dims.value).map((v) => fmt(v)).join(' × ') + ' mm')

async function loadOptions() {
  const [matRes, priceRes] = await Promise.all([api.get('/materials'), api.get('/pricing/options')])
  materials.value = matRes.data || []
  surfaces.value = (priceRes.data?.surface_treatments || []).filter((s) => s.code !== 'NONE')
}

function applySuggested(suggested, { is3d }) {
  // 类别：由文件名前缀推导（S- → 机加件 / BJ- → 钣金件），仅当用户尚未手动选定类别时回填
  if (suggested.category === 'S' || suggested.category === 'BJ') {
    form.history_category = suggested.category
  }
  // 几何量：仅 3D（STEP）来源可信
  if (is3d) {
    volumeMm3.value = Number(suggested.volume_mm3) > 0 ? Number(suggested.volume_mm3) : null
    surfaceAreaMm2.value = Number(suggested.surface_area_mm2) > 0 ? Number(suggested.surface_area_mm2) : null
    const parsedWeight = Number(suggested.weight_kg ?? suggested.material_weight_kg)
    if (parsedWeight > 0) form.weight_kg = parsedWeight
    const nextDims = {}
    for (const key of ['length_mm', 'width_mm', 'height_mm']) {
      const value = Number(suggested[key])
      if (Number.isFinite(value) && value > 0) nextDims[key] = value
    }
    if (Object.keys(nextDims).length) {
      dims.value = nextDims
      dims3d.value = { ...nextDims }
    }
    if (suggested.blank_shape) {
      form.shape = form.history_category === 'BJ' ? 'IRREGULAR' : toMatchShape(suggested.blank_shape)
    }
  }
  // 语义量：2D 的 OCR 规则解析（材料/表面处理），后续再由 AI 覆盖
  const rawMaterial = String(suggested.material_code || suggested.material || '').trim().toLowerCase()
  const match = materials.value.find((m) => m.code.toLowerCase() === rawMaterial || m.name.toLowerCase() === rawMaterial)
  if (match) form.material_code = match.code
  if (suggested.surface_treatment) form.surface_treatment = suggested.surface_treatment
}

async function onFile2dChange(uploadFile) {
  const file = uploadFile.raw
  if (!file) return
  file2d.value = file
  parsing2d.value = true
  parse2dResult.value = null
  aiResult.value = null
  aiDone.value = false
  file2dName.value = file.name
  const fd = new FormData()
  fd.append('file', file)
  try {
    const { data } = await api.post('/drawings/preview-parse', fd, { timeout: 180000 })
    parse2dResult.value = data
    applySuggested(data.suggested || {}, { is3d: false })
    ElMessage[data.ok ? 'success' : 'warning'](data.ok ? '2D 图纸解析完成' : (data.error || '2D 图纸未能完整解析'))
    // 若 3D 也已解析，触发一次 AI 融合识图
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
  aiResult.value = null
  aiDone.value = false
  file3dName.value = file.name
  const fd = new FormData()
  fd.append('file', file)
  try {
    const { data } = await api.post('/drawings/preview-parse', fd, { timeout: 180000 })
    parse3dResult.value = data
    applySuggested(data.suggested || {}, { is3d: true })
    ElMessage[data.ok ? 'success' : 'warning'](data.ok ? '3D 图纸解析完成' : (data.error || '3D 图纸未能完整解析'))
    await tryRunAiParse()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '3D 图纸解析失败')
  } finally {
    parsing3d.value = false
  }
}

async function tryRunAiParse() {
  // 只有 2D + 3D 都解析完成后才做 AI 融合识图
  if (!file2d.value || !file3d.value || !parse2dResult.value || !parse3dResult.value) return
  aiParsing.value = true
  aiDone.value = false
  aiResult.value = null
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
    aiResult.value = data
    const s = data.suggestions || {}
    // AI 结果优先覆盖语义字段
    if (s.material_code?.value) form.material_code = s.material_code.value
    // BJ 只能选「不规则/未知」，AI 识别出的其他形态一律忽略，避免残留非法值
    if (s.shape?.value) {
      form.shape = (form.history_category === 'BJ')
        ? 'IRREGULAR'
        : toMatchShape(s.shape.value)
    }
    if (s.tolerance_grade?.value) form.tolerance_grade = s.tolerance_grade.value
    if (s.appearance?.value) form.appearance = s.appearance.value
    if (s.surface_treatment?.value) form.surface_treatment = s.surface_treatment.value
    if (s.thread?.value != null) form.thread = !!s.thread.value
    if (s.laser_mark?.value != null) form.laser_mark = !!s.laser_mark.value
    if (Array.isArray(s.processes?.value) && s.processes.value.length) form.processes = s.processes.value
    // 尺寸：3D 包围盒是实测值，优先级高于 AI 推断（AI 可能编造数值，如把 6×110×6
    // 的圆柱说成 110×30×6 的方件）。仅当 AI 尺寸与 3D 实测一致（±10%）时才采用。
    const aiDims = s.dims?.value || {}
    const aiShape = toMatchShape(s.shape?.value)
    const d3 = dims3d.value || {}
    const has3d = ['length_mm', 'width_mm', 'height_mm'].every((k) => Number(d3[k]) > 0)
    if (has3d) {
      const sorted3 = ['length_mm', 'width_mm', 'height_mm'].map((k) => Number(d3[k])).sort((x, y) => x - y)
      const [a, b, c] = sorted3
      // 3D 包围盒「两短一长」且两短接近 → 圆柱类（与后端 infer_effective_shape 同规则）
      if (b / a <= 1.111 && a / c < 0.8) {
        form.shape = 'CYLINDER'
        dims.value = { length_mm: c, width_mm: a, height_mm: a }
      } else {
        // 非圆柱：校验 AI 尺寸与 3D 实测是否一致，一致才采用，否则保留 3D 尺寸
        let aiTri = null
        if (aiShape === 'CYLINDER' && Number(aiDims.diameter) > 0 && Number(aiDims.length) > 0) {
          aiTri = [Number(aiDims.diameter), Number(aiDims.diameter), Number(aiDims.length)].sort((x, y) => x - y)
        } else if (aiShape === 'SQUARE' && ['length', 'width', 'height'].every((k) => Number(aiDims[k]) > 0)) {
          aiTri = ['length', 'width', 'height'].map((k) => Number(aiDims[k])).sort((x, y) => x - y)
        }
        const close = aiTri && aiTri.every((v, i) => Math.abs(v - sorted3[i]) <= 0.1 * Math.max(sorted3[i], 1e-6))
        if (close) {
          if (aiShape === 'CYLINDER') {
            dims.value = { length_mm: Number(aiDims.length), width_mm: Number(aiDims.diameter), height_mm: Number(aiDims.diameter) }
          } else {
            dims.value = { length_mm: Number(aiDims.length), width_mm: Number(aiDims.width), height_mm: Number(aiDims.height) }
          }
        }
      }
    } else if (aiShape === 'CYLINDER') {
      if (Number(aiDims.diameter) > 0 && Number(aiDims.length) > 0) {
        dims.value = { length_mm: Number(aiDims.length), width_mm: Number(aiDims.diameter), height_mm: Number(aiDims.diameter) }
      }
    } else if (aiShape === 'SQUARE') {
      const nextDims = {}
      for (const key of ['length', 'width', 'height']) {
        const v = Number(aiDims[key])
        if (Number.isFinite(v) && v > 0) nextDims[key + '_mm'] = v
      }
      if (Object.keys(nextDims).length) dims.value = nextDims
    }
    if (data.warnings?.length) {
      ElMessage.warning(`AI 识图部分字段已忽略：${data.warnings.join('；')}`)
    }
  } catch (e) {
    // AI 识图失败不阻断主流程，保留规则解析结果
    ElMessage.warning(e.response?.data?.detail || 'AI 识图未完成，已保留规则解析结果')
  } finally {
    aiParsing.value = false
    aiDone.value = true
  }
}

async function recommend() {
  loading.value = true
  result.value = null
  try {
    const { data } = await api.post('/history/price-recommendation', {
      ...form,
      weight_kg: Number(form.weight_kg) > 0 ? Number(form.weight_kg) : null,
      volume_mm3: volumeMm3.value,
      surface_area_mm2: surfaceAreaMm2.value,
      dims: dims.value,
      shape: form.shape || null,
      tolerance_grade: form.tolerance_grade || null,
      appearance: form.appearance || null,
      thread: !!form.thread,
      laser_mark: !!form.laser_mark,
      processes: form.processes || [],
    })
    result.value = data
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '历史价查询失败')
  } finally {
    loading.value = false
  }
}

function fmt(v) { return Number(v || 0).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) }
function money(v) { return Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }
function confidenceName(v) { return ({ HIGH: '较高', MEDIUM: '中等', LOW: '较低' })[v] || '较低' }
function confidenceType(v) { return ({ HIGH: 'success', MEDIUM: 'warning', LOW: 'info' })[v] || 'info' }
function fmtSimilarity(v) { return Number(v || 0).toFixed(2) }
function fmtDims(d) {
  if (!Array.isArray(d) || !d.length) return '-'
  return d.map(x => Number(x).toLocaleString('zh-CN', { maximumFractionDigits: 2 })).join(' × ') + ' mm'
}
function shapeName(v) {
  return ({
    CYLINDER: '圆柱类',
    SQUARE: '方件',
    IRREGULAR: '不规则/未知',
    // 兼容旧数据（历史样本里可能残留旧枚举）
    ROD: '圆柱类（旧·圆棒）',
    TUBE: '圆柱类（旧·圆管）',
    LENGTH: '圆柱类（旧·按长度）',
  })[v] || v || '-'
}
function toleranceName(v) {
  return ({ none: '无（未标注）', m: '中等级', precision: '精密级' })[v] || v || '-'
}
function appearanceName(v) {
  return ({ STANDARD: '常规', NO_BURR: '无毛刺', NO_SCRATCH: '无划伤' })[v] || v || '-'
}
function surfaceName(v) {
  if (!v) return '-'
  // 优先用后端返回的中文名，兜底本地 surfaces 枚举映射，最后原样输出 code
  if (detailRow.value?.surface_treatment_name) return detailRow.value.surface_treatment_name
  const found = surfaces.value.find((s) => s.code === v)
  return found ? found.name : v
}
function openDetail(row) {
  detailRow.value = row
  detailVisible.value = true
}

onMounted(loadOptions)
</script>

<style scoped>
.page { display: flex; flex-direction: column; gap: 16px; }
.intro { margin-bottom: 0; }
.section-card, .result-card { width: 100%; }
.upload-hint { margin-bottom: 14px; }
.upload-duo { display: flex; gap: 18px; flex-wrap: wrap; }
.upload-box { flex: 1 1 320px; padding: 14px 16px; border: 1px dashed #d9d9d9; border-radius: 8px; background: #fafbfc; }
.upload-box-title { font-size: 13px; font-weight: 600; color: #303133; margin-bottom: 10px; }
.upload-box-title .req { color: #f56c6c; font-weight: 400; font-size: 12px; margin-left: 6px; }
.file-line { display: flex; align-items: center; gap: 10px; margin-top: 12px; color: #606266; }
.parse-alert { margin-top: 12px; }
.parse-summary { display: flex; flex-wrap: wrap; gap: 18px; margin: 14px 0 18px; color: #606266; font-size: 13px; }
.ai-summary { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin: -6px 0 18px; padding: 10px 14px; background: #f0f7ff; border: 1px solid #d6e8ff; border-radius: 6px; color: #1e3a5f; font-size: 13px; }
.ai-summary .ai-conf { color: #7b8aa3; font-size: 12px; margin-left: auto; }
.quote-form { margin-top: 18px; }
.result-head { display: flex; justify-content: space-between; align-items: center; gap: 24px; }
.detail-desc { margin-top: 4px; }
.eyebrow { color: #606266; font-size: 13px; }
.range { color: #1e3a5f; font-size: 30px; font-weight: 700; margin-top: 8px; }
.range small { color: #909399; font-size: 14px; font-weight: 400; }
.total { margin-top: 5px; color: #606266; }
.confidence { display: flex; flex-direction: column; align-items: flex-end; gap: 7px; color: #606266; }
.confidence small { color: #909399; }
.cost-hints { display: flex; flex-wrap: wrap; gap: 24px; color: #606266; font-size: 13px; }
.method-note { color: #7b5b11; font-size: 13px; line-height: 1.6; margin: 12px 0 0; }
.footnote { color: #909399; font-size: 12px; margin-top: 12px; }
@media (max-width: 760px) { .result-head { align-items: flex-start; flex-direction: column; } .confidence { align-items: flex-start; } .range { font-size: 24px; } }
</style>
