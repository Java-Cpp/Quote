<template>
  <div class="pricing-config">
    <div class="page-head">
      <div>
        <div class="page-title">计价配置</div>
        <div class="page-sub">
          管理即时估价的费率、工艺路线、公差/外观系数、表面处理（全国统一使用同一套配置）；保存后立即作用于「新增零件 / 零件编辑」的预估价（规则版本 {{ cfg.rule_version || 'V1-INSTANT' }}）。
        </div>
      </div>
      <el-button :loading="loading" @click="reloadAll"><el-icon><Refresh /></el-icon> 刷新</el-button>
    </div>

    <el-alert
      v-if="!canEdit"
      type="info"
      :closable="false"
      show-icon
      title="当前账号为只读权限；仅成本管理员 / 系统管理员可修改计价配置"
      style="margin-bottom: 12px"
    />

    <!-- ============ 影响最终价格的六个因素（启停条件） ============ -->
    <el-card shadow="never" class="factor-card">
      <div class="sec-head">
        <div>
          <div class="sec-title">影响最终价格的六个因素（可启停条件）</div>
          <div class="sec-desc">
            每个因素都可整体<b>启用 / 停用</b>：停用后该因素不计入预估价（费用类不计费，系数类按 1.0）；
            因子内部的明细（费率、工序、档位、工艺、系数）保留在各 Tab 中，重新启用即生效。
          </div>
        </div>
      </div>
      <div class="factor-grid">
        <div v-for="f in cfg.factors" :key="f.code" class="factor-item" :class="{ off: !f.is_enabled }">
          <div class="factor-main">
            <div class="factor-name">
              {{ f.name }}
              <el-tag size="small" :type="f.is_enabled ? 'success' : 'info'" effect="plain">{{ f.is_enabled ? '已启用' : '已停用' }}</el-tag>
            </div>
            <div class="factor-desc">{{ f.description }}</div>
          </div>
          <el-switch :model-value="f.is_enabled" :disabled="!canEdit" @change="(v) => toggleFactor(f, v)" />
        </div>
      </div>
      <div class="formula-box">
        <div class="formula-line">
          <span class="formula-label">当前生效公式</span>
          <span class="formula-text current">{{ cfg.formula || '-' }}</span>
        </div>
        <div class="formula-line">
          <span class="formula-label">原始公式（六项全开）</span>
          <span class="formula-text original">{{ cfg.formula_original || '-' }}</span>
        </div>
        <div v-if="cfg.formula_detail?.length" class="formula-detail">
          <div v-for="(line, i) in cfg.formula_detail" :key="i">· {{ line }}</div>
        </div>
        <div v-if="cfg.disabled_factors?.length" class="formula-disabled">
          已停用因子：{{ cfg.disabled_factors.join('、') }}（不计入预估价 / 系数按 1.0）
        </div>
      </div>
    </el-card>

    <el-tabs v-model="activeTab" class="cfg-tabs">
      <!-- ============ 基本费率 ============ -->
      <el-tab-pane label="基本费率" name="rates">
        <el-card shadow="never">
          <div class="sec-title">管理费率 / 利润率 / 税率（逐项启停）</div>
          <div class="sec-desc">
            在「基本费率」因子启用的前提下，三项费用还可各自启用或停用；停用后该项不计入预估价（比例数值保留）。
            比例为逐层计提：先计管理费用，再计利润，最后计税额（含税口径）。
          </div>
          <el-form label-width="140px" style="max-width: 680px; margin-top: 16px">
            <el-form-item label="管理费用率">
              <el-input-number v-model="rates.overhead_rate" :min="0" :max="100" :precision="2" :step="0.5" :disabled="!canEdit" style="width: 160px" />
              <span class="unit">%</span>
              <el-switch v-model="rates.overhead_enabled" :disabled="!canEdit" active-text="启用" inactive-text="停用" style="margin-left: 18px" />
            </el-form-item>
            <el-form-item label="利润率">
              <el-input-number v-model="rates.profit_rate" :min="0" :max="100" :precision="2" :step="0.5" :disabled="!canEdit" style="width: 160px" />
              <span class="unit">%</span>
              <el-switch v-model="rates.profit_enabled" :disabled="!canEdit" active-text="启用" inactive-text="停用" style="margin-left: 18px" />
            </el-form-item>
            <el-form-item label="增值税率">
              <el-input-number v-model="rates.tax_rate" :min="0" :max="100" :precision="2" :step="0.5" :disabled="!canEdit" style="width: 160px" />
              <span class="unit">%</span>
              <el-switch v-model="rates.tax_enabled" :disabled="!canEdit" active-text="启用" inactive-text="停用" style="margin-left: 18px" />
            </el-form-item>
            <el-form-item>
              <el-button v-if="canEdit" type="primary" :loading="savingRates" @click="saveRates">保存费率与开关</el-button>
            </el-form-item>
          </el-form>
        </el-card>
      </el-tab-pane>

      <!-- ============ 螺纹系数 ============ -->
      <el-tab-pane label="螺纹系数" name="thread">
        <el-card shadow="never">
          <div class="sec-head">
            <div>
              <div class="sec-title">螺纹系数（加工费上浮）</div>
              <div class="sec-desc">
                无螺纹时按 ×1 计（不受本系数影响）；仅当「选择加工参数 → 是否有螺纹」选「是」时，加工费才整体乘以本系数。
                1.0 = 有螺纹时也不上浮；1.2 = 有螺纹时加工费上浮 20%。
              </div>
            </div>
          </div>
          <el-form label-width="140px" style="max-width: 680px; margin-top: 16px">
            <el-form-item label="螺纹系数">
              <el-input-number v-model="rates.thread_factor" :min="0" :max="10" :precision="2" :step="0.1" :disabled="!canEdit" style="width: 160px" />
              <span class="unit" style="color: #909399; font-size: 12px">无螺纹按 ×1；有螺纹才乘此系数（1.0 = 不上浮，1.2 = 上浮 20%）</span>
            </el-form-item>
            <el-form-item>
              <el-button v-if="canEdit" type="primary" :loading="savingRates" @click="saveRates">保存螺纹系数</el-button>
              <span class="muted" style="margin-left: 12px">修改后立即作用于新增零件 / 零件编辑的估价</span>
            </el-form-item>
          </el-form>
        </el-card>
      </el-tab-pane>

      <!-- ============ 激光打码 ============ -->
      <el-tab-pane label="激光打码" name="laser">
        <el-card shadow="never">
          <div class="sec-head">
            <div>
              <div class="sec-title">激光打码（按件计费）</div>
              <div class="sec-desc">
                在「选择加工参数 → 是否激光打码」选「是」时按件计入：激光打码费 = 单价（元/件）× 加工数量，
                与材料费 / 加工费 / 表面处理费一起参与管理费、利润、税计提；停用或单价为 0 时不计费。
                此处开关与顶部「六个因素」中的<b>激光打码</b>总开关联动；当前生效：<b>{{ rates.laser_mark_enabled ? '启用' : '停用' }}</b>，单价 <b>¥{{ fmtNum(rates.laser_mark_price) }} / 件</b>。
              </div>
            </div>
          </div>
          <el-form label-width="140px" style="max-width: 680px; margin-top: 16px">
            <el-form-item label="激光打码单价">
              <el-input-number v-model="rates.laser_mark_price" :min="0" :max="100000" :precision="2" :step="0.5" :disabled="!canEdit" style="width: 160px" />
              <span class="unit">元/件</span>
              <el-switch v-model="rates.laser_mark_enabled" :disabled="!canEdit" active-text="启用" inactive-text="停用" style="margin-left: 18px" />
            </el-form-item>
            <el-form-item>
              <el-button v-if="canEdit" type="primary" :loading="savingLaser" @click="saveLaser">保存激光打码配置</el-button>
              <span class="muted" style="margin-left: 12px">默认 ¥1.00 / 件；修改后立即作用于新增零件 / 零件编辑的估价</span>
            </el-form-item>
          </el-form>
        </el-card>
      </el-tab-pane>


      <!-- ============ 工艺路线与工时 ============ -->
      <el-tab-pane label="工艺路线与工时" name="routes">
        <el-card shadow="never">
          <div class="sec-head">
            <div>
              <div class="sec-title">加工工序库（人工选择时才计入加工成本）</div>
              <div class="sec-desc">
                这里维护可选的加工工序及其时薪；估价时<b>不会自动按加工类型带入</b>，仅按采购员在「选择加工参数 → 加工工序」中人工选择（可多个）的工序计费：<b>加工成本 = 时长(小时) × 时薪 ×（公差系数 × 外观系数）</b>，时长由采购员在选工序时填写（整批一次，不乘数量）。图纸无法判断工艺，未选择工序时不计加工成本。
                <b>停用的工序不参与估价；某加工类型下工序全部停用时，该类零件不计加工成本</b>（不再回退内置默认工序）。
              </div>
            </div>
            <el-button v-if="canEdit" type="primary" @click="openRouteDialog()"><el-icon><Plus /></el-icon> 新增工序</el-button>
          </div>
          <div class="filter-row">
            <el-radio-group v-model="routeFilter" size="small">
              <el-radio-button value="ALL">全部</el-radio-button>
              <el-radio-button v-for="c in cfg.categories" :key="c.code" :value="c.code">{{ c.name }}</el-radio-button>
            </el-radio-group>
          </div>
          <el-table :data="filteredRoutes" border v-loading="loading">
            <el-table-column label="加工类型" width="110">
              <template #default="{ row }"><el-tag size="small" effect="plain">{{ categoryName(row.category) }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="process_name" label="工序名称" min-width="140" />
            <el-table-column label="时薪(元/h)" width="110" align="right">
              <template #default="{ row }">¥{{ fmtNum(row.hourly_rate) }}</template>
            </el-table-column>
            <el-table-column prop="sort_order" label="排序" width="70" align="center" />
            <el-table-column label="状态" width="80" align="center">
              <template #default="{ row }">
                <el-switch v-model="row.is_active" :disabled="!canEdit" @change="toggleRoute(row)" />
              </template>
            </el-table-column>
            <el-table-column prop="notes" label="备注" min-width="140" show-overflow-tooltip />
            <el-table-column v-if="canEdit" label="操作" width="130">
              <template #default="{ row }">
                <el-button link type="primary" @click="openRouteDialog(row)">编辑</el-button>
                <el-button link type="danger" @click="removeRoute(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <!-- ============ 公差等级 ============ -->
      <el-tab-pane label="公差等级" name="tolerances">
        <el-card shadow="never">
          <div class="sec-head">
            <div>
              <div class="sec-title">公差等级与工时系数</div>
              <div class="sec-desc">不同公差等级对应不同加工工时系数，直接乘以工序时薪（例如中等级 ×1.4、精密级 ×2.0）。</div>
            </div>
            <el-button v-if="canEdit" type="primary" @click="openTolDialog()"><el-icon><Plus /></el-icon> 新增公差等级</el-button>
          </div>
          <el-table :data="cfg.tolerances" border v-loading="loading">
            <el-table-column prop="code" label="编码" width="110" />
            <el-table-column prop="name" label="档位名称" min-width="220" />
            <el-table-column prop="tolerance_range" label="尺寸公差" width="150" />
            <el-table-column prop="roughness" label="粗糙度" width="120" />
            <el-table-column prop="equipment" label="常用设备" min-width="150" />
            <el-table-column label="工时系数" width="100" align="center">
              <template #default="{ row }"><b class="factor">×{{ fmtNum(row.factor) }}</b></template>
            </el-table-column>
            <el-table-column label="状态" width="80" align="center">
              <template #default="{ row }">
                <el-switch v-model="row.is_active" :disabled="!canEdit" @change="toggleTol(row)" />
              </template>
            </el-table-column>
            <el-table-column v-if="canEdit" label="操作" width="130">
              <template #default="{ row }">
                <el-button link type="primary" @click="openTolDialog(row)">编辑</el-button>
                <el-button link type="danger" @click="removeTol(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <!-- ============ 外观要求 ============ -->
      <el-tab-pane label="外观要求" name="appearances">
        <el-card shadow="never">
          <div class="sec-head">
            <div>
              <div class="sec-title">外观要求与工时系数</div>
              <div class="sec-desc">外观要求越严格，检验/修整工时越高，系数直接乘以工序时薪。</div>
            </div>
            <el-button v-if="canEdit" type="primary" @click="openAppDialog()"><el-icon><Plus /></el-icon> 新增外观要求</el-button>
          </div>
          <el-table :data="cfg.appearances" border v-loading="loading">
            <el-table-column prop="code" label="编码" width="130" />
            <el-table-column prop="name" label="外观要求" min-width="200" />
            <el-table-column label="工时系数" width="110" align="center">
              <template #default="{ row }"><b class="factor">×{{ fmtNum(row.factor) }}</b></template>
            </el-table-column>
            <el-table-column prop="sort_order" label="排序" width="80" align="center" />
            <el-table-column label="状态" width="80" align="center">
              <template #default="{ row }">
                <el-switch v-model="row.is_active" :disabled="!canEdit" @change="toggleApp(row)" />
              </template>
            </el-table-column>
            <el-table-column v-if="canEdit" label="操作" width="130">
              <template #default="{ row }">
                <el-button link type="primary" @click="openAppDialog(row)">编辑</el-button>
                <el-button link type="danger" @click="removeApp(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <!-- ============ 表面处理 ============ -->
      <el-tab-pane label="表面处理" name="surfaces">
        <el-card shadow="never">
          <div class="sec-head">
            <div>
              <div class="sec-title">表面处理工艺与收费标准</div>
              <div class="sec-desc">按工件重量计费：单价(元/kg) × 单件重量(kg) × 数量；整单不足最低收费（元）时按最低收费计；颜色/光泽可设置附加费。</div>
            </div>
            <el-button v-if="canEdit" type="primary" @click="openSurfaceDialog()"><el-icon><Plus /></el-icon> 新增表面处理</el-button>
          </div>
          <el-table :data="cfg.surface_treatments" border v-loading="loading">
            <el-table-column prop="code" label="编码" width="170" show-overflow-tooltip />
            <el-table-column prop="name" label="工艺名称" min-width="170" />
            <el-table-column label="单价(元/kg)" width="120" align="right">
              <template #default="{ row }">¥{{ fmtNum(row.per_kg) }}</template>
            </el-table-column>
            <el-table-column label="最低收费(元)" width="130" align="right">
              <template #default="{ row }">¥{{ fmtNum(row.min_fee) }}</template>
            </el-table-column>
            <el-table-column label="颜色 / 光泽 / 加价" min-width="240">
              <template #default="{ row }">
                <div class="tag-line" v-if="row.colors?.length || row.glosses?.length">
                  <el-tag v-for="c in row.colors" :key="'c' + c" size="small" effect="plain">
                    {{ c }}{{ row.color_extra?.[c] ? ` +¥${row.color_extra[c]}` : '' }}
                  </el-tag>
                  <el-tag v-for="g in row.glosses" :key="'g' + g" size="small" type="success" effect="plain">
                    {{ g }}{{ row.gloss_extra?.[g] ? ` +¥${row.gloss_extra[g]}` : '' }}
                  </el-tag>
                </div>
                <span v-else class="muted">无</span>
                <div v-if="row.default_color || row.default_gloss" class="default-tip">
                  默认：{{ [row.default_color, row.default_gloss].filter(Boolean).join(' / ') }}
                </div>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="80" align="center">
              <template #default="{ row }">
                <el-switch v-model="row.is_active" :disabled="!canEdit" @change="toggleSurface(row)" />
              </template>
            </el-table-column>
            <el-table-column v-if="canEdit" label="操作" width="130">
              <template #default="{ row }">
                <el-button link type="primary" @click="openSurfaceDialog(row)">编辑</el-button>
                <el-button link type="danger" @click="removeSurface(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

    </el-tabs>

    <!-- ============ 工序编辑弹窗 ============ -->
    <el-dialog v-model="routeVisible" :title="routeEditId ? '编辑工序' : '新增工序'" width="520px" :close-on-click-modal="false">
      <el-form :model="routeForm" label-width="110px">
        <el-form-item label="加工类型" required>
          <el-select v-model="routeForm.category" style="width: 100%">
            <el-option v-for="c in cfg.categories" :key="c.code" :label="c.name" :value="c.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="工序名称" required>
          <el-input v-model="routeForm.process_name" maxlength="120" placeholder="如 CNC 铣削 / 钻孔/倒角" />
        </el-form-item>
        <el-form-item label="时薪(元/h)" required>
          <el-input-number v-model="routeForm.hourly_rate" :min="0.01" :precision="2" :step="5" style="width: 180px" />
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="routeForm.sort_order" :min="0" :max="9999" style="width: 180px" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="routeForm.is_active" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="routeForm.notes" type="textarea" :rows="2" maxlength="200" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="routeVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveRoute">保存</el-button>
      </template>
    </el-dialog>

    <!-- ============ 公差等级弹窗 ============ -->
    <el-dialog v-model="tolVisible" :title="tolEditCode ? '编辑公差等级' : '新增公差等级'" width="560px" :close-on-click-modal="false">
      <el-form :model="tolForm" label-width="110px">
        <el-form-item label="编码" required>
          <el-input v-model="tolForm.code" :disabled="!!tolEditCode" maxlength="40" placeholder="小写字母/数字/下划线，如 m / precision" />
        </el-form-item>
        <el-form-item label="档位名称" required>
          <el-input v-model="tolForm.name" maxlength="160" placeholder="如 中等级（±0.05~±0.1mm / Ra1.6~3.2）" />
        </el-form-item>
        <el-form-item label="尺寸公差">
          <el-input v-model="tolForm.tolerance_range" maxlength="80" placeholder="如 ±0.05 ~ ±0.1mm" />
        </el-form-item>
        <el-form-item label="粗糙度">
          <el-input v-model="tolForm.roughness" maxlength="80" placeholder="如 Ra 1.6 ~ 3.2" />
        </el-form-item>
        <el-form-item label="常用设备">
          <el-input v-model="tolForm.equipment" maxlength="160" placeholder="如 CNC 三轴、数控车" />
        </el-form-item>
        <el-form-item label="工时系数" required>
          <el-input-number v-model="tolForm.factor" :min="0.01" :max="100" :precision="2" :step="0.1" style="width: 180px" />
          <span class="unit">× 工序时薪</span>
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="tolForm.sort_order" :min="0" :max="9999" style="width: 180px" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="tolForm.is_active" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="tolVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveTol">保存</el-button>
      </template>
    </el-dialog>

    <!-- ============ 外观要求弹窗 ============ -->
    <el-dialog v-model="appVisible" :title="appEditCode ? '编辑外观要求' : '新增外观要求'" width="480px" :close-on-click-modal="false">
      <el-form :model="appForm" label-width="100px">
        <el-form-item label="编码" required>
          <el-input v-model="appForm.code" :disabled="!!appEditCode" maxlength="40" placeholder="小写字母/数字/下划线，如 standard" />
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input v-model="appForm.name" maxlength="160" placeholder="如 常规外观" />
        </el-form-item>
        <el-form-item label="工时系数" required>
          <el-input-number v-model="appForm.factor" :min="0.01" :max="100" :precision="2" :step="0.01" style="width: 180px" />
          <span class="unit">× 工序时薪</span>
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="appForm.sort_order" :min="0" :max="9999" style="width: 180px" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="appForm.is_active" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="appVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveApp">保存</el-button>
      </template>
    </el-dialog>

    <!-- ============ 表面处理弹窗 ============ -->
    <el-dialog v-model="surfaceVisible" :title="surfaceEditCode ? '编辑表面处理' : '新增表面处理'" width="620px" :close-on-click-modal="false">
      <el-form :model="surfaceForm" label-width="120px">
        <el-form-item label="编码" required>
          <el-input v-model="surfaceForm.code" :disabled="!!surfaceEditCode" maxlength="60" placeholder="大写字母/数字/下划线，如 SANDBLAST_ANODIZE" />
        </el-form-item>
        <el-form-item label="工艺名称" required>
          <el-input v-model="surfaceForm.name" maxlength="160" placeholder="如 喷砂+普通阳极氧化" />
        </el-form-item>
        <el-form-item label="单价(元/kg)" required>
          <el-input-number v-model="surfaceForm.per_kg" :min="0" :precision="2" :step="0.5" style="width: 160px" />
          <span class="unit">按单件重量(kg)计费</span>
        </el-form-item>
        <el-form-item label="最低收费(元)" required>
          <el-input-number v-model="surfaceForm.min_fee" :min="0" :precision="2" :step="1" style="width: 160px" />
          <span class="unit">整单不足最低收费按最低收费（元）</span>
        </el-form-item>
        <el-form-item label="可选颜色">
          <el-input v-model="surfaceForm.colorsText" placeholder="多个用逗号分隔，如 本色, 黑色, 银白（留空表示无颜色选项）" />
        </el-form-item>
        <el-form-item label="颜色加价">
          <el-input v-model="surfaceForm.colorExtraText" placeholder="颜色=加价，多个用逗号分隔，如 黑色=2, 银白=1" />
        </el-form-item>
        <el-form-item label="可选光泽">
          <el-input v-model="surfaceForm.glossesText" placeholder="多个用逗号分隔，如 哑光, 亮光（留空表示无光泽选项）" />
        </el-form-item>
        <el-form-item label="光泽加价">
          <el-input v-model="surfaceForm.glossExtraText" placeholder="光泽=加价，多个用逗号分隔，如 亮光=1" />
        </el-form-item>
        <el-form-item label="默认颜色">
          <el-select v-model="surfaceForm.default_color" clearable placeholder="不设默认" style="width: 180px">
            <el-option v-for="c in surfaceColors" :key="c" :label="c" :value="c" />
          </el-select>
          <span class="unit">默认光泽</span>
          <el-select v-model="surfaceForm.default_gloss" clearable placeholder="不设默认" style="width: 140px; margin-left: 8px">
            <el-option v-for="g in surfaceGlosses" :key="g" :label="g" :value="g" />
          </el-select>
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="surfaceForm.sort_order" :min="0" :max="9999" style="width: 160px" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="surfaceForm.is_active" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="surfaceForm.note" type="textarea" :rows="2" maxlength="300" placeholder="展示在参数弹窗中的计费备注（选填）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="surfaceVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveSurface">保存</el-button>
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

