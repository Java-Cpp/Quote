"""参数化估价选项与计价配置管理（费率 / 工艺路线 / 公差 / 外观 / 表面处理）。

- 读取：所有登录用户可查看（供「选择加工参数」弹窗与计价配置页使用）
- 修改：仅成本管理员（COST_ADMIN）与系统管理员（ADMIN）
- 数据库中的配置实时影响「新增零件 / 零件编辑」的即时估价
"""
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.part import Part
from app.models.pricing_config import (
    AppearanceConfig,
    PricingFactorSwitch,
    PricingParam,
    ProcessRoutePreset,
    SurfaceTreatmentConfig,
    ToleranceGradeConfig,
)
from app.models.user import User
from app.schemas.schemas import (
    AppearanceCreate,
    AppearanceOut,
    AppearanceUpdate,
    FactorSwitchUpdate,
    PricingParamsUpdate,
    ProcessRouteCreate,
    ProcessRouteOut,
    ProcessRouteUpdate,
    SurfaceTreatmentCreate,
    SurfaceTreatmentOut,
    SurfaceTreatmentUpdate,
    ToleranceGradeCreate,
    ToleranceGradeOut,
    ToleranceGradeUpdate,
)
from app.services.audit import audit
from app.services.instant_pricing import (
    CATEGORY_NAMES,
    PRICING_FACTORS,
    RULE_VERSION,
    build_formula,
    load_pricing_config,
    pricing_options,
)

router = APIRouter(prefix="/pricing", tags=["pricing"])

_ADMIN = ("COST_ADMIN", "ADMIN")
_CODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{0,39}$")


def _num(v):
    return float(v) if v is not None else None


def _route_dict(r: ProcessRoutePreset) -> dict:
    return {
        "id": str(r.id),
        "category": r.category,
        "process_name": r.process_name,
        "hourly_rate": _num(r.hourly_rate),
        "setup_minutes": _num(r.setup_minutes),
        "cycle_minutes": _num(r.cycle_minutes),
        "sort_order": r.sort_order,
        "is_active": r.is_active,
        "notes": r.notes,
    }


def _surface_dict(s: SurfaceTreatmentConfig) -> dict:
    return {
        "code": s.code,
        "name": s.name,
        "per_kg": _num(s.per_kg),
        "min_fee": _num(s.min_fee),
        "colors": list(s.colors or []),
        "glosses": list(s.glosses or []),
        "color_extra": {k: float(v) for k, v in (s.color_extra or {}).items()},
        "gloss_extra": {k: float(v) for k, v in (s.gloss_extra or {}).items()},
        "default_color": s.default_color,
        "default_gloss": s.default_gloss,
        "note": s.note,
        "sort_order": s.sort_order,
        "is_active": s.is_active,
    }


def _tolerance_dict(t: ToleranceGradeConfig) -> dict:
    return {
        "code": t.code,
        "name": t.name,
        "factor": float(t.factor),
        "tolerance_range": t.tolerance_range,
        "roughness": t.roughness,
        "equipment": t.equipment,
        "sort_order": t.sort_order,
        "is_active": t.is_active,
    }


