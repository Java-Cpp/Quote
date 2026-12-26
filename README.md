# 机加工采购建议价系统

面向约 10 名采购员的内网报价系统，覆盖**车床件、钣金件、CNC 件**三类零件，支持 DWG/STEP/PDF 图纸管理与**确定性成本核算**；已接入豆包大模型，用于**上传图纸 → AI 识图估价**与**AI 问数**，并提供独立的历史采购单价参考模块。

技术栈：**Vue 3 + Element Plus + FastAPI + SQLAlchemy 2.0 + PostgreSQL 18 + 豆包大模型（火山方舟）**。

---

## 一、技术选型

| 层级 | 技术 | 说明 |
|------|------|------|
| 前端 | Vue 3 + Vite + Element Plus | 单页应用，开发端口 5173，`/api` 代理到后端 8000 |
| 后端 | Python 3.12 + FastAPI | REST API，Pydantic v2 校验，JWT 认证 |
| ORM | SQLAlchemy 2.0 | 声明式模型，`Mapped` 类型注解风格 |
| 数据库 | PostgreSQL 18 | 生产库 `quoting`，psycopg2 驱动 |
| 图纸解析 | OCCT（STEP）+ ezdxf/ODA（DWG）+ PyMuPDF/RapidOCR（PDF） | 几何/标注识别 |
| AI | 豆包大模型（OpenAI 兼容接口） | 识图估价、AI 问数；`AI_PROVIDER=mock` 可切占位实现 |
| 向量检索 | PostgreSQL + pgvector | 依据尺寸、重量、体积、批量和表面积检索相似历史采购记录，辅助估算单件采购价 |

**历史价格模块说明**：现有确定性报价逻辑保持不变。新模块把历史采购单的数值特征写入 PostgreSQL `vector(11)`，先用 pgvector L2 距离召回结构接近的记录，再结合材料、表面处理与历史成本拆分计算税外单件参考价。该模块使用结构化数值向量，不是文本语义向量；现有采购单没有真实加工工时，因此结果是采购单价参考，不推断真实工时。完整规则见第九节。

---

## 二、目录结构

```
demo/
├── docs/               # 开工文档（技术选型 / SRS / 数据库表说明 / 数据校准记录）
├── samples/            # 图纸样例（PDF/DWG/STEP）
├── 启动.bat             # 一键启动脚本（Windows）
├── 初始化数据库.bat      # 首次部署初始化脚本
├── 停止服务.bat          # 停止服务脚本
├── backend/            # FastAPI 后端
│   ├── app/
│   │   ├── api/        # 路由：auth / parts / drawings / quotes / ai / pricing / materials / suppliers
│   │   ├── models/     # SQLAlchemy 模型（29 张表）
│   │   ├── schemas/    # Pydantic 请求/响应模型
│   │   ├── services/   # 成本引擎（cost_engine / instant_pricing）/ 历史校准 / 审计
│   │   ├── ai/         # AI 适配层（quote_assist / price_range / ask_data）
│   │   ├── parsers/    # 图纸解析（step / pdf / dwg）
│   │   ├── core/       # 配置 / 安全
│   │   ├── db/         # 引擎 / 会话 / 类型
│   │   └── seed.py     # 初始化脚本（建库 + 种子数据，幂等）
│   ├── alembic/        # 数据库迁移（PostgreSQL 生产用）
│   └── requirements.txt
└── frontend/           # Vue3 前端
    ├── src/views/      # 登录 / 布局 / 零件 / 报价 / 计价配置 / 供应商 / AI 问数等页面
    └── package.json
```

---

## 三、环境要求

| 依赖 | 版本 | 说明 |
|------|------|------|
| Python | 3.12+ | 后端 |
| Node.js | 18+ | 前端 |
| PostgreSQL | 18 | 数据库 |
| npm | 9+ | 前端包管理 |

> 附加（按需）：ODA File Converter（DWG 转 DXF，本机已装 27.11.0）。PostgreSQL 需安装 pgvector 扩展；Windows 可按 pgvector 官方说明用 Visual C++ Build Tools 编译安装。

