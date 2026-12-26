"""零件档案路由。"""
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.config import settings
from app.db.session import get_db
from app.models.cost_base import Material
from app.models.drawing import DrawingAnnotation, DrawingFeature, DrawingPage
from app.models.part import Drawing, Part
from app.models.quote import AiAnalysis, ProcessCost, ProcessRoute, QuoteRecord
from app.models.supplier import PurchaseOrder, SupplierQuote
from app.models.user import User
from app.schemas.schemas import PartCreate, PartOut, PartUpdate
from app.services.audit import audit
from app.services.spec_dims import ALL_DIMS, PRIMARY_DIM, SHAPE_DIMS, normalize_shape
from app.services.instant_pricing import load_pricing_config

router = APIRouter(prefix="/parts", tags=["parts"])


def _normalize_process_fields(db: Session, data: dict) -> None:
    """校验并规整加工参数（材料/表面处理/公差/外观/螺纹/数量），选项来自后台计价配置。"""
    cfg = load_pricing_config(db, include_inactive=True)
    tol_map, app_map, surf_map = cfg["tolerance_map"], cfg["appearance_map"], cfg["surface_map"]
    if "tolerance_grade" in data and data["tolerance_grade"] is not None:
        code = str(data["tolerance_grade"]).strip().lower()
        if code in ("f",):
            code = "precision"
        elif code in ("c", "v"):
            code = "m"
        if code not in tol_map:
            raise HTTPException(status_code=400, detail="公差等级不在后台计价配置的选项中")
        data["tolerance_grade"] = code
    elif "tolerance_grade" in data and data["tolerance_grade"] is None:
        # 图纸未标注公差：回退到「无」档（系数 1.0）
        data["tolerance_grade"] = "none" if "none" in tol_map else ("m" if "m" in tol_map else None)
    if "appearance" in data and data["appearance"] is not None:
        code = str(data["appearance"]).strip().upper()
        if code not in app_map:
            raise HTTPException(status_code=400, detail="外观要求不在后台计价配置的选项中")
        data["appearance"] = code
    elif "appearance" in data and data["appearance"] is None:
        data["appearance"] = "STANDARD" if "STANDARD" in app_map else None
    if "surface_treatment" in data and data["surface_treatment"] is not None:
        code = str(data["surface_treatment"]).strip().upper()
        if code not in surf_map:
            raise HTTPException(status_code=400, detail="表面处理工艺不在后台计价配置的选项中")
        data["surface_treatment"] = code
        preset = surf_map[code]
        if code == "NONE":
            data["surface_color"] = None
            data["surface_gloss"] = None
        else:
            if not data.get("surface_gloss") and "surface_gloss" not in data:
                data["surface_gloss"] = preset.get("default_gloss") or None
            if not data.get("surface_color") and "surface_color" not in data:
                data["surface_color"] = preset.get("default_color") or None
            if "surface_gloss" in data and not data.get("surface_gloss"):
                data["surface_gloss"] = preset.get("default_gloss") or None
            if "surface_color" in data and not data.get("surface_color"):
                data["surface_color"] = preset.get("default_color") or None
            if data.get("surface_color") and preset.get("colors") and data["surface_color"] not in preset["colors"]:
                raise HTTPException(status_code=400, detail="表面处理颜色不在该工艺可选项内")
            if data.get("surface_gloss") and preset.get("glosses") and data["surface_gloss"] not in preset["glosses"]:
                raise HTTPException(status_code=400, detail="表面处理光泽不在该工艺可选项内")
    if "quantity" in data:
        try:
            q = int(data["quantity"]) if data["quantity"] is not None else 1
        except Exception:
            raise HTTPException(status_code=400, detail="数量必须为整数")
        if q < 1 or q > 1000000:
            raise HTTPException(status_code=400, detail="数量需在 1 ~ 1000000 之间")
        data["quantity"] = q
    if "blank_shape" in data:
        shape = normalize_shape(data.get("blank_shape"))
        if not shape:
            data["blank_shape"] = None
        elif shape not in SHAPE_DIMS:
            raise HTTPException(
                status_code=400,
                detail="毛坯形态不合法（SQUARE 方件 / ROD 圆件 / TUBE 圆管 / LENGTH 按长度）",
            )
        else:
            data["blank_shape"] = shape
    if "blank_dims" in data:
        raw = data.get("blank_dims")
        if raw is None:
            data["blank_dims"] = None
        elif not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="毛坯规格维度格式不正确")
        else:
            shape_hint = normalize_shape(data.get("blank_shape"))
            allowed = {k for k, _ in SHAPE_DIMS.get(shape_hint, [])} if shape_hint in SHAPE_DIMS else set(ALL_DIMS)
            dims: dict[str, float] = {}
            for k, v in raw.items():
                key = str(k or "").strip().lower()
                if v is None or v == "":
                    continue
                if key not in allowed:
                    raise HTTPException(status_code=400, detail=f"毛坯规格包含不支持的维度：{key}")
                try:
                    fv = float(v)
                except Exception:
                    raise HTTPException(status_code=400, detail="毛坯规格值必须为数字")
                if fv < 0 or fv > 1000000:
                    raise HTTPException(status_code=400, detail="毛坯规格值需在 0 ~ 1000000 mm 之间")
                dims[key] = fv
            data["blank_dims"] = dims or None
    shape_now = data.get("blank_shape")
    dims_now = data.get("blank_dims")
    if shape_now and dims_now:
        pk = PRIMARY_DIM.get(shape_now)
        if pk and dims_now.get(pk) is not None:
            data["blank_spec_mm"] = dims_now[pk]
    for key, label in (("blank_spec_mm", "规格值"), ("blank_length_mm", "计费长度")):
        if key in data and data[key] is not None:
            try:
                v = float(data[key])
            except Exception:
                raise HTTPException(status_code=400, detail=f"{label}必须为数字")
            if v < 0 or v > 1000000:
                raise HTTPException(status_code=400, detail=f"{label}需在 0 ~ 1000000 mm 之间")
            data[key] = v
    if "process_plan" in data:
        plan = data.get("process_plan")
        if plan is None:
            data["process_plan"] = None
        else:
            route_names = {
                r["process_name"]
                for items in (cfg.get("routes") or {}).values()
                for r in items
            }
            tr = cfg.get("thread_route")
            if tr:
                route_names.add(tr["process_name"])
            cleaned = []
            for item in plan:
                if not isinstance(item, dict):
                    continue
                pname = str(item.get("process_name") or "").strip()
                if not pname:
                    continue
                if route_names and pname not in route_names:
                    raise HTTPException(status_code=400, detail=f"加工工序「{pname}」不在计价配置的工艺路线中")
                _hours = item.get("hours")
                try:
                    hours = max(0.0, min(100000.0, float(_hours))) if _hours is not None else 1.0
                except (TypeError, ValueError):
                    hours = 1.0
                cleaned.append(
                    {
                        "process_name": pname,
                        "hours": hours,
                    }
                )
            data["process_plan"] = cleaned or None