@router.get("/options")
def get_pricing_options(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """「选择加工参数」弹窗可选项（读取后台计价配置；全国统一）。"""
    return pricing_options(db)


@router.get("/config")
def get_pricing_config(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """计价配置总览（费率参数 + 工艺路线 + 公差 + 外观 + 表面处理）。"""
    params = [
        {
            "key": p.key,
            "value": float(p.value),
            "label": p.label,
            "description": p.description,
            "is_enabled": bool(getattr(p, "is_enabled", True)),
        }
        for p in db.execute(select(PricingParam).order_by(PricingParam.key)).scalars().all()
    ]
    routes = [
        _route_dict(r)
        for r in db.execute(
            select(ProcessRoutePreset).order_by(
                ProcessRoutePreset.category, ProcessRoutePreset.sort_order, ProcessRoutePreset.process_name
            )
        ).scalars().all()
    ]
    tolerances = [
        _tolerance_dict(t)
        for t in db.execute(
            select(ToleranceGradeConfig).order_by(ToleranceGradeConfig.sort_order, ToleranceGradeConfig.code)
        ).scalars().all()
    ]
    appearances = [
        {"code": a.code, "name": a.name, "factor": float(a.factor), "sort_order": a.sort_order, "is_active": a.is_active}
        for a in db.execute(select(AppearanceConfig).order_by(AppearanceConfig.sort_order, AppearanceConfig.code)).scalars().all()
    ]
    surfaces = [
        _surface_dict(s)
        for s in db.execute(
            select(SurfaceTreatmentConfig).order_by(SurfaceTreatmentConfig.sort_order, SurfaceTreatmentConfig.code)
        ).scalars().all()
    ]
    factor_rows = (
        db.execute(select(PricingFactorSwitch).order_by(PricingFactorSwitch.sort_order, PricingFactorSwitch.code))
        .scalars()
        .all()
    )
    row_by_code = {f.code: f for f in factor_rows}
    laser_param_enabled = next(
        (p["is_enabled"] for p in params if p["key"] == "laser_mark_price"), True
    )
    factors = []
    for idx, meta in enumerate(PRICING_FACTORS):
        row = row_by_code.get(meta["code"])
        if row is not None:
            enabled = bool(row.is_enabled)
            if row.code == "LASER_MARK":
                enabled = enabled and bool(laser_param_enabled)
            factors.append({
                "code": row.code,
                "name": row.name,
                "description": row.description,
                "is_enabled": enabled,
                "sort_order": row.sort_order,
            })
        else:
            enabled = True
            if meta["code"] == "LASER_MARK":
                enabled = bool(laser_param_enabled)
            factors.append({
                "code": meta["code"],
                "name": meta["name"],
                "description": meta.get("description"),
                "is_enabled": enabled,
                "sort_order": idx,
            })
    cfg_active = load_pricing_config(db, include_inactive=False)
    finfo = build_formula(cfg_active)
    return {
        "params": params,
        "routes": routes,
        "tolerances": tolerances,
        "appearances": appearances,
        "surface_treatments": surfaces,
        "categories": [{"code": c, "name": n} for c, n in CATEGORY_NAMES.items()],
        "factors": factors,
        "formula": finfo["formula"],
        "formula_original": finfo["formula_original"],
        "formula_detail": finfo["formula_detail"],
        "disabled_factors": finfo["disabled_factors"],
        "rule_version": RULE_VERSION,
    }


# ---------------- 计价因子总开关 ----------------
@router.patch("/factors/{code}")
def update_factor_switch(
    code: str,
    body: FactorSwitchUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    """启用 / 停用某个影响最终价格的因子（基本费率 / 工艺路线与工时 / 公差等级 / 外观要求 / 表面处理 / 激光打码）。"""
    code = (code or "").strip().upper()
    meta = next((f for f in PRICING_FACTORS if f["code"] == code), None)
    if meta is None:
        raise HTTPException(status_code=404, detail="计价因子不存在")
    row = db.get(PricingFactorSwitch, code)
    before = bool(row.is_enabled) if row is not None else None
    if row is None:
        row = PricingFactorSwitch(
            code=code,
            name=meta["name"],
            description=meta.get("description"),
            is_enabled=bool(body.is_enabled),
            sort_order=PRICING_FACTORS.index(meta),
        )
        db.add(row)
    else:
        row.is_enabled = bool(body.is_enabled)
    # 激光打码因子开关与参数开关（laser_mark_price.is_enabled）双向保持一致
    if code == "LASER_MARK":
        prow = db.get(PricingParam, "laser_mark_price")
        if prow is None:
            prow = PricingParam(
                key="laser_mark_price",
                value=1.0,
                label="激光打码（元/件）",
                description="按件计费：选择「是否激光打码：是」时，激光打码费 = 单价 × 数量",
                is_enabled=bool(body.is_enabled),
            )
            db.add(prow)
        else:
            prow.is_enabled = bool(body.is_enabled)
    db.commit()
    audit(
        db,
        action="PRICING_FACTOR_UPDATE",
        entity_type="pricing_factor",
        entity_id=None,
        user_id=user.id,
        before={"code": code, "name": meta["name"], "is_enabled": before},
        after={"code": code, "name": meta["name"], "is_enabled": bool(body.is_enabled)},
        request=request,
    )
    return {"ok": True, "code": code, "name": meta["name"], "is_enabled": bool(body.is_enabled)}


# ---------------- 基本费率 ----------------
@router.patch("/config/params")
def update_pricing_params(
    body: PricingParamsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    data = body.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(status_code=400, detail="没有需要更新的参数")
    labels = {
        "overhead_rate": "管理费用率",
        "profit_rate": "利润率",
        "tax_rate": "税率",
        "laser_mark_price": "激光打码（元/件）",
        "thread_factor": "螺纹系数",
    }
    default_values = {
        "overhead_rate": 0.15,
        "profit_rate": 0.10,
        "tax_rate": 0.13,
        "laser_mark_price": 1.0,
        "thread_factor": 1.0,
    }
    enabled_map = {
        "overhead_enabled": "overhead_rate",
        "profit_enabled": "profit_rate",
        "tax_enabled": "tax_rate",
        "laser_mark_enabled": "laser_mark_price",
    }
    before, after = {}, {}
    for key, value in data.items():
        if key in enabled_map:
            if value is None:
                continue
            pkey = enabled_map[key]
            row = db.get(PricingParam, pkey)
            if row is None:
                row = PricingParam(key=pkey, value=default_values[pkey], label=labels[pkey])
                db.add(row)
            before[f"{pkey}_enabled"] = bool(getattr(row, "is_enabled", True))
            row.is_enabled = bool(value)
            after[f"{pkey}_enabled"] = bool(value)
            continue
        if key not in labels or value is None:
            continue
        row = db.get(PricingParam, key)
        if row is None:
            row = PricingParam(key=key, value=value, label=labels[key])
            db.add(row)
        else:
            before[key] = float(row.value)
            row.value = value
        after[key] = float(value)
    if not after:
        raise HTTPException(status_code=400, detail="没有需要更新的参数")
    # 激光打码参数开关同步到因子总开关（页面顶部「六个因素」卡片与激光打码 Tab 保持一致）
    if "laser_mark_price_enabled" in after:
        code = "LASER_MARK"
        meta = next((f for f in PRICING_FACTORS if f["code"] == code), None)
        frow = db.get(PricingFactorSwitch, code)
        val = bool(after["laser_mark_price_enabled"])
        if frow is None and meta is not None:
            db.add(
                PricingFactorSwitch(
                    code=code,
                    name=meta["name"],
                    description=meta.get("description"),
                    is_enabled=val,
                    sort_order=PRICING_FACTORS.index(meta),
                )
            )
        elif frow is not None:
            frow.is_enabled = val
    db.commit()
    audit(db, action="PRICING_PARAMS_UPDATE", entity_type="pricing_config", entity_id=None, user_id=user.id, before=before, after=after, request=request)
    return {"ok": True, "after": after}


# ---------------- 工艺路线 ----------------
def _validate_route_payload(db: Session, data: dict, exclude_id: uuid.UUID | None = None) -> None:
    if "category" in data and data["category"] is not None:
        cat = (data["category"] or "").strip().upper()
        if cat not in CATEGORY_NAMES:
            raise HTTPException(status_code=400, detail="加工类型不合法（CNC / LATHE / SHEET_METAL / THREAD）")
        data["category"] = cat
    if "process_name" in data and data["process_name"] is not None:
        name = (data["process_name"] or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="工序名称不能为空")
        data["process_name"] = name
    if data.get("category") and data.get("process_name"):
        stmt = select(ProcessRoutePreset).where(
            ProcessRoutePreset.category == data["category"],
            func.lower(ProcessRoutePreset.process_name) == data["process_name"].lower(),
        )
        dup = db.execute(stmt).scalars().all()
        if any(x.id != exclude_id for x in dup):
            raise HTTPException(status_code=400, detail="该加工类型下已存在同名工序")


@router.post("/config/routes", response_model=ProcessRouteOut)
def create_route(
    body: ProcessRouteCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    data = body.model_dump()
    _validate_route_payload(db, data)
    row = ProcessRoutePreset(**data)
    if isinstance(row.notes, str):
        row.notes = row.notes.strip() or None
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, action="PRICING_ROUTE_CREATE", entity_type="pricing_route", entity_id=row.id, user_id=user.id, after=_route_dict(row), request=request)
    return row


@router.patch("/config/routes/{route_id}", response_model=ProcessRouteOut)
def update_route(
    route_id: uuid.UUID,
    body: ProcessRouteUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = db.get(ProcessRoutePreset, route_id)
    if not row:
        raise HTTPException(status_code=404, detail="工序不存在")
    data = body.model_dump(exclude_unset=True)
    if "category" in data and data["category"] is None:
        data.pop("category")
    if "process_name" in data and data["process_name"] is None:
        data.pop("process_name")
    _validate_route_payload(db, data, exclude_id=route_id)
    if "notes" in data and isinstance(data["notes"], str):
        data["notes"] = data["notes"] or None
    before = _route_dict(row)
    for k, v in data.items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    audit(db, action="PRICING_ROUTE_UPDATE", entity_type="pricing_route", entity_id=row.id, user_id=user.id, before=before, after=_route_dict(row), request=request)
    return row


@router.delete("/config/routes/{route_id}")
def delete_route(
    route_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = db.get(ProcessRoutePreset, route_id)
    if not row:
        raise HTTPException(status_code=404, detail="工序不存在")
    remaining = db.execute(
        select(func.count(ProcessRoutePreset.id)).where(
            ProcessRoutePreset.category == row.category, ProcessRoutePreset.id != route_id
        )
    ).scalar_one()
    if remaining == 0 and row.category == "CNC":
        raise HTTPException(status_code=400, detail="CNC 加工类型至少保留一道工序，可改为停用")
    before = _route_dict(row)
    db.delete(row)
    db.commit()
    audit(db, action="PRICING_ROUTE_DELETE", entity_type="pricing_route", entity_id=route_id, user_id=user.id, before=before, request=request)
    return {"ok": True, "deleted": before}


# ---------------- 公差等级 ----------------
@router.post("/config/tolerances", response_model=ToleranceGradeOut)
def create_tolerance(
    body: ToleranceGradeCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    code = body.code.strip().lower()
    if not _CODE_RE.match(code):
        raise HTTPException(status_code=400, detail="编码需以字母开头，仅含字母/数字/下划线/连字符")
    if db.get(ToleranceGradeConfig, code):
        raise HTTPException(status_code=400, detail=f"公差等级编码「{code}」已存在")
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="档位名称不能为空")
    row = ToleranceGradeConfig(
        code=code,
        name=name,
        factor=body.factor,
        tolerance_range=(body.tolerance_range or "").strip() or None,
        roughness=(body.roughness or "").strip() or None,
        equipment=(body.equipment or "").strip() or None,
        sort_order=body.sort_order,
        is_active=body.is_active,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, action="PRICING_TOLERANCE_CREATE", entity_type="pricing_tolerance", entity_id=None, user_id=user.id, after=_tolerance_dict(row), request=request)
    return row


@router.patch("/config/tolerances/{code}", response_model=ToleranceGradeOut)
def update_tolerance(
    code: str,
    body: ToleranceGradeUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = db.get(ToleranceGradeConfig, code)
    if not row:
        raise HTTPException(status_code=404, detail="公差等级不存在")
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
        if not data["name"]:
            raise HTTPException(status_code=400, detail="档位名称不能为空")
    for k in ("tolerance_range", "roughness", "equipment"):
        if k in data and isinstance(data[k], str):
            data[k] = data[k].strip() or None
    before = _tolerance_dict(row)
    for k, v in data.items():
        if v is not None or k in ("tolerance_range", "roughness", "equipment"):
            setattr(row, k, v)
    db.commit()
    db.refresh(row)
    audit(db, action="PRICING_TOLERANCE_UPDATE", entity_type="pricing_tolerance", entity_id=None, user_id=user.id, before=before, after=_tolerance_dict(row), request=request)
    return row


@router.delete("/config/tolerances/{code}")
def delete_tolerance(
    code: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = db.get(ToleranceGradeConfig, code)
    if not row:
        raise HTTPException(status_code=404, detail="公差等级不存在")
    if code == "m":
        raise HTTPException(status_code=400, detail="默认档位 m（中等级）不可删除，可改为停用")
    used = db.execute(select(func.count(Part.id)).where(Part.tolerance_grade == code)).scalar_one()
    if used:
        raise HTTPException(status_code=400, detail=f"已有 {used} 个零件使用该公差等级，无法删除；可改为停用")
    total = db.execute(select(func.count(ToleranceGradeConfig.code))).scalar_one()
    if total <= 1:
        raise HTTPException(status_code=400, detail="至少保留一个公差等级")
    before = {"code": code, "name": row.name, "factor": float(row.factor)}
    db.delete(row)
    db.commit()
    audit(db, action="PRICING_TOLERANCE_DELETE", entity_type="pricing_tolerance", entity_id=None, user_id=user.id, before=before, request=request)
    return {"ok": True, "deleted": code}


# ---------------- 外观要求 ----------------
@router.post("/config/appearances", response_model=AppearanceOut)
def create_appearance(
    body: AppearanceCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    code = body.code.strip().lower()
    if not _CODE_RE.match(code):
        raise HTTPException(status_code=400, detail="编码需以字母开头，仅含字母/数字/下划线/连字符")
    if db.get(AppearanceConfig, code):
        raise HTTPException(status_code=400, detail=f"外观要求编码「{code}」已存在")
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="名称不能为空")
    row = AppearanceConfig(code=code, name=name, factor=body.factor, sort_order=body.sort_order, is_active=body.is_active)
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, action="PRICING_APPEARANCE_CREATE", entity_type="pricing_appearance", entity_id=None, user_id=user.id, after={"code": code, "name": name, "factor": body.factor}, request=request)
    return row


@router.patch("/config/appearances/{code}", response_model=AppearanceOut)
def update_appearance(
    code: str,
    body: AppearanceUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = db.get(AppearanceConfig, code)
    if not row:
        raise HTTPException(status_code=404, detail="外观要求不存在")
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
        if not data["name"]:
            raise HTTPException(status_code=400, detail="名称不能为空")
    before = {"name": row.name, "factor": float(row.factor), "is_active": row.is_active}
    for k, v in data.items():
        if v is not None:
            setattr(row, k, v)
    db.commit()
    db.refresh(row)
    audit(db, action="PRICING_APPEARANCE_UPDATE", entity_type="pricing_appearance", entity_id=None, user_id=user.id, before=before, after={"name": row.name, "factor": float(row.factor), "is_active": row.is_active}, request=request)
    return row


@router.delete("/config/appearances/{code}")
def delete_appearance(
    code: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = db.get(AppearanceConfig, code)
    if not row:
        raise HTTPException(status_code=404, detail="外观要求不存在")
    if code == "STANDARD":
        raise HTTPException(status_code=400, detail="默认项 STANDARD（常规外观）不可删除，可改为停用")
    used = db.execute(select(func.count(Part.id)).where(Part.appearance == code)).scalar_one()
    if used:
        raise HTTPException(status_code=400, detail=f"已有 {used} 个零件使用该外观要求，无法删除；可改为停用")
    total = db.execute(select(func.count(AppearanceConfig.code))).scalar_one()
    if total <= 1:
        raise HTTPException(status_code=400, detail="至少保留一个外观要求")
    before = {"code": code, "name": row.name}
    db.delete(row)
    db.commit()
    audit(db, action="PRICING_APPEARANCE_DELETE", entity_type="pricing_appearance", entity_id=None, user_id=user.id, before=before, request=request)
    return {"ok": True, "deleted": code}


# ---------------- 表面处理工艺 ----------------
def _clean_list(values: list[str]) -> list[str]:
    out: list[str] = []
    for v in values or []:
        s = str(v).strip()
        if s and s not in out:
            out.append(s)
    return out


def _clean_extra(extra, allowed: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for k, v in dict(extra or {}).items():
        key = str(k).strip()
        if key in allowed and v is not None:
            try:
                num = float(v)
            except Exception:
                continue
            if num != 0:
                out[key] = num
    return out


def _normalize_surface_payload(data: dict) -> None:
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
        if not data["name"]:
            raise HTTPException(status_code=400, detail="工艺名称不能为空")
    if "colors" in data and data["colors"] is not None:
        data["colors"] = _clean_list(data["colors"])
    if "glosses" in data and data["glosses"] is not None:
        data["glosses"] = _clean_list(data["glosses"])
    for k in ("color_extra", "gloss_extra"):
        if k in data and data[k] is not None:
            try:
                data[k] = {str(kk).strip(): float(vv) for kk, vv in data[k].items() if vv is not None and float(vv) != 0}
            except Exception:
                raise HTTPException(status_code=400, detail="加价配置格式不正确")
    for k in ("default_color", "default_gloss", "note"):
        if k in data and isinstance(data[k], str):
            data[k] = data[k].strip() or None


@router.post("/config/surfaces", response_model=SurfaceTreatmentOut)
def create_surface(
    body: SurfaceTreatmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    code = body.code.strip().upper()
    if not _CODE_RE.match(code):
        raise HTTPException(status_code=400, detail="编码需以字母开头，仅含字母/数字/下划线/连字符")
    if db.get(SurfaceTreatmentConfig, code):
        raise HTTPException(status_code=400, detail=f"表面处理编码「{code}」已存在")
    data = body.model_dump()
    data["code"] = code
    _normalize_surface_payload(data)
    colors = data.get("colors") or []
    glosses = data.get("glosses") or []
    data["color_extra"] = _clean_extra(data.get("color_extra"), colors)
    data["gloss_extra"] = _clean_extra(data.get("gloss_extra"), glosses)
    if data.get("default_color") and colors and data["default_color"] not in colors:
        raise HTTPException(status_code=400, detail="默认颜色需在可选颜色列表内")
    if data.get("default_gloss") and glosses and data["default_gloss"] not in glosses:
        raise HTTPException(status_code=400, detail="默认光泽需在可选光泽列表内")
    row = SurfaceTreatmentConfig(**data)
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, action="PRICING_SURFACE_CREATE", entity_type="pricing_surface", entity_id=None, user_id=user.id, after=_surface_dict(row), request=request)
    return row


@router.patch("/config/surfaces/{code}", response_model=SurfaceTreatmentOut)
def update_surface(
    code: str,
    body: SurfaceTreatmentUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = db.get(SurfaceTreatmentConfig, code)
    if not row:
        raise HTTPException(status_code=404, detail="表面处理工艺不存在")
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is None:
        data.pop("name")
    _normalize_surface_payload(data)
    new_colors = data.get("colors") if data.get("colors") is not None else list(row.colors or [])
    new_glosses = data.get("glosses") if data.get("glosses") is not None else list(row.glosses or [])
    if "color_extra" in data:
        data["color_extra"] = _clean_extra(data["color_extra"], new_colors)
    else:
        data["color_extra"] = _clean_extra(row.color_extra, new_colors)
    if "gloss_extra" in data:
        data["gloss_extra"] = _clean_extra(data["gloss_extra"], new_glosses)
    else:
        data["gloss_extra"] = _clean_extra(row.gloss_extra, new_glosses)
    data["colors"] = new_colors
    data["glosses"] = new_glosses
    d_color = data.get("default_color", row.default_color)
    d_gloss = data.get("default_gloss", row.default_gloss)
    if d_color and new_colors and d_color not in new_colors:
        raise HTTPException(status_code=400, detail="默认颜色需在可选颜色列表内")
    if d_gloss and new_glosses and d_gloss not in new_glosses:
        raise HTTPException(status_code=400, detail="默认光泽需在可选光泽列表内")
    before = _surface_dict(row)
    for k, v in data.items():
        if k in ("default_color", "default_gloss", "note"):
            setattr(row, k, v)
        elif v is not None:
            setattr(row, k, v)
    db.commit()
    db.refresh(row)
    audit(db, action="PRICING_SURFACE_UPDATE", entity_type="pricing_surface", entity_id=None, user_id=user.id, before=before, after=_surface_dict(row), request=request)
    return row


@router.delete("/config/surfaces/{code}")
def delete_surface(
    code: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
):
    row = db.get(SurfaceTreatmentConfig, code)
    if not row:
        raise HTTPException(status_code=404, detail="表面处理工艺不存在")
    if code == "NONE":
        raise HTTPException(status_code=400, detail="默认项 NONE（不做表面处理）不可删除")
    used = db.execute(select(func.count(Part.id)).where(Part.surface_treatment == code)).scalar_one()
    if used:
        raise HTTPException(status_code=400, detail=f"已有 {used} 个零件使用该表面处理工艺，无法删除；可改为停用")
    total = db.execute(select(func.count(SurfaceTreatmentConfig.code))).scalar_one()
    if total <= 1:
        raise HTTPException(status_code=400, detail="至少保留一个表面处理项")
    before = _surface_dict(row)
    db.delete(row)
    db.commit()
    audit(db, action="PRICING_SURFACE_DELETE", entity_type="pricing_surface", entity_id=None, user_id=user.id, before=before, request=request)
    return {"ok": True, "deleted": code}