const loading = ref(false)
const saving = ref(false)
const activeTab = ref('rates')
const cfg = reactive({
  params: [], routes: [], tolerances: [], appearances: [], surface_treatments: [],
  categories: [], rule_version: 'V1-INSTANT',
  factors: [], formula: '', formula_original: '', formula_detail: [], disabled_factors: [],
})
const CATEGORY_LABELS = {
  CNC: 'CNC 加工', LATHE: '车床件', SHEET_METAL: '钣金件', THREAD: '攻丝',
}
function categoryName(c) { return CATEGORY_LABELS[c] || c }
function fmtNum(v) { return v == null ? '-' : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 4 }) }

// ---- 计价因子总开关 ----
async function toggleFactor(f, val) {
  try {
    await api.patch(`/pricing/factors/${f.code}`, { is_enabled: !!val })
    ElMessage.success(val ? `已启用「${f.name}」，按该因素重新计价` : `已停用「${f.name}」，该因素不再计入预估价`)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '操作失败')
  } finally {
    await loadConfig()
  }
}

// ---- 基本费率 ----
const rates = reactive({
  overhead_rate: 15, profit_rate: 10, tax_rate: 13,
  overhead_enabled: true, profit_enabled: true, tax_enabled: true,
  laser_mark_price: 1, laser_mark_enabled: true,
  thread_factor: 1.0,
})
const savingRates = ref(false)
function applyRates() {
  const map = {}
  for (const p of cfg.params || []) map[p.key] = p
  const v = (k, d) => Number(map[k]?.value ?? d)
  rates.overhead_rate = Number((v('overhead_rate', 0.15) * 100).toFixed(2))
  rates.profit_rate = Number((v('profit_rate', 0.10) * 100).toFixed(2))
  rates.tax_rate = Number((v('tax_rate', 0.13) * 100).toFixed(2))
  rates.overhead_enabled = map.overhead_rate ? map.overhead_rate.is_enabled !== false : true
  rates.profit_enabled = map.profit_rate ? map.profit_rate.is_enabled !== false : true
  rates.tax_enabled = map.tax_rate ? map.tax_rate.is_enabled !== false : true
  rates.laser_mark_price = Number(v('laser_mark_price', 1.0).toFixed(2))
  rates.laser_mark_enabled = map.laser_mark_price ? map.laser_mark_price.is_enabled !== false : true
  rates.thread_factor = Number(v('thread_factor', 1.0).toFixed(2))
}
async function saveRates() {
  savingRates.value = true
  try {
    await api.patch('/pricing/config/params', {
      overhead_rate: Number((rates.overhead_rate / 100).toFixed(4)),
      profit_rate: Number((rates.profit_rate / 100).toFixed(4)),
      tax_rate: Number((rates.tax_rate / 100).toFixed(4)),
      overhead_enabled: !!rates.overhead_enabled,
      profit_enabled: !!rates.profit_enabled,
      tax_enabled: !!rates.tax_enabled,
      thread_factor: Number(rates.thread_factor),
    })
    ElMessage.success('费率与开关已保存，预估价将按新配置计算')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    savingRates.value = false
  }
}