---

## 四、一键启动（Windows）

双击项目根目录的 **`启动.bat`**，脚本会自动：

1. 检查 Python 环境
2. 安装后端依赖（首次）
3. 启动后端服务（127.0.0.1:8000）
4. 安装前端依赖（首次）+ 启动前端（localhost:5173）
5. 自动打开浏览器

> 首次部署前，先双击 **`初始化数据库.bat`** 完成建库与种子数据（或手动执行 `python -m app.seed`）。

### 演示账号

| 账号 | 密码 | 角色 | 说明 |
|------|------|------|------|
| `buyer` | `buyer123` | 采购员 | 建零件、传图纸、发起报价 |
| `cost` | `cost123` | 成本管理员 | 审核、维护计价配置、发布正式建议价 |
| `admin` | `admin123` | 系统管理员 | 全权限 |

> ⚠️ 首次部署后请务必修改演示账号密码。

---

## 五、手动启动

### 1. 后端

```bash
cd backend
pip install -r requirements.txt

# 配置数据库连接（backend/.env）
# DATABASE_URL=postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/quoting

# 初始化数据库、种子数据并启用 pgvector
python -m app.seed
python -m alembic upgrade head
python -m app.backfill_historical_vectors
# 旧库升级：历史形态枚举 ROD/TUBE/LENGTH → CYLINDER（幂等，--apply 才写库）
python -m app.migrate_shape_to_cylinder --apply

# 启动服务
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> ⚠️ 注意：未加 `--reload` 时，**后端代码改动后需手动重启才生效**；前端 vite 热更新只需刷新浏览器。

### 2. 前端（另开一个终端）

```bash
cd frontend
npm install
npm run dev
```

访问 **http://localhost:5173**（已配置 `/api` 代理到后端 8000 端口）。

---

## 六、核心业务逻辑

### 1. 确定性成本引擎（价格主干）

`app/services/instant_pricing.py`（即时估价）+ `app/services/cost_engine.py` 使用 `Decimal` 精确计算。**AI 不参与最终定价**，只提供参数/工艺建议，最终算价由确定性引擎完成。

### 2. 计费公式（当前生效口径）

```
预估含税单价 = (材料费 + 加工成本 + 表面处理费 + 激光打码费)
                × (1 + 管理费率) × (1 + 利润率) × (1 + 税率)

材料费       = 单件重量 × 材料单价 × (1 + 损耗率)          （元/kg，按规格档或基础价）
               或 计费长度(mm) × 单价(元/mm) × 数量         （「按长度」规格档，元/mm）

加工成本     = 时长(小时) × 时薪 × 公差系数 × 外观系数       （每道工序填时长，整批一次不乘数量）
               有螺纹时再 × 螺纹系数

表面处理费   = max(整单最低收费(元), 单价(元/kg) × 单件重量) + 颜色/光泽加价

激光打码费   = 激光打码单价(元/件) × 数量                    （仅选「是否激光打码：是」时计入）

