<template>
  <div class="part-new">
    <!-- 隐藏文件选择器（上传页 / 列表页都可用） -->
    <input ref="input3d" type="file" multiple accept=".step,.stp" style="display: none" @change="onInput3D" />
    <input ref="input2d" type="file" multiple accept=".dwg,.dxf,.pdf" style="display: none" @change="onInput2D" />

    <!-- 顶部导航 -->
    <div class="page-head">
      <el-button link @click="goBack" class="back-btn">
        <el-icon><ArrowLeft /></el-icon> 返回零件档案
      </el-button>
      <div class="page-title">新增零件</div>
      <div class="flow-steps">
        <span class="flow-step" :class="{ active: phase === 'upload', done: phase === 'list' }">
          <i>1</i> 上传图纸
        </span>
        <span class="flow-sep">›</span>
        <span class="flow-step" :class="{ active: phase === 'list' }">
          <i>2</i> 识别参数与预估价格
        </span>
      </div>
    </div>

    <!-- ============ 第一步：上传图纸（3D / 2D 两个独立入口） ============ -->
    <div v-if="phase === 'upload'" class="card upload-card">
      <div class="card-title-bar"><span class="bar"></span>上传图纸</div>

      <div class="upload-grid">
        <!-- 3D 模型 -->
        <div
          class="upload-zone zone-3d"
          :class="{ dragging: dragging3d }"
          @dragover.prevent="dragging3d = true"
          @dragleave.prevent="dragging3d = false"
          @drop.prevent="onDrop($event, '3D')"
        >
          <div class="zone-head" @click="pick3D">
            <div class="zone-icon"><el-icon><Box /></el-icon></div>
            <div class="zone-title-wrap">
              <div class="zone-title">3D 模型 <span class="zone-fmt">step / stp</span></div>
              <div class="zone-desc">自动识别：毛坯尺寸（包围盒）、体积、表面积、孔数/孔径</div>
            </div>
          </div>
          <div class="zone-drop" @click="pick3D">
            <el-icon class="zone-cloud"><UploadFilled /></el-icon>
            <el-button type="primary" class="pick-btn" @click.stop="pick3D">上传 3D 模型</el-button>
            <p class="zone-drop-hint">拖拽或点击上传 .step / .stp 文件</p>
          </div>
          <div v-if="queue3d.length || files3d.length" class="zone-files">
            <div v-for="q in queue3d" :key="q.key" class="zone-file-row">
              <el-icon class="spin"><Loading /></el-icon>
              <span class="zf-name">{{ q.name }}</span>
              <span class="zf-state">正在识别 3D 参数...</span>
            </div>
            <div v-for="f in files3d" :key="f.uid" class="zone-file-row">
              <el-icon v-if="f.parseOk" color="#67c23a"><CircleCheck /></el-icon>
              <el-icon v-else color="#f56c6c"><CircleClose /></el-icon>
              <span class="zf-name" :title="f.file.name">{{ f.file.name }}</span>
              <span class="zf-state" :class="{ 'zf-err': !f.parseOk }" :title="f.error || f.summaryText">{{ f.summaryText }}</span>
            </div>
          </div>
        </div>

        <!-- 2D 图纸 -->
        <div
          class="upload-zone zone-2d"
          :class="{ dragging: dragging2d }"
          @dragover.prevent="dragging2d = true"
          @dragleave.prevent="dragging2d = false"
          @drop.prevent="onDrop($event, '2D')"
        >
          <div class="zone-head" @click="pick2D">
            <div class="zone-icon"><el-icon><Document /></el-icon></div>
            <div class="zone-title-wrap">
              <div class="zone-title">2D 图纸 <span class="zone-fmt">dwg / dxf / pdf</span></div>
              <div class="zone-desc">自动识别：材料、螺纹、尺寸/形位公差、粗糙度、热处理、表面处理、技术要求</div>
            </div>
          </div>
          <div class="zone-drop" @click="pick2D">
            <el-icon class="zone-cloud"><UploadFilled /></el-icon>
            <el-button type="primary" class="pick-btn" @click.stop="pick2D">上传 2D 图纸</el-button>
            <p class="zone-drop-hint">拖拽或点击上传 .dwg / .dxf / .pdf 文件</p>
          </div>
          <div v-if="queue2d.length || files2d.length" class="zone-files">
            <div v-for="q in queue2d" :key="q.key" class="zone-file-row">
              <el-icon class="spin"><Loading /></el-icon>
              <span class="zf-name">{{ q.name }}</span>
              <span class="zf-state">正在识别 2D 标注...</span>
            </div>
            <div v-for="f in files2d" :key="f.uid" class="zone-file-row">
              <el-icon v-if="f.parseOk" color="#67c23a"><CircleCheck /></el-icon>
              <el-icon v-else color="#f56c6c"><CircleClose /></el-icon>
              <span class="zf-name" :title="f.file.name">{{ f.file.name }}</span>
              <span class="zf-state" :class="{ 'zf-err': !f.parseOk }" :title="f.error || f.summaryText">{{ f.summaryText }}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="upload-foot">
        <div class="upload-tip">
          <el-icon color="#409eff"><InfoFilled /></el-icon>
          <span>
            3D 只取几何信息（尺寸/体积/表面积/孔位），2D 只取图纸标注（材料/螺纹/公差/粗糙度/热处理/表面处理/技术要求）；
            建议同名 3D 与 2D 自动合并为同一款零件；单次最多 20 个文件，单个 &lt; 100MB；DWG 完整解析需配置 ODA。
          </span>
        </div>
        <div class="upload-next">
          <span v-if="items.length" class="next-info">已识别 <b>{{ items.length }}</b> 款零件</span>
          <el-button
            type="primary"
            size="large"
            class="next-btn"
            :disabled="!items.length || parsingQueue.length > 0"
            @click="goList"
          >
            下一步：识别参数与预估价格
          </el-button>
        </div>
      </div>
    </div>

    <!-- ============ 第二步：文件列表 + 参数 + 预估价 ============ -->
    <div v-else class="card list-card">
      <div class="list-head">
        <div class="card-title-bar"><span class="bar"></span>文件列表</div>
        <div class="list-actions">
          <el-button @click="pick3D"><el-icon><Upload /></el-icon> 上传 3D</el-button>
          <el-button @click="pick2D"><el-icon><Upload /></el-icon> 上传 2D</el-button>
          <el-button @click="phase = 'upload'">返回上传页</el-button>
          <el-button type="danger" plain :disabled="!selectedItems.length" @click="removeSelected">批量删除</el-button>
        </div>
      </div>

      <div class="list-subbar">
        <el-checkbox v-model="allChecked" :indeterminate="someIndeterminate">全选</el-checkbox>
        <span class="sel-info">已选 <b>{{ selectedItems.length }}</b> 款零件</span>
        <span class="sum-info">合计数量 <b>{{ totalQty }}</b> 件 · 预估总价 <b class="price">¥{{ fmtMoney(totalAmount) }}</b></span>
        <span v-if="parsingQueue.length" class="list-parsing">
          <el-icon class="spin"><Loading /></el-icon> 正在解析 {{ parsingQueue.length }} 个文件...
        </span>
        <i class="flex-1"></i>
        <el-button type="primary" size="large" :loading="submitting" @click="submitAll">
          保存零件
        </el-button>
      </div>

      <el-table :data="items" border stripe class="file-table" row-key="key">
        <el-table-column width="42" align="center">
          <template #header>
            <el-checkbox v-model="allChecked" :indeterminate="someIndeterminate" />
          </template>
          <template #default="{ row }">
            <el-checkbox v-model="row.selected" />
          </template>
        </el-table-column>

        <el-table-column label="序号" width="46" align="center">
          <template #default="{ $index }">{{ $index + 1 }}</template>
        </el-table-column>

        <el-table-column label="图纸" min-width="164">
          <template #default="{ row }">
            <div class="drawing-cell">
              <div class="thumb" :class="row.is3D ? 'thumb-3d' : 'thumb-2d'">
                <el-icon><Box v-if="row.is3D" /><Document v-else /></el-icon>
                <span class="thumb-badge" :class="row.is3D ? 'badge-3d' : 'badge-2d'">{{ row.is3D ? '3D' : '2D' }}</span>
              </div>
              <div class="file-meta">
                <div class="file-name" :title="row.files.map((f) => f.file.name).join('\n')">{{ row.name }}</div>
                <div class="file-tags">
                  <el-tag v-for="f in row.files" :key="f.uid" size="small" :type="f.parseOk ? 'success' : 'info'" effect="plain">
                    {{ f.sourceType }}
                  </el-tag>
                  <el-tag v-if="row.hasParseError" size="small" type="warning" effect="plain">部分待补参数</el-tag>
                </div>
                <div class="file-no">编号：{{ row.partNo }}</div>
              </div>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="3D 模型信息" min-width="136">
          <template #default="{ row }">
            <div class="model-info">
              <template v-if="hasKind(row, '3D')">
                <div><span class="k">毛坯尺寸：</span>{{ dimsText(row) }}</div>
                <div v-if="row.volume_mm3"><span class="k">体积：</span>{{ fmtNum(row.volume_mm3) }} mm³</div>
                <div v-if="row.surface_area_mm2"><span class="k">表面积：</span>{{ fmtNum(row.surface_area_mm2) }} mm²</div>
                <div v-if="row.spec.weight_kg"><span class="k">净重：</span>{{ row.spec.weight_kg }} kg</div>
                <div v-if="holesText(row)"><span class="k">孔位：</span>{{ holesText(row) }}</div>
              </template>
              <div v-else class="upload-empty">
                <span class="muted">{{ row.uploading3D ? '3D 模型解析中...' : '未上传 3D 模型' }}</span>
                <el-button
                  v-if="!row.uploading3D"
                  link
                  type="primary"
                  size="small"
                  @click="pickForRow(row, '3D')"
                >
                  <el-icon><Upload /></el-icon> 上传 3D 模型
                </el-button>
              </div>
              <div v-if="hasKind(row, '3D')" class="upload-replace">
                <el-button link type="primary" size="small" :loading="row.uploading3D" @click="pickForRow(row, '3D')">
                  重新上传
                </el-button>
              </div>
              <div v-if="kindError(row, '3D')" class="parse-err" :title="kindError(row, '3D')">
                解析提示：{{ kindError(row, '3D') }}
              </div>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="2D 图纸信息" min-width="136">
          <template #default="{ row }">
            <div class="model-info">
              <template v-if="hasKind(row, '2D')">
                <div v-if="row.annotations.length" class="anno-line" :title="annoTitle(row)">
                  识别标注：{{ annoSummary(row) }}
                </div>
                <div v-else-if="!kindError(row, '2D')" class="muted">未识别到文字标注</div>
              </template>
              <div v-else class="upload-empty">
                <span class="muted">{{ row.uploading2D ? '2D 图纸解析中...' : '未上传 2D 图纸' }}</span>
                <el-button
                  v-if="!row.uploading2D"
                  link
                  type="primary"
                  size="small"
                  @click="pickForRow(row, '2D')"
                >
                  <el-icon><Upload /></el-icon> 上传 2D 图纸
                </el-button>
              </div>
              <div v-if="hasKind(row, '2D')" class="upload-replace">
                <el-button link type="primary" size="small" :loading="row.uploading2D" @click="pickForRow(row, '2D')">
                  重新上传
                </el-button>
              </div>
              <div v-if="kindError(row, '2D')" class="parse-err" :title="kindError(row, '2D')">
                解析提示：{{ kindError(row, '2D') }}
              </div>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="参数信息" min-width="196">
          <template #default="{ row }">
            <div class="param-box">
              <div class="param-edit">
                <el-button link type="primary" size="small" @click="openParams(row)">修改参数</el-button>
              </div>
              <div class="param-line">
                <span class="k">材料：</span>
                <span :class="row.spec.material_code ? 'param-val' : 'missing'">
                  {{ row.spec.material_code || '未选择' }}
                </span>
              </div>
              <div class="param-line"><span class="k">毛坯规格：</span>{{ blankSpecText(row.spec) }}</div>
              <div class="param-line"><span class="k">表面处理：</span>{{ surfaceText(row.spec) }}</div>
              <div class="param-line"><span class="k">公差等级：</span>{{ toleranceName(row.spec.tolerance_grade) }}</div>
              <div class="param-line"><span class="k">外观要求：</span>{{ appearanceName(row.spec.appearance) }}</div>
              <div class="param-line"><span class="k">螺纹：</span>{{ row.spec.thread ? '有螺纹' : '无' }}</div>
              <div class="param-line"><span class="k">激光打码：</span>{{ row.spec.laser_mark ? '是' : '否' }}</div>
              <div class="param-line"><span class="k">加工工序：</span>{{ processPlanText(row.spec) }}</div>
              <div v-if="row.spec.remarks" class="param-line"><span class="k">备注：</span>{{ row.spec.remarks }}</div>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="数量(件)" width="134" align="center">
          <template #default="{ row }">
            <div class="qty-cell">
              <el-button class="qty-btn" circle size="small" :disabled="row.spec.quantity <= 1" @click="changeQty(row, -1)">−</el-button>
              <el-input-number
                v-model="row.spec.quantity"
                class="qty-input"
                :min="1"
                :max="999999"
                :controls="false"
                size="small"
                @change="onQtyChange(row)"
              />
              <el-button class="qty-btn" circle size="small" @click="changeQty(row, 1)">+</el-button>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="单价" width="96" align="right">
          <template #default="{ row }">
            <div v-if="row.estimating" class="muted">计算中...</div>
            <template v-else-if="row.estimate">
              <div class="unit-price">¥{{ fmtMoney(row.estimate.unit_price) }}</div>
              <el-button link type="primary" size="small" @click="showBreakdown(row)">明细</el-button>
            </template>
            <div v-else class="muted" :title="row.estimateError">—</div>
          </template>
        </el-table-column>

        <el-table-column label="总价" width="96" align="right">
          <template #default="{ row }">
            <div v-if="row.estimating" class="muted">...</div>
            <span v-else-if="row.estimate" class="total-price">¥{{ fmtMoney(row.estimate.total_price) }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>

        <el-table-column label="AI 区间总价" width="140" align="right">
          <template #default="{ row }">
            <div v-if="row.aiRangeLoading" class="muted">AI识图估价中...</div>
            <template v-else-if="row.aiRange">
              <span class="range-price" :title="aiRangeTitle(row.aiRange)">¥{{ fmtMoney(row.aiRange.low) }}~¥{{ fmtMoney(row.aiRange.high) }}</span>
              <el-button link type="primary" size="small" @click="runAiRange(row)">重估</el-button>
            </template>
            <el-button v-else link type="primary" size="small" :loading="row.aiRangeLoading" @click="runAiRange(row)">AI 识图估价</el-button>
          </template>
        </el-table-column>

        <el-table-column label="操作" width="168" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button size="small" @click="copyItem(row)">复制零件</el-button>
              <el-button size="small" type="danger" plain @click="removeItem(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="!items.length" class="empty-list">暂无图纸，请点击「上传 3D」或「上传 2D」</div>
      <div class="list-foot-tip">
        单价为系统预估价（确定性成本引擎 {{ options.rule_version || 'V1-INSTANT' }}），仅供采购参考；此处仅保存零件档案，不会生成报价单。需要报价时请在「零件档案」点击“报价”发起。
        点「AI 区间总价」列的「AI 识图估价」按钮，会把 2D/3D 图纸解析出的参数 JSON 与数量发给大模型，由大模型直接生成该批次总价参考区间（元，保留两位小数展示）；单价/总价仍为系统确定性成本引擎试算结果。
      </div>
    </div>

    <!-- ============ 第三步：选择加工参数弹窗 ============ -->
    <el-dialog
      v-model="paramVisible"
      title="选择加工参数"
      width="1060px"
      top="4vh"
      class="param-dialog"
      :close-on-click-modal="false"
      @closed="onParamClosed"
    >
      <div v-if="paramItem" class="param-body">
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
                  :key="g"
                  class="mat-group"
                  :class="{ active: activeGroup === g }"
                  @click="activeGroup = g"
                >
                  {{ g }}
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
              <b class="blue">{{ surfaceLabel(paramForm) }}</b>
            </div>
            <div class="surface-cards">
              <div
                class="surface-card"
                :class="{ active: paramForm.surface_treatment !== 'NONE' }"
                @click="setSurfaceMode(true)"
              >
                <b>需要表面处理</b>
                <span>支持多种表面处理工艺</span>
              </div>
              <div
                class="surface-card"
                :class="{ active: paramForm.surface_treatment === 'NONE' }"
                @click="setSurfaceMode(false)"
              >
                <b>表面不做处理</b>
                <span>保留机加工原始表面</span>
              </div>
            </div>
            <div v-if="paramForm.surface_treatment !== 'NONE'" class="surface-detail">
              <div class="sd-row">
                <span class="sd-label">表面处理工艺</span>
                <el-select v-model="paramForm.surface_treatment" style="width: 200px" @change="onSurfaceProcessChange">
                  <el-option
                    v-for="s in surfacePresets"
                    :key="s.code"
                    :label="s.name"
                    :value="s.code"
                  />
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
              {{ paramItem.volume_mm3 ? '按 体积×密度 自动估算，可手动修正' : '二维图纸按标题栏识别重量，可手动修正；未识别时请填写单件重量以计入材料成本' }}
            </span>
          </div>

          <!-- 编号 / 名称 -->
          <div class="pd-block">
            <div class="pd-label">零件编号 / 名称：</div>
            <div class="name-row">
              <el-input v-model="paramForm.part_no" placeholder="零件编号（自动生成，可修改）" style="width: 240px" />
              <el-input v-model="paramForm.name" placeholder="零件名称" style="flex: 1" />
            </div>
          </div>

          <!-- 备注 -->
          <div class="pd-block">
            <div class="pd-label">采购备注：</div>
            <el-input
              v-model="paramForm.remarks"
              type="textarea"
              :rows="2"
              maxlength="200"
              show-word-limit
              placeholder="采购补充要求，如交期、包装、指定标准等（选填）"
            />
          </div>
        </div>

        <!-- 右侧汇总 -->
        <div class="param-right">
          <div class="pv-thumb thumb-3d">
            <div class="thumb" :class="paramItem.is3D ? 'thumb-3d' : 'thumb-2d'">
              <el-icon><Box v-if="paramItem.is3D" /><Document v-else /></el-icon>
              <span class="thumb-badge" :class="paramItem.is3D ? 'badge-3d' : 'badge-2d'">{{ paramItem.is3D ? '3D' : '2D' }}</span>
            </div>
          </div>
          <div class="pv-name">{{ paramForm.name || paramItem.name }}</div>
          <div class="pv-dim">{{ dimsText(paramItem) }}</div>
          <div class="pv-files">
            <el-tag v-for="f in paramItem.files" :key="f.uid" size="small" effect="plain">{{ f.sourceType }}</el-tag>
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
            <el-button link type="primary" size="small" @click="previewDetailVisible = true" :disabled="!previewEstimate">查看价格明细</el-button>
          </div>
        </div>
      </div>
    </el-dialog>

    <!-- 参数弹窗内的价格明细 -->
    <el-dialog v-model="previewDetailVisible" title="预估价格明细" width="620px" append-to-body>
      <template v-if="previewEstimate">
        <el-table :data="previewEstimate.breakdown" border size="small">
          <el-table-column label="成本项" width="118">
            <template #default="{ row }">{{ costTypeName(row.cost_type) }}</template>
          </el-table-column>
          <el-table-column prop="description" label="说明" min-width="240" />
          <el-table-column label="金额(元)" width="106" align="right">
            <template #default="{ row }">¥{{ fmtMoney(row.amount) }}</template>
          </el-table-column>
        </el-table>
        <div v-if="previewEstimate.formula" style="margin-top: 10px; font-size: 12px; line-height: 1.8">
          <div style="color: #303133; font-weight: 600">计费公式：{{ previewEstimate.formula }}</div>
          <div v-for="(l, i) in (previewEstimate.formula_detail || [])" :key="i" style="color: #909399">· {{ l }}</div>
          <div v-if="previewEstimate.disabled_factors && previewEstimate.disabled_factors.length" style="color: #e6a23c">已停用因子：{{ previewEstimate.disabled_factors.join('、') }}</div>
        </div>
        <div class="bd-total">
          预估单价 <b>¥{{ fmtMoney(previewEstimate.unit_price) }}</b> × {{ paramForm.quantity }} 件 =
          <b>¥{{ fmtMoney(previewEstimate.total_price) }}</b>
        </div>
      </template>
    </el-dialog>

    <!-- 列表页价格明细 -->
    <el-dialog v-model="breakdownVisible" :title="`预估价格明细 - ${breakdownItem?.name || ''}`" width="660px">
      <template v-if="breakdownItem?.estimate">
        <el-table :data="breakdownItem.estimate.breakdown" border size="small">
          <el-table-column label="成本项" width="118">
            <template #default="{ row }">{{ costTypeName(row.cost_type) }}</template>
          </el-table-column>
          <el-table-column prop="description" label="说明" min-width="250" />
          <el-table-column label="金额(元)" width="106" align="right">
            <template #default="{ row }">¥{{ fmtMoney(row.amount) }}</template>
          </el-table-column>
        </el-table>
        <div v-if="breakdownItem.estimate.formula" style="margin-top: 10px; font-size: 12px; line-height: 1.8">
          <div style="color: #303133; font-weight: 600">计费公式：{{ breakdownItem.estimate.formula }}</div>
          <div v-for="(l, i) in (breakdownItem.estimate.formula_detail || [])" :key="i" style="color: #909399">· {{ l }}</div>
          <div v-if="breakdownItem.estimate.disabled_factors && breakdownItem.estimate.disabled_factors.length" style="color: #e6a23c">已停用因子：{{ breakdownItem.estimate.disabled_factors.join('、') }}</div>
        </div>
        <div class="bd-total">
          预估单价 <b>¥{{ fmtMoney(breakdownItem.estimate.unit_price) }}</b> × {{ breakdownItem.spec.quantity }} 件 =
          <b>¥{{ fmtMoney(breakdownItem.estimate.total_price) }}</b>
        </div>
        <div class="bd-notes">
          <div v-for="(n, i) in breakdownItem.estimate.notes" :key="i">· {{ n }}</div>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'
import { TIER_SHAPE_OPTIONS, recommendBlankSpec, findTier, shapeMeta, shapeDims, blankSpecText, tierLabel, tierPriceText, partBlankDims, blankDimsForShape, blankPayload } from '../utils/materialSpec'

const router = useRouter()

const KIND_EXT = { '3D': ['step', 'stp'], '2D': ['dwg', 'dxf', 'pdf'] }
const MAX_SIZE = 100 * 1024 * 1024
const MAX_FILES = 20
const EXT_SOURCE = { step: 'STEP', stp: 'STEP', pdf: 'PDF', dwg: 'DWG', dxf: 'DXF' }
const GROUP_ORDER = ['铝合金', '合金钢', '不锈钢', '铜合金', '塑料']

const phase = ref('upload')
const dragging3d = ref(false)
const dragging2d = ref(false)
const input3d = ref(null)
const input2d = ref(null)
const parsingQueue = ref([])
const rowUploadTarget = ref(null)
const items = ref([])
const materials = ref([])
const options = ref({ tolerances: [], appearances: [], surface_treatments: [], routes: [], laser_mark: { price: 1, enabled: true }, rule_version: 'V1-INSTANT' })
const submitting = ref(false)
const submitText = ref('')
let uidSeq = 0
let partSeq = 0

const queue3d = computed(() => parsingQueue.value.filter((q) => q.kind === '3D'))
const queue2d = computed(() => parsingQueue.value.filter((q) => q.kind === '2D'))
const files3d = computed(() => items.value.flatMap((it) => it.files.filter((f) => f.kind === '3D')))
const files2d = computed(() => items.value.flatMap((it) => it.files.filter((f) => f.kind === '2D')))

const uid = () => `k_${Date.now().toString(36)}_${++uidSeq}`

function genPartNo() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  const date = `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}`
  partSeq += 1
  const rand = Math.random().toString(36).slice(2, 4).toUpperCase()
  return `P-${date}-${String(partSeq).padStart(2, '0')}${rand}`
}

