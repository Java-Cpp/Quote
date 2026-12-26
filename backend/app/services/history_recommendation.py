"""Historical purchase-price recommendation using structured comparable records."""
from __future__ import annotations

import math
import re
from typing import Any

from sqlalchemy import Float, cast, func, select
from sqlalchemy.orm import Session

from app.models.supplier import HistoricalPrice, PurchaseOrder, Supplier
from app.services.feature_vectors import (
    appearance_code,
    build_feature_vector,
    tolerance_code,
    _shape_key,
    _ROUND_SHAPES,
    _FLAT_SHAPES,
    infer_effective_shape,
)
from app.services.instant_pricing import estimate_spec, pricing_options


CATEGORY_PREFIXES = {
    "S": ("S",),
    "BJ": ("BJ",),
}


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _dims_from_basis(basis: dict[str, Any]) -> list[float]:
    text = str(basis.get("weight_basis") or "")
    # Keep only the dimensions immediately preceding mm. Trailing density or
    # material-price figures in the same note must not become size features.
    chain = re.search(
        r"((?:[ΦφØ]\s*)?\d+(?:\.\d+)?(?:\s*[×xX*]\s*(?:[Ll]?\s*)?\d+(?:\.\d+)?){1,2})\s*mm",
        text,
    )
    if chain:
        values = [_number(v) for v in re.findall(r"\d+(?:\.\d+)?", chain.group(1))]
        values = [v for v in values if v is not None and v > 0]
        if len(values) >= 2:
            return sorted(values[:3])
    return []


def _normalize_text(value: Any) -> str:
    return re.sub(r"[\s，,。._/＋+\-]", "", str(value or "")).casefold()


def _target_dims(payload: dict[str, Any]) -> list[float]:
    raw = payload.get("dims") or {}
    if isinstance(raw, dict):
        vals = [_number(raw.get(k)) for k in ("length", "width", "height", "length_mm", "width_mm", "height_mm", "size_x", "size_y", "size_z")]
        vals = [v for v in vals if v is not None and v > 0]
        if vals:
            return sorted(vals[-3:])
    if isinstance(raw, list):
        vals = [_number(v) for v in raw]
        return sorted(v for v in vals if v is not None and v > 0)[:3]
    return []


def _target_surface_area(
    dims: list[float], payload: dict[str, Any], shape: str | None
) -> float | None:
    """目标件的表面积：优先取显式传入值，方件缺失时用三边尺寸估算。

    历史方件的表面积来自 STEP 3D 解析的「真实表面积」（含倒角/孔/槽），而目标侧
    常只带三边尺寸、缺表面积。若直接填 0，方件向量第 6 维会与历史件错位、L2 距离
    被撑爆。此处用理想长方体公式 2×(a·b+a·c+b·c) 估算，与真实值偏差约 ±30% 内，
    经 log 归一后对距离影响极小，足以消除「0 vs 有值」的错位。
    """
    explicit = _number(payload.get("surface_area_mm2"))
    if explicit is not None and explicit > 0:
        return explicit
    # 仅方件（SQUARE，三边尺寸语义）需要估算；圆柱类表面积已在 build_feature_vector
    # 内主动置空，不规则件无三边语义，均无需估算。
    if _shape_key(shape) != "SQUARE":
        return None
    positive = sorted(v for v in dims if v is not None and v > 0)
    if len(positive) != 3:
        return None
    a, b, c = positive
    return 2.0 * (a * b + a * c + b * c)


