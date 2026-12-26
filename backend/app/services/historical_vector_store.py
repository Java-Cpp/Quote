"""Build and refresh pgvector rows from purchase-order history."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.supplier import HistoricalPrice, PurchaseOrder
from app.services.feature_vectors import (
    build_feature_vector,
    dimensions_from_basis,
    feature_payload,
    is_round_shape,
    resolve_effective_shape,
    round_part_dims,
    volume_from_basis,
)


VALID_CATEGORIES = {"S", "BJ"}


def sync_historical_price_vectors(db: Session) -> int:
    orders = db.execute(
        select(PurchaseOrder).where(PurchaseOrder.unit_price.is_not(None))
    ).scalars().all()
    existing_rows = db.execute(
        select(HistoricalPrice).where(HistoricalPrice.part_no.is_not(None))
    ).scalars().all()
    existing_by_order = {row.part_no: row for row in existing_rows}

    updated = 0
    for po in orders:
        category = (po.part_no or "").split("-")[0].upper()
        if category not in VALID_CATEGORIES or po.id is None:
            continue
        basis = po.cost_basis or {}
        dims = dimensions_from_basis(basis.get("weight_basis"))
        volume_mm3 = volume_from_basis(basis.get("weight_basis"))
        weight = float(po.material_weight_kg) if po.material_weight_kg is not None else None
        qty = float(po.quantity) if po.quantity is not None else None
        # 形态：统一走 resolve_effective_shape（blank_shape → shape 中文 → weight_basis 文本语义）
        effective_shape = resolve_effective_shape(
            po.blank_shape, po.shape, basis.get("weight_basis")
        )
        area_m2 = basis.get("surface_area_m2")
        try:
            surface_area_mm2 = float(area_m2) * 1_000_000 if area_m2 is not None else None
        except (TypeError, ValueError):
            surface_area_mm2 = None
        # 圆棒/圆管/按长度类：表面积与「直径×长度」强冗余，且历史件多无可靠 STEP 表面积，
        # 置空避免污染向量第 7 维（目标侧该类件也不传表面积）。
        if is_round_shape(effective_shape):
            surface_area_mm2 = None

        order_key = po.part_no
        row = existing_by_order.get(order_key)
        prev = (row.feature_vector or {}) if row is not None else {}
        # 保留图纸回填（backfill_history_from_parse）写入的几何量：
        # weight_basis 文本里没有尺寸时（如只写「STEP 实际体积×密度」），回填值不应被同步清空。
        if not dims and prev.get("dims_mm"):
            dims = prev["dims_mm"]
        if volume_mm3 is None and prev.get("volume_mm3") is not None:
            volume_mm3 = prev["volume_mm3"]
        if surface_area_mm2 is None and not is_round_shape(effective_shape) and prev.get("surface_area_mm2") is not None:
            surface_area_mm2 = prev["surface_area_mm2"]
        if not effective_shape and prev.get("shape"):
            effective_shape = prev["shape"]

        embedding = build_feature_vector(
            dims=dims,
            weight_kg=weight,
            volume_mm3=volume_mm3,
            quantity=qty,
            surface_area_mm2=surface_area_mm2,
            shape=effective_shape,
            tolerance_grade=po.tolerance_grade,
            appearance=po.appearance,
            thread=po.thread,
            weight_basis=basis.get("weight_basis"),
        )
        feature_data = feature_payload(
            dims=dims,
            weight_kg=weight,
            volume_mm3=volume_mm3,
            quantity=qty,
            surface_area_mm2=surface_area_mm2,
            material_code=po.material_code,
            surface_treatment=po.surface_treatment,
            category=category,
            shape=effective_shape,
            tolerance_grade=po.tolerance_grade,
            appearance=po.appearance,
            thread=po.thread,
            laser_mark=po.laser_mark,
            processes=list(po.process_names or []),
        )
        if row is None:
            row = HistoricalPrice(part_no=po.part_no)
            db.add(row)
            existing_by_order[order_key] = row
        row.supplier_code = po.supplier_code
        row.category = category
        row.material_code = po.material_code
        row.quantity = po.quantity
        row.unit_price = po.unit_price
        row.currency = po.currency or "CNY"
        row.tax_basis = "TAX_INCLUDED" if po.tax_included else "TAX_EXCLUDED"
        row.feature_vector = feature_data
        row.embedding = embedding
        row.quality_flag = "VALID"
        updated += 1
    return updated