// ---- 选项 ----
const tolerances = computed(() => options.value.tolerances || [])
const appearances = computed(() => options.value.appearances || [])
const surfacePresets = computed(() => (options.value.surface_treatments || []).filter((s) => s.code !== 'NONE'))
const laserMarkInfo = computed(() => options.value.laser_mark || { price: 1, enabled: true })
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
  const plan = Array.isArray(paramForm.value.process_plan) ? paramForm.value.process_plan : []
  paramForm.value.process_plan = [
    ...plan,
    { process_name: r.process_name, hours: 1 },
  ]
}
function onProcessSelect(pr, name) {
  // 时长由采购员手动填写；切换工序时保留已填时长
}
function removeProcessRow(idx) {
  if (Array.isArray(paramForm.value.process_plan)) paramForm.value.process_plan.splice(idx, 1)
}
const laserMarkPriceText = computed(() => {
  const li = laserMarkInfo.value
  if (li.enabled === false) return '当前已停用'
  const p = Number(li.price)
  return `当前 ¥${Number.isFinite(p) ? p.toFixed(2) : '1.00'}/件`
})

const materialGroups = computed(() => {
  const groups = []
  for (const m of materials.value) {
    const g = m.material_group || '其他'
    if (!groups.includes(g)) groups.push(g)
  }
  return groups.sort((a, b) => {
    const ia = GROUP_ORDER.indexOf(a)
    const ib = GROUP_ORDER.indexOf(b)
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib)
  })
})

