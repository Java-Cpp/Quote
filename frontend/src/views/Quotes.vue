<template>
  <div>
    <div class="toolbar">
      <el-button type="primary" @click="$router.push('/quotes/new')" v-if="auth.isBuyer">
        <el-icon><Plus /></el-icon> 新建报价
      </el-button>
    </div>

    <el-table :data="quotes" v-loading="loading" border>
      <el-table-column prop="quote_no" label="报价编号" width="200" />
      <el-table-column label="基准单价(元)" width="120" align="right">
        <template #default="{ row }">{{ fmt(row.baseline_unit_price) }}</template>
      </el-table-column>
      <el-table-column label="建议单价(元)" width="120" align="right">
        <template #default="{ row }">{{ fmt(row.suggested_unit_price) }}</template>
      </el-table-column>
      <el-table-column label="置信度" width="100" align="center">
        <template #default="{ row }">
          <el-progress :percentage="Math.round((row.confidence || 0) * 100)" :stroke-width="12" />
        </template>
      </el-table-column>
      <el-table-column label="状态" width="110">
        <template #default="{ row }">
          <el-tag :type="statusTag(row.status)">{{ statusName(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="cost_rule_version" label="规则版本" width="100" />
      <el-table-column label="创建时间" width="170">
        <template #default="{ row }">{{ new Date(row.created_at).toLocaleString() }}</template>
      </el-table-column>
      <el-table-column label="操作" width="140" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="$router.push(`/quotes/${row.id}`)">明细</el-button>
          <el-button link type="danger" @click="deleteQuote(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const quotes = ref([])
const loading = ref(false)

const statusNames = {
  DRAFT: '待补充',
  PENDING_PROCESS: '待工艺审核',
  PENDING_COST: '待成本审核',
  CONFIRMED: '已确认',
  PUBLISHED: '已发布',
  VOID: '已作废',
}
function statusName(s) { return statusNames[s] || s }
function statusTag(s) {
  return { DRAFT: 'info', PUBLISHED: 'success', VOID: 'danger', CONFIRMED: 'primary' }[s] || 'warning'
}
function fmt(v) { return v == null ? '-' : Number(v).toFixed(2) }

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/quotes')
    quotes.value = data
  } finally {
    loading.value = false
  }
}

async function deleteQuote(row) {
  try {
    await ElMessageBox.confirm(
      `删除报价「${row.quote_no}」？其工艺路线、工序成本与成本明细将一并删除，且不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' }
    )
  } catch {
    return
  }
  try {
    await api.delete(`/quotes/${row.id}`)
    ElMessage.success('报价已删除')
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

onMounted(load)
</script>

<style scoped>
.toolbar {
  margin-bottom: 16px;
}
</style>