管理费 = 成本小计 × 管理费率；利润 = (成本小计 + 管理费) × 利润率；
税额   = (成本小计 + 管理费 + 利润) × 税率（含税口径）
```

**关键口径：**

- **加工时长模式**：加工工序采用「时长(小时) × 时薪」计费，采购员在「加工工序」里手动填每个工序的加工时长；**加工是对整批零件一次性的，不乘数量**（摊到单件）。
- **系数作用位置**：公差系数、外观系数、螺纹系数都**乘在加工费（时薪）上**，不乘到总价；材料费、表面处理费、激光打码费不受这些系数影响。
- **公差等级三档**：`无（none，系数 ×1，图纸获取不到信息时默认）` / `中等级（m，×1.4）` / `精密级（precision，×2.0）`。
- **螺纹系数**：无螺纹按 ×1；有螺纹时加工费 × 螺纹系数（计价配置 → 螺纹系数 Tab，默认 1.0 = 不上浮）。
- **表面处理最低收费**：`min_fee` 是**整单固定最低收费（元）**，不是「元/件」。
- **未选择加工工序时不计算加工成本**（不自动按加工类型带入默认工艺路线）。

### 3. 六大计价因子（可启停）

六个影响最终价格的因素，可在「计价配置」页面整体启用/停用：**基本费率、工艺路线与工时、公差等级、外观要求、表面处理、激光打码**。停用后该因素整体不计入（费用类不计费，系数类按 1.0）。

### 4. 计价配置管理（`/pricing-config`）

| Tab | 可维护内容 |
|-----|-----------|
| 基本费率 | 管理费用率、利润率、增值税率（%）及各自启用/停用开关 |
| 螺纹系数 | 螺纹系数（有螺纹时加工费 × 此系数；无螺纹按 ×1） |
| 激光打码 | 单价（元/件，默认 ¥1.00）+ 启用/停用开关 |
| 工艺路线与工时 | 各加工类型的工序：时薪(元/h)、装夹/编程(min)、单件节拍(min)、排序、启停 |
| 公差等级 | 档位名称、公差范围、粗糙度、设备、工时系数、启停、增删 |
| 外观要求 | 名称、工时系数、启停、增删 |
| 表面处理 | 单价(元/kg)、整单最低收费(元)、颜色/光泽及加价、启停、增删 |

### 5. 审批状态机

```
DRAFT(待补充) → PENDING_PROCESS(待工艺审核) → PENDING_COST(待成本审核)
  → CONFIRMED(已确认) → PUBLISHED(已发布) / VOID(已作废)