// ---- 工具函数 ----
const extOf = (name) => (name.split('.').pop() || '').toLowerCase()
const fmtMoney = (v) => (v == null || Number.isNaN(Number(v)) ? '--' : Number(v).toFixed(2))
const fmtNum = (v) => (v == null ? '-' : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 }))

function inferCategory(stem) {
  const s = stem || ''
  if (/钣金|折弯|支架|外壳|罩/.test(s)) return 'SHEET_METAL'
  if (/轴|车|销|套|轮|盘/.test(s) && !/法兰盘/.test(s)) return 'LATHE'
  return 'CNC'
}

function dimsText(item) {
  const vals = [item.dims.length_mm, item.dims.width_mm, item.dims.height_mm].filter((v) => v != null)
  if (!vals.length) return item.is3D ? '待补充' : '—（2D 图纸）'
  return vals.join(' × ') + ' mm'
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
  if (!spec.surface_treatment || spec.surface_treatment === 'NONE') return '不做表面处理'
  const preset = surfacePresets.value.find((s) => s.code === spec.surface_treatment)
  let t = preset?.name || spec.surface_treatment
  const extras = [spec.surface_color, spec.surface_gloss].filter(Boolean)
  if (extras.length) t += ' - ' + extras.join(' / ')
  return t
}
function surfaceLabel(form) {
  return surfaceText(form)
}
const COST_NAMES = {
  MATERIAL: '材料成本',
  PROCESSING: '加工成本',
  SURFACE_TREATMENT: '表面处理',
  LASER_MARK: '激光打码',
  HEAT_TREATMENT: '热处理',
  OUTSOURCE: '外协',
  INSPECTION: '检验',
  OVERHEAD: '管理费用',
  PROFIT: '利润',
  TAX: '税额',
}
function costTypeName(t) { return COST_NAMES[t] || t }

