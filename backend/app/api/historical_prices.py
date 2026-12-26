"""历史价（historical_prices 表）增删改查接口。

- 读取：所有登录用户
- 新增 / 修改 / 删除：成本管理员（COST_ADMIN）与系统管理员（ADMIN）

关键点：historical_prices 表同时承载「历史成交展示」与「相似价向量检索」两个职责，
其中 feature_vector（JSON）与 embedding（pgvector 11 维）必须与业务字段保持同步，
否则历史价检索会因向量陈旧/错位而失效。因此本接口在新增 / 修改后会自动重建这两个字段。

数据来源：既支持「按业务键（供应商 + 料号）新建独立历史价」，也支持对
purchase_orders 派生出的历史价行做增删改（删除时会连带删除对应派生行）。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.supplier import HistoricalPrice
from app.models.user import User
from app.services.feature_vectors import (
    build_feature_vector,
    dimensions_from_basis,
    feature_payload,
    is_round_shape,
    resolve_effective_shape,
    volume_from_basis,
)

router = APIRouter(prefix="/historical-prices", tags=["historical-prices"])

_ADMIN = ("COST_ADMIN", "ADMIN")


# ---------------------------------------------------------------------------
# 请求体模型
# ---------------------------------------------------------------------------
class HistoricalPriceWrite(BaseModel):
    """新增 / 修改历史价的可编辑字段。

    说明：
    - ``weight_basis`` 是「毛坯规格 / 重量口径」文本，向量构建依赖它解析出尺寸
      （如「Φ55×L342mm」「30×77×120mm」）与体积（如「展开料体积 12.3cm³」），
      因此是除尺寸外的关键输入。
    - ``dims_mm`` / ``volume_mm3`` / ``surface_area_mm2`` 是可选的显式几何量，
      优先级高于从 weight_basis 文本解析（用于直接录入精确几何）。
    """

    supplier_code: str | None = Field(default=None, description="供应商业务编码")
    part_no: str = Field(..., min_length=1, description="料号（全局唯一业务标识）")
    category: str = Field(..., min_length=1, description="类别（S / BJ）")
    material_code: str | None = Field(default=None, description="材料编码")
    quantity: float = Field(..., gt=0, description="采购数量")
    unit_price: float = Field(..., ge=0, description="未税单价")
    currency: str = Field(default="CNY", description="币种")
    tax_basis: str = Field(default="TAX_INCLUDED", description="含税口径 TAX_INCLUDED / TAX_EXCLUDED")
    shape: str | None = Field(default=None, description="形态（SQUARE / CYLINDER / IRREGULAR）")
    tolerance_grade: str | None = Field(default=None, description="公差等级（none / m / precision）")
    appearance: str | None = Field(default=None, description="外观要求（STANDARD / NO_BURR / NO_SCRATCH）")
    thread: bool | None = Field(default=None, description="是否有螺纹")
    laser_mark: bool | None = Field(default=None, description="是否激光打码")
    process_names: list[str] | None = Field(default=None, description="加工工序")
    weight_basis: str | None = Field(default=None, description="毛坯规格 / 重量口径文本")
    dims_mm: list[float] | None = Field(default=None, description="显式尺寸（覆盖文本解析）")
    weight_kg: float | None = Field(default=None, description="单件重量 kg（向量第 4 维）")
    volume_mm3: float | None = Field(default=None, description="显式体积 mm³（覆盖文本解析）")
    surface_area_mm2: float | None = Field(default=None, description="显式表面积 mm²")
    quality_flag: str = Field(default="VALID", description="质量标记 VALID / SUSPECT")


# ---------------------------------------------------------------------------
# 序列化
# ---------------------------------------------------------------------------
def _f(v) -> float | None:
    return round(float(v), 4) if v is not None else None


def _row_dict(row: HistoricalPrice) -> dict[str, Any]:
    fv = row.feature_vector or {}
    supplier_name = None
    unit_price = _f(row.unit_price)
    return {
        "id": str(row.id),
        "supplier_code": row.supplier_code,
        "part_no": row.part_no,
        "category": row.category,
        "material_code": row.material_code,
        "quantity": _f(row.quantity),
        "unit_price": unit_price,
        "currency": row.currency,
        "tax_basis": row.tax_basis,
        "shape": fv.get("shape"),
        "tolerance_grade": fv.get("tolerance_grade"),
        "appearance": fv.get("appearance"),
        "thread": fv.get("thread"),
        "laser_mark": fv.get("laser_mark"),
        "process_names": list(fv.get("processes") or []),
        "weight_basis": fv.get("weight_basis"),
        "dims_mm": fv.get("dims_mm") or [],
        "volume_mm3": fv.get("volume_mm3"),
        "surface_area_mm2": fv.get("surface_area_mm2"),
        "weight_kg": fv.get("weight_kg"),
        "quality_flag": row.quality_flag,
        "has_embedding": row.embedding is not None,
        "normalized_at": row.normalized_at.isoformat() if row.normalized_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


# ---------------------------------------------------------------------------
# 向量重建（新增 / 修改共用）
# ---------------------------------------------------------------------------
def _rebuild_vector(row: HistoricalPrice, data: HistoricalPriceWrite) -> None:
    """根据业务字段重建 feature_vector 与 embedding。

    与历史向量同步（sync_historical_price_vectors）口径保持一致：优先显式几何量，
    其次从 weight_basis 文本解析尺寸/体积；形态走 resolve_effective_shape。
    """
    dims = list(data.dims_mm) if data.dims_mm else dimensions_from_basis(data.weight_basis)
    volume = data.volume_mm3 if data.volume_mm3 is not None else volume_from_basis(data.weight_basis)
    effective_shape = resolve_effective_shape(None, data.shape, data.weight_basis)

    area = data.surface_area_mm2
    # 圆柱类：表面积与「直径×长度」强冗余，且历史件多无可靠表面积，置空避免污染向量。
    if is_round_shape(effective_shape):
        area = None

    embedding = build_feature_vector(
        dims=dims,
        weight_kg=data.weight_kg,
        volume_mm3=volume,
        quantity=data.quantity,
        surface_area_mm2=area,
        shape=effective_shape,
        tolerance_grade=data.tolerance_grade,
        appearance=data.appearance,
        thread=data.thread,
        weight_basis=data.weight_basis,
    )
    payload = feature_payload(
        dims=dims,
        weight_kg=data.weight_kg,
        volume_mm3=volume,
        quantity=data.quantity,
        surface_area_mm2=area,
        material_code=data.material_code,
        surface_treatment=None,
        category=data.category,
        shape=effective_shape,
        tolerance_grade=data.tolerance_grade,
        appearance=data.appearance,
        thread=data.thread,
        laser_mark=data.laser_mark,
        processes=list(data.process_names or []),
    )
    # weight_basis 也存进 payload，便于前端编辑时回显
    payload["weight_basis"] = data.weight_basis

    row.feature_vector = payload
    row.embedding = embedding
    row.normalized_at = datetime.now(timezone.utc)


def _apply_write(row: HistoricalPrice, data: HistoricalPriceWrite) -> None:
    row.supplier_code = data.supplier_code
    row.part_no = data.part_no
    row.category = data.category
    row.material_code = data.material_code
    row.quantity = data.quantity
    row.unit_price = data.unit_price
    row.currency = data.currency
    row.tax_basis = data.tax_basis
    row.quality_flag = data.quality_flag
    _rebuild_vector(row, data)


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------
@router.get("")
def list_historical_prices(
    category: str | None = Query(default=None, description="类别 S / BJ"),
    material: str | None = Query(default=None, description="材料编码"),
    supplier_code: str | None = Query(default=None, description="供应商编码"),
    keyword: str | None = Query(default=None, description="模糊搜索：料号"),
    limit: int = Query(default=200, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """历史价列表（分页 + 筛选）。"""
    stmt = select(HistoricalPrice).order_by(HistoricalPrice.created_at.desc())
    if category:
        stmt = stmt.where(HistoricalPrice.category == category.upper())
    if material:
        stmt = stmt.where(HistoricalPrice.material_code == material)
    if supplier_code:
        stmt = stmt.where(HistoricalPrice.supplier_code == supplier_code)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(HistoricalPrice.part_no.ilike(like))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.limit(limit).offset(offset)).scalars().all()
    return {"total": total, "items": [_row_dict(r) for r in rows]}


@router.get("/{price_id}")
def get_historical_price(
    price_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = _get_or_404(db, price_id)
    return _row_dict(row)


@router.post("")
def create_historical_price(
    data: HistoricalPriceWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = HistoricalPrice()
    _apply_write(row, data)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _row_dict(row)


@router.put("/{price_id}")
def update_historical_price(
    price_id: str,
    data: HistoricalPriceWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = _get_or_404(db, price_id)
    _apply_write(row, data)
    db.commit()
    db.refresh(row)
    return _row_dict(row)


@router.delete("/{price_id}")
def delete_historical_price(
    price_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = _get_or_404(db, price_id)
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": price_id}


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------
def _get_or_404(db: Session, price_id: str) -> HistoricalPrice:
    try:
        uid = uuid.UUID(price_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="无效的记录 ID") from exc
    row = db.get(HistoricalPrice, uid)
    if row is None:
        raise HTTPException(status_code=404, detail="历史价记录不存在")
    return row