```

### 6. 图纸解析适配器

- **STEP**（OCCT）：包围盒、体积、表面积、拓扑计数、面分类、孔位/轴特征候选。
- **DWG**（ODA File Converter + ezdxf）：单位、包围盒、实体统计、标注、孔/轴候选。
- **PDF**（PyMuPDF + RapidOCR）：文字层、标注抽取（尺寸/公差/材料/粗糙度/螺纹/热处理/表面处理/形位公差/技术要求），文字稀少时自动 OCR。

### 7. AI 接入（豆包大模型）

- **AI 识图估价**（`POST /api/ai/drawing-quote`）：上传 2D/3D 图纸 → 多模态模型识别参数（材料/表面处理/公差/外观/螺纹/重量/加工类型）+ 工艺路线与工时建议 → 人工勾选应用 → 确定性引擎算价。
- **AI 问数**（`POST /api/ai/ask`）：自然语言 → 白名单只读 SQL → 校验执行 → 中文回答。
- **AI 配置**（`/ai-config`）：四类提示词在线维护（区间总价 / 识图建议 / 问数 SQL / 问数总结）。
- 配置在 `backend/.env`（`AI_PROVIDER` / `AI_API_BASE` / `AI_API_KEY` / `AI_MODEL_NAME` 等），默认对接火山方舟豆包。

### 8. 历史数据与供应商

- **历史成交成本拆分**：111 笔成交（鹏顺 77 / 宗铭钣金 34）未税单价拆为材料费 + 表面处理费 + 加工费，数据入库 `purchase_orders`。
- **供应商管理**（`/suppliers`）与**成交明细**（`/deals`）：供应商档案维护、成本结构对比、成交明细查询导出。
- **历史采购价建议**（`/history-price`）：上传 PDF/STEP/DWG/DXF 图纸做预解析，按机加 S / 钣金 BJ / 大件 DX、材料、尺寸/重量、表面处理和批量检索相似历史成交；参考历史未税单价，并按当前材料费和表面处理费与历史拆分值的差额调整。结果仅供采购参考，不创建原报价任务；历史成本拆分包含估算项，不能视作供应商真实工时。**完整匹配规则见第九节「历史采购价建议规则」。**

---

## 七、数据库表说明（29 张表）

按模块归类，简单说明每张表的用途：

### 用户与权限

| 表名 | 用途 |
|------|------|
| `users` | 用户账号（用户名、密码哈希、显示名、邮箱、启停） |
| `roles` | 角色定义（采购员 / 成本管理员 / 系统管理员） |
| `user_roles` | 用户-角色多对多关联表 |

### 材料与成本基础

| 表名 | 用途 |
|------|------|
| `materials` | 材料档案（牌号、密度、基础单价元/kg、损耗率、启停） |
| `material_spec_tiers` | 材料规格价目档位（材料+形态+规格区间 → 单价，元/kg 或元/mm） |
| `processes` | 工序定义（编码、名称、类别、默认参数） |
| `machine_rates` | 设备费率（设备名、时薪、人工费率、生效期、地区） |
| `cost_rules` | 成本规则（规则编码、版本、参数、生效期、状态） |

### 计价配置

| 表名 | 用途 |
|------|------|
| `pricing_params` | 全局费率参数（管理费率/利润率/税率/激光打码单价/螺纹系数，key-value + 启停） |
| `process_route_presets` | 加工工序库（分类、工序名、时薪、装夹/节拍分钟、排序、启停） |
| `tolerance_grade_configs` | 公差等级档（无/中等级/精密级，工时系数、公差范围、粗糙度、设备） |
| `appearance_configs` | 外观要求档（常规/无毛刺/无划伤，工时系数） |
| `surface_treatment_configs` | 表面处理工艺（单价元/kg、整单最低收费、颜色/光泽加价） |
| `pricing_factor_switches` | 六大计价因子总开关 |

### 零件与图纸

| 表名 | 用途 |
|------|------|
| `parts` | 零件主档（编号、名称、类别、材料、尺寸、重量、加工参数、毛坯规格、数量） |
| `drawings` | 图纸文件（文件名、格式、存储键、解析状态、解析器） |
| `drawing_pages` | 图纸页面（页码、尺寸、预览、原始抽取数据） |
| `drawing_features` | 图纸特征（孔位/轴等几何特征，带置信度） |
| `drawing_annotations` | 图纸标注（尺寸/公差/材料/螺纹/表面处理等，带归一化值与置信度） |

### 报价

| 表名 | 用途 |
|------|------|
| `quote_records` | 报价记录（报价号、成本构成、基准价/建议价、状态、规则版本） |
| `process_routes` | 报价的工艺路线（工序快照、装夹/节拍、批量、置信度） |
| `process_costs` | 报价的工序成本明细（成本类型、数量、单价、金额、公式快照） |

### 供应商与历史数据

| 表名 | 用途 |
|------|------|
| `suppliers` | 供应商档案（编码、名称、地区、能力标签、启停） |
| `supplier_quotes` | 供应商报价单（单价、含税、交期、有效期） |
| `purchase_orders` | 采购订单 / 历史成交（含成本拆分：材料费/表面处理费/加工费） |
| `historical_prices` | 历史价格样本（用于历史校准，含特征向量） |

### pgvector 历史价格检索

- `historical_prices.embedding` 保存 11 维归一化数值特征：三边尺寸（或圆柱直径/长度，占前 3 维）、重量、体积、采购批量、表面积，以及 4 个恒 0 的软特征占位维（形态/公差/外观/螺纹，交由精排层处理）；原始可读参数同时保存在 `feature_vector` JSON 中。向量各维编码规则见第九节。
- 迁移 `20261223_01` 创建 PostgreSQL `vector` 扩展、向量列、来源采购单唯一索引和 HNSW L2 索引。回填脚本按 `purchase_orders` 幂等生成向量。
- 业务键（迁移 `20261226_01`）：供应商引用统一用可读编码 `supplier_code`（`SUP-PS` 鹏顺 / `SUP-ZM` 宗铭钣金，外键指向 `suppliers.supplier_code`，供应商改编码级联更新）；`historical_prices` 的来源采购记录用可读组合键 `source_order_no`（采购单号，如 `POD-261203-32767`）+ `part_no`（料号），不再存 UUID；`purchase_orders` 对 `(order_no, part_no)` 建唯一约束（一条采购记录 = 单号 + 料号）。
- 新导入采购历史时，`python -m app.import_history` 会同步向量；如果直接编辑数据库，需再次执行 `python -m app.backfill_historical_vectors`。
- 查询按 `S / BJ / DX` 类别过滤，取最近的 30 条税外 CNY 记录，再按向量距离、材料、表面处理等信息重排并计算单件参考区间。
- 历史表里若没有有效工时，向量只用于找相似零件和历史价格，不代表加工时长或真实加工成本。

### AI 与审计

| 表名 | 用途 |
|------|------|
| `ai_analysis` | AI 调用记录（任务类型、模型、提示词版本、输入摘要、输出、状态） |
| `ai_prompt_configs` | AI 提示词配置（四类任务、系统提示词、启用状态、版本） |
| `audit_logs` | 审计日志（操作、实体、前后数据、IP、操作人） |

---

## 八、API 概览

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/auth/login` | 登录（获取 JWT） |
| GET/POST | `/api/parts` | 零件列表 / 新建 |
| GET/PATCH/DELETE | `/api/parts/{id}` | 零件详情 / 编辑 / 删除 |
| GET/POST/PATCH/DELETE | `/api/materials` | 材料列表 / 新增 / 调价 / 删除 |
| GET/POST/PATCH/DELETE | `/api/materials/{id}/tiers` | 材料规格档位管理 |
| GET | `/api/pricing/options` | 参数化估价选项（公差/外观/表面处理/加工类别） |
| GET | `/api/pricing/config` | 计价配置总览 |
| PATCH | `/api/pricing/factors/{code}` | 启停计价因子 |
| PATCH | `/api/pricing/config/params` | 修改费率参数（含螺纹系数、启停开关） |
| POST/PATCH/DELETE | `/api/pricing/config/routes[/{id}]` | 工艺路线增删改 |
| POST/PATCH/DELETE | `/api/pricing/config/tolerances[/{code}]` | 公差等级增删改 |
| POST/PATCH/DELETE | `/api/pricing/config/appearances[/{code}]` | 外观要求增删改 |
| POST/PATCH/DELETE | `/api/pricing/config/surfaces[/{code}]` | 表面处理增删改 |
| POST | `/api/drawings/preview-parse` | 上传前预览解析（不落库） |
| POST | `/api/drawings/{part_id}` | 上传图纸 |
| POST/GET | `/api/drawings/{id}/parse[/-result]` | 解析图纸 / 查看结果 |
| POST | `/api/quotes/estimate` | 即时估价（不落库，返回成本明细与公式） |
| POST | `/api/quotes/instant` | 生成 DRAFT 报价 |
| POST | `/api/quotes` | 创建报价 |
| POST | `/api/quotes/{id}/publish` | 发布正式建议价 |
| POST | `/api/ai/drawing-quote` | AI 识图估价 |
| POST | `/api/ai/ask` | AI 问数 |
| GET/PUT/POST | `/api/ai/prompts[/{code}/reset]` | AI 提示词配置 |
| GET | `/api/history/deals` | 历史成交明细 |
| POST | `/api/history/price-recommendation` | 按图纸参数检索相似历史采购价并返回参考区间 |
| GET | `/api/suppliers` | 供应商列表 |
| GET | `/api/suppliers/overview` | 供应商数据总览 |

