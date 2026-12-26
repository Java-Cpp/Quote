<template>
  <div>
    <el-page-header @back="$router.back()" content="新建报价" style="margin-bottom: 16px" />

    <el-form :model="form" label-width="120px" class="form">
      <el-card header="基础信息" style="margin-bottom: 16px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="零件" required>
              <el-select v-model="form.part_id" filterable placeholder="选择零件" style="width: 100%" @change="onPartChange">
                <el-option v-for="p in parts" :key="p.id" :label="`${p.part_no} - ${p.name}`" :value="p.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="图纸" required>
              <el-select v-model="form.drawing_id" placeholder="选择图纸版本" style="width: 100%">
                <el-option v-for="d in drawings" :key="d.id" :label="`${d.file_name}`" :value="d.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="核价批量" required>
              <el-input-number v-model="form.quantity" :min="1" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="税务口径">
              <el-radio-group v-model="form.tax_basis">
                <el-radio value="TAX_INCLUDED">含税</el-radio>
                <el-radio value="TAX_EXCLUDED">未税</el-radio>
              </el-radio-group>
            </el-form-item>
          </el-col>
        </el-row>
      </el-card>

      <el-card header="材料成本" style="margin-bottom: 16px">
        <el-row :gutter="16">
          <el-col :span="6"><el-form-item label="材料牌号"><el-input v-model="form.material.code" placeholder="如 45#" /></el-form-item></el-col>
          <el-col :span="6"><el-form-item label="净重(kg)"><el-input-number v-model="form.material.weight_kg" :min="0" :precision="3" :controls="false" style="width:100%" /></el-form-item></el-col>
          <el-col :span="6"><el-form-item label="单价(元/kg)"><el-input-number v-model="form.material.unit_price_per_kg" :min="0" :precision="2" :controls="false" style="width:100%" /></el-form-item></el-col>
          <el-col :span="6"><el-form-item label="损耗率"><el-input-number v-model="form.material.scrap_rate" :min="0" :max="1" :step="0.01" :precision="3" :controls="false" style="width:100%" /></el-form-item></el-col>
        </el-row>
      </el-card>

      <el-card header="工艺路线" style="margin-bottom: 16px">
        <div v-for="(r, i) in form.routes" :key="i" class="route-row">
          <el-input v-model="r.process_name" placeholder="工序名称" style="width: 160px" />
          <el-input-number v-model="r.hourly_rate" placeholder="小时费率" :min="0" :precision="2" :controls="false" style="width: 130px" />
          <span class="label">时长(h)</span>
          <el-input-number v-model="r.hours" :min="0" :precision="2" :step="0.5" :controls="false" style="width: 100px" />
          <el-button link type="danger" @click="form.routes.splice(i, 1)">删除</el-button>
        </div>
        <el-button @click="addRoute" style="margin-top: 8px">
          <el-icon><Plus /></el-icon> 添加工序
        </el-button>
      </el-card>

      <el-card header="费用与修正" style="margin-bottom: 16px">
        <el-row :gutter="16">
          <el-col :span="6"><el-form-item label="管理费用率"><el-input-number v-model="form.overhead_rate" :min="0" :step="0.01" :precision="3" :controls="false" style="width:100%" /></el-form-item></el-col>
          <el-col :span="6"><el-form-item label="利润率"><el-input-number v-model="form.profit_rate" :min="0" :step="0.01" :precision="3" :controls="false" style="width:100%" /></el-form-item></el-col>
          <el-col :span="6"><el-form-item label="税率"><el-input-number v-model="form.tax_rate" :min="0" :step="0.01" :precision="3" :controls="false" style="width:100%" /></el-form-item></el-col>
          <el-col :span="6"><el-form-item label="规则版本"><el-input v-model="form.cost_rule_version" /></el-form-item></el-col>
        </el-row>
      </el-card>

      <div class="actions">
        <el-button size="large" @click="$router.back()">取消</el-button>
        <el-button type="primary" size="large" :loading="submitting" @click="submit">
          <el-icon><Cpu /></el-icon> 计算建议价
        </el-button>
      </div>
    </el-form>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '../api'

const route = useRoute()
const router = useRouter()
const parts = ref([])
const drawings = ref([])
const submitting = ref(false)

const form = ref({
  part_id: '',
  drawing_id: '',
  quantity: 100,
  tax_basis: 'TAX_INCLUDED',
  tax_rate: 0.13,
  material: { code: '', weight_kg: 0, unit_price_per_kg: 0, scrap_rate: 0.05 },
  routes: [],
  overhead_rate: 0.15,
  profit_rate: 0.1,
  cost_rule_version: 'V1',
})

function addRoute() {
  form.value.routes.push({ process_name: '', hourly_rate: 80, hours: 1 })
}

async function onPartChange(partId) {
  drawings.value = []
  form.value.drawing_id = ''
  if (!partId) return
  const { data } = await api.get('/drawings', { params: { part_id: partId } })
  drawings.value = data
}

async function loadParts() {
  const { data } = await api.get('/parts')
  parts.value = data
  const pid = route.query.part_id
  if (pid) {
    form.value.part_id = pid
    onPartChange(pid)
  }
}

async function submit() {
  if (!form.value.part_id || !form.value.drawing_id) {
    ElMessage.warning('请选择零件和图纸')
    return
  }
  submitting.value = true
  try {
    const { data } = await api.post('/quotes', form.value)
    ElMessage.success('报价已生成')
    router.push(`/quotes/${data.id}`)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '计算失败')
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  loadParts()
  addRoute()
})
</script>

<style scoped>
.form {
  max-width: 1000px;
}
.route-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.label {
  color: #606266;
  font-size: 13px;
}
.actions {
  text-align: center;
  margin-top: 24px;
}
</style>
