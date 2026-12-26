<template>
  <div>
    <div class="toolbar">
      <el-input v-model="keyword" placeholder="搜索零件编号/名称" clearable style="width: 260px" @keyup.enter="load" />
      <el-button type="primary" @click="load">查询</el-button>
      <div style="flex: 1"></div>
      <el-button type="primary" size="large" @click="$router.push('/parts/new')" v-if="auth.isBuyer">
        <el-icon><Plus /></el-icon> 新增零件
      </el-button>
    </div>

    <el-table :data="parts" v-loading="loading" border>
      <el-table-column prop="part_no" label="零件编号" width="160" />
      <el-table-column prop="name" label="名称" min-width="180" />
      <el-table-column label="类别" width="120">
        <template #default="{ row }">
          <el-tag :type="categoryTag(row.category)">{{ categoryName(row.category) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="revision" label="版本" width="80" />
      <el-table-column label="尺寸(mm)" width="180">
        <template #default="{ row }">{{ dim(row) }}</template>
      </el-table-column>
      <el-table-column prop="weight_kg" label="重量(kg)" width="110" />
      <el-table-column label="操作" width="224" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="$router.push({ path: `/parts/${row.id}`, query: { edit: '1' } })">编辑</el-button>
          <el-button link type="primary" @click="$router.push(`/quotes/new?part_id=${row.id}`)">报价</el-button>
          <el-button link type="danger" @click="deletePart(row)">删除</el-button>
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
const parts = ref([])
const loading = ref(false)
const keyword = ref('')

const categoryNames = { LATHE: '车床件', SHEET_METAL: '钣金件', CNC: 'CNC件' }
function categoryName(c) { return categoryNames[c] || c }
function categoryTag(c) { return c === 'LATHE' ? 'primary' : c === 'CNC' ? 'success' : 'warning' }
function dim(r) {
  return [r.length_mm, r.width_mm, r.height_mm].filter(Boolean).join(' × ') || '-'
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/parts')
    parts.value = data.filter((p) => {
      if (!keyword.value) return true
      return p.part_no.includes(keyword.value) || p.name.includes(keyword.value)
    })
  } finally {
    loading.value = false
  }
}

async function deletePart(row) {
  try {
    await ElMessageBox.confirm(
      `删除零件「${row.part_no} - ${row.name}」？将同时删除其图纸、解析结果与关联报价，且不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' }
    )
  } catch {
    return
  }
  try {
    await api.delete(`/parts/${row.id}`)
    ElMessage.success('零件已删除')
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

onMounted(load)
</script>

<style scoped>
.toolbar {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
}
</style>