const ANNO_NAMES = {
  MATERIAL: '材料',
  TOLERANCE: '公差',
  THREAD: '螺纹',
  ROUGHNESS: '粗糙度',
  DIMENSION: '尺寸',
  HEAT_TREATMENT: '热处理',
  SURFACE_TREATMENT: '表面处理',
  GEOMETRIC_TOLERANCE: '形位公差',
  TECHNICAL_REQUIREMENT: '技术要求',
  HOLE: '孔',
  TEXT: '文字',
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
function annoSummary(row) {
  return annotationsSummary(row.annotations)
}

// 3D / 2D 各自的识别信息摘要（显示在上传区文件行）
function summarize3D(data) {
  const s = data.suggested || {}
  const dims = [s.length_mm, s.width_mm, s.height_mm].filter((v) => v != null)
  const parts = []
  if (dims.length) parts.push(`毛坯尺寸 ${dims.join(' × ')} mm`)
  if (s.volume_mm3 != null) parts.push(`体积 ${fmtNum(s.volume_mm3)} mm³`)
  if (s.surface_area_mm2 != null) parts.push(`表面积 ${fmtNum(s.surface_area_mm2)} mm²`)
  const holes = (data.features || []).filter((f) => f.feature_type === 'HOLE_CANDIDATE')
  if (holes.length) {
    const total = holes.reduce((n, f) => n + (f.evidence?.face_count || 1), 0)
    const dias = holes.map((f) => 'Ø' + f.value_num).join('/')
    parts.push(`${total} 处孔位 ${dias}`)
  }
  return parts.join(' · ') || '识别完成'
}
function summarize2D(data) {
  const parts = []
  const annos = data.annotations || []
  if (annos.length) parts.push(annotationsSummary(annos))
  const circles = (data.features || []).filter((f) => f.feature_type === 'CIRCLE_CANDIDATE')
  if (circles.length) {
    parts.push('圆 ' + circles.map((f) => `Ø${f.value_num}×${f.evidence?.count || 1}`).join(' / '))
  }
  return parts.join(' · ') || '识别完成（未发现文字标注）'
}

function hasKind(row, kind) {
  return (row.files || []).some((f) => f.kind === kind)
}
function kindError(row, kind) {
  const bad = (row.files || []).find((f) => f.kind === kind && !f.parseOk)
  return bad ? `${bad.file.name}：${bad.error || '解析失败'}` : ''
}
function holesText(row) {
  const holes = (row.features || []).filter((f) => f.feature_type === 'HOLE_CANDIDATE')
  if (!holes.length) return ''
  const total = holes.reduce((n, f) => n + (f.evidence?.face_count || 1), 0)
  const dias = holes.map((f) => 'Ø' + f.value_num).join(' / ')
  return `${total} 处（${dias}）`
}
function annoTitle(row) {
  return row.annotations
    .map((a) => `${ANNO_NAMES[a.annotation_type] || a.annotation_type}: ${a.raw_text || a.normalized_text || ''} [${Math.round((a.confidence || 0) * 100)}%]`)
    .join('\n')
}

// ---- 加载基础数据 ----
async function loadBase() {
  try {
    const [mRes, oRes] = await Promise.all([api.get('/materials'), api.get('/pricing/options')])
    materials.value = mRes.data || []
    options.value = oRes.data || options.value
  } catch (e) {
    ElMessage.error('加载材料/参数选项失败：' + (e.response?.data?.detail || e.message))
  }
}

// ---- 文件选择与上传解析（3D / 2D 分开入口） ----
function pick3D() {
  rowUploadTarget.value = null
  if (input3d.value) {
    input3d.value.value = ''
    input3d.value.click()
  }
}
function pick2D() {
  rowUploadTarget.value = null
  if (input2d.value) {
    input2d.value.value = ''
    input2d.value.click()
  }
}
// 列表行内上传：为指定零件补充 / 重新上传 3D 或 2D 图纸
function pickForRow(row, kind) {
  rowUploadTarget.value = row
  if (kind === '3D') {
    if (input3d.value) {
      input3d.value.value = ''
      input3d.value.click()
    }
  } else if (input2d.value) {
    input2d.value.value = ''
    input2d.value.click()
  }
}
function onInput3D(e) {
  const files = e.target.files
  const target = rowUploadTarget.value
  rowUploadTarget.value = null
  if (files?.length) handleFiles(files, '3D', target)
  e.target.value = ''
}
function onInput2D(e) {
  const files = e.target.files
  const target = rowUploadTarget.value
  rowUploadTarget.value = null
  if (files?.length) handleFiles(files, '2D', target)
  e.target.value = ''
}
function onDrop(e, kind) {
  if (kind === '3D') dragging3d.value = false
  else dragging2d.value = false
  const files = e.dataTransfer?.files
  if (files?.length) handleFiles(files, kind)
}

async function handleFiles(fileList, kind, targetRow = null) {
  const files = Array.from(fileList)
  if (!files.length) return
  const kindLabel = kind === '3D' ? '3D 模型' : '2D 图纸'
  const allowed = KIND_EXT[kind]
  const existing = items.value.reduce((n, i) => n + i.files.length, 0) + parsingQueue.value.length
  const accepted = []
  for (const file of files) {
    const ext = extOf(file.name)
    if (!allowed.includes(ext)) {
      ElMessage.warning(`${kindLabel}仅支持 ${allowed.join(' / ')}，已跳过：${file.name}`)
      continue
    }
    if (file.size === 0) {
      ElMessage.warning(`文件为空，已跳过：${file.name}`)
      continue
    }
    if (file.size > MAX_SIZE) {
      ElMessage.warning(`文件超过 100MB，已跳过：${file.name}`)
      continue
    }
    if (existing + accepted.length >= MAX_FILES) {
      ElMessage.warning(`单次最多上传 ${MAX_FILES} 个文件`)
      break
    }
    accepted.push(file)
  }
  if (!accepted.length) return
  const busyKey = kind === '3D' ? 'uploading3D' : 'uploading2D'
  if (targetRow) targetRow[busyKey] = true
  try {
    for (const file of accepted) {
      const q = reactive({ key: uid(), name: file.name, kind, status: 'parsing', message: '' })
      parsingQueue.value.push(q)
      try {
        const fd = new FormData()
        fd.append('file', file)
        const { data } = await api.post('/drawings/preview-parse', fd, { timeout: 180000 })
        mergeFileIntoItem(file, data, kind, { targetRow })
      } catch (e) {
        const msg = e.response?.data?.detail || e.message || '解析请求失败'
        mergeFileIntoItem(
          file,
          {
            ok: false,
            error: msg,
            source_type: EXT_SOURCE[extOf(file.name)],
            suggested: { name: file.name.replace(/\.[^.]+$/, '') },
          },
          kind,
          { targetRow }
        )
      } finally {
        const idx = parsingQueue.value.findIndex((x) => x.key === q.key)
        if (idx >= 0) parsingQueue.value.splice(idx, 1)
      }
    }
  } finally {
    if (targetRow) targetRow[busyKey] = false
  }
}

function goList() {
  if (!items.value.length) {
    ElMessage.warning('请先上传 3D 模型或 2D 图纸')
    return
  }
  if (parsingQueue.value.length) {
    ElMessage.warning('仍有文件正在识别，请稍候')
    return
  }
  phase.value = 'list'
}

function updateItemListPhase() {
  if (!items.value.length) phase.value = 'upload'
}

function mergeFileIntoItem(file, data, kind = '3D', opts = {}) {
  const ext = extOf(file.name)
  const stem = file.name.replace(/\.[^.]+$/, '').trim()
  const key = stem.toLowerCase()
  const targetRow = opts.targetRow || null
  let item = targetRow
  if (item) {
    // 行内上传：同一类型只保留最新一份图纸及相关识别结果
    item.files = item.files.filter((f) => f.kind !== kind)
  } else {
    item = items.value.find((i) => i.stemKey === key)
  }
  if (!item) {
    item = reactive({
      key: uid(),
      stemKey: key,
      stem,
      name: data.suggested?.name || stem,
      partNo: genPartNo(),
      files: [],
      is3D: false,
      dims: { length_mm: null, width_mm: null, height_mm: null },
      volume_mm3: null,
      surface_area_mm2: null,
      annotations: [],
      features: [],
      parseErrors: [],
      hasParseError: false,
      spec: {
        material_id: '',
        material_code: '',
        material_name: '',
        quantity: 1,
        tolerance_grade: 'none',
        surface_treatment: 'NONE',
        surface_color: '',
        surface_gloss: '',
        appearance: 'STANDARD',
        thread: false,
        laser_mark: false,
        weight_kg: null,
        category: inferCategory(stem),
        remarks: '',
        process_plan: [],
        blank_shape: '',
        blank_dims: {},
        blank_spec_mm: null,
        blank_length_mm: null,
      },
      parsedSuggested: {},
      aiProcessPlan: null,
      aiLoading: false,
      aiRange: null,
      aiRangeLoading: false,
      uploading3D: false,
      uploading2D: false,
      estimate: null,
      estimating: false,
      estimateError: '',
      selected: true,
    })
    items.value.push(item)
  }

  const sourceType = data.source_type || EXT_SOURCE[ext] || ext.toUpperCase()
  const parseOk = !!data.ok
  const rawErr = data.error || '解析失败'
  const dlpEncrypted = /Forworld|透明加密/i.test(rawErr)
  const summaryText = parseOk
    ? kind === '3D'
      ? summarize3D(data)
      : summarize2D(data)
    : dlpEncrypted
      ? '企业透明加密文件，需解密/导出明文后再上传'
      : rawErr
  item.files.push({
    uid: uid(),
    file,
    fileExt: ext,
    sourceType,
    kind,
    parseOk,
    error: data.error || '',
    summaryText,
    parsed: parseOk
      ? {
          suggested: data.suggested || {},
          annotations: data.annotations || [],
          features: data.features || [],
        }
      : null,
  })
  if (kind === '3D') item.is3D = true

  if (targetRow) {
    rebuildFromFiles(item)
    if (!parseOk) {
      ElMessage.warning(`${file.name}：${data.error || '解析失败'}`)
    } else {
      applySuggestions(item, data.suggested || {})
    }
    // 行内上传后清空该行 AI 区间（参数/图纸已变化）
    item.aiRange = null
    if (item.volume_mm3 && item.spec.material_id) recomputeWeight(item.spec, item)
    applyBlankSpecToItem(item)
    estimateItem(item)
    return
  }

  if (!parseOk) {
    item.parseErrors.push(`${file.name}：${data.error || '解析失败'}`)
    item.hasParseError = true
  } else {
    item.hasParseError = item.parseErrors.length > 0
    const s = data.suggested || {}
    item.parsedSuggested = { ...(item.parsedSuggested || {}), ...s }
    if (s.length_mm != null && item.dims.length_mm == null) item.dims.length_mm = s.length_mm
    if (s.width_mm != null && item.dims.width_mm == null) item.dims.width_mm = s.width_mm
    if (s.height_mm != null && item.dims.height_mm == null) item.dims.height_mm = s.height_mm
    if (s.volume_mm3 != null && item.volume_mm3 == null) item.volume_mm3 = s.volume_mm3
    if (s.surface_area_mm2 != null && item.surface_area_mm2 == null) item.surface_area_mm2 = s.surface_area_mm2
    if (data.features?.length) item.features.push(...data.features)
    if (data.annotations?.length) item.annotations.push(...data.annotations)
    applySuggestions(item, s)
  }
  // 3D 与 2D 合并后重新按体积×密度计算重量
  if (item.volume_mm3 && item.spec.material_id) recomputeWeight(item.spec, item)
  applyBlankSpecToItem(item)
  estimateItem(item)
}

// 根据当前图纸文件列表重算 3D/2D 识别结果（行内重新上传时使用）
function rebuildFromFiles(item) {
  const failed = item.files.filter((f) => !f.parseOk)
  item.parseErrors = failed.map((f) => `${f.file.name}：${f.error || '解析失败'}`)
  item.hasParseError = item.parseErrors.length > 0
  item.annotations = item.files.flatMap((f) => f.parsed?.annotations || [])
  item.features = item.files.flatMap((f) => f.parsed?.features || [])
  const three = item.files.find((f) => f.kind === '3D' && f.parsed)
  const two = item.files.find((f) => f.kind === '2D' && f.parsed)
  const s3 = three?.parsed?.suggested || {}
  const s2 = two?.parsed?.suggested || {}
  item.parsedSuggested = { ...s2, ...s3 }
  const dims = [s3.length_mm, s3.width_mm, s3.height_mm]
  const pick = dims.some((v) => v != null) ? s3 : s2
  item.dims.length_mm = pick.length_mm ?? null
  item.dims.width_mm = pick.width_mm ?? null
  item.dims.height_mm = pick.height_mm ?? null
  item.volume_mm3 = s3.volume_mm3 ?? s2.volume_mm3 ?? null
  item.surface_area_mm2 = s3.surface_area_mm2 ?? s2.surface_area_mm2 ?? null
  item.is3D = item.files.some((f) => f.kind === '3D')
}

function applySuggestions(item, s) {
  if (s.material_code && !item.spec.material_id) {
    const code = String(s.material_code).toUpperCase()
    const mat = materials.value.find((m) => (m.code || '').toUpperCase() === code)
    if (mat) {
      item.spec.material_id = mat.id
      item.spec.material_code = mat.code
      item.spec.material_name = mat.name
    }
  }
  if (s.tolerance_grade) {
    const grades = options.value.tolerances || []
    if (!grades.length || grades.some((g) => g.code === s.tolerance_grade)) {
      item.spec.tolerance_grade = s.tolerance_grade
    }
  }
  if (s.appearance) {
    const apps = options.value.appearances || []
    if (!apps.length || apps.some((a) => a.code === s.appearance)) {
      item.spec.appearance = s.appearance
    }
  }
  if (s.thread) item.spec.thread = true
  // 2D 图纸标题栏识别出的单件重量：仅当当前尚未填写重量时回填，可在「修改参数」中手动修正
  if (s.weight_kg != null && Number(s.weight_kg) > 0 && (item.spec.weight_kg == null || item.spec.weight_kg === '')) {
    item.spec.weight_kg = Number(s.weight_kg)
  }
  if (s.surface_treatment && s.surface_treatment !== 'NONE') {
    const preset = (options.value.surface_treatments || []).find((p) => p.code === s.surface_treatment)
    if (preset) {
      item.spec.surface_treatment = preset.code
      item.spec.surface_color = s.surface_color || preset.default_color || ''
      item.spec.surface_gloss = s.surface_gloss || preset.default_gloss || ''
    }
  }
}

function recomputeWeight(spec, item) {
  if (!item?.volume_mm3 || !spec.material_id) return
  const m = materials.value.find((x) => x.id === spec.material_id)
  if (m?.density_kg_m3) {
    spec.weight_kg = +(item.volume_mm3 * 1e-9 * m.density_kg_m3).toFixed(3)
  }
}

// ---- 估价 ----
function buildSpecPayload(spec, item) {
  return {
    material_id: spec.material_id || null,
    material_code: spec.material_code || null,
    quantity: Number(spec.quantity) || 1,
    weight_kg: spec.weight_kg || null,
    volume_mm3: item.volume_mm3 || null,
    surface_area_mm2: item.surface_area_mm2 || null,
    category: spec.category || 'CNC',
    tolerance_grade: spec.tolerance_grade || 'none',
    surface_treatment: spec.surface_treatment || 'NONE',
    surface_color: spec.surface_color || null,
    surface_gloss: spec.surface_gloss || null,
    appearance: spec.appearance || 'STANDARD',
    thread: !!spec.thread,
    laser_mark: !!spec.laser_mark,
    tax_basis: 'TAX_INCLUDED',
    remarks: spec.remarks || null,
    ...blankPayload(spec),
    process_plan: spec.process_plan?.length
      ? spec.process_plan.map((p) => ({
          process_name: p.process_name,
          hours: Number(p.hours) || 0,
        }))
      : null,
    ai_process_plan: item?.aiProcessPlan?.length
      ? item.aiProcessPlan.map((p) => ({
          process_name: p.process_name,
          hours: Number(p.hours) || 0,
        }))
      : null,
  }
}

async function estimateItem(item) {
  item.estimating = true
  item.estimateError = ''
  item._estSeq = (item._estSeq || 0) + 1
  const seq = item._estSeq
  try {
    const { data } = await api.post('/quotes/estimate', buildSpecPayload(item.spec, item))
    if (seq !== item._estSeq) return
    item.estimate = data
    if (item.spec.weight_kg == null && data.weight_kg != null) item.spec.weight_kg = data.weight_kg
  } catch (e) {
    if (seq !== item._estSeq) return
    item.estimate = null
    item.estimateError = e.response?.data?.detail || e.message || '估价失败'
  } finally {
    if (seq === item._estSeq) item.estimating = false
  }
}

// 数量变化（列表内）
let qtyTimers = {}
function onQtyChange(row) {
  clearTimeout(qtyTimers[row.key])
  qtyTimers[row.key] = setTimeout(() => estimateItem(row), 300)
}
function changeQty(row, delta) {
  row.spec.quantity = Math.max(1, (Number(row.spec.quantity) || 1) + delta)
  row.aiRange = null
  onQtyChange(row)
}

// 勾选 / 汇总
const selectedItems = computed(() => items.value.filter((i) => i.selected))
const allChecked = computed({
  get: () => items.value.length > 0 && items.value.every((i) => i.selected),
  set: (v) => items.value.forEach((i) => (i.selected = v)),
})
const someIndeterminate = computed(() => items.value.some((i) => i.selected) && !allChecked.value)
const totalQty = computed(() => selectedItems.value.reduce((n, i) => n + (Number(i.spec.quantity) || 0), 0))
const totalAmount = computed(() =>
  selectedItems.value.reduce((n, i) => n + (Number(i.estimate?.total_price) || 0), 0)
)

// ---- 行操作 ----
function removeItem(row) {
  const idx = items.value.findIndex((i) => i.key === row.key)
  if (idx >= 0) items.value.splice(idx, 1)
  updateItemListPhase()
}
async function removeSelected() {
  if (!selectedItems.value.length) return
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selectedItems.value.length} 个零件图纸？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  items.value = items.value.filter((i) => !i.selected)
  updateItemListPhase()
}
function copyItem(row) {
  const idx = items.value.findIndex((i) => i.key === row.key)
  const copy = reactive({
    key: uid(),
    stemKey: row.stemKey + '_copy_' + uidSeq,
    stem: row.stem,
    name: row.name + '（副本）',
    partNo: genPartNo(),
    files: [...row.files],
    is3D: row.is3D,
    dims: { ...row.dims },
    volume_mm3: row.volume_mm3,
    surface_area_mm2: row.surface_area_mm2,
    annotations: [...row.annotations],
    features: [...row.features],
    parsedSuggested: { ...(row.parsedSuggested || {}) },
    aiProcessPlan: row.aiProcessPlan ? row.aiProcessPlan.map((p) => ({ ...p })) : null,
    aiLoading: false,
    aiRange: row.aiRange ? { ...row.aiRange } : null,
    aiRangeLoading: false,
    uploading3D: false,
    uploading2D: false,
    parseErrors: [...row.parseErrors],
    hasParseError: row.hasParseError,
    spec: { ...row.spec },
    estimate: row.estimate ? JSON.parse(JSON.stringify(row.estimate)) : null,
    estimating: false,
    estimateError: '',
    selected: true,
  })
  items.value.splice(idx + 1, 0, copy)
}