完整 OpenAPI 文档：启动后访问 **http://127.0.0.1:8000/docs**

---

## 九、历史采购价建议规则

历史采购价建议（`POST /api/history/price-recommendation`）基于 pgvector 结构化数值向量做相似历史成交召回，再经结构化精排与价格加权，输出税外单件参考价。核心实现位于 `app/services/history_recommendation.py` 与 `app/services/feature_vectors.py`。

### 1. 整体流程

```
上传图纸预解析 → 提取目标参数 → 构建 11 维特征向量
  → pgvector L2 距离粗召回（Top 30）
  → 结构化精排（相似度 = 0.70×向量分 + 0.30×精排分）
  → 保留相似度 ≥ 0.90 的候选，取前 5 名
  → 按未税单价加权估算参考价（区间）
```

### 2. 11 维特征向量

| 维度 | 含义 | 编码方式 |
|------|------|----------|
| 0–2 | 尺寸（三边或直径/长度） | 按形态分两种编码，log 归一（cap 1000mm） |
| 3 | 重量 | log 归一（cap 100kg） |
| 4 | 体积 | log 归一（cap 10⁹ mm³），方形件/回转体置空 |
| 5 | 批量 | 恒 0（数量不参与相似度，折扣在定价层处理） |
| 6 | 表面积 | log 归一（cap 10⁷ mm²） |
| 7 | 形态 | 恒 0（已由尺寸编码方式隐式体现） |
| 8 | 公差 | 恒 0（软特征，交精排层处理） |
| 9 | 外观 | 恒 0（同上） |
| 10 | 螺纹 | 恒 0（同上） |