@router.get("", response_model=list[PartOut])
def list_parts(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rows = db.execute(select(Part).order_by(Part.created_at.desc())).scalars().all()
    return rows


@router.post("", response_model=PartOut)
def create_part(
    body: PartCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    payload = body.model_dump()
    _normalize_process_fields(db, payload)
    part = Part(**payload, created_by=user.id)
    db.add(part)
    db.commit()
    db.refresh(part)
    audit(db, action="PART_CREATE", entity_type="part", entity_id=part.id, user_id=user.id, after=payload, request=request)
    return part


@router.get("/{part_id}", response_model=PartOut)
def get_part(part_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    part = db.get(Part, part_id)
    if not part:
        raise HTTPException(status_code=404, detail="零件不存在")
    return part


@router.patch("/{part_id}", response_model=PartOut)
def update_part(
    part_id: uuid.UUID,
    body: PartUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """编辑零件信息（部分更新：仅更新请求中传入的字段）。"""
    part = db.get(Part, part_id)
    if not part:
        raise HTTPException(status_code=404, detail="零件不存在")

    data = body.model_dump(exclude_unset=True)
    if "part_no" in data:
        data["part_no"] = (data["part_no"] or "").strip()
        if not data["part_no"]:
            raise HTTPException(status_code=400, detail="零件编号不能为空")
    if "name" in data:
        data["name"] = (data["name"] or "").strip()
        if not data["name"]:
            raise HTTPException(status_code=400, detail="零件名称不能为空")
    if "category" in data:
        cat = (data["category"] or "").strip().upper()
        if cat not in ("CNC", "LATHE", "SHEET_METAL"):
            raise HTTPException(status_code=400, detail="零件类别不合法（CNC / LATHE / SHEET_METAL）")
        data["category"] = cat
    if data.get("material_id") is not None:
        if not db.get(Material, data["material_id"]):
            raise HTTPException(status_code=400, detail="所选材料不存在")
    for key in ("drawing_no", "revision", "description"):
        if key in data and isinstance(data[key], str):
            data[key] = data[key].strip() or None
    _normalize_process_fields(db, data)

    editable = (
        "part_no", "name", "category", "material_id", "drawing_no", "revision",
        "length_mm", "width_mm", "height_mm", "weight_kg", "description",
        "tolerance_grade", "surface_treatment", "surface_color", "surface_gloss",
        "appearance", "thread", "laser_mark", "quantity", "process_plan",
        "blank_shape", "blank_dims", "blank_spec_mm", "blank_length_mm",
    )
    before = {k: (float(getattr(part, k)) if k in ("length_mm", "width_mm", "height_mm", "weight_kg", "blank_spec_mm", "blank_length_mm") and getattr(part, k) is not None else (str(getattr(part, k)) if k == "material_id" and getattr(part, k) is not None else getattr(part, k))) for k in editable}
    changed = {}
    for key, value in data.items():
        if key not in editable:
            continue
        if key in ("length_mm", "width_mm", "height_mm", "weight_kg", "blank_spec_mm", "blank_length_mm"):
            value = float(value) if value is not None else None
        setattr(part, key, value)
        changed[key] = str(value) if key == "material_id" and value is not None else value
    db.commit()
    db.refresh(part)

    audit(
        db,
        action="PART_UPDATE",
        entity_type="part",
        entity_id=part.id,
        user_id=user.id,
        before=before,
        after=changed,
        request=request,
    )
    return part


@router.delete("/{part_id}")
def delete_part(
    part_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """删除零件，并级联清理其图纸/解析结果/报价与成本明细（历史价格等弱引用置空）。"""
    part = db.get(Part, part_id)
    if not part:
        raise HTTPException(status_code=404, detail="零件不存在")

    before = {
        "part_no": part.part_no,
        "name": part.name,
        "category": part.category,
        "created_at": part.created_at.isoformat() if part.created_at else None,
    }
    drawing_ids = list(
        db.execute(select(Drawing.id).where(Drawing.part_id == part_id)).scalars().all()
    )
    quote_ids = list(
        db.execute(select(QuoteRecord.id).where(QuoteRecord.part_id == part_id)).scalars().all()
    )
    before["drawing_count"] = len(drawing_ids)
    before["quote_count"] = len(quote_ids)

    # 1) AI 分析（引用图纸或报价）
    if drawing_ids or quote_ids:
        conds = []
        if drawing_ids:
            conds.append(AiAnalysis.drawing_id.in_(drawing_ids))
        if quote_ids:
            conds.append(AiAnalysis.quote_id.in_(quote_ids))
        for c in conds:
            db.execute(delete(AiAnalysis).where(c))

    # 2) 报价 → 工序成本 / 工艺路线（必须先删报价，因 quote_records.drawing_id 引用 drawings）
    if quote_ids:
        db.execute(delete(ProcessCost).where(ProcessCost.quote_id.in_(quote_ids)))
        db.execute(delete(ProcessRoute).where(ProcessRoute.quote_id.in_(quote_ids)))
        db.execute(delete(QuoteRecord).where(QuoteRecord.id.in_(quote_ids)))

    # 3) 图纸解析子表 + 图纸；供应商报价/订单对图纸的弱引用置空
    if drawing_ids:
        db.execute(delete(DrawingAnnotation).where(DrawingAnnotation.drawing_id.in_(drawing_ids)))
        db.execute(delete(DrawingFeature).where(DrawingFeature.drawing_id.in_(drawing_ids)))
        db.execute(delete(DrawingPage).where(DrawingPage.drawing_id.in_(drawing_ids)))
        db.execute(update(SupplierQuote).where(SupplierQuote.drawing_id.in_(drawing_ids)).values(drawing_id=None))
        db.execute(update(PurchaseOrder).where(PurchaseOrder.drawing_id.in_(drawing_ids)).values(drawing_id=None))
        db.execute(delete(Drawing).where(Drawing.id.in_(drawing_ids)))

    # 4) 其他弱引用置空后删除零件
    db.execute(update(SupplierQuote).where(SupplierQuote.part_id == part_id).values(part_id=None))
    db.execute(update(PurchaseOrder).where(PurchaseOrder.part_id == part_id).values(part_id=None))
    db.execute(delete(Part).where(Part.id == part_id))
    db.commit()

    # 5) 清理内网存储的图纸文件
    try:
        folder = Path(settings.storage_root) / "drawings" / str(part_id)
        if folder.exists() and folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
    except Exception:
        pass

    audit(
        db,
        action="PART_DELETE",
        entity_type="part",
        entity_id=part_id,
        user_id=user.id,
        before=before,
        request=request,
    )
    return {"ok": True, "deleted": before}
