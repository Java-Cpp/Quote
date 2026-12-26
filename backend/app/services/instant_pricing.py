"""采购员参数化即时估价（新建零件页 → 选择加工参数 → 系统预估价）。

说明：
- 复用确定性成本引擎（Decimal 计算），不引入 AI 推断价格；
- 费率来自内置 V1-即时估价 预设：材料单价、工艺路线、公差/外观系数、表面处理单价；
- 输出包含成本明细与计算输入快照，便于后续成本管理员复核 / 迁移到正式成本规则表。
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.cost_base import Material
from app.models.pricing_config import (
    AppearanceConfig,
    PricingFactorSwitch,
    PricingParam,
    ProcessRoutePreset,
    SurfaceTreatmentConfig,
    ToleranceGradeConfig,
)
from app.services.cost_engine import cost_engine
from app.services.spec_dims import (
    PRIMARY_DIM,
    actual_dims_label,
    get_tier_dims,
    is_open_range,
    normalize_shape,
    tier_label as _format_tier_label,
    tier_matches,
)

RULE_VERSION = "V1-INSTANT"
Q2 = Decimal("0.01")
D = Decimal

# ---- 材料单价（元/kg，V1 预设；代码中可维护，后续可迁到 cost_rules） ----
MATERIAL_PRICES: dict[str, Decimal] = {
    "Q235": D("5.2"),
    "45#": D("6.8"),
    "40Cr": D("8.5"),
    "6061-T6": D("26.0"),
    "6061": D("26.0"),
    "7075-T6": D("36.0"),
    "7075": D("36.0"),
    "5052": D("24.0"),
    "304": D("21.0"),
    "SUS304": D("21.0"),
    "316L": D("28.0"),
    "316": D("28.0"),
    "H62": D("48.0"),
    "T2": D("62.0"),
    "POM": D("18.0"),
    "ABS": D("14.0"),
}
GROUP_FALLBACK_PRICE: dict[str, Decimal] = {
    "铝合金": D("26.0"),
    "不锈钢": D("22.0"),
    "铜合金": D("50.0"),
    "塑料": D("16.0"),
    "合金钢": D("7.0"),
    "碳钢": D("6.0"),
}
DEFAULT_PRICE = D("8.0")
SCRAP_RATE = D("0.08")  # 材料损耗率（下料/夹持余量）

# ---- 公差等级（含「无」档，图纸未标注公差时默认，系数 1.0） ----
# 无（图纸未标注公差）：默认档，图纸获取不到信息时选用，工时系数 1.0
# 中等级（一般机加）：±0.05~±0.1mm、Ra1.6~3.2、CNC三轴/数控车，工时系数 1.2~1.6 取 1.4
# 精密级：±0.01~±0.05mm、Ra0.8~1.6、精镗/磨/慢走丝，工时系数 1.6~2.4 取 2.0
TOLERANCE_GRADES: list[dict[str, Any]] = [
    {
        "code": "none",
        "name": "无（图纸未标注公差）",
        "factor": 1.0,
        "tolerance_range": "",
        "roughness": "—",
        "equipment": "—",
    },
    {
        "code": "m",
        "name": "中等级（±0.05~±0.1mm / Ra1.6~3.2）",
        "factor": 1.4,
        "tolerance_range": "±0.05 ~ ±0.1mm",
        "roughness": "Ra 1.6 ~ 3.2",
        "equipment": "CNC 三轴、数控车",
    },
    {
        "code": "precision",
        "name": "精密级（±0.01~±0.05mm / Ra0.8~1.6）",
        "factor": 2.0,
        "tolerance_range": "±0.01 ~ ±0.05mm",
        "roughness": "Ra 0.8 ~ 1.6",
        "equipment": "精镗、磨、慢走丝",
    },
]
TOLERANCE_MAP = {t["code"]: t for t in TOLERANCE_GRADES}
# 旧数据 / 旧图纸标准兼容：f 级按精密级计，c/v 级按中等级计
TOLERANCE_MAP["f"] = TOLERANCE_MAP["precision"]
TOLERANCE_MAP["c"] = TOLERANCE_MAP["m"]
TOLERANCE_MAP["v"] = TOLERANCE_MAP["m"]

# ---- 外观要求 ----
APPEARANCES: list[dict[str, Any]] = [
    {"code": "STANDARD", "name": "常规外观", "factor": 1.00},
    {"code": "NO_BURR", "name": "无毛刺", "factor": 1.06},
    {"code": "NO_SCRATCH", "name": "无划伤/无磕碰", "factor": 1.12},
]
APPEARANCE_MAP = {a["code"]: a for a in APPEARANCES}

# ---- 表面处理（按重量计费：单价 元/kg × 单件重量kg × 数量，含整单最低收费(元)；颜色/光泽附加费） ----
# 单价口径：元/kg（依据公司表面处理价目表校准，2026-12-22 由「元/dm² × 面积」改为「元/kg × 重量」）
SURFACE_TREATMENTS: list[dict[str, Any]] = [
    {
        "code": "NONE", "name": "表面不做处理",
        "per_kg": 0.0, "min_fee": 0.0,
        "colors": [], "glosses": [],
    },
    {
        "code": "SANDBLAST_ANODIZE", "name": "喷砂+普通阳极氧化",
        "per_kg": 8.0, "min_fee": 1.0,
        "colors": ["本色", "银白", "黑色"], "glosses": ["哑光", "亮光"],
        "color_extra": {"银白": 0.0, "黑色": 2.0}, "gloss_extra": {"亮光": 1.0},
        "default_color": "本色", "default_gloss": "哑光",
        "note": "公司价目表：喷砂氧化大件 白 8 / 黑 10 元/kg，小件最低 1 元（整单最低收费）",
    },
    {
        "code": "HARD_ANODIZE", "name": "硬质阳极氧化",
        "per_kg": 18.0, "min_fee": 1.0,
        "colors": ["本色", "黑色"], "glosses": ["哑光"],
        "color_extra": {"黑色": 2.0}, "gloss_extra": {},
        "default_color": "本色", "default_gloss": "哑光",
        "note": "公司价目表：硬质氧化 18 元/kg；整单最低收费 1 元",
    },
    {
        "code": "BLACK_OXIDE", "name": "发黑处理",
        "per_kg": 2.0, "min_fee": 1.0,
        "colors": [], "glosses": ["哑光"],
        "color_extra": {}, "gloss_extra": {},
        "default_color": "", "default_gloss": "哑光",
        "note": "公司价目表：发黑 2 元/kg；整单最低收费 1 元",
    },
    {
        "code": "ZINC_PLATE", "name": "镀锌",
        "per_kg": 3.0, "min_fee": 1.0,
        "colors": ["蓝白锌", "彩锌"], "glosses": ["亮光"],
        "color_extra": {"彩锌": 1.0}, "gloss_extra": {},
        "default_color": "蓝白锌", "default_gloss": "亮光",
        "note": "公司价目表无此工艺，单价沿用原值（元/kg），整单最低收费 1 元，请在计价配置核对",
    },
    {
        "code": "NICKEL_PLATE", "name": "镀镍（含化学镍）",
        "per_kg": 5.0, "min_fee": 1.0,
        "colors": [], "glosses": ["哑光", "亮光"],
        "color_extra": {}, "gloss_extra": {},
        "default_color": "", "default_gloss": "哑光",
        "note": "公司价目表无此工艺，单价沿用原值（元/kg），整单最低收费 1 元，请在计价配置核对",
    },
    {
        "code": "CHROME_PLATE", "name": "镀铬",
        "per_kg": 3.0, "min_fee": 2.0,
        "colors": [], "glosses": ["亮光"],
        "color_extra": {}, "gloss_extra": {},
        "default_color": "", "default_gloss": "亮光",
        "note": "公司价目表：特大件 3 元/kg，大/中/小件 3/2.5/2 元；按 kg 计 3 元/kg、整单最低收费 2 元",
    },
    {
        "code": "POWDER_COAT", "name": "喷塑（粉末喷涂）",
        "per_kg": 3.0, "min_fee": 0.0,
        "colors": ["哑光黑", "灰白", "可定制"], "glosses": ["哑光", "亮光"],
        "color_extra": {"可定制": 3.0}, "gloss_extra": {},
        "default_color": "哑光黑", "default_gloss": "哑光",
        "note": "公司价目表按面积：钣金喷粉 20 元/m²（按 1mm 钢板 7.85kg/m² 折算≈2.55 元/kg，暂取 3 元/kg，请按实际核对）",
    },
    {
        "code": "BEAD_BLAST", "name": "喷砂处理",
        "per_kg": 2.0, "min_fee": 1.0,
        "colors": [], "glosses": ["哑光"],
        "color_extra": {}, "gloss_extra": {},
        "default_color": "", "default_gloss": "哑光",
        "note": "单价沿用原值（元/kg），整单最低收费 1 元，请在计价配置核对",
    },
    {
        "code": "BRUSHED", "name": "拉丝处理",
        "per_kg": 2.5, "min_fee": 1.0,
        "colors": [], "glosses": ["哑光", "亮光"],
        "color_extra": {}, "gloss_extra": {},
        "default_color": "", "default_gloss": "哑光",
        "note": "单价沿用原值（元/kg），整单最低收费 1 元，请在计价配置核对",
    },
    {
        "code": "PAINT_BAKE", "name": "烤漆",
        "per_kg": 0.0, "min_fee": 0.0,
        "colors": [], "glosses": [],
        "color_extra": {}, "gloss_extra": {},
        "default_color": "", "default_gloss": "",
        "note": "历史数据新增枚举，单价待定（暂按 0），请在计价配置核对后填写",
    },
    {
        "code": "PAINT_SPRAY", "name": "喷漆",
        "per_kg": 0.0, "min_fee": 0.0,
        "colors": [], "glosses": [],
        "color_extra": {}, "gloss_extra": {},
        "default_color": "", "default_gloss": "",
        "note": "历史数据新增枚举，单价待定（暂按 0），请在计价配置核对后填写",
    },
    {
        "code": "PU_COATING", "name": "包胶（PU）",
        "per_kg": 0.0, "min_fee": 0.0,
        "colors": [], "glosses": [],
        "color_extra": {}, "gloss_extra": {},
        "default_color": "", "default_gloss": "",
        "note": "历史数据新增枚举，单价待定（暂按 0），请在计价配置核对后填写",
    },
]
SURFACE_MAP = {s["code"]: s for s in SURFACE_TREATMENTS}

# ---- 加工工序库（按加工类型分组；人工在选择加工参数时选择后才计入加工成本） ----
ROUTE_PRESETS: dict[str, list[dict[str, Any]]] = {
    "CNC": [
        {"process_name": "CNC 铣削", "hourly_rate": 95.0, "setup_minutes": 20, "cycle_minutes": 8},
        {"process_name": "钻孔/倒角", "hourly_rate": 75.0, "setup_minutes": 10, "cycle_minutes": 2},
    ],
    "LATHE": [
        {"process_name": "粗车", "hourly_rate": 80.0, "setup_minutes": 15, "cycle_minutes": 3},
        {"process_name": "精车", "hourly_rate": 90.0, "setup_minutes": 15, "cycle_minutes": 4.5},
    ],
    "SHEET_METAL": [
        {"process_name": "激光下料", "hourly_rate": 70.0, "setup_minutes": 5, "cycle_minutes": 1.2},
        {"process_name": "折弯", "hourly_rate": 70.0, "setup_minutes": 10, "cycle_minutes": 1.5},
    ],
}
THREAD_ROUTE = {"process_name": "攻丝", "hourly_rate": 75.0, "setup_minutes": 5, "cycle_minutes": 2.0}

OVERHEAD_RATE = D("0.15")
PROFIT_RATE = D("0.10")
TAX_RATE = D("0.13")

LASER_MARK_PRICE = D("1.0")

DEFAULT_PARAMS: dict[str, Decimal] = {
    "overhead_rate": OVERHEAD_RATE,
    "profit_rate": PROFIT_RATE,
    "tax_rate": TAX_RATE,
    "laser_mark_price": LASER_MARK_PRICE,
    "thread_factor": D("1.0"),
}
CATEGORY_NAMES: dict[str, str] = {
    "CNC": "CNC 加工",
    "LATHE": "车床件",
    "SHEET_METAL": "钣金件",
    "THREAD": "攻丝",
}

# ---- 影响最终价格的六个因素（可整体启停） ----
# 因子停用：费用类不计费、系数类按 1.0；因子内部明细配置保留，重新启用即生效。
PRICING_FACTORS: list[dict[str, Any]] = [
    {
        "code": "BASIC_RATES",
        "name": "基本费率",
        "description": "管理费率 / 利润率 / 税率逐层计提；停用后三项费用均不计入预估价",
    },
    {
        "code": "ROUTES",
        "name": "工艺路线与工时",
        "description": "加工成本 = 时长(小时) × 时薪；停用后不计加工成本",
    },
    {
        "code": "TOLERANCE",
        "name": "公差等级",
        "description": "工序时薪 × 公差等级系数；停用后系数按 1.0（公差等级仍可记录）",
    },
    {
        "code": "APPEARANCE",
        "name": "外观要求",
        "description": "工序时薪 × 外观要求系数；停用后系数按 1.0（外观要求仍可记录）",
    },
    {
        "code": "SURFACE",
        "name": "表面处理",
        "description": "按单件重量(kg) × 单价 × 数量 / 整单最低收费(元) + 颜色光泽加价；停用后不计表面处理费",
    },
    {
        "code": "LASER_MARK",
        "name": "激光打码",
        "description": "按件计费：单价 × 数量；停用后不计激光打码费（单价与参数选项保留）",
    },
]
FACTOR_CODES: list[str] = [f["code"] for f in PRICING_FACTORS]
FACTOR_NAMES: dict[str, str] = {f["code"]: f["name"] for f in PRICING_FACTORS}


def _active(stmt, col, include_inactive: bool):
    return stmt if include_inactive else stmt.where(col == True)  # noqa: E712


def _table_seeded(db: Session, model) -> bool:
    """表里是否已有配置数据：用于区分「从未初始化」与「全部被停用」。

    - 未初始化（表为空）：回退内置默认值，保证新环境可用；
    - 已初始化但某类配置全部停用：严格按停用处理，不再回退内置默认值。
    """
    try:
        return db.execute(select(model).limit(1)).first() is not None
    except Exception:
        return False


def load_pricing_config(
    db: Session, include_inactive: bool = False
) -> dict[str, Any]:
    """从数据库读取计价配置（费率参数 / 工艺路线 / 公差 / 外观 / 表面处理），缺失时回退内置默认值。

    include_inactive=True 时包含已停用项（用于校验历史零件参数是否合法）。
    全国统一使用同一套全局计价配置，不再按供应商/地区画像覆盖。
    """
    params: dict[str, Decimal] = {k: D(str(v)) for k, v in DEFAULT_PARAMS.items()}
    enabled: dict[str, bool] = {k: True for k in DEFAULT_PARAMS}
    tolerances: list[dict[str, Any]] = [dict(t) for t in TOLERANCE_GRADES]
    appearances: list[dict[str, Any]] = [dict(a) for a in APPEARANCES]
    surfaces: list[dict[str, Any]] = [dict(s) for s in SURFACE_TREATMENTS]
    routes: dict[str, list[dict[str, Any]]] = {k: [dict(r) for r in v] for k, v in ROUTE_PRESETS.items()}
    thread_route: dict[str, Any] | None = dict(THREAD_ROUTE)

    try:
        for row in db.execute(select(PricingParam)).scalars().all():
            if row.key in params:
                params[row.key] = D(str(row.value))
                enabled[row.key] = bool(getattr(row, "is_enabled", True))
    except Exception:
        pass

    # 六大计价因子总开关（表缺失或未初始化时默认全部启用）
    factors: dict[str, bool] = {code: True for code in FACTOR_CODES}
    try:
        for row in db.execute(select(PricingFactorSwitch)).scalars().all():
            if row.code in factors:
                factors[row.code] = bool(row.is_enabled)
    except Exception:
        pass
    # 激光打码：因子开关与参数开关（pricing_params.laser_mark_price.is_enabled）保持一致，
    # 两者任一停用即视为停用（兼容旧数据只写了参数开关的情况）。
    factors["LASER_MARK"] = bool(factors.get("LASER_MARK", True)) and bool(enabled.get("laser_mark_price", True))

    try:
        seeded = _table_seeded(db, ToleranceGradeConfig)
        rows = (
            db.execute(
                _active(select(ToleranceGradeConfig), ToleranceGradeConfig.is_active, include_inactive)
                .order_by(ToleranceGradeConfig.sort_order, ToleranceGradeConfig.code)
            )
            .scalars()
            .all()
        )
        if rows or (seeded and not include_inactive):
            tolerances = [
                {
                    "code": r.code,
                    "name": r.name,
                    "factor": float(r.factor),
                    "tolerance_range": r.tolerance_range,
                    "roughness": r.roughness,
                    "equipment": r.equipment,
                }
                for r in rows
            ]
    except Exception:
        pass

    try:
        seeded = _table_seeded(db, AppearanceConfig)
        rows = (
            db.execute(
                _active(select(AppearanceConfig), AppearanceConfig.is_active, include_inactive)
                .order_by(AppearanceConfig.sort_order, AppearanceConfig.code)
            )
            .scalars()
            .all()
        )
        if rows or (seeded and not include_inactive):
            appearances = [{"code": r.code, "name": r.name, "factor": float(r.factor)} for r in rows]
    except Exception:
        pass

    try:
        seeded = _table_seeded(db, SurfaceTreatmentConfig)
        rows = (
            db.execute(
                _active(select(SurfaceTreatmentConfig), SurfaceTreatmentConfig.is_active, include_inactive)
                .order_by(SurfaceTreatmentConfig.sort_order, SurfaceTreatmentConfig.code)
            )
            .scalars()
            .all()
        )
        if rows or (seeded and not include_inactive):
            surfaces = [
                {
                    "code": r.code,
                    "name": r.name,
                    "per_kg": float(r.per_kg),
                    "min_fee": float(r.min_fee),
                    "colors": list(r.colors or []),
                    "glosses": list(r.glosses or []),
                    "color_extra": dict(r.color_extra or {}),
                    "gloss_extra": dict(r.gloss_extra or {}),
                    "default_color": r.default_color,
                    "default_gloss": r.default_gloss,
                    "note": r.note,
                }
                for r in rows
            ]
    except Exception:
        pass

    try:
        seeded = _table_seeded(db, ProcessRoutePreset)
        rows = (
            db.execute(
                _active(select(ProcessRoutePreset), ProcessRoutePreset.is_active, include_inactive)
                .order_by(ProcessRoutePreset.category, ProcessRoutePreset.sort_order, ProcessRoutePreset.process_name)
            )
            .scalars()
            .all()
        )
        if rows or (seeded and not include_inactive):
            grouped: dict[str, list[dict[str, Any]]] = {}
            for r in rows:
                grouped.setdefault(r.category, []).append(
                    {
                        "process_name": r.process_name,
                        "hourly_rate": float(r.hourly_rate),
                        "setup_minutes": float(r.setup_minutes),
                        "cycle_minutes": float(r.cycle_minutes),
                    }
                )
            if include_inactive:
                for cat, items in grouped.items():
                    if cat == "THREAD":
                        thread_route = items[0]
                    else:
                        routes[cat] = items
            else:
                # 配置已初始化：任何加工类型都严格按启停状态取值，全部停用即为空（不再回退内置默认路线）
                for cat in list(routes.keys()):
                    routes[cat] = grouped.get(cat, [])
                for cat, items in grouped.items():
                    if cat != "THREAD" and cat not in routes:
                        routes[cat] = items
                thread_items = grouped.get("THREAD") or []
                thread_route = thread_items[0] if thread_items else None
    except Exception:
        pass

    tolerance_map = {t["code"]: t for t in tolerances}
    # 旧数据 / 旧标准兼容
    if "precision" in tolerance_map:
        tolerance_map.setdefault("f", tolerance_map["precision"])
    if "m" in tolerance_map:
        tolerance_map.setdefault("c", tolerance_map["m"])
        tolerance_map.setdefault("v", tolerance_map["m"])

    return {
        "params": params,
        "enabled": enabled,
        "factors": factors,
        "tolerances": tolerances,
        "appearances": appearances,
        "surfaces": surfaces,
        "tolerance_map": tolerance_map,
        "appearance_map": {a["code"]: a for a in appearances},
        "surface_map": {s["code"]: s for s in surfaces},
        "routes": routes,
        "thread_route": thread_route,
    }


def build_formula(
    cfg: dict[str, Any],
    tax_basis: str = "TAX_INCLUDED",
    category: str | None = None,
    has_routes: bool | None = None,
    has_surface: bool | None = None,
    has_laser_mark: bool | None = None,
    material_billing: str = "WEIGHT",
) -> dict[str, Any]:
    """生成计费公式展示文本（与估价引擎口径一致）。

    原始公式（六个因素全部启用时）：
      预估含税单价 = (材料费 + 加工成本 + 表面处理费 + 激光打码费) × (1 + 管理费率) × (1 + 利润率) × (1 + 税率)
      加工成本 = 时长(小时) × 时薪 × 公差系数 × 外观系数（每道工序填时长，整批一次不乘数量）
      表面处理费 = max(整单最低收费(元), 单价/kg × 单件重量kg × 数量) + 颜色/光泽加价×数量
      材料费 = 单件重量 × 材料单价 × (1 + 损耗率)

    返回：formula（当前生效公式）、formula_original（原始完整公式）、
          formula_detail（逐项口径）、disabled_factors（已停用因子名称）。
    """
    params = cfg["params"]
    enabled = cfg.get("enabled") or {}
    factors = cfg.get("factors") or {}
    factor_on = {code: bool(factors.get(code, True)) for code in FACTOR_CODES}
    rates_on = factor_on["BASIC_RATES"]
    fee_on = {
        k: bool(enabled.get(k, True)) and rates_on
        for k in ("overhead_rate", "profit_rate", "tax_rate")
    }

    def _pct(key: str) -> str:
        return f"{float(params[key]) * 100:g}%"

    # 加工成本 / 表面处理是否实际参与本次计算
    if has_routes is None:
        if category:
            has_routes = bool((cfg.get("routes") or {}).get(category))
        else:
            has_routes = any((cfg.get("routes") or {}).values())
    routes_used = factor_on["ROUTES"] and bool(has_routes)
    if has_surface is None:
        has_surface = any((s.get("code") or "") != "NONE" for s in (cfg.get("surfaces") or []))
    surface_used = factor_on["SURFACE"] and bool(has_surface)

    # 激光打码（按件计费；因子开关与参数开关均启用、且当前选了激光打码才计入）
    laser_price = params.get("laser_mark_price", LASER_MARK_PRICE)
    laser_cfg_enabled = (
        factor_on["LASER_MARK"]
        and bool(enabled.get("laser_mark_price", True))
        and laser_price > 0
    )
    laser_used = laser_cfg_enabled and (True if has_laser_mark is None else bool(has_laser_mark))

    # ---- 原始完整公式（六个因素全部启用，按当前费率） ----
    orig_expr = "(材料费 + 加工成本 + 表面处理费 + 激光打码费)"
    orig_expr += f" × (1 + 管理费率 {_pct('overhead_rate')})"
    orig_expr += f" × (1 + 利润率 {_pct('profit_rate')})"
    orig_expr += f" × (1 + 税率 {_pct('tax_rate')})"
    formula_original = f"预估含税单价 = {orig_expr}"

    # ---- 当前生效公式 ----
    tax_applied = fee_on["tax_rate"] and tax_basis == "TAX_INCLUDED"
    base_terms = ["材料费"]
    if routes_used:
        base_terms.append("加工成本")
    if surface_used:
        base_terms.append("表面处理费")
    if laser_used:
        base_terms.append("激光打码费")
    base = base_terms[0] if len(base_terms) == 1 else "(" + " + ".join(base_terms) + ")"
    expr = base
    if fee_on["overhead_rate"]:
        expr += f" × (1 + 管理费率 {_pct('overhead_rate')})"
    if fee_on["profit_rate"]:
        expr += f" × (1 + 利润率 {_pct('profit_rate')})"
    if tax_applied:
        expr += f" × (1 + 税率 {_pct('tax_rate')})"
    label = "预估含税单价" if tax_applied else "预估未税单价"
    formula = f"{label} = {expr}"

    # ---- 逐项口径 ----
    if str(material_billing or "WEIGHT").upper() == "LENGTH":
        detail: list[str] = ["材料费 = 计费长度(mm) × 单价(元/mm) × 数量（按长度计价；重量仅作辅助校验）"]
    else:
        detail = ["材料费 = 单件重量 × 材料单价 × (1 + 损耗率)"]
    if routes_used:
        coef = []
        if factor_on["TOLERANCE"]:
            coef.append("公差系数")
        if factor_on["APPEARANCE"]:
            coef.append("外观系数")
        _coef_tail = (" × " + " × ".join(coef)) if coef else ""
        detail.append("加工成本 = 时长(小时) × 时薪" + _coef_tail + "（每道工序填时长，整批一次不乘数量；有螺纹时再 × 螺纹系数）")
    elif factor_on["ROUTES"]:
        detail.append("加工成本：未选择加工工序（或所选工序不可用）→ 不计加工成本")
    if surface_used:
        detail.append("表面处理费 = max(整单最低收费(元), 单价/kg × 单件重量kg × 数量) + 颜色/光泽加价×数量")
    if laser_cfg_enabled:
        detail.append(f"激光打码费 = 单价 {float(laser_price):.2f} 元/件 × 数量（选择「是否激光打码：是」时计入）")
    else:
        detail.append("激光打码：因子已停用 / 单价为 0 → 不计激光打码费")
    if fee_on["overhead_rate"]:
        detail.append(f"管理费 = 成本小计 × {_pct('overhead_rate')}")
    if fee_on["profit_rate"]:
        detail.append(f"利润 = (成本小计 + 管理费) × {_pct('profit_rate')}")
    if fee_on["tax_rate"]:
        if tax_basis == "TAX_INCLUDED":
            detail.append(f"税额 = (成本小计 + 管理费 + 利润) × {_pct('tax_rate')}")
        else:
            detail.append(f"税额：未税口径不计入（税率 {_pct('tax_rate')} 仅记录）")

    disabled = [f["name"] for f in PRICING_FACTORS if not factor_on[f["code"]]]
    return {
        "formula": formula,
        "formula_original": formula_original,
        "formula_detail": detail,
        "disabled_factors": disabled,
    }


def pricing_options(db: Session | None = None) -> dict[str, Any]:
    """返回前端「选择加工参数」弹窗所需的可选项（读取后台计价配置；全国统一，无画像覆盖）。"""
    laser_mark = {"price": float(LASER_MARK_PRICE), "enabled": True}
    routes_out: list[dict[str, Any]] = []
    if db is not None:
        cfg = load_pricing_config(db)
        tolerances = cfg["tolerances"]
        appearances = cfg["appearances"]
        surfaces = cfg["surfaces"]
        laser_mark = {
            "price": float(cfg["params"].get("laser_mark_price", LASER_MARK_PRICE)),
            "enabled": bool((cfg.get("enabled") or {}).get("laser_mark_price", True)),
        }
        for cat, items in (cfg.get("routes") or {}).items():
            for r in items:
                routes_out.append(
                    {
                        "category": cat,
                        "process_name": r["process_name"],
                        "hourly_rate": r["hourly_rate"],
                    }
                )
        tr = cfg.get("thread_route")
        if tr:
            routes_out.append(
                {
                    "category": "THREAD",
                    "process_name": tr["process_name"],
                    "hourly_rate": tr["hourly_rate"],
                }
            )
    else:
        tolerances = TOLERANCE_GRADES
        appearances = APPEARANCES
        surfaces = SURFACE_TREATMENTS
        for cat, items in ROUTE_PRESETS.items():
            for r in items:
                routes_out.append({"category": cat, "process_name": r["process_name"], "hourly_rate": r["hourly_rate"]})
        routes_out.append({"category": "THREAD", "process_name": THREAD_ROUTE["process_name"], "hourly_rate": THREAD_ROUTE["hourly_rate"]})
    return {
        "tolerances": tolerances,
        "appearances": appearances,
        "surface_treatments": surfaces,
        "laser_mark": laser_mark,
        "routes": routes_out,
        "categories": [{"code": c, "name": n} for c, n in CATEGORY_NAMES.items() if c != "THREAD"],
        "rule_version": RULE_VERSION,
    }


def resolve_material(
    db: Session, material_id: uuid.UUID | None = None, material_code: str | None = None
) -> Material | None:
    if material_id:
        mat = db.get(Material, material_id)
        if mat:
            return mat
    if material_code:
        code = material_code.strip()
        mat = db.execute(select(Material).where(Material.code == code)).scalar_one_or_none()
        if mat:
            return mat
        # 宽松匹配（大小写 / 常见别名）
        want = code.upper()
        for m in db.execute(select(Material)).scalars().all():
            if m.code.upper() == want or (m.name or "").upper().find(want) >= 0:
                return m
    return None


def material_price(mat: Material | None) -> Decimal:
    """原材料单价：优先取「原材料费管理」维护的 DB 单价，未维护时回退 V1 预设。"""
    if mat is not None and mat.price_per_kg is not None:
        v = D(str(mat.price_per_kg))
        if v > 0:
            return v
    if mat is None:
        return DEFAULT_PRICE
    code = (mat.code or "").strip().upper()
    if code in MATERIAL_PRICES:
        return MATERIAL_PRICES[code]
    for k, v in MATERIAL_PRICES.items():
        if k.upper() == code:
            return v
    group = (mat.material_group or "").strip()
    return GROUP_FALLBACK_PRICE.get(group, DEFAULT_PRICE)


def material_scrap_rate(mat: Material | None) -> Decimal:
    """材料损耗率：优先取 DB 配置，未配置时回退 8%。"""
    if mat is not None and mat.scrap_rate is not None:
        v = D(str(mat.scrap_rate))
        if v >= 0:
            return v
    return SCRAP_RATE


def _dec(v: Any, default: str = "0") -> Decimal:
    if v is None or v == "":
        return D(default)
    try:
        return D(str(v))
    except Exception:
        return D(default)


def _unit_price_range(breakdown: list[dict[str, Any]], unit_price: Decimal) -> tuple[Decimal, Decimal]:
    """AI 预估价区间：材料费固定，加工类成本 ±15%，表面处理 ±10%，费用项按比例随总额缩放，保留两位小数。"""
    FEE_TYPES = {"OVERHEAD", "PROFIT", "TAX"}
    SURFACE_TYPES = {"SURFACE_TREATMENT"}
    EXACT_TYPES = {"MATERIAL", "LASER_MARK"}
    proc_pct = Decimal("0.15")
    surf_pct = Decimal("0.10")
    low = Decimal("0")
    high = Decimal("0")
    subtotal = Decimal("0")
    for b in breakdown:
        amt = Decimal(str(b.get("amount") or 0))
        ct = b.get("cost_type") or ""
        if ct in FEE_TYPES:
            continue
        subtotal += amt
        if ct in EXACT_TYPES:
            low += amt
            high += amt
        elif ct in SURFACE_TYPES:
            low += amt * (Decimal("1") - surf_pct)
            high += amt * (Decimal("1") + surf_pct)
        else:
            low += amt * (Decimal("1") - proc_pct)
            high += amt * (Decimal("1") + proc_pct)
    fee_ratio = (unit_price / subtotal) if subtotal > 0 else Decimal("1")
    lo = (low * fee_ratio).quantize(Q2, rounding=ROUND_HALF_UP)
    hi = (high * fee_ratio).quantize(Q2, rounding=ROUND_HALF_UP)
    if hi < lo:
        lo, hi = hi, lo
    return lo, hi


def estimate_spec(db: Session, spec: dict[str, Any]) -> dict[str, Any]:
    """按参数估算单价与总价，返回 EstimateOut 结构（费率/工艺/系数均读取后台全局计价配置，全国统一）。"""
    qty = max(1, int(_dec(spec.get("quantity"), "1")))
    cfg = load_pricing_config(db)
    params = cfg["params"]
    enabled = cfg.get("enabled") or {}
    factors = cfg.get("factors") or {}
    # 五大因子总开关（任一停用：费用类不计费、系数类按 1.0）
    factor_on = {code: bool(factors.get(code, True)) for code in FACTOR_CODES}
    # 费用项启停：停用的费用不计入预估价（如管理费 / 利润 / 税额暂时不开启）
    fee_enabled = {
        k: bool(enabled.get(k, True)) for k in ("overhead_rate", "profit_rate", "tax_rate")
    }
    if not factor_on["BASIC_RATES"]:
        fee_enabled = {k: False for k in fee_enabled}
    overhead_rate = params["overhead_rate"] if fee_enabled["overhead_rate"] else D("0")
    profit_rate = params["profit_rate"] if fee_enabled["profit_rate"] else D("0")
    tax_rate = params["tax_rate"] if fee_enabled["tax_rate"] else D("0")

    mat = resolve_material(db, spec.get("material_id"), spec.get("material_code"))
    density = _dec(mat.density_kg_m3) if mat and mat.density_kg_m3 else None
    price_per_kg = material_price(mat)
    scrap_rate = material_scrap_rate(mat)

    notes: list[str] = []
    # 重量：优先人工填写，其次 体积 × 密度
    weight: Decimal | None = None
    weight_manual = _dec(spec.get("weight_kg"), "0") > 0
    if weight_manual:
        weight = _dec(spec.get("weight_kg")).quantize(D("0.0001"))
        notes.append(f"重量按填写值 {weight} kg 计算")
    elif spec.get("volume_mm3") and density:
        volume_mm3 = _dec(spec.get("volume_mm3"))
        weight = (volume_mm3 * D("1e-9") * density).quantize(D("0.0001"))
        notes.append(f"重量按 体积 {volume_mm3.quantize(D('0.01'))} mm³ × 密度 {density} kg/m³ 自动估算为 {weight} kg")
    elif spec.get("volume_mm3") and not density:
        notes.append("未选择材料，无法按体积估算重量")

    # 公差 / 外观系数（读取配置，缺失时回退首项；全部停用时系数按 1.0）
    tol_map = cfg["tolerance_map"]
    app_map = cfg["appearance_map"]
    tol = (
        tol_map.get(spec.get("tolerance_grade") or "none")
        or tol_map.get("none")
        or tol_map.get("m")
        or (cfg["tolerances"][0] if cfg["tolerances"] else None)
    )
    app = (
        app_map.get(spec.get("appearance") or "STANDARD")
        or app_map.get("STANDARD")
        or (cfg["appearances"][0] if cfg["appearances"] else None)
    )
    if tol is None or not factor_on["TOLERANCE"]:
        tol_factor = D("1")
        tol_name = "未启用公差等级（系数按 1.0）" if tol is None else tol["name"]
    else:
        tol_factor = D(str(tol["factor"]))
        tol_name = tol["name"]
    if app is None or not factor_on["APPEARANCE"]:
        app_factor = D("1")
        app_name = "未启用外观要求（系数按 1.0）" if app is None else app["name"]
    else:
        app_factor = D(str(app["factor"]))
        app_name = app["name"]
    notes.append(f"公差系数：{tol_name} ×{tol_factor}；外观系数：{app_name} ×{app_factor}")
    if not factor_on["TOLERANCE"]:
        notes.append("公差等级因子已停用（计价配置 → 因子开关），公差系数按 1.0 计")
    if not factor_on["APPEARANCE"]:
        notes.append("外观要求因子已停用（计价配置 → 因子开关），外观系数按 1.0 计")

    # 加工工序：仅按人工选择的加工工序（或显式采用的 AI 建议）计加工成本；
    # 不再按加工类型自动带入默认工艺路线（图纸无法判断工艺，必须由人工在「加工工序」中选择）
    category = spec.get("category") or "CNC"
    if not factor_on["ROUTES"]:
        notes.append("工艺路线与工时因子已停用（计价配置 → 因子开关），未计加工成本")
    # 可用工序表（用于 AI 工艺路线匹配：时薪一律取配置，AI 只调整工序选择与工时）
    route_lookup: dict[str, dict[str, Any]] = {}
    if factor_on["ROUTES"]:
        for _items in (cfg.get("routes") or {}).values():
            for _r in _items:
                route_lookup[_r["process_name"]] = {**_r, "category": _r.get("category")}
        if cfg.get("thread_route"):
            _tr0 = cfg["thread_route"]
            route_lookup[_tr0["process_name"]] = {**_tr0, "category": "THREAD"}

    routes: list[dict[str, Any]] = []
    manual_plan = spec.get("process_plan") or []
    ai_plan = spec.get("ai_process_plan") or []
    ai_applied: list[dict[str, Any]] = []
    manual_applied: list[dict[str, Any]] = []

    def _append_plan_routes(plan_items: list, applied: list[dict[str, Any]]) -> None:
        for item in plan_items:
            pname = str((item or {}).get("process_name") or "").strip()
            base = route_lookup.get(pname)
            if not base:
                notes.append(f"所选工序「{pname or '未命名'}」不存在或已停用（计价配置 → 工艺路线与工时），已忽略")
                continue
            rate = (D(str(base["hourly_rate"])) * tol_factor * app_factor).quantize(D("0.0001"))
            # 时长（小时）：整批一次，不乘数量；缺省按 1 小时
            _h = (item or {}).get("hours")
            hours = D(str(_h)) if _h is not None else D("1")
            hours = max(D("0"), hours)
            routes.append(
                {
                    "process_name": pname,
                    "hourly_rate": str(rate),
                    "hours": str(hours),
                }
            )
            applied.append(
                {
                    "process_name": pname,
                    "hourly_rate": str(rate),
                    "hours": str(hours),
                }
            )

    if factor_on["ROUTES"] and manual_plan:
        # 手动选择的加工工序（可多个，可重复以区分粗加工/精加工；时薪取计价配置对应工序）
        _append_plan_routes(manual_plan, manual_applied)
        if routes:
            notes.append(
                "加工工序（手动选择）："
                + "、".join(f"{r['process_name']}（{D(r['hours']):g}h × ¥{r['hourly_rate']}/h）" for r in routes)
                + "；时薪取计价配置并由确定性引擎计算"
            )
        else:
            notes.append("手动选择的加工工序均不存在或已停用，未计加工成本")
    elif factor_on["ROUTES"] and ai_plan:
        seen_names: set[str] = set()
        filtered: list[dict[str, Any]] = []
        for item in ai_plan:
            pname = str((item or {}).get("process_name") or "").strip()
            if pname in seen_names:
                continue
            seen_names.add(pname)
            filtered.append(item)
        _append_plan_routes(filtered, ai_applied)
        if routes:
            notes.append(
                "AI 工艺路线与工时：采用 AI 识图建议（"
                + "、".join(f"{r['process_name']} {D(r['hours']):g}h × ¥{r['hourly_rate']}/h" for r in routes)
                + "），时薪取计价配置并由确定性引擎计算"
            )
        else:
            notes.append("AI 建议工艺无一匹配当前启用工序，未计加工成本")

    # 不再按加工类型自动带入默认工艺路线：加工成本仅在人工选择加工工序（或显式采用 AI 建议）后计入
    if not routes and factor_on["ROUTES"] and not manual_plan and not ai_plan:
        notes.append("未选择加工工序：未计加工成本（请在「选择加工参数 → 加工工序」中手动添加并选择工序）")

    # 螺纹：选「有螺纹」时，加工费整体 × 螺纹系数（计价配置 → 基本费率 → 螺纹系数），不再额外加攻丝工序
    thread_factor = D("1")
    if spec.get("thread"):
        tf = params.get("thread_factor", D("1.0"))
        thread_factor = tf if tf > 0 else D("1")
        if thread_factor != D("1"):
            for r in routes:
                r["hourly_rate"] = str(
                    (D(str(r.get("hourly_rate") or 0)) * thread_factor).quantize(D("0.0001"))
                )
        notes.append(
            f"含螺纹：加工费 × 螺纹系数 {thread_factor.normalize():g}（计价配置 → 基本费率 → 螺纹系数）"
        )

    # 材料成本输入（材料 + 形态 + 多维度规格档；支持「按长度计价」分支，重量仅辅助校验）
    blank_shape = normalize_shape(spec.get("blank_shape")) or None
    blank_spec = _dec(spec.get("blank_spec_mm"), "0")
    blank_length = _dec(spec.get("blank_length_mm"), "0")

    # 零件实际毛坯规格：优先 blank_dims；旧数据按 blank_shape + blank_spec_mm 推导
    blank_dims: dict[str, float] = {}
    raw_dims = spec.get("blank_dims")
    if isinstance(raw_dims, dict):
        for k, v in raw_dims.items():
            try:
                fv = float(v)
            except Exception:
                continue
            if fv > 0:
                blank_dims[str(k).strip().lower()] = fv
    if blank_shape and not blank_dims and blank_spec > 0:
        if blank_shape == "SQUARE":
            blank_dims = {"width": float(blank_spec), "height": float(blank_spec)}
        elif blank_shape == "ROD":
            blank_dims = {"diameter": float(blank_spec)}
        elif blank_shape == "TUBE":
            blank_dims = {"outer_diameter": float(blank_spec)}
        elif blank_shape == "LENGTH":
            blank_dims = {"diameter": float(blank_spec)}
    if blank_shape and blank_dims:
        pk = PRIMARY_DIM.get(blank_shape)
        if blank_spec <= 0 and pk and blank_dims.get(pk):
            blank_spec = D(str(blank_dims[pk]))
    blank_dims_text = actual_dims_label(blank_shape, blank_dims) if (blank_shape and blank_dims) else ""

    material_tier = None
    if mat is not None and blank_shape and blank_dims:
        tiers = getattr(mat, "spec_tiers", None) or []

        def _match_tiers(strict_upper: bool) -> list[Any]:
            out = []
            for t in tiers:
                if not getattr(t, "is_active", True):
                    continue
                if normalize_shape(getattr(t, "shape", "")) != blank_shape:
                    continue
                if tier_matches(blank_shape, get_tier_dims(t), blank_dims, strict_upper):
                    out.append(t)
            return out

        # 每个维度按 [下限, 上限) 匹配（相邻档位衔接时取上一档）；到最高边界时再按闭区间兜底
        cands = _match_tiers(True) or _match_tiers(False)
        if cands:
            def _specificity(t: Any) -> tuple:
                td = get_tier_dims(t)
                constrained = [
                    (float(r[0]), float(r[1]))
                    for r in td.values()
                    if not is_open_range(r[0], r[1])
                ]
                return (
                    -len(constrained),
                    sum(hi - lo for lo, hi in constrained),
                    sum(lo for lo, hi in constrained),
                )

            cands.sort(key=_specificity)
            material_tier = cands[0]

    def _tier_label(t: Any) -> str:
        return _format_tier_label(t.shape, get_tier_dims(t))

    material_billing = "WEIGHT"
    material_input: dict[str, Any] | None = None
    if mat is not None:
        if material_tier is not None:
            t_shape = normalize_shape(getattr(material_tier, "shape", ""))
            t_label = _tier_label(material_tier)
            t_price = D(str(material_tier.price))
            if t_shape == "LENGTH":
                material_billing = "LENGTH"
                if blank_length > 0:
                    material_input = {
                        "code": mat.code,
                        "display_name": f"{mat.code} {t_label}",
                        "billing": "LENGTH",
                        "length_mm": str(blank_length),
                        "unit_price_per_mm": str(t_price),
                        "aux_weight_kg": str(weight) if (weight is not None and weight > 0) else None,
                        "tier_id": str(material_tier.id),
                        "material_tier": t_label,
                    }
                    aux_note = (
                        f"；估算重量 {weight} kg 仅作辅助校验，不参与材料费"
                        if (weight is not None and weight > 0)
                        else "；未估算重量（按长度计价无需重量）"
                    )
                    notes.append(
                        f"材料：{mat.name}（{mat.code}），规格档「{t_label}」按长度计价："
                        f"计费长度 {blank_length} mm × {t_price} 元/mm{aux_note}"
                    )
                else:
                    notes.append(
                        f"材料：{mat.name}（{mat.code}）规格档「{t_label}」按长度计价，"
                        "但未填写单件计费长度（mm），未计材料成本"
                    )
            else:
                price_per_kg = t_price
                if weight is not None and weight > 0:
                    material_input = {
                        "code": mat.code,
                        "display_name": f"{mat.code} {t_label}",
                        "billing": "WEIGHT",
                        "weight_kg": str(weight),
                        "unit_price_per_kg": str(price_per_kg),
                        "scrap_rate": str(scrap_rate),
                        "tier_id": str(material_tier.id),
                        "material_tier": t_label,
                    }
                    notes.append(
                        f"材料：{mat.name}（{mat.code}），毛坯「{blank_dims_text}」命中规格档「{t_label}」"
                        f"{price_per_kg} 元/kg，损耗率 {scrap_rate}"
                    )
        else:
            if blank_shape == "LENGTH":
                notes.append(
                    f"材料：{mat.name}（{mat.code}）按长度计价"
                    + (f"（{blank_dims_text}）" if blank_dims_text else "")
                    + "未命中启用的规格档位；按长度计价不回退元/kg，未计材料成本"
                    "（请在「原材料费管理 → 规格档位」维护并启用对应档位）"
                )
            elif weight is not None and weight > 0:
                material_input = {
                    "code": mat.code,
                    "display_name": mat.code,
                    "billing": "WEIGHT",
                    "weight_kg": str(weight),
                    "unit_price_per_kg": str(price_per_kg),
                    "scrap_rate": str(scrap_rate),
                }
                if blank_shape and blank_dims:
                    notes.append(
                        f"毛坯规格「{blank_dims_text}」未命中启用的规格档位，"
                        f"按材料基础价 {price_per_kg} 元/kg 计算"
                    )
                elif blank_shape:
                    notes.append(f"未填写毛坯规格值，按材料基础价 {price_per_kg} 元/kg 计算")
                else:
                    notes.append(
                        f"材料：{mat.name}（{mat.code}），{price_per_kg} 元/kg，损耗率 {scrap_rate}"
                    )
    if material_input is None and mat is not None:
        if material_billing != "LENGTH" and blank_shape != "LENGTH" and (weight is None or weight <= 0):
            notes.append("缺少重量/体积（二维图纸需手填单件重量），材料成本未计入")
    elif material_input is None and mat is None:
        if weight is None or weight <= 0:
            notes.append("缺少重量/体积（二维图纸需手填单件重量），材料成本未计入")

    # 表面处理
    st_code = spec.get("surface_treatment") or "NONE"
    preset = cfg["surface_map"].get(st_code) if factor_on["SURFACE"] else None
    surface_input: dict[str, Any] | None = None
    if not factor_on["SURFACE"]:
        if st_code != "NONE":
            notes.append("表面处理因子已停用（计价配置 → 因子开关），未计表面处理费")
    elif preset is None and st_code != "NONE":
        notes.append(f"表面处理「{st_code}」未启用或未配置（计价配置 → 表面处理），未计表面处理费")
    if preset and st_code != "NONE":
        surf_weight = weight if (weight is not None and weight > 0) else D("0")
        min_fee = D(str(preset["min_fee"]))
        # 按重量算整单费用：单价(元/kg) × 单件重量(kg) × 数量
        by_weight_total = (D(str(preset["per_kg"])) * surf_weight * qty).quantize(Q2, rounding=ROUND_HALF_UP)
        # 整单最低收费（元）：一笔固定费用，不乘数量
        total_surface = max(min_fee, by_weight_total)
        color = (spec.get("surface_color") or preset.get("default_color") or "").strip()
        gloss = (spec.get("surface_gloss") or preset.get("default_gloss") or "").strip()
        color_add = D(str((preset.get("color_extra") or {}).get(color, 0)))
        gloss_add = D(str((preset.get("gloss_extra") or {}).get(gloss, 0)))
        color_gloss_total = (color_add + gloss_add) * qty
        # 整单表面处理费 = max(整单最低收费, 按重量算总费用) + 颜色/光泽加价×数量
        total_amount = (total_surface + color_gloss_total).quantize(Q2, rounding=ROUND_HALF_UP)
        # 折成单件价传给成本引擎（成本引擎会 × 数量还原为整单总额，再 ÷ 数量得到单件均价）
        per_unit = (total_amount / qty).quantize(D("0.0001"), rounding=ROUND_HALF_UP) if qty > 0 else total_amount
        label = preset["name"] + (f"（{color}）" if color else "") + (f"（{gloss}）" if gloss else "")
        surface_input = {"unit_price": str(per_unit), "base": "1", "description": f"表面处理：{label}"}
        if surf_weight > 0:
            if by_weight_total < min_fee:
                basis = (
                    f"整单按重量 {surf_weight.quantize(D('0.01'))} kg × ¥{float(preset['per_kg']):g}/kg × {qty} 件 = ¥{by_weight_total}，"
                    f"不足整单最低收费 ¥{min_fee}，按最低收费计"
                )
            else:
                basis = f"整单按重量 {surf_weight.quantize(D('0.01'))} kg × ¥{float(preset['per_kg']):g}/kg × {qty} 件 = ¥{by_weight_total}"
        else:
            basis = f"未填重量，按整单最低收费 ¥{min_fee}" if min_fee > 0 else "未填重量，按单件重量 0 kg 计"
        if color_add or gloss_add:
            basis += f"，另加颜色/光泽加价 ¥{(color_add + gloss_add).quantize(Q2)} × {qty} 件"
        notes.append(f"表面处理：{label}，整单 ¥{total_amount}（{basis}）")

    # 激光打码（按件计费，六因素之一；读取计价配置 laser_mark_price 与启停）
    laser_mark_price = params.get("laser_mark_price", LASER_MARK_PRICE)
    laser_mark_cfg_enabled = bool(enabled.get("laser_mark_price", True)) and laser_mark_price > 0
    laser_input: dict[str, Any] | None = None
    if spec.get("laser_mark"):
        if not laser_mark_cfg_enabled:
            notes.append("已选择激光打码，但「激光打码」计价配置已停用或单价为 0（计价配置 → 激光打码），未计激光打码费")
        else:
            lp = laser_mark_price.quantize(Q2, rounding=ROUND_HALF_UP)
            laser_input = {
                "unit_price": str(lp),
                "description": f"激光打码：¥{lp}/件 × {qty} 件",
            }
            notes.append(f"激光打码：按件计费，单件 ¥{lp} × {qty} 件")

    # 税 / 管理费 / 利润（读取配置、费用开关与因子开关）
    tax_basis = spec.get("tax_basis") or "TAX_INCLUDED"
    finfo = build_formula(
        cfg,
        tax_basis,
        category=category,
        has_routes=bool(routes),
        has_surface=surface_input is not None,
        has_laser_mark=laser_input is not None,
        material_billing=material_billing,
    )
    formula = finfo["formula"]
    formula_original = finfo["formula_original"]
    formula_detail = finfo["formula_detail"]
    disabled_factors = finfo["disabled_factors"]
    if not factor_on["BASIC_RATES"]:
        notes.append("基本费率因子已停用（计价配置 → 因子开关），管理费 / 利润 / 税额均不计入")
    elif not any(fee_enabled.values()):
        notes.append("管理费 / 利润 / 税额已在「计价配置 → 基本费率」停用，暂不计入")
    else:
        fee_bits: list[str] = []
        fee_bits.append(
            f"管理费 {float(overhead_rate) * 100:g}%" if fee_enabled["overhead_rate"] else "管理费 已停用"
        )
        fee_bits.append(
            f"利润 {float(profit_rate) * 100:g}%" if fee_enabled["profit_rate"] else "利润 已停用"
        )
        fee_bits.append(
            f"税率 {float(tax_rate) * 100:g}%（{'含税' if tax_basis == 'TAX_INCLUDED' else '未税'}）"
            if fee_enabled["tax_rate"]
            else "税额 已停用"
        )
        notes.append("，".join(fee_bits) + "（后台计价配置）")

    cost_input: dict[str, Any] = {
        "quantity": qty,
        "tax_basis": tax_basis,
        "tax_rate": str(tax_rate),
        "material": material_input,
        "blank_spec": {
            "shape": blank_shape,
            "dims": blank_dims or None,
            "spec_mm": str(blank_spec) if blank_spec > 0 else None,
            "length_mm": str(blank_length) if blank_length > 0 else None,
            "tier_id": str(material_tier.id) if material_tier is not None else None,
            "tier_label": _tier_label(material_tier) if material_tier is not None else None,
            "tier_dims": get_tier_dims(material_tier) if material_tier is not None else None,
            "billing": material_billing,
        },
        "routes": routes,
        "process_plan": manual_applied or None,
        "ai_process_plan": ai_applied or None,
        "surface_treatment": surface_input,
        "laser_mark": laser_input,
        "overhead_rate": str(overhead_rate),
        "profit_rate": str(profit_rate),
        "fee_enabled": fee_enabled,
        "factor_enabled": factor_on,
        "formula": formula,
        "cost_rule_version": RULE_VERSION,
    }

    result = cost_engine.calculate(cost_input, RULE_VERSION)
    unit_price = result.baseline_unit_price.quantize(Q2, rounding=ROUND_HALF_UP)
    total_price = (unit_price * D(qty)).quantize(Q2, rounding=ROUND_HALF_UP)

    breakdown = [
        {
            "cost_type": i.cost_type,
            "description": i.description,
            "amount": float(D(str(i.amount)).quantize(Q2, rounding=ROUND_HALF_UP)),
        }
        for i in result.items
    ]
    range_low, range_high = _unit_price_range(breakdown, unit_price)
    notes.append(
        f"预估价区间 ¥{range_low:.2f}~¥{range_high:.2f}：材料费固定，加工类成本 ±15%、表面处理 ±10%，费用项随总额同比例缩放"
    )
    notes.append("结果为系统预估价（基于确定性成本引擎），正式建议价需成本管理员审核发布")

    return {
        "unit_price": float(unit_price),
        "total_price": float(total_price),
        "unit_price_low": float(range_low),
        "unit_price_high": float(range_high),
        "quantity": qty,
        "weight_kg": float(weight) if weight is not None else None,
        "material_code": mat.code if mat else None,
        "material_name": mat.name if mat else None,
        "density_kg_m3": float(density) if density is not None else None,
        "breakdown": breakdown,
        "notes": notes,
        "formula": formula,
        "formula_original": formula_original,
        "formula_detail": formula_detail,
        "disabled_factors": disabled_factors,
        "cost_input": cost_input,
    }
