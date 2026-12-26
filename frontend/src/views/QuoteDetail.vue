<template>
  <div v-if="quote">
    <el-page-header @back="$router.back()" :content="quote.quote_no" style="margin-bottom: 16px" />

    <el-row :gutter="16" style="margin-bottom: 16px">
      <el-col :span="6">
        <el-card>
          <div class="stat-label">成本基准单价</div>
          <div class="stat-value">¥{{ fmt(quote.baseline_unit_price) }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card>
          <div class="stat-label">采购建议单价</div>
          <div class="stat-value highlight">¥{{ fmt(quote.suggested_unit_price) }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card>
          <div class="stat-label">合理区间</div>
          <div class="stat-value small">¥{{ fmt(quote.range_low) }} ~ ¥{{ fmt(quote.range_high) }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card>
          <div class="stat-label">综合置信度</div>
          <el-progress :percentage="Math.round((quote.confidence || 0) * 100)" :stroke-width="14" />
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16">
      <el-col :span="14">
        <el-card header="成本构成" style="margin-bottom: 16px">
          <el-table :data="costRows" border size="small">
            <el-table-column prop="name" label="成本项" min-width="120" />
            <el-table-column label="金额(元)" width="140" align="right">
              <template #default="{ row }">{{ fmt(row.value) }}</template>
            </el-table-column>
            <el-table-column label="占比" width="120" align="right">
              <template #default="{ row }">{{ pct(row.value) }}</template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card header="状态与操作">
          <el-descriptions :column="1" border>
            <el-descriptions-item label="状态">
              <el-tag :type="statusTag(quote.status)">{{ statusName(quote.status) }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="税务口径">{{ quote.tax_basis === 'TAX_INCLUDED' ? '含税' : '未税' }}</el-descriptions-item>
            <el-descriptions-item label="批量">{{ quote.quantity }}</el-descriptions-item>
            <el-descriptions-item label="规则版本">{{ quote.cost_rule_version }}</el-descriptions-item>
          </el-descriptions>
          <div style="margin-top: 16px" v-if="auth.isCostAdmin && quote.status !== 'PUBLISHED' && quote.status !== 'VOID'">
            <el-button type="success" @click="publish">发布正式建议价</el-button>
            <el-button type="danger" @click="voidQuote">作废</el-button>
          </div>
          <div style="margin-top: 12px">
            <el-button type="danger" plain @click="deleteQuote">删除报价</el-button>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const quote = ref(null)

const statusNames = {
  DRAFT: '待补充', PENDING_PROCESS: '待工艺审核', PENDING_COST: '待成本审核',
  CONFIRMED: '已确认', PUBLISHED: '已发布', VOID: '已作废',
}
function statusName(s) { return statusNames[s] || s }
function statusTag(s) {
  return { DRAFT: 'info', PUBLISHED: 'success', VOID: 'danger', CONFIRMED: 'primary' }[s] || 'warning'
}
function fmt(v) { return v == null ? '-' : Number(v).toFixed(2) }

const costRows = computed(() => {
  if (!quote.value) return []
  const m = [
    ['材料成本', quote.value.material_cost],
    ['加工成本', quote.value.processing_cost],
    ['表面处理', quote.value.surface_treatment_cost],
    ['激光打码', quote.value.laser_mark_cost ?? 0],
    ['热处理', quote.value.heat_treatment_cost],
    ['外协成本', quote.value.outsource_cost],
    ['检验成本', quote.value.inspection_cost],
    ['管理费用', quote.value.overhead_cost],
    ['利润', quote.value.profit_amount],
    ['税额', quote.value.tax_amount],
  ]
  return m.map(([name, value]) => ({ name, value }))
})
const totalCost = computed(() => costRows.value.reduce((s, r) => s + Number(r.value), 0))
function pct(v) {
  const t = totalCost.value
  if (!t) return '-'
  return ((Number(v) / t) * 100).toFixed(1) + '%'
}

async function load() {
  const { data } = await api.get(`/quotes/${route.params.id}`)
  quote.value = data
}

async function publish() {
  await ElMessageBox.confirm('确认发布正式建议价？', '提示')
  try {
    await api.post(`/quotes/${quote.value.id}/publish`)
    ElMessage.success('已发布')
    load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '发布失败')
  }
}

async function voidQuote() {
  await ElMessageBox.confirm('确认作废该报价？', '提示', { type: 'warning' })
  try {
    await api.post(`/quotes/${quote.value.id}/void`)
    ElMessage.success('已作废')
    load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '操作失败')
  }
}

async function deleteQuote() {
  try {
    await ElMessageBox.confirm(
      `删除报价「${quote.value.quote_no}」？其工艺路线、工序成本与成本明细将一并删除，且不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' }
    )
  } catch {
    return
  }
  try {
    await api.delete(`/quotes/${quote.value.id}`)
    ElMessage.success('报价已删除')
    router.push('/quotes')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

onMounted(load)
</script>

<style scoped>
.stat-label {
  color: #909399;
  font-size: 13px;
  margin-bottom: 8px;
}
.stat-value {
  font-size: 24px;
  font-weight: 700;
  color: #303133;
}
.stat-value.highlight {
  color: #e6a23c;
}
.stat-value.small {
  font-size: 16px;
}
</style>
