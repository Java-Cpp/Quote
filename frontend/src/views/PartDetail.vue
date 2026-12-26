<template>
  <div class="part-detail">
    <input ref="input3d" type="file" multiple accept=".step,.stp" style="display: none" @change="onInput3D" />
    <input ref="input2d" type="file" multiple accept=".dwg,.dxf,.pdf" style="display: none" @change="onInput2D" />

    <el-page-header @back="$router.back()" style="margin-bottom: 16px">
      <template #content>
        <span class="ph-title">{{ editing ? '编辑基本信息' : (part?.name || '零件编辑') }}</span>
        <el-tag v-if="part" size="small" effect="plain" style="margin-left: 8px">{{ part.part_no }}</el-tag>
      </template>
    </el-page-header>

    <!-- ============ 基本信息 ============ -->
    <el-card class="basic-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span class="card-title"><i class="bar"></i>基本信息</span>
          <div>
            <template v-if="!editing">
              <el-button v-if="part && auth.isBuyer" type="primary" size="small" @click="startEdit">
                <el-icon><Edit /></el-icon> 编辑
              </el-button>
            </template>
            <template v-else>
              <el-button size="small" :disabled="saving" @click="cancelEdit">取消</el-button>
              <el-button type="primary" size="small" :loading="saving" @click="savePart">保存</el-button>
            </template>
          </div>
        </div>
      </template>

      <el-descriptions v-if="!editing" :column="4" border size="small">
        <el-descriptions-item label="零件编号">{{ part?.part_no || '-' }}</el-descriptions-item>
        <el-descriptions-item label="名称">{{ part?.name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="类别">{{ categoryName(part?.category) }}</el-descriptions-item>
        <el-descriptions-item label="材料">{{ materialLabel(part?.material_id) }}</el-descriptions-item>
        <el-descriptions-item label="图号">{{ part?.drawing_no || '-' }}</el-descriptions-item>
        <el-descriptions-item label="版本">{{ part?.revision || '-' }}</el-descriptions-item>
        <el-descriptions-item label="尺寸">{{ dim(part) }}</el-descriptions-item>
        <el-descriptions-item label="重量">{{ part?.weight_kg != null ? part.weight_kg + ' kg' : '-' }}</el-descriptions-item>
        <el-descriptions-item label="备注" :span="4">{{ part?.description || '-' }}</el-descriptions-item>
      </el-descriptions>

      <el-form v-else :model="form" label-width="82px" class="edit-form">
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="零件编号" required>
              <el-input v-model="form.part_no" maxlength="100" placeholder="零件编号" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="名称" required>
              <el-input v-model="form.name" maxlength="200" placeholder="零件名称" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="类别">
              <el-select v-model="form.category" style="width: 100%">
                <el-option v-for="c in categories" :key="c.value" :label="c.label" :value="c.value" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="材料">
              <el-select v-model="form.material_id" clearable filterable placeholder="未选择" style="width: 100%">
                <el-option-group v-for="g in materialGroups" :key="g.name" :label="g.name">
                  <el-option
                    v-for="m in g.items"
                    :key="m.id"
                    :label="`${m.code} ${m.name}${m.is_active === false ? '（停用）' : ''}`"
                    :value="m.id"
                  />
                </el-option-group>
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="图号">
              <el-input v-model="form.drawing_no" maxlength="120" placeholder="图号（选填）" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="版本">
              <el-input v-model="form.revision" maxlength="40" placeholder="如 A" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="长(mm)">
              <el-input-number v-model="form.length_mm" :min="0" :precision="3" :controls="false" placeholder="-" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="宽(mm)">
              <el-input-number v-model="form.width_mm" :min="0" :precision="3" :controls="false" placeholder="-" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="高(mm)">
              <el-input-number v-model="form.height_mm" :min="0" :precision="3" :controls="false" placeholder="-" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="重量(kg)">
              <el-input-number v-model="form.weight_kg" :min="0" :precision="4" :step="0.1" :controls="false" placeholder="-" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="备注">
              <el-input v-model="form.description" type="textarea" :rows="2" maxlength="500" show-word-limit placeholder="采购备注（选填）" />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
    </el-card>

    <!-- ============ 文件列表（图纸信息 + 参数 + 预估价格） ============ -->
    <div class="card list-card">
      <div class="list-head">
        <div class="card-title-bar"><span class="bar"></span>文件列表</div>
        <div class="list-actions">
          <el-button v-if="auth.isBuyer" :loading="uploading" @click="pick3D">
            <el-icon><Upload /></el-icon> 上传 3D
          </el-button>
          <el-button v-if="auth.isBuyer" :loading="uploading" @click="pick2D">
            <el-icon><Upload /></el-icon> 上传 2D
          </el-button>
        </div>
      </div>

      <div class="list-subbar">
        <el-checkbox :model-value="true" disabled>全选</el-checkbox>
        <span class="sel-info">已选 <b>1</b> 款零件</span>
        <span class="sum-info">
          合计数量 <b>{{ part?.quantity || 1 }}</b> 件 · 预估总价
          <b class="price">¥{{ fmtMoney(estimate?.total_price) }}</b>
        </span>
        <span v-if="estimating" class="muted">估价计算中...</span>
        <span v-else-if="estimateError" class="parse-err" :title="estimateError">估价失败：{{ estimateError }}</span>
        <i class="flex-1"></i>
        <span v-if="pollTimer" class="list-parsing">
          <el-icon class="spin"><Loading /></el-icon> 图纸解析中...
        </span>
      </div>

      <el-table :data="rows" border class="file-table" row-key="id">
        <el-table-column width="36" align="center">
          <template #header>
            <el-checkbox :model-value="true" disabled />
          </template>
          <template #default>
            <el-checkbox :model-value="true" disabled />
          </template>
        </el-table-column>

        <el-table-column label="序号" width="40" align="center">
          <template #default>1</template>
        </el-table-column>

        <!-- 图纸 -->
        <el-table-column label="图纸" min-width="178">
          <template #default>
            <div class="drawing-cell">
              <div class="thumb" :class="has3D ? 'thumb-3d' : 'thumb-2d'">
                <el-icon><Box v-if="has3D" /><Document v-else /></el-icon>
                <span class="thumb-badge" :class="has3D ? 'badge-3d' : 'badge-2d'">{{ has3D ? '3D' : '2D' }}</span>
              </div>
              <div class="file-meta">
                <div class="file-name">{{ part?.name }}</div>
                <div class="file-tags">
                  <template v-for="d in drawings" :key="d.id">
                    <el-tag
                      size="small"
                      :type="d.parse_status === 'SUCCEEDED' ? 'success' : d.parse_status === 'FAILED' ? 'danger' : 'info'"
                      effect="plain"
                      class="dwg-tag"
                      :title="`${d.file_name}（${statusName(d.parse_status)}）`"
                      @click="openResult(d)"
                    >
                      {{ d.source_type }}
                    </el-tag>
                  </template>
                  <span v-if="!drawings.length" class="muted">暂无图纸</span>
                </div>
                <div class="file-no">编号：{{ part?.part_no }}</div>
                <div v-if="drawings.length" class="file-links">
                  <el-button link type="primary" size="small" @click="openResult(drawings[0])">查看解析</el-button>
                  <el-button
                    v-if="stepDrawing && stepDrawing.parse_status !== 'RUNNING'"
                    link
                    type="warning"
                    size="small"
                    @click="reparse(stepDrawing)"
                  >
                    重新解析
                  </el-button>
                </div>
              </div>
            </div>
          </template>
        </el-table-column>

        <!-- 3D 模型信息 -->
        <el-table-column label="3D 模型信息" min-width="150">
          <template #default>
            <div class="model-info">
              <template v-if="has3D">
                <div><span class="k">毛坯尺寸：</span>{{ dims3DText }}</div>
                <div v-if="volume3D != null"><span class="k">体积：</span>{{ fmtNum(volume3D) }} mm³</div>
                <div v-if="area3D != null"><span class="k">表面积：</span>{{ fmtNum(area3D) }} mm²</div>
                <div v-if="part?.weight_kg != null"><span class="k">净重：</span>{{ part.weight_kg }} kg</div>
                <div v-if="holes3D"><span class="k">孔位：</span>{{ holes3D }}</div>
              </template>
              <div v-else class="muted">未上传 3D 模型</div>
              <div v-if="stepError" class="parse-err" :title="stepError">解析提示：{{ stepError }}</div>
            </div>
          </template>
        </el-table-column>

        <!-- 2D 图纸信息 -->
        <el-table-column label="2D 图纸信息" min-width="150">
          <template #default>
            <div class="model-info">
              <template v-if="has2D">
                <div v-if="annotations2D.length" class="anno-line" :title="annoTitle">
                  识别标注：{{ annotations2DSummary }}
                </div>
                <div v-else-if="!error2D" class="muted">未识别到文字标注</div>
              </template>
              <div v-else class="muted">未上传 2D 图纸</div>
              <div v-if="error2D" class="parse-err" :title="error2D">解析提示：{{ error2D }}</div>
            </div>
          </template>
        </el-table-column>

        <!-- 参数信息 -->
        <el-table-column label="参数信息" min-width="200">
          <template #default>
            <div class="param-box">
              <div class="param-edit">
                <el-button v-if="auth.isBuyer" link type="primary" size="small" @click="openParams">修改参数</el-button>
              </div>
              <div class="param-line">
                <span class="k">材料：</span>
                <span :class="part?.material_id ? 'param-val' : 'missing'">{{ materialCode(part?.material_id) }}</span>
              </div>
              <div class="param-line"><span class="k">毛坯规格：</span>{{ blankSpecText(part) }}</div>
              <div class="param-line"><span class="k">表面处理：</span>{{ surfaceText(part) }}</div>
              <div class="param-line"><span class="k">公差等级：</span>{{ toleranceName(part?.tolerance_grade) }}</div>
              <div class="param-line"><span class="k">外观要求：</span>{{ appearanceName(part?.appearance) }}</div>
              <div class="param-line"><span class="k">螺纹：</span>{{ part?.thread ? '有螺纹' : '无' }}</div>
              <div class="param-line"><span class="k">激光打码：</span>{{ part?.laser_mark ? '是' : '否' }}</div>
              <div class="param-line"><span class="k">加工工序：</span>{{ processPlanText(part) }}</div>
              <div v-if="part?.description" class="param-line"><span class="k">备注：</span>{{ part.description }}</div>
            </div>
          </template>
        </el-table-column>

        <!-- 数量 -->
        <el-table-column label="数量(件)" width="118" align="center">
          <template #default>
            <div class="qty-cell">
              <el-button circle size="small" :disabled="!auth.isBuyer || (part?.quantity || 1) <= 1" @click="changeQty(-1)">−</el-button>
              <el-input-number
                :model-value="part?.quantity || 1"
                :min="1"
                :max="999999"
                :controls="false"
                :disabled="!auth.isBuyer"
                size="small"
                style="width: 46px"
                @change="onQtyChange"
              />
              <el-button circle size="small" :disabled="!auth.isBuyer" @click="changeQty(1)">+</el-button>
            </div>
          </template>
        </el-table-column>

        <!-- 单价 -->
        <el-table-column label="单价" width="82" align="right">
          <template #default>
            <div v-if="estimating && !estimate" class="muted">计算中...</div>
            <template v-else-if="estimate">
              <div class="unit-price">¥{{ fmtMoney(estimate.unit_price) }}</div>
              <el-button link type="primary" size="small" @click="showDetail(estimate)">明细</el-button>
            </template>
            <div v-else class="muted" :title="estimateError">—</div>
          </template>
        </el-table-column>

        <!-- 总价 -->
        <el-table-column label="总价" width="94" align="right">
          <template #default>
            <span v-if="estimate" class="total-price">¥{{ fmtMoney(estimate.total_price) }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>

        <!-- AI 区间价 -->
        <el-table-column label="AI 区间总价" width="142" align="right">
          <template #default>
            <div v-if="aiRangeLoading" class="muted">AI识图估价中...</div>
            <template v-else-if="aiRange">
              <span class="range-price" :title="aiRangeTitle(aiRange)">¥{{ fmtMoney(aiRange.low) }}~¥{{ fmtMoney(aiRange.high) }}</span>
              <el-button link type="primary" size="small" @click="runAiRange">重估</el-button>
            </template>
            <el-button v-else link type="primary" size="small" :loading="aiRangeLoading" @click="runAiRange">AI 识图估价</el-button>
          </template>
        </el-table-column>

        <!-- 操作 -->
        <el-table-column label="操作" width="72">
          <template #default>
            <el-button v-if="auth.isBuyer" size="small" type="danger" plain @click="deletePart">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="list-foot-tip">
        单价为系统预估价（确定性成本引擎 {{ options.rule_version || 'V1-INSTANT' }}），仅供采购参考；参数或数量修改后自动保存并重新估价，不会生成报价单。需要报价时请在「零件档案」点击“报价”发起。
      </div>
    </div>

    <!-- ============ 选择加工参数弹窗 ============ -->
    <el-dialog
      v-model="paramVisible"
      title="选择加工参数"
      width="1040px"
      top="4vh"
      class="param-dialog"
      :close-on-click-modal="false"
      @closed="onParamClosed"
    >
      <div v-if="part" class="param-body">
        <div class="param-left">
          <!-- 材料 -->
          <div class="pd-block">
            <div class="pd-label">
              <span class="req">*</span> 材料：
              <b class="blue">{{ paramForm.material_code || '未选择' }}</b>
              <span v-if="paramForm.material_name" class="muted">（{{ paramForm.material_name }}）</span>
            </div>
            <div class="mat-selector">
              <div class="mat-groups">
                <div
                  v-for="g in materialGroups"
                  :key="g.name"
                  class="mat-group"
                  :class="{ active: activeGroup === g.name }"
                  @click="activeGroup = g.name"
                >
                  {{ g.name }}
                </div>
              </div>
              <div class="mat-grades">
                <button
                  v-for="m in groupMaterials"
                  :key="m.id"
                  type="button"
                  class="grade-btn"
                  :class="{ active: paramForm.material_id === m.id }"
                  @click="selectMaterial(m)"
                >
                  <span class="grade-code">{{ m.code }}</span>
                  <span class="grade-name">{{ m.name }}</span>
                  <span class="grade-density">
                    密度 {{ m.density_kg_m3 }} kg/m³ · ¥{{ m.price_per_kg != null ? m.price_per_kg : '--' }}/kg
                  </span>
                </button>
                <div v-if="!groupMaterials.length" class="muted">该分类暂无材料</div>
              </div>
            </div>
            <div class="blank-row">
              <span class="blank-label">毛坯规格：</span>
              <el-select v-model="paramForm.blank_shape" placeholder="未指定（按基础价）" clearable style="width: 132px" @change="onBlankShapeChange">
                <el-option v-for="s in TIER_SHAPE_OPTIONS" :key="s.code" :label="s.label" :value="s.code" />
              </el-select>
              <template v-if="paramForm.blank_shape">
                <template v-for="(dim, idx) in blankFormDims" :key="dim.key">
                  <span v-if="idx > 0" class="blank-sep">{{ blankShapeSep }}</span>
                  <span class="blank-label">{{ dim.label }}</span>
                  <el-input-number v-model="paramForm.blank_dims[dim.key]" :min="0" :precision="2" :step="1" :controls="false" style="width: 82px" />
                </template>
                <span class="blank-unit">mm</span>
              </template>
              <template v-if="paramForm.blank_shape === 'LENGTH'">
                <span class="blank-label">计费长度</span>
                <el-input-number v-model="paramForm.blank_length_mm" :min="0" :precision="1" :step="10" :controls="false" style="width: 100px" />
                <span class="blank-unit">mm</span>
              </template>
              <span class="blank-match" :class="blankMatchClass">{{ blankMatchText }}</span>
              <el-button link type="primary" size="small" @click="applyBlankRecommendation(true)">
                <el-icon><Refresh /></el-icon> 图纸推荐
              </el-button>
            </div>
          </div>

          <!-- 加工工序（人工多选、可删除；未选则不计加工成本） -->
          <div class="pd-block proc-block">
            <div class="proc-head">
              <div class="proc-head-left">
                <span class="proc-title">加工工序</span>
                <span class="proc-sub">图纸无法识别工序，须人工选择；未选择不计加工成本</span>
              </div>
              <el-dropdown trigger="click" @command="addProcessByName">
                <el-button type="primary" plain size="small" class="proc-add-btn">
                  <el-icon><Plus /></el-icon><span>添加工序</span>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item
                      v-for="r in processRoutes"
                      :key="r.category + '|' + r.process_name"
                      :command="r.process_name"
                    >
                      <div style="display: flex; align-items: center; gap: 10px; min-width: 230px">
                        <span style="color: #909399; font-size: 12px; min-width: 56px">{{ ROUTE_CATEGORY_LABELS[r.category] || r.category }}</span>
                        <span style="font-weight: 600; flex: 1">{{ r.process_name }}</span>
                        <span style="color: #1769ff; font-size: 12px">¥{{ r.hourly_rate }}/h</span>
                      </div>
                    </el-dropdown-item>
                    <el-dropdown-item v-if="!processRoutes.length" disabled>
                      暂无可选工序，请先在「计价配置 → 工艺路线与工时」配置
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
            <div v-if="paramForm.process_plan?.length" class="proc-list">
              <div v-for="(pr, idx) in paramForm.process_plan" :key="idx" class="proc-row">
                <span class="proc-idx">{{ idx + 1 }}</span>
                <el-select v-model="pr.process_name" class="proc-select" filterable placeholder="选择工序" @change="(v) => onProcessSelect(pr, v)">
                  <el-option-group v-for="g in routeGroups" :key="g.category" :label="g.label">
                    <el-option
                      v-for="r in g.routes"
                      :key="r.process_name"
                      :label="r.process_name"
                      :value="r.process_name"
                    />
                  </el-option-group>
                </el-select>
                <span class="proc-rate">{{ processRateText(pr.process_name) }}</span>
                <div class="proc-field">
                  <span class="proc-field-label">时长</span>
                  <el-input-number v-model="pr.hours" :min="0" :max="100000" :precision="2" :step="0.5" controls-position="right" class="proc-num" />
                  <span class="proc-unit">h</span>
                </div>
                <el-button class="proc-del" circle plain type="danger" size="small" title="删除该工序" @click="removeProcessRow(idx)">
                  <el-icon><Delete /></el-icon>
                </el-button>
              </div>
            </div>
          </div>

          <!-- 表面处理 -->
          <div class="pd-block">
            <div class="pd-label">
              <span class="req">*</span> 表面处理：
              <b class="blue">{{ surfaceText(paramForm) }}</b>
            </div>
            <div class="surface-cards">
              <div class="surface-card" :class="{ active: paramForm.surface_treatment !== 'NONE' }" @click="setSurfaceMode(true)">
                <b>需要表面处理</b>
                <span>支持多种表面处理工艺</span>
              </div>
              <div class="surface-card" :class="{ active: paramForm.surface_treatment === 'NONE' }" @click="setSurfaceMode(false)">
                <b>表面不做处理</b>
                <span>保留机加工原始表面</span>
              </div>
            </div>
            <div v-if="paramForm.surface_treatment !== 'NONE'" class="surface-detail">
              <div class="sd-row">
                <span class="sd-label">表面处理工艺</span>
                <el-select v-model="paramForm.surface_treatment" style="width: 200px" @change="onSurfaceProcessChange">
                  <el-option v-for="s in surfacePresets" :key="s.code" :label="s.name" :value="s.code" />
                </el-select>
                <template v-if="currentSurface?.colors?.length">
                  <span class="sd-label">颜色</span>
                  <el-select v-model="paramForm.surface_color" style="width: 110px">
                    <el-option v-for="c in currentSurface.colors" :key="c" :label="c" :value="c" />
                  </el-select>
                </template>
                <template v-if="currentSurface?.glosses?.length">
                  <span class="sd-label">光泽</span>
                  <el-radio-group v-model="paramForm.surface_gloss">
                    <el-radio v-for="g in currentSurface.glosses" :key="g" :value="g">{{ g }}</el-radio>
                  </el-radio-group>
                </template>
              </div>
              <div class="sd-note">
                备注：{{ currentSurface?.note || '按单件重量计费（单价 元/kg × 单件净重 × 数量，整单不足最低收费按最低收费计）；实际费用以供应商确认为准。' }}
              </div>
            </div>
          </div>

          <!-- 公差等级 / 外观要求 / 是否有螺纹（枚举单选） -->
          <div class="pd-block param-enum">
            <div class="pe-line">
              <span class="pe-title"><span class="req">*</span> 最严公差：</span>
              <el-radio-group v-model="paramForm.tolerance_grade" class="pe-radios">
                <el-radio v-for="t in tolerances" :key="t.code" :value="t.code">
                  {{ shortTolName(t.code) }}<span v-if="t.tolerance_range" class="pe-sub">{{ t.tolerance_range }}</span>
                </el-radio>
              </el-radio-group>
            </div>
            <div class="pe-hint">
              未上传带标注的 2D 图及未标注公差特征，统一按所选公差等级执行；精度越高工时系数越高（当前系数 ×{{ toleranceFactor(paramForm.tolerance_grade) }}，需启用「公差等级」因子才计入预估价）。
            </div>

            <div class="pe-line">
              <span class="pe-title"><span class="req">*</span> 外观要求：</span>
              <el-radio-group v-model="paramForm.appearance" class="pe-radios">
                <el-radio v-for="a in appearances" :key="a.code" :value="a.code">{{ a.name }}</el-radio>
              </el-radio-group>
            </div>
            <div class="pe-hint">
              允许轻微外观瑕疵，如无特殊要求建议选「常规外观」；外观要求越高工时系数越高（当前系数 ×{{ appearanceFactor(paramForm.appearance) }}，需启用「外观要求」因子才计入预估价）。
            </div>

            <div class="pe-line">
              <span class="pe-title"><span class="req">*</span> 是否有螺纹：</span>
              <el-radio-group v-model="paramForm.thread" class="pe-radios">
                <el-radio :value="false">否</el-radio>
                <el-radio :value="true">是</el-radio>
              </el-radio-group>
            </div>
            <div class="pe-hint">
              如零件有螺纹，选择「是」时加工费会 × 螺纹系数（计价配置 → 基本费率 → 螺纹系数）；2D 图纸识别到 M 螺纹标注时会自动选中「是」。三项参数随零件档案保存，并作为 AI 识图估价与报价的输入。
            </div>

            <div class="pe-line">
              <span class="pe-title"><span class="req">*</span> 是否激光打码：</span>
              <el-radio-group v-model="paramForm.laser_mark" class="pe-radios">
                <el-radio :value="false">否</el-radio>
                <el-radio :value="true">是（按件计费）</el-radio>
              </el-radio-group>
            </div>
            <div class="pe-hint">
              选择「是」按「计价配置 → 激光打码」的单价额外计费（{{ laserMarkPriceText }}，按件 × 加工数量）；未启用激光打码配置或单价为 0 时不计费。
            </div>
          </div>

          <!-- 数量 -->
          <div class="pd-block pd-inline">
            <div class="pd-label"><span class="req">*</span> 加工数量：</div>
            <div class="qty-big">
              <el-button @click="stepParamQty(-1)">−</el-button>
              <el-input-number v-model="paramForm.quantity" :min="1" :max="999999" :controls="false" style="width: 96px" />
              <el-button @click="stepParamQty(1)">+</el-button>
              <span class="muted" style="margin-left: 8px">件</span>
            </div>
          </div>

          <!-- 重量 -->
          <div class="pd-block pd-inline">
            <div class="pd-label">单件重量(kg)：</div>
            <el-input-number
              v-model="paramForm.weight_kg"
              :min="0"
              :precision="3"
              :step="0.1"
              controls-position="right"
              style="width: 150px"
            />
            <span class="pd-hint">
              {{ volume3D ? '按 体积×密度 自动估算，可手动修正' : '二维图纸按标题栏识别重量，可手动修正；未识别时请填写单件重量以计入材料成本' }}
            </span>
          </div>
        </div>

        <!-- 右侧汇总 -->
        <div class="param-right">
          <div class="pv-thumb">
            <div class="thumb" :class="has3D ? 'thumb-3d' : 'thumb-2d'">
              <el-icon><Box v-if="has3D" /><Document v-else /></el-icon>
              <span class="thumb-badge" :class="has3D ? 'badge-3d' : 'badge-2d'">{{ has3D ? '3D' : '2D' }}</span>
            </div>
          </div>
          <div class="pv-name">{{ part.name }}</div>
          <div class="pv-dim">{{ dims3DText }}</div>
          <div class="pv-files">
            <el-tag v-for="d in drawings" :key="d.id" size="small" effect="plain">{{ d.source_type }}</el-tag>
          </div>
          <div class="pv-divider"></div>
          <div class="pv-row">
            <span>预估单价</span>
            <b class="price">{{ previewLoading && !previewEstimate ? '计算中...' : '¥' + fmtMoney(previewEstimate?.unit_price) }}</b>
          </div>
          <div class="pv-row">
            <span>加工数量</span>
            <span>{{ paramForm.quantity }} 件</span>
          </div>
          <div class="pv-row">
            <span>单件重量</span>
            <span>{{ paramForm.weight_kg ? paramForm.weight_kg + ' kg' : '待补充' }}</span>
          </div>
          <div class="pv-row">
            <span>材料单价</span>
            <span>{{ materialRateText }}</span>
          </div>
          <div class="pv-divider"></div>
          <div class="pv-total">
            <span>总计</span>
            <b class="price">{{ previewLoading && !previewEstimate ? '...' : '¥' + fmtMoney(previewEstimate?.total_price) }}</b>
          </div>
          <el-button type="primary" size="large" class="confirm-btn" :loading="confirming" @click="confirmParams">
            确 认
          </el-button>
          <div class="pv-note">
            系统预估价，由确定性成本引擎计算<br />
            <el-button link type="primary" size="small" :disabled="!previewEstimate" @click="showDetail(previewEstimate)">
              查看价格明细
            </el-button>
          </div>
        </div>
      </div>
    </el-dialog>

    <!-- ============ 价格明细弹窗 ============ -->
    <el-dialog v-model="detailVisible" title="预估价格明细" width="620px" append-to-body>
      <template v-if="detailEstimate">
        <el-table :data="detailEstimate.breakdown" border size="small">
          <el-table-column label="成本项" width="118">
            <template #default="{ row }">{{ costTypeName(row.cost_type) }}</template>
          </el-table-column>
          <el-table-column prop="description" label="说明" min-width="240" />
          <el-table-column label="金额(元)" width="106" align="right">
            <template #default="{ row }">¥{{ fmtMoney(row.amount) }}</template>
          </el-table-column>
        </el-table>
        <div v-if="detailEstimate.formula" style="margin-top: 10px; font-size: 12px; line-height: 1.8">
          <div style="color: #303133; font-weight: 600">计费公式：{{ detailEstimate.formula }}</div>
          <div v-for="(l, i) in (detailEstimate.formula_detail || [])" :key="i" style="color: #909399">· {{ l }}</div>
          <div v-if="detailEstimate.disabled_factors && detailEstimate.disabled_factors.length" style="color: #e6a23c">已停用因子：{{ detailEstimate.disabled_factors.join('、') }}</div>
        </div>
        <div class="breakdown-total">
          预估单价 <b class="price">¥{{ fmtMoney(detailEstimate.unit_price) }}</b>
          × {{ detailEstimate.quantity }} 件 =
          <b class="price">¥{{ fmtMoney(detailEstimate.total_price) }}</b>
        </div>
        <ul v-if="detailEstimate.notes?.length" class="notes">
          <li v-for="(n, i) in detailEstimate.notes" :key="i">{{ n }}</li>
        </ul>
      </template>
    </el-dialog>

    <!-- ============ 解析结果弹窗 ============ -->
    <el-dialog v-model="resultVisible" :title="`解析结果 - ${resultDrawing?.file_name || ''}`" width="900px">
      <div v-if="result" v-loading="resultLoading">
        <el-alert v-if="result.error" :title="result.error" type="error" show-icon :closable="false" style="margin-bottom: 12px" />
        <el-alert v-if="result.parse_status === 'PENDING' || result.parse_status === 'RUNNING'" title="解析中/尚未解析，请稍候或点击“重新解析”" type="info" show-icon :closable="false" style="margin-bottom: 12px" />

        <el-descriptions :column="3" border size="small" style="margin-bottom: 12px">
          <el-descriptions-item label="解析状态">
            <el-tag :type="statusTag(result.parse_status)" size="small">{{ statusName(result.parse_status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="解析器">{{ result.parser_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="解析器版本">{{ result.parser_version || '-' }}</el-descriptions-item>
          <el-descriptions-item label="单位">{{ result.units || '-' }}</el-descriptions-item>
          <el-descriptions-item label="包围盒(mm)" :span="2">{{ bboxText }}</el-descriptions-item>
          <el-descriptions-item label="体积(mm³)">{{ fmt(summary.volume_mm3) }}</el-descriptions-item>
          <el-descriptions-item label="体积(cm³)">{{ fmt(summary.volume_cm3) }}</el-descriptions-item>
          <el-descriptions-item label="表面积(mm²)">{{ fmt(summary.surface_area_mm2) }}</el-descriptions-item>
          <el-descriptions-item label="拓扑计数" :span="3">
            实体 {{ summary.counts?.solids ?? '-' }} / 壳 {{ summary.counts?.shells ?? '-' }} / 面 {{ summary.counts?.faces ?? '-' }} / 边 {{ summary.counts?.edges ?? '-' }} / 顶点 {{ summary.counts?.vertices ?? '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="STEP Schema" :span="2">{{ summary.schema || '-' }}</el-descriptions-item>
          <el-descriptions-item label="文件单位">{{ summary.units_in_file || (result.units || '-') }}</el-descriptions-item>
          <el-descriptions-item label="页数/视图">{{ summary.page_count ?? 1 }}</el-descriptions-item>
          <el-descriptions-item label="识别标注数">{{ summary.annotation_total ?? result.annotations?.length ?? 0 }}</el-descriptions-item>
          <el-descriptions-item label="OCR 引擎">{{ summary.ocr_engine || '未使用' }}</el-descriptions-item>
          <el-descriptions-item v-if="summary.entity_total != null" label="实体总数">{{ summary.entity_total }}</el-descriptions-item>
          <el-descriptions-item v-if="summary.layer_count != null" label="图层数">{{ summary.layer_count }}</el-descriptions-item>
        </el-descriptions>

        <div class="section-title">识别特征（候选，需人工确认）</div>
        <el-table :data="result.features" border size="small" empty-text="无几何特征（PDF 等二维图纸仅输出标注）">
          <el-table-column prop="feature_type" label="特征类型" width="150" />
          <el-table-column prop="feature_name" label="名称" width="130" />
          <el-table-column label="数值" width="100" align="right">
            <template #default="{ row }">{{ row.value_num != null ? row.value_num + (row.unit || '') : '-' }}</template>
          </el-table-column>
          <el-table-column label="置信度" width="80" align="center">
            <template #default="{ row }">{{ row.confidence != null ? Math.round(row.confidence * 100) + '%' : '-' }}</template>
          </el-table-column>
          <el-table-column label="证据" min-width="300">
            <template #default="{ row }">{{ evidenceText(row) }}</template>
          </el-table-column>
        </el-table>

        <div class="section-title">识别标注（{{ result.annotations?.length || 0 }} 条，待人工复核）</div>
        <el-table :data="result.annotations || []" border size="small" max-height="280" empty-text="未识别到标注">
          <el-table-column label="类型" width="105">
            <template #default="{ row }">
              <el-tag size="small" :type="annoTag(row.annotation_type)">{{ annoName(row.annotation_type) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="raw_text" label="原文" min-width="130" show-overflow-tooltip />
          <el-table-column label="标准化" width="130">
            <template #default="{ row }">
              {{ row.normalized_text || (row.normalized_value != null ? row.normalized_value + (row.unit || '') : '-') }}
            </template>
          </el-table-column>
          <el-table-column label="置信度" width="75" align="center">
            <template #default="{ row }">{{ row.confidence != null ? Math.round(row.confidence * 100) + '%' : '-' }}</template>
          </el-table-column>
          <el-table-column prop="source_ref" label="来源" min-width="140" show-overflow-tooltip />
        </el-table>
      </div>
      <template #footer>
        <el-button @click="resultVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'
import { TIER_SHAPE_OPTIONS, recommendBlankSpec, findTier, shapeMeta, shapeDims, blankSpecText, tierLabel, tierPriceText, partBlankDims, blankDimsForShape, blankPayload } from '../utils/materialSpec'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const part = ref(null)
const drawings = ref([])
const parseMap = reactive({})
const materials = ref([])
const options = ref({ tolerances: [], appearances: [], surface_treatments: [], routes: [], laser_mark: { price: 1, enabled: true }, rule_version: 'V1-INSTANT' })

const GROUP_ORDER = ['铝合金', '合金钢', '不锈钢', '铜合金', '塑料']

// ---- 页面状态 ----
const loading = ref(false)
const uploading = ref(false)
const pollTimer = ref(null)
const input3d = ref(null)
const input2d = ref(null)
const estimate = ref(null)
const estimateError = ref('')
const estimating = ref(false)

// ---- 选项 ----
const categories = computed(() => (options.value.categories || []).map((c) => ({ value: c.code, label: c.name })))
const tolerances = computed(() => options.value.tolerances || [])
const appearances = computed(() => options.value.appearances || [])
const surfacePresets = computed(() => (options.value.surface_treatments || []).filter((s) => s.code !== 'NONE'))
const laserMarkInfo = computed(() => options.value.laser_mark || { price: 1, enabled: true })
const laserMarkPriceText = computed(() => {
  const li = laserMarkInfo.value
  if (li.enabled === false) return '当前已停用'
  const p = Number(li.price)
  return `当前 ¥${Number.isFinite(p) ? p.toFixed(2) : '1.00'}/件`
})
const ROUTE_CATEGORY_LABELS = { CNC: 'CNC 加工', LATHE: '车床件', SHEET_METAL: '钣金件', THREAD: '攻丝' }
const processRoutes = computed(() => options.value.routes || [])
const routeGroups = computed(() => {
  const order = ['CNC', 'LATHE', 'SHEET_METAL', 'THREAD']
  return order
    .map((cat) => ({
      category: cat,
      label: ROUTE_CATEGORY_LABELS[cat] || cat,
      routes: processRoutes.value.filter((r) => r.category === cat),
    }))
    .filter((g) => g.routes.length)
})
function routeByName(name) {
  return processRoutes.value.find((r) => r.process_name === name)
}
function processRateText(name) {
  const r = routeByName(name)
  return r ? `¥${r.hourly_rate}/h` : '未匹配到时薪'
}
function processPlanText(spec) {
  const plan = spec?.process_plan
  if (!Array.isArray(plan) || !plan.length) return '未选择（不计加工成本）'
  return plan.map((p) => `${p.process_name}(${Number(p.hours) || 0}h)`).join('、')
}
function addProcessByName(name) {
  const r = routeByName(name)
  if (!r) {
    ElMessage.warning('该工序不存在或已停用，请到「计价配置 → 工艺路线与工时」确认')
    return
  }
  const plan = Array.isArray(paramForm.process_plan) ? paramForm.process_plan : []
  paramForm.process_plan = [
    ...plan,
    { process_name: r.process_name, hours: 1 },
  ]
}
function onProcessSelect(pr, name) {
  // 时长由采购员手动填写；切换工序时保留已填时长
}
function removeProcessRow(idx) {
  if (Array.isArray(paramForm.process_plan)) paramForm.process_plan.splice(idx, 1)
}

// ---- 图纸分类 / 3D 解析结果 ----
const drawings3D = computed(() => drawings.value.filter((d) => d.source_type === 'STEP'))
const drawings2D = computed(() => drawings.value.filter((d) => d.source_type !== 'STEP'))
const has3D = computed(() => drawings3D.value.length > 0)
const has2D = computed(() => drawings2D.value.length > 0)
const stepDrawing = computed(() => drawings3D.value[0] || null)
const stepResult = computed(() => {
  const d = stepDrawing.value
  return d ? parseMap[d.id] || null : null
})
const stepSummary = computed(() => stepResult.value?.summary || {})
const stepError = computed(() => {
  const d = stepDrawing.value
  if (!d) return ''
  const r = stepResult.value
  if (!r) return d.parse_status === 'FAILED' ? '3D 图纸解析失败' : ''
  if (r.error) return r.error
  return d.parse_status === 'FAILED' ? '3D 图纸解析失败' : ''
})

// ---- 材料分组 ----
const materialGroups = computed(() => {
  const map = new Map()
  for (const m of materials.value) {
    const g = m.material_group || '其他'
    if (!map.has(g)) map.set(g, [])
    map.get(g).push(m)
  }
  const names = [...map.keys()].sort((a, b) => {
    const ia = GROUP_ORDER.indexOf(a)
    const ib = GROUP_ORDER.indexOf(b)
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib)
  })
  return names.map((name) => ({ name, items: map.get(name) }))
})
const activeMaterials = computed(() => materials.value.filter((m) => m.is_active !== false))

// ---- 工具函数 ----
const categoryNames = { LATHE: '车床件', SHEET_METAL: '钣金件', CNC: 'CNC件' }
const statusNames = { PENDING: '待解析', RUNNING: '解析中', SUCCEEDED: '已解析', FAILED: '失败', REVIEW: '待复核' }
const statusTags = { PENDING: 'info', RUNNING: 'warning', SUCCEEDED: 'success', FAILED: 'danger', REVIEW: 'warning' }

function categoryName(c) { return categoryNames[c] || c || '-' }
function statusName(s) { return statusNames[s] || s }
function statusTag(s) { return statusTags[s] || 'info' }
function fmt(v) { return v == null ? '-' : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 4 }) }
function fmtNum(v) { return v == null ? '-' : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) }
function fmtMoney(v) { return v == null || Number.isNaN(Number(v)) ? '--' : Number(v).toFixed(2) }
function dim(p) {
  if (!p) return '-'
  const vals = [p.length_mm, p.width_mm, p.height_mm].filter((v) => v != null && v !== '')
  return vals.length ? vals.join(' × ') : '-'
}
function materialLabel(id) {
  if (!id) return '未选择材料'
  const m = materials.value.find((x) => x.id === id)
  return m ? `${m.code} ${m.name}` : id
}
function materialCode(id) {
  if (!id) return '未选择材料'
  const m = materials.value.find((x) => x.id === id)
  return m ? m.code : id
}
function toleranceName(code) {
  return tolerances.value.find((t) => t.code === code)?.name || code || '-'
}
function toleranceFactor(code) {
  return tolerances.value.find((t) => t.code === code)?.factor ?? '-'
}
function appearanceName(code) {
  return appearances.value.find((a) => a.code === code)?.name || code || '-'
}
function appearanceFactor(code) {
  return appearances.value.find((a) => a.code === code)?.factor ?? '-'
}
function shortTolName(code) {
  return String(toleranceName(code)).split('（')[0]
}
function surfaceText(spec) {
  if (!spec || !spec.surface_treatment || spec.surface_treatment === 'NONE') return '不做表面处理'
  const preset = surfacePresets.value.find((s) => s.code === spec.surface_treatment)
  let t = preset?.name || spec.surface_treatment
  const extras = [spec.surface_color, spec.surface_gloss].filter(Boolean)
  if (extras.length) t += ' - ' + extras.join(' / ')
  return t
}
const volume3D = computed(() => stepSummary.value.volume_mm3 ?? null)
const area3D = computed(() => stepSummary.value.surface_area_mm2 ?? null)
const bbox3D = computed(() => stepSummary.value.bbox_mm || null)
const dims3DText = computed(() => {
  const b = bbox3D.value
  if (b && b.size_x != null) {
    return [b.size_x, b.size_y, b.size_z].filter((v) => v != null).join(' × ') + ' mm'
  }
  return dim(part.value) === '-' ? '-' : dim(part.value) + ' mm'
})
const holes3D = computed(() => {
  const holes = (stepResult.value?.features || []).filter((f) => f.feature_type === 'HOLE_CANDIDATE')
  if (!holes.length) return ''
  const total = holes.reduce((n, f) => n + (f.evidence?.face_count || 1), 0)
  return `${total} 处（${holes.map((f) => 'Ø' + f.value_num).join(' / ')}）`
})
const annotations2D = computed(() => {
  const arr = []
  for (const d of drawings2D.value) {
    const r = parseMap[d.id]
    if (r?.annotations?.length) arr.push(...r.annotations)
  }
  return arr
})
const error2D = computed(() => {
  const errs = drawings2D.value.map((d) => parseMap[d.id]?.error).filter(Boolean)
  return errs[0] || ''
})
const ANNO_NAMES = {
  MATERIAL: '材料', TOLERANCE: '公差', THREAD: '螺纹', ROUGHNESS: '粗糙度',
  DIMENSION: '尺寸', HEAT_TREATMENT: '热处理', SURFACE_TREATMENT: '表面处理',
  GEOMETRIC_TOLERANCE: '形位公差', TECHNICAL_REQUIREMENT: '技术要求', HOLE: '孔', TEXT: '文字',
}
function annotationsSummary(annos) {
  const counts = {}
  for (const a of annos || []) {
    const label = ANNO_NAMES[a.annotation_type] || a.annotation_type
    if (!counts[label]) counts[label] = new Set()
    const val = a.normalized_text || (a.normalized_value != null ? String(a.normalized_value) : '')
    if (val && counts[label].size < 3) counts[label].add(val)
  }
  return Object.entries(counts)
    .map(([k, set]) => `${k}(${[...set].join('/') || '已识别'})`)
    .join('、')
}
const annotations2DSummary = computed(() => annotationsSummary(annotations2D.value))
const annoTitle = computed(() =>
  annotations2D.value
    .map((a) => `${ANNO_NAMES[a.annotation_type] || a.annotation_type}: ${a.raw_text || a.normalized_text || ''}`)
    .join('\n')
)

// ---- 估价 ----
function buildEstimatePayload(src) {
  return {
    material_id: src.material_id || null,
    quantity: Number(src.quantity) || 1,
    weight_kg: src.weight_kg || null,
    volume_mm3: volume3D.value,
    surface_area_mm2: area3D.value,
    category: src.category || 'CNC',
    tolerance_grade: src.tolerance_grade || 'none',
    surface_treatment: src.surface_treatment || 'NONE',
    surface_color: src.surface_color || null,
    surface_gloss: src.surface_gloss || null,
    appearance: src.appearance || 'STANDARD',
    thread: !!src.thread,
    laser_mark: !!src.laser_mark,
    tax_basis: 'TAX_INCLUDED',
    ...blankPayload(src),
    process_plan: src.process_plan?.length
      ? src.process_plan.map((p) => ({
          process_name: p.process_name,
          hours: Number(p.hours) || 0,
        }))
      : null,
  }
}
let estSeq = 0
async function runEstimate() {
  if (!part.value) return
  const seq = ++estSeq
  estimating.value = true
  estimateError.value = ''
  try {
    const { data } = await api.post('/quotes/estimate', buildEstimatePayload(part.value))
    if (seq !== estSeq) return
    estimate.value = data
  } catch (e) {
    if (seq !== estSeq) return
    estimate.value = null
    estimateError.value = e.response?.data?.detail || e.message || '估价失败'
  } finally {
    if (seq === estSeq) estimating.value = false
  }
}

const rows = computed(() => (part.value ? [part.value] : []))

// ---- 加载 ----
async function loadBase() {
  try {
    const [mRes, oRes] = await Promise.all([
      api.get('/materials', { params: { include_inactive: true } }),
      api.get('/pricing/options'),
    ])
    materials.value = mRes.data || []
    options.value = oRes.data || options.value
  } catch (e) {
    ElMessage.error('加载材料/参数选项失败：' + (e.response?.data?.detail || e.message))
  }
}
async function refreshMaterials() {
  try {
    const { data } = await api.get('/materials', { params: { include_inactive: true } })
    materials.value = data || []
  } catch { /* 保留当前列表 */ }
}
async function loadParseResults() {
  const entries = await Promise.all(
    drawings.value.map(async (d) => {
      try {
        const { data } = await api.get(`/drawings/${d.id}/parse-result`)
        return [d.id, data]
      } catch {
        return [d.id, null]
      }
    })
  )
  for (const [id, data] of entries) parseMap[id] = data
}
// 2D 图纸解析完成后，自动把公差等级 / 外观要求 / 是否有螺纹同步到零件参数
let syncingParsedParams = false
async function syncParsedParams() {
  if (!part.value || syncingParsedParams) return
  const merged = {}
  for (const d of drawings.value) {
    const r = parseMap[d.id]
    const sg = r?.suggested
    if (!sg || typeof sg !== 'object') continue
    for (const k of ['tolerance_grade', 'appearance', 'thread']) {
      if (sg[k] != null) merged[k] = sg[k]
    }
  }
  const patch = {}
  if (merged.tolerance_grade && ['none', 'm', 'precision'].includes(merged.tolerance_grade) && part.value.tolerance_grade !== merged.tolerance_grade) {
    patch.tolerance_grade = merged.tolerance_grade
  }
  if (merged.appearance && part.value.appearance !== merged.appearance) {
    const ok = !appearances.value.length || appearances.value.some((a) => a.code === merged.appearance)
    if (ok) patch.appearance = merged.appearance
  }
  if (typeof merged.thread === 'boolean' && !!part.value.thread !== merged.thread) {
    patch.thread = merged.thread
  }
  if (!Object.keys(patch).length) return
  syncingParsedParams = true
  try {
    const { data } = await api.patch(`/parts/${route.params.id}`, patch)
    part.value = data
    aiRange.value = null
  } catch {
    /* 同步失败不阻塞页面 */
  } finally {
    syncingParsedParams = false
  }
}

function clearPoll() {
  if (pollTimer.value) {
    clearTimeout(pollTimer.value)
    pollTimer.value = null
  }
}
async function load() {
  loading.value = true
  try {
    const { data } = await api.get(`/parts/${route.params.id}`)
    part.value = data
    aiRange.value = null
    const res = await api.get('/drawings', { params: { part_id: route.params.id } })
    drawings.value = res.data || []
    clearPoll()
    const parsing = drawings.value.some((d) => d.parse_status === 'PENDING' || d.parse_status === 'RUNNING')
    if (parsing) pollTimer.value = setTimeout(load, 2500)
    await loadParseResults()
    await syncParsedParams()
    runEstimate()
  } finally {
    loading.value = false
  }
}

// ---- 基本信息编辑 ----
const editing = ref(false)
const saving = ref(false)
const form = reactive({
  part_no: '', name: '', category: 'CNC', material_id: '', drawing_no: '', revision: '',
  length_mm: null, width_mm: null, height_mm: null, weight_kg: null, description: '',
})
function fillForm(p) {
  form.part_no = p?.part_no || ''
  form.name = p?.name || ''
  form.category = p?.category || 'CNC'
  form.material_id = p?.material_id || ''
  form.drawing_no = p?.drawing_no || ''
  form.revision = p?.revision || ''
  form.length_mm = p?.length_mm != null ? Number(p.length_mm) : null
  form.width_mm = p?.width_mm != null ? Number(p.width_mm) : null
  form.height_mm = p?.height_mm != null ? Number(p.height_mm) : null
  form.weight_kg = p?.weight_kg != null ? Number(p.weight_kg) : null
  form.description = p?.description || ''
}
function startEdit() {
  if (!auth.isBuyer) { ElMessage.warning('无编辑权限'); return }
  fillForm(part.value)
  editing.value = true
}
function clearEditQuery() {
  if (route.query.edit) router.replace({ path: route.path })
}
function cancelEdit() {
  editing.value = false
  fillForm(part.value)
  clearEditQuery()
}
function numOrNull(v) {
  if (v === '' || v == null || Number.isNaN(Number(v))) return null
  return Number(v)
}
async function savePart() {
  if (!form.part_no.trim()) { ElMessage.warning('请填写零件编号'); return }
  if (!form.name.trim()) { ElMessage.warning('请填写零件名称'); return }
  saving.value = true
  try {
    const payload = {
      part_no: form.part_no.trim(),
      name: form.name.trim(),
      category: form.category,
      material_id: form.material_id || null,
      drawing_no: form.drawing_no?.trim() || null,
      revision: form.revision?.trim() || null,
      length_mm: numOrNull(form.length_mm),
      width_mm: numOrNull(form.width_mm),
      height_mm: numOrNull(form.height_mm),
      weight_kg: numOrNull(form.weight_kg),
      description: form.description?.trim() || null,
    }
    const { data } = await api.patch(`/parts/${route.params.id}`, payload)
    part.value = data
    editing.value = false
    clearEditQuery()
    ElMessage.success('基本信息已保存')
    runEstimate()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '保存失败')
  } finally {
    saving.value = false
  }
}

// ---- 数量 ----
async function onQtyChange(val) {
  if (!auth.isBuyer || !part.value) return
  const q = Math.max(1, parseInt(val, 10) || 1)
  if (Number(part.value.quantity) === q) return
  try {
    const { data } = await api.patch(`/parts/${route.params.id}`, { quantity: q })
    part.value = data
    aiRange.value = null
    runEstimate()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '数量保存失败')
    load()
  }
}
function changeQty(delta) {
  if (!auth.isBuyer) return
  const q = Math.max(1, (Number(part.value?.quantity) || 1) + delta)
  onQtyChange(q)
}

// ---- 上传图纸 ----
function pick3D() {
  if (input3d.value) { input3d.value.value = ''; input3d.value.click() }
}
function pick2D() {
  if (input2d.value) { input2d.value.value = ''; input2d.value.click() }
}
async function uploadFiles(files) {
  if (!files.length) return
  uploading.value = true
  let ok = 0
  let lastErr = ''
  for (const f of files) {
    const fd = new FormData()
    fd.append('file', f)
    try {
      await api.post(`/drawings/${route.params.id}`, fd, { timeout: 180000 })
      ok += 1
    } catch (e) {
      lastErr = e.response?.data?.detail || e.message || '上传失败'
    }
  }
  uploading.value = false
  if (ok) ElMessage.success(`已上传 ${ok} 个图纸文件，正在自动解析...`)
  if (lastErr) ElMessage.error(lastErr)
  await load()
}
function onInput3D(e) {
  const files = [...(e.target.files || [])]
  e.target.value = ''
  uploadFiles(files)
}
function onInput2D(e) {
  const files = [...(e.target.files || [])]
  e.target.value = ''
  uploadFiles(files)
}

// ---- 加工参数弹窗 ----
const paramVisible = ref(false)
const paramForm = reactive({
  material_id: '', material_code: '', material_name: '', quantity: 1,
  tolerance_grade: 'none', surface_treatment: 'NONE', surface_color: '', surface_gloss: '',
  appearance: 'STANDARD', thread: false, laser_mark: false, weight_kg: null,
  category: 'CNC', process_plan: [],
  blank_shape: '', blank_dims: {}, blank_spec_mm: null, blank_length_mm: null,
})
const activeGroup = ref('')
const previewEstimate = ref(null)
const previewLoading = ref(false)
const confirming = ref(false)
let previewTimer = null

const currentSurface = computed(() => surfacePresets.value.find((s) => s.code === paramForm.surface_treatment) || null)
const selectedMaterial = computed(() => materials.value.find((m) => m.id === paramForm.material_id) || null)
const blankFormDims = computed(() => shapeDims(paramForm.blank_shape))
const blankShapeSep = computed(() => shapeMeta(paramForm.blank_shape).sep || '，')
const blankTierMatch = computed(() =>
  findTier(selectedMaterial.value, paramForm.blank_shape, paramForm.blank_dims || {})
)
const blankMatchText = computed(() => {
  const m = selectedMaterial.value
  if (!m) return '请先选择材料'
  const shape = paramForm.blank_shape
  if (!shape) return m.price_per_kg != null ? `未指定规格：按基础价 ¥${fmtMoney(m.price_per_kg)}/kg` : '未指定规格：材料未维护基础价'
  const t = blankTierMatch.value
  if (t) {
    if (shape === 'LENGTH' && !(Number(paramForm.blank_length_mm) > 0)) {
      return `命中档位 ${tierLabel(t)}，请填写计费长度(mm)`
    }
    return `命中档位：${tierLabel(t)} · ${tierPriceText(t)}`
  }
  if (shape === 'LENGTH') return '未命中按长度档位（不回退元/kg，需先到「原材料费管理 → 规格档位」维护）'
  return m.price_per_kg != null ? `未命中档位：按基础价 ¥${fmtMoney(m.price_per_kg)}/kg` : '未命中档位：材料未维护基础价'
})
const blankMatchClass = computed(() => ({
  hit: !!blankTierMatch.value,
  miss: !!paramForm.blank_shape && !blankTierMatch.value,
}))
const materialRateText = computed(() => {
  const m = selectedMaterial.value
  if (!m) return '未选择材料'
  const t = blankTierMatch.value
  if (t) return `${tierPriceText(t)}（${shapeMeta(t.shape).label}档）`
  if (m.price_per_kg != null) return `¥${fmtMoney(m.price_per_kg)}/kg · 损耗 ${((m.scrap_rate || 0) * 100).toFixed(0)}%`
  return '未维护基础价'
})
function partDims() {
  const p = part.value || {}
  return { length_mm: p.length_mm, width_mm: p.width_mm, height_mm: p.height_mm }
}
function applyBlankRecommendation(force = true) {
  if (!force && paramForm.blank_shape) return
  const rec = recommendBlankSpec({
    category: paramForm.category || part.value?.category || 'CNC',
    dims: partDims(),
    annotations: annotations2D.value || [],
    volume_mm3: volume3D.value,
    material: selectedMaterial.value,
  })
  paramForm.blank_shape = rec.blank_shape || ''
  paramForm.blank_dims = rec.blank_shape ? blankDimsForShape(rec.blank_shape, rec.blank_dims) : {}
  paramForm.blank_spec_mm = rec.blank_spec_mm
  paramForm.blank_length_mm = rec.blank_length_mm
}
function onBlankShapeChange(v) {
  if (!v) {
    paramForm.blank_dims = {}
    paramForm.blank_spec_mm = null
    paramForm.blank_length_mm = null
    return
  }
  const rec = recommendBlankSpec({
    category: paramForm.category || part.value?.category || 'CNC',
    dims: partDims(),
    annotations: annotations2D.value || [],
    volume_mm3: volume3D.value,
    material: selectedMaterial.value,
    forceShape: v,
  })
  paramForm.blank_dims = blankDimsForShape(v, rec.blank_dims)
  paramForm.blank_spec_mm = rec.blank_spec_mm
  paramForm.blank_length_mm = rec.blank_length_mm
  if (v === 'LENGTH' && !(Number(paramForm.blank_length_mm) > 0)) {
    const d = partDims()
    const vals = [d.length_mm, d.width_mm, d.height_mm].map(Number).filter((x) => Number.isFinite(x) && x > 0)
    if (vals.length) paramForm.blank_length_mm = Math.max(...vals)
  }
}
const groupMaterials = computed(() =>
  activeMaterials.value.filter((m) => (m.material_group || '其他') === activeGroup.value)
)

function fillParamForm(p) {
  const m = materials.value.find((x) => x.id === p.material_id)
  Object.assign(paramForm, {
    material_id: p.material_id || '',
    material_code: m?.code || '',
    material_name: m?.name || '',
    quantity: Number(p.quantity) || 1,
    tolerance_grade: p.tolerance_grade || 'none',
    surface_treatment: p.surface_treatment || 'NONE',
    surface_color: p.surface_color || '',
    surface_gloss: p.surface_gloss || '',
    appearance: p.appearance || 'STANDARD',
    thread: !!p.thread,
    laser_mark: !!p.laser_mark,
    weight_kg: p.weight_kg != null ? Number(p.weight_kg) : null,
    category: p.category || 'CNC',
    blank_shape: p.blank_shape || '',
    blank_dims: p.blank_shape ? partBlankDims(p) : {},
    blank_spec_mm: p.blank_spec_mm != null ? Number(p.blank_spec_mm) : null,
    blank_length_mm: p.blank_length_mm != null ? Number(p.blank_length_mm) : null,
    process_plan: Array.isArray(p.process_plan)
      ? p.process_plan.map((x) => ({
          process_name: x.process_name,
          hours: Number(x.hours) || 0,
        }))
      : [],
  })
}
function openParams() {
  if (!part.value || !auth.isBuyer) return
  fillParamForm(part.value)
  const mat = materials.value.find((x) => x.id === part.value.material_id)
  activeGroup.value = mat?.material_group || materialGroups.value[0]?.name || ''
  if (paramForm.surface_treatment !== 'NONE') {
    const preset = surfacePresets.value.find((s) => s.code === paramForm.surface_treatment)
    if (preset) {
      if (preset.colors?.length && !preset.colors.includes(paramForm.surface_color)) {
        paramForm.surface_color = preset.default_color || preset.colors[0]
      }
      if (preset.glosses?.length && !preset.glosses.includes(paramForm.surface_gloss)) {
        paramForm.surface_gloss = preset.default_gloss || preset.glosses[0]
      }
    }
  }
  previewEstimate.value = estimate.value
  paramVisible.value = true
  if (!paramForm.blank_shape) applyBlankRecommendation(true)
  schedulePreview(60)
  refreshMaterials().then(() => {
    if (paramVisible.value) schedulePreview(80)
  })
}
function selectMaterial(m) {
  paramForm.material_id = m.id
  paramForm.material_code = m.code
  paramForm.material_name = m.name
  if (volume3D.value && m.density_kg_m3) {
    paramForm.weight_kg = +(volume3D.value * 1e-9 * m.density_kg_m3).toFixed(3)
  }
  if (!paramForm.blank_shape) applyBlankRecommendation(true)
}
function applySurfaceDefaults(preset) {
  if (!preset) return
  const colors = preset.colors || []
  const glosses = preset.glosses || []
  if (colors.length) {
    if (!colors.includes(paramForm.surface_color)) paramForm.surface_color = preset.default_color || colors[0]
  } else {
    paramForm.surface_color = ''
  }
  if (glosses.length) {
    if (!glosses.includes(paramForm.surface_gloss)) paramForm.surface_gloss = preset.default_gloss || glosses[0]
  } else {
    paramForm.surface_gloss = ''
  }
}
function onSurfaceProcessChange(code) {
  applySurfaceDefaults(surfacePresets.value.find((s) => s.code === code))
}
function setSurfaceMode(need) {
  if (need) {
    if (!paramForm.surface_treatment || paramForm.surface_treatment === 'NONE') {
      const first = surfacePresets.value[0]
      if (first) {
        paramForm.surface_treatment = first.code
        applySurfaceDefaults(first)
      }
    }
  } else {
    paramForm.surface_treatment = 'NONE'
    paramForm.surface_color = ''
    paramForm.surface_gloss = ''
  }
}
function stepParamQty(delta) {
  paramForm.quantity = Math.max(1, (Number(paramForm.quantity) || 1) + delta)
}
function schedulePreview(delay = 300) {
  clearTimeout(previewTimer)
  previewTimer = setTimeout(runPreview, delay)
}
async function runPreview() {
  if (!paramVisible.value) return null
  previewLoading.value = true
  try {
    const { data } = await api.post('/quotes/estimate', buildEstimatePayload(paramForm))
    previewEstimate.value = data
    return data
  } catch (e) {
    previewEstimate.value = null
    return null
  } finally {
    previewLoading.value = false
  }
}
watch(
  paramForm,
  () => { if (paramVisible.value) schedulePreview(300) },
  { deep: true }
)
function onParamClosed() {
  clearTimeout(previewTimer)
  paramVisible.value = false
}
async function confirmParams() {
  if (!paramForm.material_id) { ElMessage.warning('请选择材料'); return }
  confirming.value = true
  try {
    const payload = {
      material_id: paramForm.material_id,
      quantity: Number(paramForm.quantity) || 1,
      tolerance_grade: paramForm.tolerance_grade,
      surface_treatment: paramForm.surface_treatment,
      surface_color: paramForm.surface_treatment === 'NONE' ? null : (paramForm.surface_color || null),
      surface_gloss: paramForm.surface_treatment === 'NONE' ? null : (paramForm.surface_gloss || null),
      appearance: paramForm.appearance,
      thread: !!paramForm.thread,
      laser_mark: !!paramForm.laser_mark,
      weight_kg: paramForm.weight_kg != null && paramForm.weight_kg !== '' ? Number(paramForm.weight_kg) : null,
      ...blankPayload(paramForm),
      process_plan: (paramForm.process_plan || []).map((p) => ({
        process_name: p.process_name,
        hours: Number(p.hours) || 0,
      })),
    }
    const { data } = await api.patch(`/parts/${route.params.id}`, payload)
    part.value = data
    aiRange.value = null
    paramVisible.value = false
    ElMessage.success('加工参数已保存，已重新估价')
    runEstimate()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '保存失败')
  } finally {
    confirming.value = false
  }
}

// ---- 价格明细 ----
const detailVisible = ref(false)
const detailEstimate = ref(null)
const COST_NAMES = {
  MATERIAL: '材料成本', PROCESSING: '加工成本', SURFACE_TREATMENT: '表面处理', LASER_MARK: '激光打码',
  HEAT_TREATMENT: '热处理', OUTSOURCE: '外协', INSPECTION: '检验',
  OVERHEAD: '管理费用', PROFIT: '利润', TAX: '税额',
}
function costTypeName(t) { return COST_NAMES[t] || t }
function showDetail(est) {
  if (!est) return
  detailEstimate.value = est
  detailVisible.value = true
}

// ---- 解析结果 ----
const resultVisible = ref(false)
const resultLoading = ref(false)
const result = ref(null)
const resultDrawing = ref(null)
const summary = computed(() => (result.value?.summary || {}))
const bboxText = computed(() => {
  const b = summary.value.bbox_mm
  if (b) {
    const z = b.size_z != null ? ` × ${b.size_z}` : ''
    return `${b.size_x} × ${b.size_y}${z}`
  }
  const p = summary.value.pages?.[0]
  if (p) return `幅面 ${p.width_mm} × ${p.height_mm}`
  return '-'
})
const annoNames = { DIMENSION: '尺寸', TOLERANCE: '公差', MATERIAL: '材料', ROUGHNESS: '粗糙度', THREAD: '螺纹', TEXT: '文字' }
function annoName(t) { return annoNames[t] || t }
function annoTag(t) {
  return { DIMENSION: 'primary', TOLERANCE: 'warning', MATERIAL: 'success', ROUGHNESS: 'info', THREAD: 'danger' }[t] || 'info'
}
function evidenceText(row) {
  const e = row.evidence || {}
  if (row.feature_type === 'HOLE_CANDIDATE' || row.feature_type === 'SHAFT_CANDIDATE') {
    return `面数 ${e.face_count}；总面积 ${e.total_area_mm2} mm²；轴向 ${JSON.stringify(e.axis_directions || [])}`
  }
  if (row.feature_type === 'PLANE_FACE') return `平面面数 ${e.face_count}`
  return JSON.stringify(e)
}
async function openResult(row) {
  if (!row) return
  resultDrawing.value = row
  resultVisible.value = true
  resultLoading.value = true
  result.value = null
  try {
    const { data } = await api.get(`/drawings/${row.id}/parse-result`)
    result.value = data
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '获取解析结果失败')
  } finally {
    resultLoading.value = false
  }
}
async function reparse(row) {
  try {
    const { data } = await api.post(`/drawings/${row.id}/parse`)
    resultDrawing.value = row
    result.value = data
    resultVisible.value = true
    ElMessage[data.parse_status === 'SUCCEEDED' ? 'success' : 'warning'](
      data.parse_status === 'SUCCEEDED' ? '解析成功' : (data.error || '解析未成功')
    )
    load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '解析失败')
  }
}

// ---- 删除零件 ----
async function deletePart() {
  try {
    await ElMessageBox.confirm(
      `删除零件「${part.value.part_no} - ${part.value.name}」？将同时删除其图纸、解析结果与关联报价，且不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' }
    )
  } catch {
    return
  }
  try {
    await api.delete(`/parts/${route.params.id}`)
    ElMessage.success('零件已删除')
    router.push('/parts')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

// ---- AI 估价区间（把 3D/2D 解析参数 JSON 发给大模型，返回整数区间） ----
const aiRange = ref(null)
const aiRangeLoading = ref(false)
function aiRangeTitle(r) {
  if (!r) return ''
  const bits = []
  if (r.reason) bits.push(r.reason)
  for (const x of r.risks || []) bits.push('风险：' + x)
  return bits.join('\n')
}
function buildAiRangePayload() {
  const p = part.value || {}
  const mat = materials.value.find((m) => m.id === p.material_id)
  const annos = []
  const feats = []
  const suggestions = {}
  for (const d of drawings.value) {
    const r = parseMap[d.id]
    if (r?.annotations?.length) annos.push(...r.annotations)
    if (r?.features?.length) feats.push(...r.features)
    if (r?.suggested && typeof r.suggested === 'object') Object.assign(suggestions, r.suggested)
  }
  const parsed = {
    files: drawings.value.map((d) => {
      const r = parseMap[d.id] || {}
      return {
        name: d.file_name || '',
        source_type: d.source_type,
        parse_status: d.parse_status,
        parse_ok: d.parse_status === 'SUCCEEDED',
        summary: r.summary || null,
        error: r.error || '',
      }
    }),
    dims: {
      length_mm: p.length_mm ?? null,
      width_mm: p.width_mm ?? null,
      height_mm: p.height_mm ?? null,
      bbox_3d: bbox3D.value,
    },
    volume_mm3: volume3D.value,
    surface_area_mm2: area3D.value,
    annotations: annos.slice(0, 160).map((a) => ({
      annotation_type: a.annotation_type,
      raw_text: a.raw_text,
      normalized_value: a.normalized_value,
      normalized_text: a.normalized_text,
      unit: a.unit,
    })),
    features: feats.slice(0, 120).map((f) => ({
      feature_type: f.feature_type,
      feature_name: f.feature_name,
      value_num: f.value_num,
      unit: f.unit,
    })),
    parsed_suggested: suggestions,
  }
  const spec = {
    material_code: mat?.code || null,
    material_name: mat?.name || null,
    surface_treatment: p.surface_treatment || 'NONE',
    surface_color: p.surface_color || null,
    surface_gloss: p.surface_gloss || null,
    tolerance_grade: p.tolerance_grade || null,
    appearance: p.appearance || null,
    thread: !!p.thread,
    laser_mark: !!p.laser_mark,
    category: p.category || 'CNC',
    quantity: Number(p.quantity) || 1,
    weight_kg: p.weight_kg ?? null,
    remarks: p.description || null,
  }
  const est = estimate.value
  const estimateBrief = est
    ? {
        quantity: Number(p.quantity) || 1,
        unit_price: est.unit_price,
        total_price: est.total_price,
        unit_price_low: est.unit_price_low,
        unit_price_high: est.unit_price_high,
        breakdown: (est.breakdown || []).slice(0, 12),
      }
    : null
  return { parsed, spec, estimate: estimateBrief }
}
async function runAiRange() {
  if (aiRangeLoading.value) return
  aiRangeLoading.value = true
  try {
    const { data } = await api.post('/ai/price-range', buildAiRangePayload(), { timeout: 180000 })
    aiRange.value = data
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || 'AI 估价失败')
  } finally {
    aiRangeLoading.value = false
  }
}

onMounted(async () => {
  await Promise.all([loadBase(), load()])
  if (route.query.edit === '1' && auth.isBuyer && part.value) startEdit()
})
onBeforeUnmount(() => {
  clearPoll()
  clearTimeout(previewTimer)
})
</script>

<style scoped>
.part-detail {
  max-width: 1440px;
  margin: 0 auto;
}
.ph-title {
  font-size: 17px;
  font-weight: 600;
  color: #1f2d3d;
}
.basic-card {
  margin-bottom: 16px;
  border-radius: 8px;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.card-title {
  font-weight: 600;
  color: #1f2d3d;
  display: inline-flex;
  align-items: center;
}
.bar {
  display: inline-block;
  width: 3px;
  height: 14px;
  background: #1769ff;
  margin-right: 8px;
  border-radius: 2px;
}
.edit-form :deep(.el-form-item) {
  margin-bottom: 14px;
}
.edit-form :deep(.el-input-number .el-input__inner) {
  text-align: left;
}

/* 文件列表 */
.card {
  background: #fff;
  border-radius: 8px;
  padding: 18px 20px 14px;
  box-shadow: 0 1px 4px rgba(21, 50, 91, 0.06);
}
.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
}
.card-title-bar {
  font-size: 15px;
  font-weight: 600;
  color: #1f2d3d;
  display: inline-flex;
  align-items: center;
}
.card-title-bar .bar {
  margin-right: 8px;
}
.list-actions {
  display: flex;
  gap: 8px;
}
.list-subbar {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 10px 2px 14px;
  font-size: 13px;
  color: #606266;
  flex-wrap: wrap;
}
.list-subbar b {
  color: #303133;
}
.sel-info b {
  color: #1769ff;
}
.sum-info .price {
  color: #ff5722;
  font-size: 16px;
}
.flex-1 {
  flex: 1;
}
.list-parsing {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #1769ff;
  font-size: 12px;
}
.spin {
  animation: rot 1s linear infinite;
}
@keyframes rot {
  to {
    transform: rotate(360deg);
  }
}
.file-table :deep(th.el-table__cell) {
  background: #f5f7fa;
  color: #303133;
  font-weight: 600;
}
.file-table :deep(.el-table__cell) {
  padding: 8px 0;
  vertical-align: top;
}
.file-table :deep(.cell) {
  padding: 0 8px;
}
.drawing-cell {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}
.thumb {
  position: relative;
  width: 74px;
  height: 70px;
  border-radius: 5px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 30px;
  flex-shrink: 0;
  overflow: hidden;
}
.thumb-3d {
  background: linear-gradient(135deg, #eef4fb 0%, #dbe7f7 100%);
  color: #6b8cbf;
}
.thumb-2d {
  background: linear-gradient(135deg, #f0f7f1 0%, #dcefdf 100%);
  color: #6aa377;
}
.thumb-badge {
  position: absolute;
  left: 0;
  bottom: 0;
  font-size: 11px;
  line-height: 18px;
  padding: 0 7px;
  color: #fff;
  border-radius: 0 4px 0 4px;
  font-weight: 600;
}
.badge-3d {
  background: #1769ff;
}
.badge-2d {
  background: #13a34f;
}
.file-meta {
  min-width: 0;
}
.file-name {
  font-weight: 600;
  color: #1f2d3d;
  font-size: 12px;
  line-height: 1.4;
  word-break: break-all;
}
.file-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 5px;
}
.dwg-tag {
  cursor: pointer;
}
.file-no {
  margin-top: 5px;
  font-size: 12px;
  color: #909399;
}
.file-links {
  margin-top: 2px;
  display: flex;
  gap: 4px;
}
.model-info,
.param-box {
  font-size: 12px;
  line-height: 1.75;
  color: #303133;
}
.model-info .k,
.param-line .k {
  color: #909399;
}
.muted {
  color: #909399;
  font-size: 12px;
}
.anno-line {
  color: #6b7a90;
  line-height: 1.65;
  word-break: break-all;
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.parse-err {
  color: #e6a23c;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 240px;
}
.param-box {
  position: relative;
  padding: 4px 8px;
  border: 1px solid #e4e9f2;
  border-radius: 6px;
  background: #fafcff;
}
.param-edit {
  text-align: right;
  line-height: 1.4;
  margin-bottom: 2px;
}
.param-val {
  font-weight: 600;
  color: #1769ff;
}
.missing {
  color: #e6a23c;
}
.qty-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
}
.qty-cell :deep(.el-input__inner) {
  text-align: center;
}
.unit-price {
  font-size: 15px;
  font-weight: 700;
  color: #ff5722;
}
.total-price {
  font-size: 15px;
  font-weight: 700;
  color: #ff5722;
}
.list-foot-tip {
  margin-top: 12px;
  font-size: 12px;
  color: #909399;
}

/* 参数弹窗 */
.param-body {
  display: flex;
  gap: 20px;
  align-items: flex-start;
}
.param-left {
  flex: 1;
  min-width: 0;
}
.param-right {
  width: 240px;
  flex-shrink: 0;
  border-left: 1px solid #f0f2f5;
  padding-left: 20px;
  position: sticky;
  top: 0;
  align-self: flex-start;
}
.pd-block {
  margin-bottom: 14px;
}
.pd-block.pd-inline {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.pd-label {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
  flex-shrink: 0;
}
.pd-inline .pd-label {
  margin-bottom: 0;
}
.req {
  color: #f56c6c;
  margin-right: 2px;
}
.blue {
  color: #1769ff;
}
.pd-hint {
  font-size: 12px;
  color: #909399;
}
.mat-selector {
  display: flex;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  overflow: hidden;
  background: #fafbfc;
}
.mat-groups {
  width: 120px;
  background: #f4f6f9;
  flex-shrink: 0;
  padding: 8px 0;
}
.mat-group {
  padding: 10px 16px;
  font-size: 13px;
  color: #606266;
  cursor: pointer;
  border-left: 3px solid transparent;
  transition: all 0.15s;
}
.mat-group:hover {
  color: #1769ff;
}
.mat-group.active {
  background: #fff;
  color: #1769ff;
  font-weight: 700;
  border-left-color: #1769ff;
}
.mat-grades {
  flex: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 14px;
  align-content: flex-start;
  min-height: 96px;
}
.grade-btn {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  min-width: 172px;
  padding: 8px 12px;
  background: #fff;
  border: 1px solid #dcdfe6;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s;
  text-align: left;
}
.grade-btn:hover {
  border-color: #1769ff;
}
.grade-btn.active {
  border-color: #1769ff;
  background: #f2f7ff;
  box-shadow: 0 0 0 1px #1769ff inset;
}
.grade-code {
  font-size: 13px;
  font-weight: 700;
  color: #1f2d3d;
}
.grade-btn.active .grade-code {
  color: #1769ff;
}
.grade-name {
  font-size: 11px;
  color: #606266;
}
.grade-density {
  font-size: 11px;
  color: #a0a8b4;
}
.surface-cards {
  display: flex;
  gap: 12px;
}
.surface-card {
  flex: 1;
  border: 1px solid #dcdfe6;
  border-radius: 6px;
  padding: 12px 16px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 4px;
  transition: all 0.15s;
}
.surface-card b {
  font-size: 13px;
  color: #303133;
}
.surface-card span {
  font-size: 12px;
  color: #909399;
}
.surface-card.active {
  border-color: #1769ff;
  background: #f2f7ff;
  box-shadow: 0 0 0 1px #1769ff inset;
}
.surface-card.active b {
  color: #1769ff;
}
.surface-detail {
  margin-top: 10px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  background: #fafbfc;
  padding: 12px 14px;
}
.sd-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.sd-label {
  font-size: 12px;
  color: #606266;
  margin-left: 4px;
}
.param-enum {
  margin-top: 2px;
}
.pe-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 12px;
  min-height: 32px;
}
.pe-title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  min-width: 88px;
  flex-shrink: 0;
}
.pe-radios {
  flex: 1;
  min-width: 0;
}
.pe-radios .el-radio {
  margin-right: 20px;
  height: 32px;
}
.pe-sub {
  color: #909399;
  font-size: 12px;
  margin-left: 4px;
}
.pe-hint {
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
  margin: 2px 0 10px;
}
.sd-note {
  margin-top: 8px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
}
.qty-big {
  display: flex;
  align-items: center;
  gap: 4px;
}
.tol-opt {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}
.tol-factor {
  color: #e6a23c;
  font-size: 12px;
  white-space: nowrap;
}
.pv-thumb {
  height: 118px;
  border-radius: 6px;
  background: #f4f7fb;
  display: flex;
  align-items: center;
  justify-content: center;
}
.pv-thumb .thumb {
  width: 120px;
  height: 100px;
  font-size: 42px;
}
.pv-name {
  margin-top: 10px;
  font-size: 13px;
  font-weight: 600;
  color: #1f2d3d;
  text-align: center;
  word-break: break-all;
}
.pv-dim {
  margin-top: 4px;
  text-align: center;
  font-size: 12px;
  color: #909399;
}
.pv-files {
  margin-top: 8px;
  display: flex;
  justify-content: center;
  gap: 4px;
}
.pv-divider {
  height: 1px;
  background: #f0f2f5;
  margin: 12px 0;
}
.pv-row {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: #606266;
  margin-bottom: 8px;
  gap: 8px;
}
.pv-row b {
  color: #1f2d3d;
}
.pv-row .price,
.pv-total .price {
  color: #ff5722;
}
.pv-total {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin: 12px 0 14px;
  font-size: 14px;
  color: #303133;
  font-weight: 600;
}
.pv-total .price {
  font-size: 22px;
  font-weight: 700;
}
.confirm-btn {
  width: 100%;
  background: #1769ff;
  border-color: #1769ff;
  font-size: 15px;
  font-weight: 600;
}
.pv-note {
  margin-top: 10px;
  text-align: center;
  font-size: 12px;
  color: #a0a8b4;
  line-height: 1.6;
}
/* 价格明细 */
.breakdown-total {
  margin-top: 12px;
  text-align: right;
  font-size: 14px;
  color: #303133;
}
.breakdown-total b.price {
  color: #ff5722;
  font-size: 16px;
}
.notes {
  margin: 10px 0 0;
  padding-left: 18px;
  font-size: 12px;
  color: #909399;
  line-height: 1.75;
}
/* 解析弹窗 */
.section-title {
  font-weight: 600;
  margin: 8px 0;
  color: #303133;
}
.range-price {
  font-size: 12px;
  font-weight: 600;
  color: #e6a23c;
  white-space: nowrap;
}
</style>

<style>
.el-dialog.param-dialog {
  padding-bottom: 0;
}
.el-dialog.param-dialog .el-dialog__body {
  max-height: 78vh;
  overflow-y: auto;
  padding-top: 12px;
  padding-bottom: 12px;
}

/* ---- 加工工序（人工多选） ---- */
.proc-block {
  padding: 12px 14px 14px;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  background: linear-gradient(180deg, #fbfdff 0%, #f5f9ff 100%);
  box-shadow: 0 1px 2px rgba(31, 45, 61, 0.04);
}
.proc-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.proc-head-left {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
  flex-wrap: wrap;
}
.proc-title {
  position: relative;
  padding-left: 10px;
  font-size: 13px;
  font-weight: 600;
  color: #303133;
}
.proc-title::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  width: 3px;
  height: 14px;
  margin-top: -7px;
  border-radius: 2px;
  background: #1769ff;
}
.proc-sub {
  font-size: 12px;
  color: #909399;
}
.proc-add-btn :deep(.el-icon) {
  margin-right: 4px;
}
.proc-list {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.proc-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 10px;
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.proc-row:hover {
  border-color: #b3d0ff;
  box-shadow: 0 2px 8px rgba(23, 105, 255, 0.08);
}
.proc-idx {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #eaf2ff;
  color: #1769ff;
  font-size: 12px;
  font-weight: 600;
}
.proc-select {
  width: 188px;
  flex: none;
}
.proc-field {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.proc-field-label {
  font-size: 12px;
  color: #606266;
  white-space: nowrap;
}
.proc-num {
  width: 96px;
}
.proc-unit {
  font-size: 12px;
  color: #909399;
}
.proc-rate {
  flex: none;
  padding: 2px 8px;
  border-radius: 10px;
  background: #f0f6ff;
  color: #1769ff;
  font-size: 12px;
  white-space: nowrap;
}
.proc-del {
  margin-left: auto;
  flex: none;
}

/* ---- 毛坯规格 / 规格档位（材料下） ---- */
.blank-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
  margin-top: 10px;
  padding: 9px 12px;
  border-radius: 6px;
  background: #f7f9fc;
  border: 1px dashed #d9e2f0;
}
.blank-sep {
  color: #909399;
  font-size: 12px;
}
.blank-label {
  font-size: 12px;
  color: #606266;
  white-space: nowrap;
}
.blank-unit {
  font-size: 12px;
  color: #909399;
}
.blank-match {
  font-size: 12px;
  color: #909399;
  margin-left: 4px;
}
.blank-match.hit {
  color: #13a34f;
  font-weight: 600;
}
.blank-match.miss {
  color: #e6a23c;
}
</style>