def _similarity(target: dict[str, Any], row: dict[str, Any]) -> tuple[float, list[str]]:
    """精排层结构化相似度：形态/工序(Jaccard)/公差/外观/螺纹/打码加权。

    材料、表面处理已在粗筛层硬过滤（不一致直接排除），此处不再重复比较。
    权重只对「双方都有值」的因子归一化。
    """
    parts: list[tuple[float, float, str]] = []
    explanations: list[str] = []

    # 形态：同档匹配（旧枚举 ROD/TUBE/LENGTH 已在 feature_vectors 归一为 CYLINDER）
    # 圆柱类（CYLINDER）统一为一类：圆棒/圆管/按长度的毛坯都是「Φ直径 × L长度」语义，
    # 仅成品是否空心/带孔不同，形态视为完全等价，由重量/孔特征在向量与精排中区分。
    t_shape = _shape_key(target.get("shape"))
    h_shape = _shape_key(row.get("shape"))
    if t_shape and h_shape:
        if t_shape == h_shape:
            shape_sim = 1.0
        elif t_shape in _ROUND_SHAPES and h_shape in _ROUND_SHAPES:
            # 兼容旧值（若上游传入了未归一化的形态）仍视为等价
            shape_sim = 1.0
        elif t_shape in _FLAT_SHAPES and h_shape in _FLAT_SHAPES:
            # 方件/板件内部（方料/薄板）三边语义一致，形态视为完全等价：
            # 厚薄差异已由三边尺寸在向量中体现，不在此处重复扣分。
            shape_sim = 1.0
        else:
            shape_sim = 0.0
        parts.append((0.20, shape_sim, "形态"))

    # 加工工序：集合 Jaccard
    t_proc = {_normalize_text(p) for p in (target.get("processes") or []) if p}
    h_proc = {_normalize_text(p) for p in (row.get("processes") or []) if p}
    if t_proc and h_proc:
        jaccard = len(t_proc & h_proc) / len(t_proc | h_proc)
        parts.append((0.22, jaccard, "工序"))
        if jaccard >= 0.6:
            explanations.append("工序接近")

    # 公差：有序距离（none/m/precision → 0/0.5/1）
    # 历史侧 tolerance_grade 为 none 或 None 时视为「未解析的占位值」（回填脚本默认填 none，
    # 并非真实的无公差要求），跳过比较，避免目标侧真实公差要求被错误扣光。
    t_tol_raw = target.get("tolerance_grade")
    h_tol_raw = row.get("tolerance_grade")
    h_tol_known = h_tol_raw not in (None, "none", "")
    if t_tol_raw is not None and h_tol_raw is not None and h_tol_known:
        t_tol = tolerance_code(t_tol_raw)
        h_tol = tolerance_code(h_tol_raw)
        tol_sim = 1.0 - abs(t_tol - h_tol)
        parts.append((0.18, tol_sim, "公差"))
        if tol_sim >= 0.5:
            explanations.append("公差接近")

    # 外观：有序距离
    # 历史侧 appearance 为 None/空时视为「未解析」，跳过比较（同公差）。
    t_app_raw = target.get("appearance")
    h_app_raw = row.get("appearance")
    if t_app_raw is not None and h_app_raw not in (None, "", "STANDARD"):
        # 仅当历史侧有「非默认」外观要求时才比较；历史侧为空/STANDARD 视为未标注，跳过
        if h_app_raw not in (None, ""):
            t_app = appearance_code(t_app_raw)
            h_app = appearance_code(h_app_raw)
            app_sim = 1.0 - abs(t_app - h_app)
            parts.append((0.14, app_sim, "外观"))
            if app_sim >= 0.5:
                explanations.append("外观接近")

    # 螺纹 / 激光打码：精确 0/1
    t_thread = target.get("thread")
    h_thread = row.get("thread")
    if t_thread is not None and h_thread is not None:
        parts.append((0.04, 1.0 if bool(t_thread) == bool(h_thread) else 0.0, "螺纹"))
    t_laser = target.get("laser_mark")
    h_laser = row.get("laser_mark")
    if t_laser is not None and h_laser is not None:
        parts.append((0.02, 1.0 if bool(t_laser) == bool(h_laser) else 0.0, "打码"))

    denom = sum(weight for weight, _, _ in parts)
    if denom == 0:
        # 双方均无可比软特征（形态/工序/公差/外观/螺纹/打码全部缺失或单侧缺失）时，
        # 精排层不提供额外信息，返回中性分 1.0 —— 既不因「无可比项」而误判为 0 分、
        # 也不凭空加分，让综合分完全由向量分主导。
        # 否则方件（DWG 常无形态关键词/公差/外观标注）即使向量完美匹配（向量分 0.9999），
        # 也会被 0.70×0.9999 + 0.30×0 = 0.70 卡在 80% 阈值以下，导致大面积漏召回。
        return 1.0, explanations
    score = sum(weight * value for weight, value, _ in parts) / denom
    return score, explanations


