"""原材料费管理路由：材料档案 + 原材料单价 / 损耗率维护。

- 列表默认仅返回启用材料（供新增零件选材）；include_inactive=true 返回全部（管理页使用）
- 新增 / 修改 / 启停：仅成本管理员（COST_ADMIN）与系统管理员（ADMIN）
- 修改单价会更新 price_updated_at 并写入审计日志（MATERIAL_PRICE_UPDATE）
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.cost_base import Material, MaterialSpecTier
from app.models.part import Part
from app.models.user import User
from app.schemas.schemas import (
    MaterialCreate,
    MaterialOut,
    MaterialSpecTierCreate,
    MaterialSpecTierOut,
    MaterialSpecTierUpdate,
    MaterialUpdate,
)
from app.services.audit import audit
from app.services.spec_dims import (
    SHAPE_DIMS,
    dims_overlap,
    get_tier_dims,
    legacy_spec_dims,
    normalize_shape,
    normalize_spec_dims,
    primary_range,
    tier_label as _format_tier_label,
)

router = APIRouter(prefix="/materials", tags=["materials"])


def _snapshot(m: Material) -> dict:
    return {
        "code": m.code,
        "name": m.name,
        "material_group": m.material_group,
        "density_kg_m3": float(m.density_kg_m3) if m.density_kg_m3 is not None else None,
        "price_per_kg": float(m.price_per_kg) if m.price_per_kg is not None else None,
        "scrap_rate": float(m.scrap_rate) if m.scrap_rate is not None else None,
        "unit": m.unit,
        "is_active": m.is_active,
        "notes": m.notes,
    }


def _tier_snapshot(t: MaterialSpecTier) -> dict:
    return {
        "id": str(t.id),
        "material_id": str(t.material_id),
        "shape": t.shape,
        "spec_dims": get_tier_dims(t),
        "spec_min": float(t.spec_min),
        "spec_max": float(t.spec_max),
        "price": float(t.price),
        "billing": t.billing,
        "is_active": bool(t.is_active),
        "sort_order": t.sort_order,
        "note": t.note,
    }


def _tier_label(t: MaterialSpecTier) -> str:
    return _format_tier_label(t.shape, get_tier_dims(t))


def _validate_tier_data(
    db: Session,
    material_id: uuid.UUID,
    data: dict,
    exclude_id: uuid.UUID | None = None,
) -> None:
    existing = db.get(MaterialSpecTier, exclude_id) if exclude_id is not None else None
    shape = normalize_shape(data.get("shape") or (existing.shape if existing else ""))
    if shape not in SHAPE_DIMS:
        raise HTTPException(
            status_code=400,
            detail="形态不合法（SQUARE 方件 / ROD 圆件 / TUBE 圆管 / LENGTH 按长度）",
        )
    data["shape"] = shape
    if "price" in data and data["price"] is not None and data["price"] <= 0:
        raise HTTPException(status_code=400, detail="档位单价必须大于 0")
    if "note" in data and isinstance(data["note"], str):
        data["note"] = data["note"].strip() or None

    # 解析多维度规格范围：优先 spec_dims；兼容旧接口仅传 spec_min / spec_max
    raw_dims = data.get("spec_dims") if "spec_dims" in data else None
    if raw_dims is not None:
        try:
            dims = normalize_spec_dims(shape, raw_dims)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    elif "spec_min" in data or "spec_max" in data:
        lo, hi = data.get("spec_min"), data.get("spec_max")
        if existing is not None and shape == normalize_shape(existing.shape):
            ex_lo, ex_hi = primary_range(shape, get_tier_dims(existing))
            if lo is None:
                lo = ex_lo
            if hi is None:
                hi = ex_hi
        if lo is None or hi is None:
            raise HTTPException(status_code=400, detail="请填写规格下限与上限")
        if float(hi) < float(lo):
            raise HTTPException(status_code=400, detail="规格上限不能小于规格下限")
        if float(hi) <= 0:
            raise HTTPException(status_code=400, detail="规格上限必须大于 0")
        dims = legacy_spec_dims(shape, float(lo), float(hi))
    elif existing is not None:
        if shape == normalize_shape(existing.shape):
            dims = get_tier_dims(existing)
        else:
            ex_shape = normalize_shape(existing.shape)
            ex_lo, ex_hi = primary_range(ex_shape, get_tier_dims(existing))
            dims = legacy_spec_dims(shape, ex_lo, ex_hi)
    else:
        raise HTTPException(status_code=400, detail="请填写各维度规格范围")
    data["spec_dims"] = dims
    data["spec_min"], data["spec_max"] = primary_range(shape, dims)

    # 同材料同形态：所有维度范围均重叠视为冲突
    siblings = (
        db.execute(
            select(MaterialSpecTier).where(
                MaterialSpecTier.material_id == material_id,
                func.upper(MaterialSpecTier.shape) == shape,
            )
        )
        .scalars()
        .all()
    )
    for t in siblings:
        if exclude_id is not None and t.id == exclude_id:
            continue
        if dims_overlap(dims, get_tier_dims(t)):
            raise HTTPException(
                status_code=400,
                detail=f"与已有档位「{_tier_label(t)}」规格重复或冲突，请调整规格值",
            )


@router.get("/{material_id}/tiers", response_model=list[MaterialSpecTierOut])
def list_material_tiers(
    material_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not db.get(Material, material_id):
        raise HTTPException(status_code=404, detail="材料不存在")
    rows = (
        db.execute(
            select(MaterialSpecTier)
            .where(MaterialSpecTier.material_id == material_id)
            .order_by(MaterialSpecTier.shape, MaterialSpecTier.spec_min, MaterialSpecTier.spec_max)
        )
        .scalars()
        .all()
    )
    return rows


@router.post("/{material_id}/tiers", response_model=MaterialSpecTierOut)
def create_material_tier(
    material_id: uuid.UUID,
    body: MaterialSpecTierCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("COST_ADMIN")),
):
    mat = db.get(Material, material_id)
    if not mat:
        raise HTTPException(status_code=404, detail="材料不存在")
    data = body.model_dump()
    _validate_tier_data(db, material_id, data)
    tier = MaterialSpecTier(material_id=material_id, **data)
    db.add(tier)
    db.commit()
    db.refresh(tier)
    audit(
        db,
        action="MATERIAL_TIER_CREATE",
        entity_type="material_tier",
        entity_id=tier.id,
        user_id=user.id,
        after=_tier_snapshot(tier),
        request=request,
    )
    return tier


@router.patch("/{material_id}/tiers/{tier_id}", response_model=MaterialSpecTierOut)
def update_material_tier(
    material_id: uuid.UUID,
    tier_id: uuid.UUID,
    body: MaterialSpecTierUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("COST_ADMIN")),
):
    tier = db.get(MaterialSpecTier, tier_id)
    if not tier or tier.material_id != material_id:
        raise HTTPException(status_code=404, detail="规格档位不存在")
    data = body.model_dump(exclude_unset=True)
    _validate_tier_data(db, material_id, data, exclude_id=tier_id)
    before = _tier_snapshot(tier)
    for k, v in data.items():
        setattr(tier, k, v)
    db.add(tier)
    db.commit()
    db.refresh(tier)
    audit(
        db,
        action="MATERIAL_TIER_UPDATE",
        entity_type="material_tier",
        entity_id=tier.id,
        user_id=user.id,
        before=before,
        after=_tier_snapshot(tier),
        request=request,
    )
    return tier


@router.delete("/{material_id}/tiers/{tier_id}")
def delete_material_tier(
    material_id: uuid.UUID,
    tier_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("COST_ADMIN")),
):
    tier = db.get(MaterialSpecTier, tier_id)
    if not tier or tier.material_id != material_id:
        raise HTTPException(status_code=404, detail="规格档位不存在")
    before = _tier_snapshot(tier)
    db.delete(tier)
    db.commit()
    audit(
        db,
        action="MATERIAL_TIER_DELETE",
        entity_type="material_tier",
        entity_id=tier_id,
        user_id=user.id,
        before=before,
        request=request,
    )
    return {"ok": True, "deleted": before}


def _validate_payload(data: dict) -> None:
    if "price_per_kg" in data and data["price_per_kg"] is not None and data["price_per_kg"] <= 0:
        raise HTTPException(status_code=400, detail="原材料单价必须大于 0")
    if "scrap_rate" in data and data["scrap_rate"] is not None:
        if data["scrap_rate"] < 0 or data["scrap_rate"] > 0.95:
            raise HTTPException(status_code=400, detail="损耗率需在 0% ~ 95% 之间")
    if "density_kg_m3" in data and data["density_kg_m3"] is not None and data["density_kg_m3"] <= 0:
        raise HTTPException(status_code=400, detail="密度必须大于 0")


@router.get("", response_model=list[MaterialOut])
def list_materials(
    include_inactive: bool = False,
    group: str | None = None,
    keyword: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Material)
    if not include_inactive:
        stmt = stmt.where(Material.is_active == True)  # noqa: E712
    if group:
        stmt = stmt.where(Material.material_group == group)
    if keyword:
        kw = f"%{keyword.strip()}%"
        stmt = stmt.where(or_(Material.code.ilike(kw), Material.name.ilike(kw)))
    stmt = stmt.order_by(Material.material_group, Material.code)
    return db.execute(stmt).scalars().all()


@router.post("", response_model=MaterialOut)
def create_material(
    body: MaterialCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("COST_ADMIN")),
):
    data = body.model_dump()
    data["code"] = (data.get("code") or "").strip()
    data["name"] = (data.get("name") or "").strip()
    if not data["code"] or not data["name"]:
        raise HTTPException(status_code=400, detail="材料牌号与名称不能为空")
    _validate_payload(data)
    exists = db.execute(
        select(Material).where(func.lower(Material.code) == data["code"].lower())
    ).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=400, detail=f"材料牌号「{data['code']}」已存在")

    mat = Material(**data)
    if mat.price_per_kg is not None:
        mat.price_updated_at = datetime.now(timezone.utc)
    db.add(mat)
    db.commit()
    db.refresh(mat)
    audit(
        db,
        action="MATERIAL_CREATE",
        entity_type="material",
        entity_id=mat.id,
        user_id=user.id,
        after=_snapshot(mat),
        request=request,
    )
    return mat


@router.patch("/{material_id}", response_model=MaterialOut)
def update_material(
    material_id: uuid.UUID,
    body: MaterialUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("COST_ADMIN")),
):
    mat = db.get(Material, material_id)
    if not mat:
        raise HTTPException(status_code=404, detail="材料不存在")

    data = body.model_dump(exclude_unset=True)
    if "code" in data:
        data["code"] = (data["code"] or "").strip()
        if not data["code"]:
            raise HTTPException(status_code=400, detail="材料牌号不能为空")
        if data["code"] != mat.code:
            dup = db.execute(
                select(Material).where(func.lower(Material.code) == data["code"].lower())
            ).scalar_one_or_none()
            if dup and dup.id != mat.id:
                raise HTTPException(status_code=400, detail=f"材料牌号「{data['code']}」已存在")
    if "name" in data:
        data["name"] = (data["name"] or "").strip()
        if not data["name"]:
            raise HTTPException(status_code=400, detail="材料名称不能为空")
    _validate_payload(data)

    before = _snapshot(mat)
    price_changed = "price_per_kg" in data and data["price_per_kg"] != before["price_per_kg"]
    for k, v in data.items():
        setattr(mat, k, v)
    if price_changed and mat.price_per_kg is not None:
        mat.price_updated_at = datetime.now(timezone.utc)
    db.add(mat)
    db.commit()
    db.refresh(mat)

    after = _snapshot(mat)
    audit(
        db,
        action="MATERIAL_PRICE_UPDATE" if price_changed else "MATERIAL_UPDATE",
        entity_type="material",
        entity_id=mat.id,
        user_id=user.id,
        before=before,
        after=after,
        request=request,
    )
    return mat


@router.delete("/{material_id}")
def delete_material(
    material_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("COST_ADMIN")),
):
    """删除材料（仅未被任何零件引用时可删；已被引用请改为停用）。"""
    mat = db.get(Material, material_id)
    if not mat:
        raise HTTPException(status_code=404, detail="材料不存在")

    used = db.execute(select(func.count(Part.id)).where(Part.material_id == material_id)).scalar_one()
    if used and int(used) > 0:
        raise HTTPException(
            status_code=400,
            detail=f"该材料已被 {int(used)} 个零件引用，无法删除；可改为「停用」",
        )

    before = _snapshot(mat)
    db.execute(delete(Material).where(Material.id == material_id))
    db.commit()
    audit(
        db,
        action="MATERIAL_DELETE",
        entity_type="material",
        entity_id=material_id,
        user_id=user.id,
        before=before,
        request=request,
    )
    return {"ok": True, "deleted": before}