const savingLaser = ref(false)
async function saveLaser() {
  if (rates.laser_mark_price == null || Number.isNaN(Number(rates.laser_mark_price))) {
    ElMessage.warning('请输入有效的激光打码单价')
    return
  }
  savingLaser.value = true
  try {
    await api.patch('/pricing/config/params', {
      laser_mark_price: Number(rates.laser_mark_price),
      laser_mark_enabled: !!rates.laser_mark_enabled,
    })
    ElMessage.success('激光打码配置已保存，预估价将按新配置计算')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    savingLaser.value = false
  }
}

// ---- 加载 ----
async function loadConfig() {
  loading.value = true
  try {
    const { data } = await api.get('/pricing/config')
    cfg.params = data.params || []
    cfg.routes = data.routes || []
    cfg.tolerances = data.tolerances || []
    cfg.appearances = data.appearances || []
    cfg.surface_treatments = data.surface_treatments || []
    cfg.categories = data.categories || []
    cfg.factors = data.factors || []
    cfg.formula = data.formula || ''
    cfg.formula_original = data.formula_original || ''
    cfg.formula_detail = data.formula_detail || []
    cfg.disabled_factors = data.disabled_factors || []
    cfg.rule_version = data.rule_version || 'V1-INSTANT'
    applyRates()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载计价配置失败')
  } finally {
    loading.value = false
  }
}
async function reloadAll() {
  await loadConfig()
}