// ---- 价格明细 ----
const breakdownVisible = ref(false)
const breakdownItem = ref(null)
function showBreakdown(row) {
  breakdownItem.value = row
  breakdownVisible.value = true
}

// ---- 参数弹窗（第三步） ----
const paramVisible = ref(false)
const paramItem = ref(null)
const paramForm = ref({})
const activeGroup = ref('')
const previewEstimate = ref(null)
const previewLoading = ref(false)
const confirming = ref(false)
const previewDetailVisible = ref(false)
let previewTimer = null

const currentSurface = computed(() => surfacePresets.value.find((s) => s.code === paramForm.value.surface_treatment))
const selectedMaterial = computed(() => materials.value.find((m) => m.id === paramForm.value.material_id) || null)
const blankFormDims = computed(() => shapeDims(paramForm.value.blank_shape))
const blankShapeSep = computed(() => shapeMeta(paramForm.value.blank_shape).sep || '，')
const blankTierMatch = computed(() =>
  findTier(selectedMaterial.value, paramForm.value.blank_shape, paramForm.value.blank_dims || {})
)
const blankMatchText = computed(() => {
  const m = selectedMaterial.value
  if (!m) return '请先选择材料'
  const shape = paramForm.value.blank_shape
  if (!shape) return m.price_per_kg != null ? `未指定规格：按基础价 ¥${fmtMoney(m.price_per_kg)}/kg` : '未指定规格：材料未维护基础价'
  const t = blankTierMatch.value
  if (t) {
    if (shape === 'LENGTH' && !(Number(paramForm.value.blank_length_mm) > 0)) {
      return `命中档位 ${tierLabel(t)}，请填写计费长度(mm)`
    }
    return `命中档位：${tierLabel(t)} · ${tierPriceText(t)}`
  }
  if (shape === 'LENGTH') return '未命中按长度档位（不回退元/kg，需先到「原材料费管理 → 规格档位」维护）'
  return m.price_per_kg != null ? `未命中档位：按基础价 ¥${fmtMoney(m.price_per_kg)}/kg` : '未命中档位：材料未维护基础价'
})
const blankMatchClass = computed(() => ({
  hit: !!blankTierMatch.value,
  miss: !!paramForm.value.blank_shape && !blankTierMatch.value,
}))
const materialRateText = computed(() => {
  const m = selectedMaterial.value
  if (!m) return '未选择材料'
  const t = blankTierMatch.value
  if (t) return `${tierPriceText(t)}（${shapeMeta(t.shape).label}档）`
  if (m.price_per_kg != null) return `¥${fmtMoney(m.price_per_kg)}/kg · 损耗 ${((m.scrap_rate || 0) * 100).toFixed(0)}%`
  return '未维护基础价'
})
function applyBlankSpecToItem(item) {
  if (!item?.spec) return
  const mat = materials.value.find((m) => m.id === item.spec.material_id)
  const rec = recommendBlankSpec({
    category: item.spec.category,
    dims: item.dims,
    annotations: item.annotations,
    material: mat,
  })
  item.spec.blank_shape = rec.blank_shape || ''
  item.spec.blank_dims = rec.blank_shape ? blankDimsForShape(rec.blank_shape, rec.blank_dims) : {}
  item.spec.blank_spec_mm = rec.blank_spec_mm
  item.spec.blank_length_mm = rec.blank_length_mm
}
function applyBlankRecommendation(force = true) {
  if (!paramVisible.value) return
  if (!force && paramForm.value.blank_shape) return
  const item = paramItem.value
  const mat = materials.value.find((m) => m.id === paramForm.value.material_id)
  const rec = recommendBlankSpec({
    category: paramForm.value.category || item?.spec?.category || 'CNC',
    dims: item?.dims,
    annotations: item?.annotations || [],
    volume_mm3: item?.volume_mm3,
    material: mat,
  })
  paramForm.value.blank_shape = rec.blank_shape || ''
  paramForm.value.blank_dims = rec.blank_shape ? blankDimsForShape(rec.blank_shape, rec.blank_dims) : {}
  paramForm.value.blank_spec_mm = rec.blank_spec_mm
  paramForm.value.blank_length_mm = rec.blank_length_mm
}
function onBlankShapeChange(v) {
  if (!v) {
    paramForm.value.blank_dims = {}
    paramForm.value.blank_spec_mm = null
    paramForm.value.blank_length_mm = null
    return
  }
  const item = paramItem.value
  const mat = materials.value.find((m) => m.id === paramForm.value.material_id)
  const rec = recommendBlankSpec({
    category: paramForm.value.category || item?.spec?.category || 'CNC',
    dims: item?.dims,
    annotations: item?.annotations || [],
    volume_mm3: item?.volume_mm3,
    material: mat,
    forceShape: v,
  })
  paramForm.value.blank_dims = blankDimsForShape(v, rec.blank_dims)
  paramForm.value.blank_spec_mm = rec.blank_spec_mm
  paramForm.value.blank_length_mm = rec.blank_length_mm
  if (v === 'LENGTH' && !(Number(paramForm.value.blank_length_mm) > 0)) {
    const d = item?.dims || {}
    const vals = [d.length_mm, d.width_mm, d.height_mm].map(Number).filter((x) => Number.isFinite(x) && x > 0)
    if (vals.length) paramForm.value.blank_length_mm = Math.max(...vals)
  }
}
const groupMaterials = computed(() =>
  materials.value.filter((m) => (m.material_group || '其他') === activeGroup.value)
)

