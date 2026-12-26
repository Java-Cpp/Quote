<template>
  <el-container class="layout">
    <el-aside width="220px" class="aside">
      <div class="logo">采购建议价系统</div>
      <el-menu :default-active="activeMenu" router background-color="#1e3a5f" text-color="#c0c4cc" active-text-color="#fff">
        <el-sub-menu index="base-mgmt">
          <template #title>
            <el-icon><FolderOpened /></el-icon><span>基础管理</span>
          </template>
          <el-menu-item index="/parts">
            <el-icon><Box /></el-icon><span>零件档案</span>
          </el-menu-item>
          <el-menu-item index="/materials">
            <el-icon><Coin /></el-icon><span>原材料费管理</span>
          </el-menu-item>
          <el-menu-item index="/pricing-config">
            <el-icon><Setting /></el-icon><span>计价配置</span>
          </el-menu-item>
          <el-menu-item index="/quotes">
            <el-icon><Tickets /></el-icon><span>报价任务</span>
          </el-menu-item>
        </el-sub-menu>
        <el-menu-item index="/suppliers">
          <el-icon><OfficeBuilding /></el-icon><span>供应商数据</span>
        </el-menu-item>
        <el-menu-item index="/deals">
          <el-icon><List /></el-icon><span>成交明细</span>
        </el-menu-item>
        <el-menu-item index="/history-price">
          <el-icon><Tickets /></el-icon><span>历史价建议</span>
        </el-menu-item>
        <el-menu-item index="/historical-prices">
          <el-icon><EditPen /></el-icon><span>历史价管理</span>
        </el-menu-item>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header class="header">
        <span class="page-title">{{ $route.meta.title }}</span>
        <div class="user-info">
          <span>{{ auth.displayName }}</span>
          <el-tag size="small" v-for="r in auth.roles" :key="r" style="margin-left: 6px">{{ roleName(r) }}</el-tag>
          <el-button link @click="logout">退出</el-button>
        </div>
      </el-header>
      <el-main>
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const activeMenu = computed(() => {
  if (route.path.startsWith('/parts')) return '/parts'
  if (route.path.startsWith('/quotes')) return '/quotes'
  if (route.path.startsWith('/materials')) return '/materials'
  return route.path
})

const roleNames = {
  ADMIN: '管理员',
  BUYER: '采购员',
  PROCESS_REVIEWER: '工艺审核',
  COST_ADMIN: '成本管理',
  AUDITOR: '审计',
}
function roleName(code) {
  return roleNames[code] || code
}
function logout() {
  auth.logout()
  router.push('/login')
}
</script>

<style scoped>
.layout {
  height: 100vh;
}
.aside {
  background: #1e3a5f;
}
.logo {
  color: #fff;
  font-weight: bold;
  padding: 20px 16px;
  font-size: 16px;
}
.aside :deep(.el-menu) {
  border-right: none;
}
.header {
  background: #fff;
  display: flex;
  align-items: center;
  justify-content: space-between;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
}
.page-title {
  font-size: 18px;
  font-weight: 600;
  color: #303133;
}
.user-info {
  display: flex;
  align-items: center;
  color: #606266;
}
</style>