// ---- 工艺路线 ----
const routeFilter = ref('ALL')
const filteredRoutes = computed(() =>
  routeFilter.value === 'ALL' ? cfg.routes : cfg.routes.filter((r) => r.category === routeFilter.value)
)
const routeVisible = ref(false)
const routeEditId = ref(null)
const routeForm = reactive({
  category: 'CNC', process_name: '', hourly_rate: 80,
  sort_order: 0, is_active: true, notes: '',
})
function openRouteDialog(row) {
  routeEditId.value = row?.id || null
  Object.assign(routeForm, {
    category: row?.category || (routeFilter.value !== 'ALL' ? routeFilter.value : 'CNC'),
    process_name: row?.process_name || '',
    hourly_rate: row ? Number(row.hourly_rate) : 80,
    sort_order: row?.sort_order ?? 0,
    is_active: row ? !!row.is_active : true,
    notes: row?.notes || '',
  })
  routeVisible.value = true
}
async function saveRoute() {
  if (!routeForm.process_name.trim()) { ElMessage.warning('请填写工序名称'); return }
  if (routeForm.hourly_rate == null || routeForm.hourly_rate <= 0) { ElMessage.warning('请输入大于 0 的时薪'); return }
  saving.value = true
  try {
    const payload = {
      category: routeForm.category,
      process_name: routeForm.process_name.trim(),
      hourly_rate: Number(routeForm.hourly_rate),
      sort_order: Number(routeForm.sort_order) || 0,
      is_active: !!routeForm.is_active,
      notes: routeForm.notes?.trim() || null,
    }
    if (routeEditId.value) await api.patch(`/pricing/config/routes/${routeEditId.value}`, payload)
    else await api.post('/pricing/config/routes', payload)
    ElMessage.success('工序已保存')
    routeVisible.value = false
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}
async function toggleRoute(row) {
  try {
    await api.patch(`/pricing/config/routes/${row.id}`, { is_active: row.is_active })
    ElMessage.success(row.is_active ? '已启用' : '已停用')
  } catch (e) {
    row.is_active = !row.is_active
    ElMessage.error(e.response?.data?.detail || '状态更新失败')
  }
}
async function removeRoute(row) {
  try {
    await ElMessageBox.confirm(`删除工序「${categoryName(row.category)} · ${row.process_name}」？估价时将不再计入该工序。`, '删除确认', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch { return }
  try {
    await api.delete(`/pricing/config/routes/${row.id}`)
    ElMessage.success('工序已删除')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

// ---- 公差等级 ----
const tolVisible = ref(false)
const tolEditCode = ref(null)
const tolForm = reactive({
  code: '', name: '', factor: 1.5, tolerance_range: '', roughness: '', equipment: '',
  sort_order: 0, is_active: true,
})
function openTolDialog(row) {
  tolEditCode.value = row?.code || null
  Object.assign(tolForm, {
    code: row?.code || '',
    name: row?.name || '',
    factor: row ? Number(row.factor) : 1.5,
    tolerance_range: row?.tolerance_range || '',
    roughness: row?.roughness || '',
    equipment: row?.equipment || '',
    sort_order: row?.sort_order ?? 0,
    is_active: row ? !!row.is_active : true,
  })
  tolVisible.value = true
}
async function saveTol() {
  if (!tolEditCode.value && !tolForm.code.trim()) { ElMessage.warning('请填写编码'); return }
  if (!tolForm.name.trim()) { ElMessage.warning('请填写档位名称'); return }
  if (!tolForm.factor || tolForm.factor <= 0) { ElMessage.warning('工时系数需大于 0'); return }
  saving.value = true
  try {
    if (tolEditCode.value) {
      await api.patch(`/pricing/config/tolerances/${tolEditCode.value}`, {
        name: tolForm.name.trim(),
        factor: Number(tolForm.factor),
        tolerance_range: tolForm.tolerance_range.trim(),
        roughness: tolForm.roughness.trim(),
        equipment: tolForm.equipment.trim(),
        sort_order: Number(tolForm.sort_order) || 0,
        is_active: !!tolForm.is_active,
      })
    } else {
      await api.post('/pricing/config/tolerances', {
        code: tolForm.code.trim().toLowerCase(),
        name: tolForm.name.trim(),
        factor: Number(tolForm.factor),
        tolerance_range: tolForm.tolerance_range.trim(),
        roughness: tolForm.roughness.trim(),
        equipment: tolForm.equipment.trim(),
        sort_order: Number(tolForm.sort_order) || 0,
        is_active: !!tolForm.is_active,
      })
    }
    ElMessage.success('公差等级已保存')
    tolVisible.value = false
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}
async function toggleTol(row) {
  try {
    await api.patch(`/pricing/config/tolerances/${row.code}`, { is_active: row.is_active })
    ElMessage.success(row.is_active ? '已启用' : '已停用')
  } catch (e) {
    row.is_active = !row.is_active
    ElMessage.error(e.response?.data?.detail || '状态更新失败')
  }
}
async function removeTol(row) {
  try {
    await ElMessageBox.confirm(`删除公差等级「${row.name}」？`, '删除确认', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch { return }
  try {
    await api.delete(`/pricing/config/tolerances/${row.code}`)
    ElMessage.success('公差等级已删除')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

// ---- 外观要求 ----
const appVisible = ref(false)
const appEditCode = ref(null)
const appForm = reactive({ code: '', name: '', factor: 1.0, sort_order: 0, is_active: true })
function openAppDialog(row) {
  appEditCode.value = row?.code || null
  Object.assign(appForm, {
    code: row?.code || '',
    name: row?.name || '',
    factor: row ? Number(row.factor) : 1.0,
    sort_order: row?.sort_order ?? 0,
    is_active: row ? !!row.is_active : true,
  })
  appVisible.value = true
}
async function saveApp() {
  if (!appEditCode.value && !appForm.code.trim()) { ElMessage.warning('请填写编码'); return }
  if (!appForm.name.trim()) { ElMessage.warning('请填写名称'); return }
  saving.value = true
  try {
    if (appEditCode.value) {
      await api.patch(`/pricing/config/appearances/${appEditCode.value}`, {
        name: appForm.name.trim(),
        factor: Number(appForm.factor),
        sort_order: Number(appForm.sort_order) || 0,
        is_active: !!appForm.is_active,
      })
    } else {
      await api.post('/pricing/config/appearances', {
        code: appForm.code.trim().toLowerCase(),
        name: appForm.name.trim(),
        factor: Number(appForm.factor),
        sort_order: Number(appForm.sort_order) || 0,
        is_active: !!appForm.is_active,
      })
    }
    ElMessage.success('外观要求已保存')
    appVisible.value = false
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}
async function toggleApp(row) {
  try {
    await api.patch(`/pricing/config/appearances/${row.code}`, { is_active: row.is_active })
    ElMessage.success(row.is_active ? '已启用' : '已停用')
  } catch (e) {
    row.is_active = !row.is_active
    ElMessage.error(e.response?.data?.detail || '状态更新失败')
  }
}
async function removeApp(row) {
  try {
    await ElMessageBox.confirm(`删除外观要求「${row.name}」？`, '删除确认', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch { return }
  try {
    await api.delete(`/pricing/config/appearances/${row.code}`)
    ElMessage.success('外观要求已删除')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

// ---- 表面处理 ----
const surfaceVisible = ref(false)
const surfaceEditCode = ref(null)
const surfaceForm = reactive({
  code: '', name: '', per_kg: 3, min_fee: 1, colorsText: '', glossesText: '',
  colorExtraText: '', glossExtraText: '', default_color: '', default_gloss: '',
  sort_order: 0, is_active: true, note: '',
})
function splitList(text) {
  const out = []
  for (const part of String(text || '').split(/[,，、;；\n]/)) {
    const s = part.trim()
    if (s && !out.includes(s)) out.push(s)
  }
  return out
}
function parsePairs(text) {
  const out = {}
  for (const pair of String(text || '').split(/[,，;；\n]/)) {
    const s = pair.trim()
    if (!s) continue
    const idx = s.search(/[=＝:：]/)
    if (idx < 0) continue
    const k = s.slice(0, idx).trim()
    const v = Number(s.slice(idx + 1).replace(/[^\d.\-]/g, ''))
    if (k && !Number.isNaN(v) && v !== 0) out[k] = v
  }
  return out
}
function formatPairs(dict) {
  return Object.entries(dict || {}).map(([k, v]) => `${k}=${v}`).join(', ')
}
const surfaceColors = computed(() => splitList(surfaceForm.colorsText))
const surfaceGlosses = computed(() => splitList(surfaceForm.glossesText))
function openSurfaceDialog(row) {
  surfaceEditCode.value = row?.code || null
  Object.assign(surfaceForm, {
    code: row?.code || '',
    name: row?.name || '',
    per_kg: row ? Number(row.per_kg) : 3,
    min_fee: row ? Number(row.min_fee) : 1,
    colorsText: (row?.colors || []).join(', '),
    glossesText: (row?.glosses || []).join(', '),
    colorExtraText: formatPairs(row?.color_extra),
    glossExtraText: formatPairs(row?.gloss_extra),
    default_color: row?.default_color || '',
    default_gloss: row?.default_gloss || '',
    sort_order: row?.sort_order ?? 0,
    is_active: row ? !!row.is_active : true,
    note: row?.note || '',
  })
  surfaceVisible.value = true
}
async function saveSurface() {
  if (!surfaceEditCode.value && !surfaceForm.code.trim()) { ElMessage.warning('请填写编码'); return }
  if (!surfaceForm.name.trim()) { ElMessage.warning('请填写工艺名称'); return }
  saving.value = true
  try {
    const colors = splitList(surfaceForm.colorsText)
    const glosses = splitList(surfaceForm.glossesText)
    const payload = {
      name: surfaceForm.name.trim(),
      per_kg: Number(surfaceForm.per_kg) || 0,
      min_fee: Number(surfaceForm.min_fee) || 0,
      colors,
      glosses,
      color_extra: parsePairs(surfaceForm.colorExtraText),
      gloss_extra: parsePairs(surfaceForm.glossExtraText),
      default_color: surfaceForm.default_color || null,
      default_gloss: surfaceForm.default_gloss || null,
      sort_order: Number(surfaceForm.sort_order) || 0,
      is_active: !!surfaceForm.is_active,
      note: surfaceForm.note?.trim() || null,
    }
    if (surfaceEditCode.value) {
      await api.patch(`/pricing/config/surfaces/${surfaceEditCode.value}`, payload)
    } else {
      await api.post('/pricing/config/surfaces', { code: surfaceForm.code.trim().toUpperCase(), ...payload })
    }
    ElMessage.success('表面处理已保存')
    surfaceVisible.value = false
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}
async function toggleSurface(row) {
  try {
    await api.patch(`/pricing/config/surfaces/${row.code}`, { is_active: row.is_active })
    ElMessage.success(row.is_active ? '已启用' : '已停用')
  } catch (e) {
    row.is_active = !row.is_active
    ElMessage.error(e.response?.data?.detail || '状态更新失败')
  }
}
async function removeSurface(row) {
  try {
    await ElMessageBox.confirm(`删除表面处理「${row.name}」？`, '删除确认', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch { return }
  try {
    await api.delete(`/pricing/config/surfaces/${row.code}`)
    ElMessage.success('表面处理已删除')
    await loadConfig()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.pricing-config {
  max-width: 1440px;
  margin: 0 auto;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 12px;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
  color: #1f2d3d;
}
.page-sub {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
}
.cfg-tabs :deep(.el-tabs__header) {
  margin-bottom: 12px;
}
.sec-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
}
.sec-title {
  font-size: 15px;
  font-weight: 600;
  color: #1f2d3d;
}
.sec-desc {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
}
.unit {
  margin-left: 8px;
  font-size: 12px;
  color: #909399;
}
.factor {
  color: #e6a23c;
}
.filter-row {
  margin-bottom: 10px;
}
.tag-line {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.default-tip {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
}
.muted {
  color: #909399;
  font-size: 12px;
}
.foot-tip {
  margin-top: 10px;
  font-size: 12px;
  color: #909399;
}
.pd-sec-title {
  margin: 16px 0 8px;
  padding-left: 8px;
  border-left: 3px solid #409eff;
  font-size: 13px;
  font-weight: 600;
  color: #1f2d3d;
}
.pd-sec-title .muted {
  font-weight: 400;
  margin-left: 6px;
}
.factor-card {
  margin-bottom: 14px;
}
.factor-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 12px;
}
.factor-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  background: #fafcff;
}
.factor-item.off {
  background: #f5f7fa;
  border-color: #ebeef5;
}
.factor-item.off .factor-name {
  color: #909399;
}
.factor-main {
  min-width: 0;
}
.factor-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #1f2d3d;
}
.factor-desc {
  margin-top: 3px;
  font-size: 12px;
  color: #909399;
  line-height: 1.5;
}
.formula-box {
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: 6px;
  background: #f4f8ff;
  border: 1px solid #d9ecff;
}
.formula-line {
  display: flex;
  align-items: baseline;
  gap: 10px;
  line-height: 1.9;
}
.formula-label {
  flex: 0 0 150px;
  font-size: 12px;
  color: #606266;
}
.formula-text {
  font-size: 13px;
  color: #1f2d3d;
  word-break: break-word;
}
.formula-text.current {
  font-weight: 600;
  color: #409eff;
}
.formula-text.original {
  color: #606266;
}
.formula-detail {
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px dashed #d9ecff;
  font-size: 12px;
  color: #606266;
  line-height: 1.8;
}
.formula-disabled {
  margin-top: 6px;
  font-size: 12px;
  color: #e6a23c;
}
</style>
