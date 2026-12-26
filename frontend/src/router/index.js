import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/login', name: 'login', component: () => import('../views/Login.vue') },
  {
    path: '/',
    component: () => import('../views/Layout.vue'),
    redirect: '/parts',
    children: [
      { path: 'parts', name: 'parts', component: () => import('../views/Parts.vue'), meta: { title: '零件档案' } },
      { path: 'parts/new', name: 'part-new', component: () => import('../views/PartNew.vue'), meta: { title: '新增零件' } },
      { path: 'parts/:id', name: 'part-detail', component: () => import('../views/PartDetail.vue'), meta: { title: '零件编辑' } },
      { path: 'materials', name: 'materials', component: () => import('../views/Materials.vue'), meta: { title: '原材料费管理' } },
      { path: 'suppliers', name: 'supplier-data', component: () => import('../views/SupplierData.vue'), meta: { title: '供应商数据' } },
      { path: 'deals', name: 'deals', component: () => import('../views/HistoryDeals.vue'), meta: { title: '成交明细' } },
      { path: 'history-price', name: 'history-price', component: () => import('../views/HistoryPriceQuote.vue'), meta: { title: '历史采购价建议' } },
      { path: 'historical-prices', name: 'historical-prices', component: () => import('../views/HistoricalPrices.vue'), meta: { title: '历史价管理' } },
      { path: 'pricing-config', name: 'pricing-config', component: () => import('../views/PricingConfig.vue'), meta: { title: '计价配置' } },
      { path: 'quotes', name: 'quotes', component: () => import('../views/Quotes.vue'), meta: { title: '报价任务' } },
      { path: 'quotes/new', name: 'quote-new', component: () => import('../views/QuoteNew.vue'), meta: { title: '新建报价' } },
      { path: 'quotes/:id', name: 'quote-detail', component: () => import('../views/QuoteDetail.vue'), meta: { title: '报价明细' } },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  const token = localStorage.getItem('token')
  if (to.name !== 'login' && !token) {
    return { name: 'login' }
  }
  if (to.name === 'login' && token) {
    return { name: 'parts' }
  }
})

export default router