**尺寸维按形态分两种编码（前 3 维）：**

- **圆柱类 CYLINDER**（圆棒/圆管/按长度统一为一类）：`[直径, 长度, 0]`，直径与长度语义分开编码，两者不互换。
- **方件/板件 SQUARE**：三边**降序**排列（长/宽/高语义无关，降序保证形状不变性）。

**关键置空规则（避免向量错位导致"明明有零件却匹配不到"）：**

- 圆柱类：体积、表面积与「直径×长度」强冗余，历史侧与目标侧**统一置空**。
- 方形件：历史回填时体积全为空，目标带 STEP 时能算出体积，为避免第 5 维错位，**方形件体积维统一置空**（规模区分度由表面积维承担，两侧均有值）。
- 不规则件：历史侧体积有值（展开料体积），**保留体积维**。
- 公差/外观/螺纹不进向量：软差异若按 0/0.5/1 硬档位进向量，会让「精度 vs 无公差」贡献与直径差 10 倍等效的距离，几何一致零件因标注不同就相似度暴跌；这些交由精排层软加权处理。

### 3. 形态语义与防御推断

匹配语义层形态只有三类（`CYLINDER` / `SQUARE` / `IRREGULAR`）。原 `ROD`（圆棒）/ `TUBE`（圆管）/ `LENGTH`（按长度）统一折叠为 **`CYLINDER` 圆柱类**——毛坯都是「Φ直径 × 长度」语义，仅成品是否空心/带孔不同，由重量维（同尺寸圆管更轻）与孔特征体现，不再区分三套枚举，避免同一几何出现多种形态值。

| 形态档 | 归并结果 |
|--------|----------|
| 圆柱类 CYLINDER（旧 ROD / TUBE / LENGTH） | 圆柱档（直径 × 长度语义）；`_shape_key` 把旧枚举与中文说法（圆/圆棒/圆管/按长度…）统一归一 |
| 方件 SQUARE（板件已并入） | 方件档（三边尺寸语义） |
| 不规则 IRREGULAR / 未知 | 无可靠尺寸语义，尺寸维统一置空 |

> 注意：**计价域不合并**——`parts.blank_shape`、`material_spec_tiers.shape` 仍保留 `ROD`（高+直径）/ `TUBE`（高+外径+内径）/ `LENGTH`（按米计价）三套枚举，供毛坯规格与材料费档位使用；历史价表单/接口传旧值也会在匹配层自动归一为 `CYLINDER`。

**`infer_effective_shape` 统一形态推断**（向量层与精排层共用，保证两层一致）：

1. `weight_basis` 文本含「Φ直径×L长度」语义 → `CYLINDER`；
2. `shape` 本身是圆柱类（`CYLINDER`，或旧值 `ROD`/`TUBE`/`LENGTH` 经归一）→ 保持；
3. 否则若 dims 呈「两短一长」且两个短边相等/接近（圆柱 bbox 特征，如 `[6,6,110]`），**判为 `CYLINDER`**——即使 AI/规则误判成 SQUARE，也按圆柱类编码；
4. 其余返回归一化后的 shape。

> 关键：不规则件的「置空尺寸」必须在「两短一长防御推断」**之后**执行，否则误判 IRREGULAR 的圆柱件尺寸被提前清空，防御推断失效、尺寸维错位。