// 实时同步「原材料费管理」的最新单价 / 损耗率（页面停留期间调价也能立即生效）
async function refreshMaterials() {
  try {
    const { data } = await api.get('/materials')
    materials.value = data || []
  } catch {
    /* 静默失败，保留当前列表 */
  }
}
function onWindowFocus() {
  refreshMaterials()
}

function openParams(item) {
  paramItem.value = item
  const s = item.spec
  paramForm.value = {
    material_id: s.material_id || '',
    material_code: s.material_code || '',
    material_name: s.material_name || '',
    quantity: Number(s.quantity) || 1,
    tolerance_grade: s.tolerance_grade || 'none',
    surface_treatment: s.surface_treatment || 'NONE',
    surface_color: s.surface_color || '',
    surface_gloss: s.surface_gloss || '',
    appearance: s.appearance || 'STANDARD',
    thread: !!s.thread,
    laser_mark: !!s.laser_mark,
    weight_kg: s.weight_kg ?? null,
    remarks: s.remarks || '',
    part_no: item.partNo || '',
    name: item.name || '',
    category: s.category || 'CNC',
    blank_shape: s.blank_shape || '',
    blank_dims: s.blank_shape ? partBlankDims(s) : {},
    blank_spec_mm: s.blank_spec_mm != null ? Number(s.blank_spec_mm) : null,
    blank_length_mm: s.blank_length_mm != null ? Number(s.blank_length_mm) : null,
    process_plan: Array.isArray(s.process_plan)
      ? s.process_plan.map((p) => ({
          process_name: p.process_name,
          hours: Number(p.hours) || 0,
        }))
      : [],
  }
  const matGroup = materials.value.find((m) => m.id === s.material_id)?.material_group
  activeGroup.value = matGroup || materialGroups.value[0] || ''
  previewEstimate.value = item.estimate
  previewDetailVisible.value = false
  confirming.value = false
  paramVisible.value = true
  if (!paramForm.value.blank_shape) applyBlankRecommendation(true)
  schedulePreview(60)
  refreshMaterials().then(() => {
    if (paramVisible.value) schedulePreview(80)
  })
}

function selectMaterial(m) {
  paramForm.value.material_id = m.id
  paramForm.value.material_code = m.code
  paramForm.value.material_name = m.name
  if (paramItem.value) paramItem.value.aiRange = null
  if (paramItem.value?.volume_mm3 && m.density_kg_m3) {
    paramForm.value.weight_kg = +(paramItem.value.volume_mm3 * 1e-9 * m.density_kg_m3).toFixed(3)
  }
  if (!paramForm.value.blank_shape) applyBlankRecommendation(true)
}

function applySurfaceDefaults(preset) {
  if (!preset) return
  const colors = preset.colors || []
  const glosses = preset.glosses || []
  if (colors.length) {
    if (!colors.includes(paramForm.value.surface_color)) {
      paramForm.value.surface_color = preset.default_color || colors[0]
    }
  } else {
    paramForm.value.surface_color = ''
  }
  if (glosses.length) {
    if (!glosses.includes(paramForm.value.surface_gloss)) {
      paramForm.value.surface_gloss = preset.default_gloss || glosses[0]
    }
  } else {
    paramForm.value.surface_gloss = ''
  }
}
function onSurfaceProcessChange(code) {
  applySurfaceDefaults(surfacePresets.value.find((s) => s.code === code))
}
function setSurfaceMode(need) {
  if (need) {
    if (!paramForm.value.surface_treatment || paramForm.value.surface_treatment === 'NONE') {
      const first = surfacePresets.value[0]
      if (first) {
        paramForm.value.surface_treatment = first.code
        applySurfaceDefaults(first)
      }
    }
  } else {
    paramForm.value.surface_treatment = 'NONE'
    paramForm.value.surface_color = ''
    paramForm.value.surface_gloss = ''
  }
}
function stepParamQty(delta) {
  paramForm.value.quantity = Math.max(1, (Number(paramForm.value.quantity) || 1) + delta)
}