def _weighted_quantile(items: list[tuple[float, float]], quantile: float) -> float:
    ordered = sorted(items, key=lambda x: x[0])
    total = sum(max(0.001, weight) for _, weight in ordered)
    cutoff = total * quantile
    acc = 0.0
    for value, weight in ordered:
        acc += max(0.001, weight)
        if acc >= cutoff:
            return value
    return ordered[-1][0]


def recommend_history_price(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    category = str(payload.get("history_category") or "S").upper()
    if category not in CATEGORY_PREFIXES:
        raise ValueError("报价类别必须是 S 或 BJ")
    quantity = max(1, int(_number(payload.get("quantity")) or 1))

    target_dims = _target_dims(payload)
    target_weight = _number(payload.get("weight_kg"))
    material_code = str(payload.get("material_code") or "").strip() or None
    spec = {
        "category": "SHEET_METAL" if category == "BJ" else "CNC",
        "quantity": quantity,
        "material_code": material_code,
        "weight_kg": target_weight,
        "volume_mm3": _number(payload.get("volume_mm3")),
        "surface_treatment": payload.get("surface_treatment") or "NONE",
        "surface_color": payload.get("surface_color"),
        "surface_gloss": payload.get("surface_gloss"),
        "tax_basis": "TAX_EXCLUDED",
        "process_plan": [],
    }
    estimate = estimate_spec(db, spec)
    current_material_total = sum(
        _number(item.get("amount")) or 0.0
        for item in estimate.get("breakdown", [])
        if item.get("cost_type") == "MATERIAL"
    )
    current_surface_total = sum(
        _number(item.get("amount")) or 0.0
        for item in estimate.get("breakdown", [])
        if item.get("cost_type") == "SURFACE_TREATMENT"
    )
    # instant_pricing returns batch totals; compare them with per-piece history.
    current_material = current_material_total / quantity
    current_surface = current_surface_total / quantity
    opts = pricing_options(db)
    surface_map = {str(s.get("code")): s.get("name") for s in opts.get("surface_treatments", [])}
    target = {
        "material_code": material_code,
        "surface_treatment": payload.get("surface_treatment"),
        "surface_treatment_name": surface_map.get(str(payload.get("surface_treatment"))) or payload.get("surface_treatment"),
        "weight_kg": target_weight or estimate.get("weight_kg"),
        "dims": target_dims,
        "quantity": quantity,
        # 用与向量层一致的形态推断结果（含「两短一长→CYLINDER」防御纠正），
        # 避免向量层已把误判的 SQUARE 纠正为 CYLINDER、精排层却仍按 SQUARE vs CYLINDER 判 0 分。
        "shape": infer_effective_shape(
            target_dims, payload.get("shape"), volume_mm3=_number(payload.get("volume_mm3"))
        ),
        "processes": payload.get("processes") or [],
        "tolerance_grade": payload.get("tolerance_grade"),
        "appearance": payload.get("appearance"),
        "thread": payload.get("thread"),
        "laser_mark": payload.get("laser_mark"),
    }

    target_embedding = build_feature_vector(
        dims=target_dims,
        weight_kg=target["weight_kg"],
        volume_mm3=_number(payload.get("volume_mm3")),
        quantity=quantity,
        surface_area_mm2=_target_surface_area(target_dims, payload, target["shape"]),
        shape=payload.get("shape"),
        tolerance_grade=payload.get("tolerance_grade"),
        appearance=payload.get("appearance"),
        thread=payload.get("thread"),
    )
    vector_filters = (
        HistoricalPrice.category == category,
        HistoricalPrice.embedding.is_not(None),
        HistoricalPrice.part_no.is_not(None),
        HistoricalPrice.quality_flag == "VALID",
        HistoricalPrice.currency == "CNY",
        HistoricalPrice.unit_price > 0,
    )
    # 第 1 层粗筛：材料 / 表面处理不一致直接排除（历史件缺该字段时不排除，保留召回兜底）
    if material_code:
        vector_filters += (
            (HistoricalPrice.material_code == material_code)
            | (HistoricalPrice.material_code.is_(None)),
        )
    # 表面处理存储在 feature_vector JSON 中，用 JSON 取值做硬过滤
    if payload.get("surface_treatment") and payload.get("surface_treatment") != "NONE":
        st = str(payload.get("surface_treatment"))
        fv_surface = HistoricalPrice.feature_vector["surface_treatment"].as_string()
        vector_filters += (
            (fv_surface == st)
            | (fv_surface.is_(None)),
        )
    # 第 2 层硬隔离：形态 —— 圆/方/钣金的向量前 3 维语义不同，跨形态相似度无意义，
    # 必须在召回层直接排除（历史件形态为空时保留兜底，照顾老数据）。
    target_shape = target.get("shape")
    if target_shape:
        fv_shape = HistoricalPrice.feature_vector["shape"].as_string()
        vector_filters += (
            (fv_shape == target_shape)
            | (fv_shape.is_(None)),
        )
    # 第 2 层硬隔离：重量软区间 —— 重量受密度/壁厚/公差影响有波动，不能用精确相等，
    # 用相对区间 [目标×0.5, 目标×2.0] 过滤明显错量级的件（历史件重量为空时保留兜底）。
    # 注意：必须用「估算后的重量」target["weight_kg"]（体积×密度自动计算），而非原始
    # payload 的 weight_kg —— 方件/钣金件 DWG 常不写重量，但体积×密度能可靠算出重量。
    effective_weight = target.get("weight_kg")
    if effective_weight:
        lo, hi = effective_weight * 0.5, effective_weight * 2.0
        fv_weight = cast(HistoricalPrice.feature_vector["weight_kg"].as_string(), Float)
        vector_filters += (
            (fv_weight.is_(None))
            | (fv_weight >= lo) & (fv_weight <= hi),
        )
    sample_count = db.scalar(
        select(func.count(HistoricalPrice.id)).where(*vector_filters)
    ) or 0
    distance = HistoricalPrice.embedding.l2_distance(target_embedding)
    nearest = db.execute(
        select(HistoricalPrice, PurchaseOrder, Supplier.name, distance.label("distance"))
        .join(
            PurchaseOrder,
            PurchaseOrder.part_no == HistoricalPrice.part_no,
        )
        .join(Supplier, Supplier.supplier_code == PurchaseOrder.supplier_code, isouter=True)
        .where(*vector_filters)
        .order_by(distance)
        .limit(30)
    ).all()
    candidates: list[dict[str, Any]] = []
    for history, po, supplier_name, vector_distance in nearest:
        price = _number(history.unit_price)
        if price is None or price <= 0:
            continue
        if history.tax_basis == "TAX_INCLUDED":
            tax_rate = _number(po.tax_rate)
            if tax_rate is None or tax_rate < 0:
                continue
            price = price / (1.0 + tax_rate)
        basis = po.cost_basis or {}
        stored_features = history.feature_vector or {}
        stored_dims = stored_features.get("dims_mm") or _dims_from_basis(basis)
        # 历史含税单价：优先取 cost_basis.price_incl_tax，缺失时按未税单价×(1+税率) 反推
        incl_tax = _number(basis.get("price_incl_tax"))
        if incl_tax is None:
            tax_rate = _number(po.tax_rate)
            if tax_rate is not None and tax_rate >= 0:
                incl_tax = price * (1.0 + tax_rate)
        qty = _number(po.quantity)
        candidates.append(
            {
                "id": str(po.id),
                "order_no": po.order_no,
                "part_no": po.part_no,
                "part_name": po.part_name,
                "supplier": supplier_name,
                "supplier_code": po.supplier_code,
                "ordered_at": po.ordered_at.isoformat() if po.ordered_at else None,
                "quantity": qty,
                "unit_price_excl_tax": price,
                "unit_price_incl_tax": round(incl_tax, 2) if incl_tax is not None else None,
                "total_price_incl_tax": round(incl_tax * qty, 2) if incl_tax is not None and qty else None,
                "material_code": po.material_code,
                "material_weight_kg": _number(po.material_weight_kg),
                "material_cost_estimated": _number(po.material_cost),
                "surface_treatment": po.surface_treatment,
                "surface_treatment_name": surface_map.get(str(po.surface_treatment)) or po.surface_treatment,
                "surface_cost_estimated": _number(po.surface_cost),
                "dims": stored_dims,
                "data_source": po.data_source,
                "vector_distance": float(vector_distance),
                "shape": stored_features.get("shape") or po.blank_shape,
                "processes": stored_features.get("processes") or po.process_names or [],
                "tolerance_grade": stored_features.get("tolerance_grade") or po.tolerance_grade,
                "appearance": stored_features.get("appearance") or po.appearance,
                "thread": stored_features.get("thread") if stored_features.get("thread") is not None else po.thread,
                "laser_mark": stored_features.get("laser_mark") if stored_features.get("laser_mark") is not None else po.laser_mark,
                # 原始物理量（未向量化前的参数），供前端「详情」弹窗展示
                "weight_kg": _number(stored_features.get("weight_kg")) if stored_features.get("weight_kg") is not None else _number(po.material_weight_kg),
                "volume_mm3": _number(stored_features.get("volume_mm3")),
                "surface_area_mm2": _number(stored_features.get("surface_area_mm2")),
                "blank_shape": po.blank_shape,
                # 完整的原始特征 JSON（向量化前的最全信息，含 schema_version 等），供详情弹窗
                "raw_features": stored_features,
            }
        )

    ranked: list[dict[str, Any]] = []
    for row in candidates:
        metadata_score, why = _similarity(target, row)
        vector_score = 1.0 / (1.0 + row["vector_distance"])
        score = 0.70 * vector_score + 0.30 * metadata_score
        if row["vector_distance"] <= 0.35:
            why.append("图纸结构特征接近")
        row["similarity"] = round(score, 4)
        row["similarity_percent"] = round(score * 100, 2)
        row["match_reasons"] = why
        ranked.append(row)
    ranked.sort(key=lambda x: (x["similarity"], x.get("ordered_at") or ""), reverse=True)
    # 仅保留相似度 ≥ 80%（0.80）的候选，再取前 5 名
    top = [x for x in ranked if x["similarity"] >= 0.80][:5]
    if not top:
        return {
            "history_category": category,
            "sample_count": sample_count,
            "confidence": "LOW",
            "message": (
                "该类别暂无已向量化的可用历史成交记录，请先运行数据库迁移和历史向量回填。"
                if sample_count == 0
                else "该类别暂无可用于税外单价估算的历史记录，请核对历史价格的含税标记和税率。"
            ),
            "comparables": [],
            "current_material_cost": round(current_material, 2),
            "current_surface_cost": round(current_surface, 2),
        }

    top_similarity = top[0]["similarity"]
    if top_similarity >= 0.99:
        # 方案 A：最高相似度达到 99% 及以上，直接采用最相似单条的未税单价，避免被其他低价记录稀释
        exact_price = top[0]["unit_price_excl_tax"]
        return {
            "history_category": category,
            "sample_count": sample_count,
            "matched_count": len(top),
            "confidence": "HIGH",
            "quantity": quantity,
            "unit_price_excl_tax": round(exact_price, 2),
            "unit_price_low": round(exact_price, 2),
            "unit_price_high": round(exact_price, 2),
            "total_price_excl_tax": round(exact_price * quantity, 2),
            "total_price_low": round(exact_price * quantity, 2),
            "total_price_high": round(exact_price * quantity, 2),
            "current_material_cost": round(current_material, 2),
            "current_surface_cost": round(current_surface, 2),
            "message": "已精确匹配到最相似历史成交记录，直接采用其未税单价作为建议价。",
            "comparables": top,
        }

    weighted = [(x["unit_price_excl_tax"], max(0.05, x["similarity"])) for x in top]
    low = _weighted_quantile(weighted, 0.25)
    median = _weighted_quantile(weighted, 0.50)
    high = _weighted_quantile(weighted, 0.75)
    average_similarity = sum(x["similarity"] for x in top) / len(top)
    confidence = "HIGH" if len(top) >= 4 and average_similarity >= 0.72 else "MEDIUM" if len(top) >= 2 and average_similarity >= 0.45 else "LOW"
    return {
        "history_category": category,
        "sample_count": sample_count,
        "matched_count": len(top),
        "confidence": confidence,
        "quantity": quantity,
        "unit_price_excl_tax": round(median, 2),
        "unit_price_low": round(low, 2),
        "unit_price_high": round(max(high, low), 2),
        "total_price_excl_tax": round(median * quantity, 2),
        "total_price_low": round(low * quantity, 2),
        "total_price_high": round(max(high, low) * quantity, 2),
        "current_material_cost": round(current_material, 2),
        "current_surface_cost": round(current_surface, 2),
        "message": "按相似历史成交的未税单价加权估算，供采购参考；历史加工余额含供应商管理费与利润，不代表真实工时成本。",
        "comparables": top,
    }