**3D 实测校正 AI 形态/尺寸**（`history_parse_assist._reconcile_geometry_with_3d`）：AI 识图可能凭空补出图纸/模型上不存在的数值（如 3D 包围盒 6×110×6 的圆柱被 AI 报成 110×30×6 的方件）。3D 包围盒与体积是实测值，优先级高于 AI 推断——若包围盒「两短一长且两短接近」且体积接近实心圆柱（含孔/倒角可略小）或明显小于方料体积，则强制形态 `CYLINDER`、尺寸改写为 `Φ短边 × L长边`；非圆柱时若 AI 三边与包围盒偏差超 10%，直接用 3D 包围盒。前端 `HistoryPriceQuote.vue` 同理：有 3D 尺寸时 AI 尺寸仅在 ±10% 内一致才采用（否则保留 3D 实测尺寸），3D 包围盒满足圆柱特征时形态直接置 `CYLINDER`。

### 4. 粗筛（硬过滤）

向量召回前先按以下条件过滤，不一致直接排除：

- **类别**：S（机加）/ BJ（钣金），前缀匹配。
- **材料**：不一致排除；历史件缺材料字段时不排除（保留召回兜底）。
- **表面处理**：不一致排除；历史件缺该字段时不排除。
- **质量**：`quality_flag == VALID`、`currency == CNY`、`unit_price > 0`、已向量化（`embedding` 非空）。

### 5. 精排层结构化相似度

对 Top 30 候选逐条计算结构化相似度，权重只对「双方都有值」的因子归一化：

| 因子 | 权重 | 判定方式 |
|------|------|----------|
| 形态 | 0.20 | 同档（CYLINDER / SQUARE / IRREGULAR）=1.0；跨类=0.0 |
| 加工工序 | 0.22 | 集合 Jaccard 系数 |
| 公差 | 0.18 | 有序距离（none/m/precision → 0/0.5/1），历史侧为 none/空时跳过（回填占位值，非真实无公差） |
| 外观 | 0.14 | 有序距离（STANDARD/NO_BURR/NO_SCRATCH → 0/0.5/1），历史侧为空/STANDARD 时跳过 |
| 螺纹 | 0.04 | 精确 0/1 |
| 激光打码 | 0.02 | 精确 0/1 |

**综合相似度** = `0.70 × 向量分 + 0.30 × 精排分`，其中向量分 = `1 / (1 + L2距离)`。

### 6. 价格估算

- **保留阈值**：仅保留综合相似度 ≥ 0.90 的候选，取前 5 名（不足则按可用数量）。
- **方案 A（精确命中）**：最高相似度 ≥ 0.99，直接采用最相似单条的未税单价（避免被低价记录稀释），`confidence = HIGH`。
- **方案 B（加权估算）**：对 Top 候选按「未税单价 + 相似度权重」做加权分位数：
  - `unit_price_excl_tax` = 加权中位数（P50）；
  - `unit_price_low` = P25，`unit_price_high` = P75。
- **含税换算**：历史含税单价先按税率折成未税再参与计算；历史含税价优先取 `cost_basis.price_incl_tax`，缺失时按「未税单价 × (1+税率)」反推。
- **置信度**：`HIGH`（候选 ≥ 4 且平均相似度 ≥ 0.72）/ `MEDIUM`（≥ 2 且 ≥ 0.45）/ `LOW`。
- **材料费/表面处理费差额调整**：返回当前材料费、表面处理费（由确定性引擎 `estimate_spec` 按当前参数计算，除以数量取单件值），供前端对照历史拆分值做差额调整；**不直接参与最终单价的加权公式**。

> 结果仅供采购参考；历史成本拆分含估算项，历史加工余额含供应商管理费与利润，不能视作真实工时或加工成本。

---

## 十、验收口径提醒

开工文档中的精度指标（CAD 解析 ≥99%、建议价 MdAPE ≤10% 等）均为**建议目标**，需真实图纸与成交数据回测验证，当前系统未承诺达到。