function schedulePreview(delay = 300) {
  clearTimeout(previewTimer)
  previewTimer = setTimeout(runPreview, delay)
}
async function runPreview() {
  if (!paramVisible.value || !paramItem.value) return null
  previewLoading.value = true
  try {
    const { data } = await api.post('/quotes/estimate', buildSpecPayload(paramForm.value, paramItem.value))
    previewEstimate.value = data
    return data
  } catch (e) {
    previewEstimate.value = null
    return null
  } finally {
    previewLoading.value = false
  }
}

async function confirmParams() {
  const item = paramItem.value
  if (!item) return
  const f = paramForm.value
  if (!f.material_id) {
    ElMessage.warning('请选择材料')
    return
  }
  clearTimeout(previewTimer)
  const threadChanged = !!f.thread !== !!item.spec.thread
  let clearedAiPlan = false
  if (threadChanged && item.aiProcessPlan && item.aiProcessPlan.length) {
    item.aiProcessPlan = null
    clearedAiPlan = true
  }
  confirming.value = true
  let est = null
  try {
    est = await runPreview()
  } finally {
    confirming.value = false
  }
  Object.assign(item.spec, {
    material_id: f.material_id,
    material_code: f.material_code,
    material_name: f.material_name,
    quantity: Number(f.quantity) || 1,
    tolerance_grade: f.tolerance_grade,
    surface_treatment: f.surface_treatment,
    surface_color: f.surface_color || '',
    surface_gloss: f.surface_gloss || '',
    appearance: f.appearance,
    thread: !!f.thread,
    laser_mark: !!f.laser_mark,
    weight_kg: f.weight_kg ?? null,
    remarks: f.remarks || '',
    ...blankPayload(f),
    process_plan: (f.process_plan || []).map((p) => ({
      process_name: p.process_name,
      hours: Number(p.hours) || 0,
    })),
  })
  if (f.name) item.name = f.name
  if (f.part_no) item.partNo = f.part_no
  item.aiRange = null
  paramVisible.value = false
  if (clearedAiPlan) {
    ElMessage.info('螺纹参数已变更，已清除 AI 工艺（如需计加工成本请重新选择加工工序）')
    estimateItem(item)
  } else if (est) {
    item._estSeq = (item._estSeq || 0) + 1
    item.estimate = est
    item.estimating = false
    item.estimateError = ''
  } else {
    estimateItem(item)
  }
}
function onParamClosed() {
  clearTimeout(previewTimer)
  previewItemCleanup()
  paramItem.value = null
}
function previewItemCleanup() {
  previewLoading.value = false
}

// 监听弹窗表单变化 → 自动重算右侧预估价
watch(
  paramForm,
  () => {
    if (paramVisible.value) schedulePreview(320)
  },
  { deep: true }
)

// ---- 提交保存（只保存零件与图纸，不生成报价单） ----
async function submitAll() {
  const list = selectedItems.value
  if (!list.length) {
    ElMessage.warning('请至少勾选一个零件')
    return
  }
  for (const item of list) {
    if (!item.partNo) item.partNo = genPartNo()
  }
  submitting.value = true
  const created = []
  try {
    for (let idx = 0; idx < list.length; idx++) {
      const item = list[idx]
      submitText.value = `正在保存（${idx + 1}/${list.length}）：${item.name}`
      const payload = {
        part_no: item.partNo,
        name: item.name,
        category: item.spec.category || 'CNC',
        material_id: item.spec.material_id || null,
        drawing_no: item.stem,
        revision: 'A',
        length_mm: item.dims.length_mm,
        width_mm: item.dims.width_mm,
        height_mm: item.dims.height_mm,
        weight_kg: item.spec.weight_kg ?? null,
        description: item.spec.remarks || null,
        // 加工参数随零件档案一起保存，供编辑页参数区展示与重新估价
        tolerance_grade: item.spec.tolerance_grade || 'none',
        surface_treatment: item.spec.surface_treatment || 'NONE',
        surface_color: item.spec.surface_color || null,
        surface_gloss: item.spec.surface_gloss || null,
        appearance: item.spec.appearance || 'STANDARD',
        thread: !!item.spec.thread,
        laser_mark: !!item.spec.laser_mark,
        quantity: Math.max(1, Number(item.spec.quantity) || 1),
        ...blankPayload(item.spec),
        process_plan: item.spec.process_plan?.length
          ? item.spec.process_plan.map((p) => ({
              process_name: p.process_name,
              hours: Number(p.hours) || 0,
            }))
          : null,
      }
      const { data: part } = await api.post('/parts', payload)

      // 上传图纸：3D 优先
      const ordered = [...item.files].sort((a, b) => {
        const w = (f) => (f.kind === '3D' ? 0 : 1)
        return w(a) - w(b)
      })
      let uploaded = 0
      let lastErr = ''
      for (const f of ordered) {
        const fd = new FormData()
        fd.append('file', f.file)
        try {
          await api.post(`/drawings/${part.id}`, fd, { timeout: 180000 })
          uploaded += 1
        } catch (e) {
          lastErr = e.response?.data?.detail || e.message || '上传失败'
        }
      }
      if (ordered.length && !uploaded) {
        throw new Error(`零件「${item.name}」创建成功，但图纸上传失败：${lastErr || '未知错误'}`)
      }
      created.push({ part, uploaded })
    }
    ElMessage.success(`已保存 ${created.length} 个零件`)
    router.push('/parts')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '提交失败')
    if (created.length) {
      ElMessage.warning(`已成功保存 ${created.length} 个零件，其余因错误中断，请到「零件档案」查看`)
    }
  } finally {
    submitting.value = false
    submitText.value = ''
  }
}

function goBack() {
  router.push('/parts')
}

// ---- AI 估价区间（把 3D/2D 解析参数 JSON 发给大模型，返回整数区间） ----
function aiRangeTitle(r) {
  if (!r) return ''
  const bits = []
  if (r.reason) bits.push(r.reason)
  for (const x of r.risks || []) bits.push('风险：' + x)
  return bits.join('\n')
}

function buildAiRangePayload(row) {
  const s = row.spec
  const parsed = {
    files: row.files.map((f) => ({
      name: f.file?.name || '',
      kind: f.kind,
      source_type: f.sourceType,
      parse_ok: f.parseOk,
      summary: f.summaryText || '',
      error: f.parseOk ? '' : f.error || '',
    })),
    dims: row.dims,
    volume_mm3: row.volume_mm3,
    surface_area_mm2: row.surface_area_mm2,
    annotations: row.annotations.slice(0, 160).map((a) => ({
      annotation_type: a.annotation_type,
      raw_text: a.raw_text,
      normalized_value: a.normalized_value,
      normalized_text: a.normalized_text,
      unit: a.unit,
    })),
    features: row.features.slice(0, 120).map((f) => ({
      feature_type: f.feature_type,
      feature_name: f.feature_name,
      value_num: f.value_num,
      unit: f.unit,
    })),
    parsed_suggested: row.parsedSuggested || {},
  }
  const spec = {
    material_code: s.material_code || null,
    material_name: s.material_name || null,
    surface_treatment: s.surface_treatment || 'NONE',
    surface_color: s.surface_color || null,
    surface_gloss: s.surface_gloss || null,
    tolerance_grade: s.tolerance_grade || null,
    appearance: s.appearance || null,
    thread: !!s.thread,
    laser_mark: !!s.laser_mark,
    category: s.category || 'CNC',
    quantity: Number(s.quantity) || 1,
    weight_kg: s.weight_kg ?? null,
    remarks: s.remarks || null,
  }
  const estimate = row.estimate
    ? {
        quantity: Number(s.quantity) || 1,
        unit_price: row.estimate.unit_price,
        total_price: row.estimate.total_price,
        unit_price_low: row.estimate.unit_price_low,
        unit_price_high: row.estimate.unit_price_high,
        breakdown: (row.estimate.breakdown || []).slice(0, 12),
      }
    : null
  return { parsed, spec, estimate }
}

async function runAiRange(row) {
  if (!row || row.aiRangeLoading) return
  row.aiRangeLoading = true
  try {
    const { data } = await api.post('/ai/price-range', buildAiRangePayload(row), { timeout: 180000 })
    row.aiRange = data
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || 'AI 估价失败')
  } finally {
    row.aiRangeLoading = false
  }
}

onMounted(() => {
  loadBase()
  window.addEventListener('focus', onWindowFocus)
})
onBeforeUnmount(() => {
  window.removeEventListener('focus', onWindowFocus)
  clearTimeout(previewTimer)
  Object.values(qtyTimers).forEach(clearTimeout)
})
</script>

<style scoped>
.part-new {
  width: 100%;
  max-width: none;
}
.page-head {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 16px;
}
.back-btn {
  color: #606266;
}
.page-title {
  font-size: 20px;
  font-weight: 700;
  color: #1f2d3d;
}
.flow-steps {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #909399;
}
.flow-step i {
  display: inline-flex;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #e4e7ed;
  color: #909399;
  align-items: center;
  justify-content: center;
  font-style: normal;
  font-size: 12px;
  margin-right: 4px;
}
.flow-step.active {
  color: #1769ff;
  font-weight: 600;
}
.flow-step.active i {
  background: #1769ff;
  color: #fff;
}
.flow-step.done {
  color: #67c23a;
}
.flow-step.done i {
  background: #67c23a;
  color: #fff;
}
.flow-sep {
  color: #c0c4cc;
}

.card {
  background: #fff;
  border-radius: 6px;
  padding: 20px 22px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.06);
}
.card-title-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 17px;
  font-weight: 700;
  color: #1f2d3d;
  margin-bottom: 16px;
}
.card-title-bar .bar {
  width: 4px;
  height: 18px;
  background: #1769ff;
  border-radius: 2px;
}

/* 上传区（3D / 2D 双入口） */
.upload-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.upload-zone {
  display: flex;
  flex-direction: column;
  min-width: 0;
  border: 1.5px dashed #d9dde3;
  border-radius: 8px;
  background: #f7f8fa;
  padding: 14px 16px;
  transition: all 0.2s;
}
.upload-zone.zone-3d.dragging {
  border-color: #1769ff;
  background: #f2f7ff;
}
.upload-zone.zone-2d.dragging {
  border-color: #13a34f;
  background: #f2fbf5;
}
.zone-head {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  cursor: pointer;
}
.zone-icon {
  width: 42px;
  height: 42px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 22px;
  flex-shrink: 0;
}
.zone-3d .zone-icon {
  background: #e8f1ff;
  color: #1769ff;
}
.zone-2d .zone-icon {
  background: #e7f7ee;
  color: #13a34f;
}
.zone-title-wrap {
  min-width: 0;
  flex: 1;
}
.zone-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 15px;
  font-weight: 700;
  color: #1f2d3d;
}
.zone-fmt {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 8px;
  border-radius: 10px;
}
.zone-3d .zone-fmt {
  background: #e8f1ff;
  color: #1769ff;
}
.zone-2d .zone-fmt {
  background: #e7f7ee;
  color: #13a34f;
}
.zone-desc {
  margin-top: 3px;
  font-size: 12px;
  color: #909399;
}
.zone-drop {
  margin-top: 12px;
  padding: 20px 12px;
  background: #fff;
  border: 1px solid #eef0f3;
  border-radius: 6px;
  text-align: center;
  cursor: pointer;
  transition: box-shadow 0.15s;
}
.zone-drop:hover {
  box-shadow: 0 2px 10px rgba(23, 105, 255, 0.1);
}
.zone-2d .zone-drop:hover {
  box-shadow: 0 2px 10px rgba(19, 163, 79, 0.12);
}
.zone-cloud {
  display: block;
  margin: 0 auto 8px;
  font-size: 40px;
  color: #c0c6cf;
  line-height: 1;
}
.pick-btn {
  padding: 0 20px;
  font-size: 14px;
  font-weight: 600;
}
.zone-3d .pick-btn {
  background: #1769ff;
  border-color: #1769ff;
}
.zone-2d .pick-btn {
  background: #13a34f;
  border-color: #13a34f;
}
.zone-drop-hint {
  margin: 8px 0 0;
  font-size: 12px;
  color: #909399;
}
.zone-files {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 150px;
  overflow-y: auto;
}
.zone-file-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding: 6px 8px;
  background: #fff;
  border: 1px solid #eef0f3;
  border-radius: 4px;
  font-size: 12px;
}
.zf-name {
  max-width: 44%;
  flex-shrink: 0;
  color: #303133;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.zf-state {
  flex: 1;
  min-width: 0;
  margin-left: auto;
  color: #909399;
  text-align: right;
  line-height: 1.5;
  word-break: break-all;
  white-space: normal;
}
.zf-err {
  color: #f56c6c;
}
.upload-foot {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 16px;
}
.upload-foot .upload-tip {
  margin-top: 0;
  flex: 1;
}
.upload-next {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
}
.next-info {
  font-size: 13px;
  color: #606266;
}
.next-info b {
  color: #1769ff;
}
.next-btn {
  background: #1769ff;
  border-color: #1769ff;
  font-weight: 600;
}
@media (max-width: 960px) {
  .upload-grid {
    grid-template-columns: 1fr;
  }
  .upload-foot {
    flex-direction: column;
    align-items: stretch;
  }
  .upload-next {
    justify-content: flex-end;
  }
}
.parsing-list {
  margin-top: 14px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  overflow: hidden;
}
.parsing-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  font-size: 13px;
  border-bottom: 1px solid #f2f4f7;
  background: #fff;
}
.parsing-row:last-child {
  border-bottom: none;
}
.pq-name {
  color: #303133;
  font-weight: 500;
}
.pq-state {
  color: #909399;
  margin-left: auto;
}
.spin {
  animation: rot 1s linear infinite;
}
@keyframes rot {
  to {
    transform: rotate(360deg);
  }
}
.upload-tip {
  margin-top: 16px;
  padding: 10px 14px;
  background: #f4f8ff;
  border-radius: 4px;
  font-size: 12px;
  color: #606266;
  display: flex;
  align-items: flex-start;
  gap: 6px;
  line-height: 1.6;
}

/* 列表页 */
.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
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
.file-table {
  border-radius: 8px;
  overflow: hidden;
}
.file-table :deep(th.el-table__cell) {
  background: #f5f7fa;
  color: #303133;
  font-weight: 600;
}
.file-table :deep(.el-table__cell) {
  padding: 8px 0;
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
  width: 78px;
  height: 74px;
  border-radius: 5px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 32px;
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
  font-size: 13px;
  line-height: 1.4;
  word-break: break-all;
}
.file-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 5px;
}
.file-no {
  margin-top: 5px;
  font-size: 12px;
  color: #909399;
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
.upload-empty {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.upload-empty .el-button,
.upload-replace .el-button {
  padding: 0;
  height: auto;
  font-size: 12px;
}
.upload-replace {
  margin-top: 2px;
}
.upload-replace :deep(.el-icon) {
  margin-right: 2px;
}
.anno-line {
  color: #6b7a90;
  line-height: 1.65;
  word-break: break-all;
}
.parse-err {
  color: #e6a23c;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 230px;
}
.param-box {
  position: relative;
  padding: 4px 8px;
  border: 1px solid #e4e9f2;
  border-radius: 6px;
  background: #fafcff;
}
.param-edit {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px 6px;
  margin-bottom: 3px;
}
.param-edit :deep(.el-button + .el-button) {
  margin-left: 0;
}
.param-val {
  font-weight: 600;
  color: #1769ff;
}
.missing {
  color: #e6a23c;
}
.row-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: nowrap;
  white-space: nowrap;
}
.row-actions .el-button {
  margin-left: 0;
}
.qty-cell {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  width: 100%;
}
.qty-btn {
  flex: 0 0 24px;
  width: 24px;
  height: 24px;
}
.qty-input {
  flex: 1 1 auto;
  width: 58px;
  min-width: 0;
}
.qty-input :deep(.el-input__wrapper) {
  padding: 0 4px;
}
.qty-input :deep(.el-input__inner) {
  text-align: center;
  padding: 0;
}
.unit-price {
  font-size: 15px;
  font-weight: 700;
  color: #ff5722;
  white-space: nowrap;
}
.total-price {
  font-size: 15px;
  font-weight: 700;
  color: #ff5722;
  white-space: nowrap;
}
.empty-list {
  padding: 40px 0;
  text-align: center;
  color: #909399;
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
.name-row {
  display: flex;
  gap: 10px;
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
  color: #909399;
  line-height: 1.6;
}
.bd-total {
  margin-top: 12px;
  text-align: right;
  font-size: 13px;
  color: #303133;
}
.bd-total b {
  color: #ff5722;
}
.bd-notes {
  margin-top: 10px;
  font-size: 12px;
  color: #909399;
  line-height: 1.7;
  background: #fafbfc;
  border-radius: 4px;
  padding: 8px 10px;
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
.ai-loading {
  padding: 36px 12px;
  text-align: center;
}
.ai-loading-title {
  margin-top: 12px;
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}
.ai-loading-sub {
  margin-top: 6px;
  font-size: 12px;
  color: #909399;
  line-height: 1.7;
}
.ai-summary {
  background: #f5f9ff;
  border: 1px solid #d9ecff;
  border-radius: 6px;
  padding: 10px 12px;
  margin-bottom: 12px;
}
.ai-sum-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
}
.ai-sum-text {
  margin-top: 6px;
  font-size: 13px;
  color: #303133;
  line-height: 1.7;
  font-weight: 500;
}
.ai-note {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
}
.ai-sec-title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin: 12px 0 6px;
}
.ai-val {
  color: #1769ff;
  font-weight: 600;
}
.ai-flags {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.ai-flag {
  font-size: 12px;
  color: #606266;
  background: #fafafa;
  border-radius: 4px;
  padding: 5px 8px;
  line-height: 1.6;
}
.ai-flag.warn {
  color: #b88230;
  background: #fdf6ec;
}
.ai-disclaimer {
  margin-top: 10px;
  font-size: 12px;
  color: #909399;
  line-height: 1.7;
  background: #f7f9fc;
  border-radius: 4px;
  padding: 8px 10px;
}
.ai-foot {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.range-price {
  font-size: 12px;
  font-weight: 600;
  color: #e6a23c;
  white-space: nowrap;
}
</style>

<style>
/* 参数弹窗内容较长时内部滚动，右侧汇总保持可见 */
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
