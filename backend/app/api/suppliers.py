"""供应商管理（多供应商档案 CRUD）+ 供应商数据总览（供「供应商数据」可视化页面使用）。

- 读取：所有登录用户
- 新增 / 修改 / 删除：成本管理员（COST_ADMIN）与系统管理员（ADMIN）
- 供应商数据（成交统计）按 purchase_orders 全量数据实时聚合，支持任意数量供应商；
  没有任何成交的供应商同样会出现在列表中（笔数 0、金额为空）。
"""
from __future__ import annotations

import statistics
import uuid
from collections import Counter, defaultdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.supplier import PurchaseOrder, Supplier, SupplierQuote
from app.models.user import User
from app.schemas.schemas import SupplierCreate, SupplierUpdate
from app.services.audit import audit

router = APIRouter(prefix="/suppliers", tags=["suppliers"])

SOURCE = "HISTORY_IMPORT_26115195"
_ADMIN = ("COST_ADMIN", "ADMIN")

QTY_BANDS: list[tuple[str, float, float]] = [
    ("1件", 1, 1),
    ("2-3件", 2, 3),
    ("4-8件", 4, 8),
    ("9件及以上", 9, 1e9),
]


def _f(v, nd: int = 2) -> float | None:
    return round(float(v), nd) if v is not None else None


def _pct(part: float, total: float) -> float | None:
    return round(part / total, 4) if total else None


def _supplier_dict(s: Supplier) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "supplier_code": s.supplier_code,
        "name": s.name,
        "region": s.region,
        "capabilities": list(s.capabilities or []),
        "notes": s.notes,
        "is_active": bool(s.is_active),
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


def _supplier_stats(rows: list[PurchaseOrder]) -> dict[str, Any]:
    count = len(rows)
    prices = [float(r.unit_price) for r in rows if r.unit_price is not None]
    excl = sum(prices)
    mat = sum(float(r.material_cost or 0) for r in rows)
    surf = sum(float(r.surface_cost or 0) for r in rows)
    proc = sum(float(r.processing_cost or 0) for r in rows)

    # 材料分布（笔数 + 金额）
    mat_cnt: Counter[str] = Counter()
    mat_amt: defaultdict[str, float] = defaultdict(float)
    for r in rows:
        code = r.material_code or "未填写"
        mat_cnt[code] += 1
        mat_amt[code] += float(r.material_cost or 0)
    materials = [
        {
            "code": code,
            "count": cnt,
            "share": _pct(cnt, count),
            "cost": round(mat_amt[code], 2),
            "cost_share": _pct(mat_amt[code], excl),
        }
        for code, cnt in mat_cnt.most_common()
    ]

    # 表面处理分布（笔数 + 金额）
    surf_cnt: Counter[str] = Counter((r.surface_treatment or "未填写") for r in rows)
    surf_amt: defaultdict[str, float] = defaultdict(float)
    for r in rows:
        surf_amt[r.surface_treatment or "未填写"] += float(r.surface_cost or 0)
    surfaces = [
        {
            "name": name,
            "count": cnt,
            "share": _pct(cnt, count),
            "cost": round(surf_amt[name], 2),
            "cost_share": _pct(surf_amt[name], excl),
        }
        for name, cnt in surf_cnt.most_common()
    ]

    # 形态分布（圆棒 / 方料 / 钣金）
    shape_cnt: Counter[str] = Counter((r.shape or "钣金") for r in rows)
    shapes = [{"shape": s, "count": cnt, "share": _pct(cnt, count)} for s, cnt in shape_cnt.most_common()]

    # 数量区间：笔数 + 平均未税单价
    qty_bands = []
    for label, lo, hi in QTY_BANDS:
        band_rows = [r for r in rows if r.quantity is not None and lo <= float(r.quantity) <= hi]
        band_prices = [float(r.unit_price) for r in band_rows if r.unit_price is not None]
        qty_bands.append(
            {
                "band": label,
                "count": len(band_rows),
                "avg_unit_price": round(sum(band_prices) / len(band_prices), 2) if band_prices else None,
            }
        )

    # 单价最高的零件（用于"高价件"速览）
    top_parts = [
        {
            "part_no": r.part_no,
            "part_name": r.part_name,
            "shape": r.shape or "钣金",
            "quantity": _f(r.quantity, 1),
            "material_code": r.material_code,
            "surface_treatment": r.surface_treatment,
            "unit_price": _f(r.unit_price),
            "material_cost": _f(r.material_cost),
            "surface_cost": _f(r.surface_cost),
            "processing_cost": _f(r.processing_cost),
            "ordered_at": r.ordered_at.isoformat() if r.ordered_at else None,
        }
        for r in sorted(rows, key=lambda x: float(x.unit_price or 0), reverse=True)[:8]
    ]

    return {
        "count": count,
        "total_excl_tax": round(excl, 2),
        "avg_unit_price": round(excl / count, 2) if count else None,
        "median_unit_price": round(statistics.median(prices), 2) if prices else None,
        "min_unit_price": round(min(prices), 2) if prices else None,
        "max_unit_price": round(max(prices), 2) if prices else None,
        "material_cost": round(mat, 2),
        "surface_cost": round(surf, 2),
        "processing_cost": round(proc, 2),
        "material_share": _pct(mat, excl),
        "surface_share": _pct(surf, excl),
        "processing_share": _pct(proc, excl),
        "materials": materials,
        "surfaces": surfaces,
        "shapes": shapes,
        "qty_bands": qty_bands,
        "top_parts": top_parts,
    }


# ================= 供应商档案 CRUD =================
def _norm_capabilities(values: list[str] | None) -> list[str]:
    seen: list[str] = []
    for v in values or []:
        s = str(v).strip()
        if s and s not in seen:
            seen.append(s)
    return seen


def _check_unique(db: Session, code: str | None, name: str | None, exclude_id: uuid.UUID | None = None) -> None:
    if code:
        rows = db.execute(select(Supplier).where(func.lower(Supplier.supplier_code) == code.lower())).scalars().all()
        if any(r.id != exclude_id for r in rows):
            raise HTTPException(status_code=400, detail=f"供应商编码「{code}」已存在")
    if name:
        rows = db.execute(select(Supplier).where(func.lower(Supplier.name) == name.lower())).scalars().all()
        if any(r.id != exclude_id for r in rows):
            raise HTTPException(status_code=400, detail=f"供应商名称「{name}」已存在")


@router.get("")
def list_suppliers(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """供应商档案列表（全部，含停用）。"""
    rows = db.execute(select(Supplier).order_by(Supplier.name)).scalars().all()
    return [_supplier_dict(s) for s in rows]


@router.post("")
def create_supplier(
    body: SupplierCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
) -> dict[str, Any]:
    """新增供应商档案。"""
    code = (body.supplier_code or "").strip()
    name = (body.name or "").strip()
    if not code:
        raise HTTPException(status_code=400, detail="供应商编码不能为空")
    if not name:
        raise HTTPException(status_code=400, detail="供应商名称不能为空")
    _check_unique(db, code, name)
    row = Supplier(
        supplier_code=code,
        name=name,
        region=(body.region or "").strip() or None,
        capabilities=_norm_capabilities(body.capabilities),
        notes=(body.notes or "").strip() or None,
        is_active=bool(body.is_active),
    )
    db.add(row)
    db.flush()
    after = _supplier_dict(row)
    db.commit()
    db.refresh(row)
    audit(db, action="SUPPLIER_CREATE", entity_type="supplier", entity_id=row.id, user_id=user.id, after=after, request=request)
    return _supplier_dict(row)


@router.patch("/{supplier_id}")
def update_supplier(
    supplier_id: uuid.UUID,
    body: SupplierUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
) -> dict[str, Any]:
    """编辑供应商档案（编码 / 名称 / 地区 / 能力 / 备注 / 启用状态）。"""
    row = db.get(Supplier, supplier_id)
    if not row:
        raise HTTPException(status_code=404, detail="供应商不存在")
    data = body.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(status_code=400, detail="没有需要更新的字段")

    if "supplier_code" in data:
        code = (data["supplier_code"] or "").strip()
        if not code:
            raise HTTPException(status_code=400, detail="供应商编码不能为空")
        _check_unique(db, code, None, exclude_id=supplier_id)
        data["supplier_code"] = code
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="供应商名称不能为空")
        _check_unique(db, None, name, exclude_id=supplier_id)
        data["name"] = name
    if "region" in data:
        data["region"] = (data["region"] or "").strip() or None
    if "notes" in data:
        data["notes"] = (data["notes"] or "").strip() or None
    if "capabilities" in data:
        data["capabilities"] = _norm_capabilities(data["capabilities"])
    if "is_active" in data:
        data["is_active"] = bool(data["is_active"])

    before = _supplier_dict(row)
    for k, v in data.items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    audit(db, action="SUPPLIER_UPDATE", entity_type="supplier", entity_id=row.id, user_id=user.id, before=before, after=_supplier_dict(row), request=request)
    return _supplier_dict(row)


@router.delete("/{supplier_id}")
def delete_supplier(
    supplier_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_ADMIN)),
) -> dict[str, Any]:
    """删除供应商档案；存在历史成交 / 报价时禁止删除，可改为停用。"""
    row = db.get(Supplier, supplier_id)
    if not row:
        raise HTTPException(status_code=404, detail="供应商不存在")
    po_count = db.execute(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.supplier_code == row.supplier_code)).scalar() or 0
    quote_count = db.execute(select(func.count()).select_from(SupplierQuote).where(SupplierQuote.supplier_code == row.supplier_code)).scalar() or 0
    if po_count or quote_count:
        raise HTTPException(
            status_code=400,
            detail=(
                f"该供应商存在 {po_count} 笔历史成交、{quote_count} 条报价，"
                "不能删除；可在编辑中将状态改为停用"
            ),
        )
    before = _supplier_dict(row)
    db.delete(row)
    db.commit()
    audit(db, action="SUPPLIER_DELETE", entity_type="supplier", entity_id=None, user_id=user.id, before=before, request=request)
    return {"ok": True, "deleted": str(supplier_id)}


# ================= 供应商数据总览 =================
@router.get("/overview")
def suppliers_overview(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """供应商数据总览：全部供应商档案 + 历史成交统计 + 数据来源说明。

    支持任意数量供应商：统计按 purchase_orders 全量实时聚合；无成交的供应商也会返回（笔数 0）。
    """
    suppliers = db.execute(select(Supplier).order_by(Supplier.name)).scalars().all()
    po_rows = db.execute(
        select(PurchaseOrder).order_by(PurchaseOrder.ordered_at, PurchaseOrder.order_no, PurchaseOrder.part_no)
    ).scalars().all()

    by_supplier: defaultdict[Any, list[PurchaseOrder]] = defaultdict(list)
    for po in po_rows:
        by_supplier[po.supplier_code].append(po)

    supplier_items: list[dict[str, Any]] = []
    for s in suppliers:
        supplier_items.append(
            {
                "id": str(s.id),
                "supplier_code": s.supplier_code,
                "name": s.name,
                "region": s.region,
                "capabilities": list(s.capabilities or []),
                "notes": s.notes,
                "is_active": bool(s.is_active),
                "stats": _supplier_stats(by_supplier.get(s.supplier_code, [])),
            }
        )

    total_deals = sum(item["stats"]["count"] for item in supplier_items)
    total_excl = sum(item["stats"]["total_excl_tax"] for item in supplier_items)
    all_stats = _supplier_stats(po_rows)
    active_count = sum(1 for s in suppliers if s.is_active)

    # 数据来源（表名 / 字段 / 行数 / 维护入口），便于接口自描述与文档生成
    data_sources = [
        {
            "table": "suppliers",
            "label": "供应商档案",
            "row_count": len(suppliers),
            "columns": ["supplier_code 供应商编码", "name 名称", "region 地区", "capabilities 能力", "notes 备注", "is_active 启用"],
            "maintain": "「供应商数据」页面新增 / 编辑 / 删除（成本管理员 / 系统管理员）；接口 /api/suppliers",
            "used_by": "purchase_orders.supplier_code、supplier_quotes.supplier_code、historical_prices.supplier_code",
        },
        {
            "table": "purchase_orders",
            "label": "历史成交（含成本拆分）",
            "row_count": len(po_rows),
            "columns": [
                "supplier_code 供应商编码", "part_no 料号", "order_no 采购单号", "shape 形态", "quantity 数量",
                "unit_price 未税单价", "material_code 材料", "material_cost 材料费",
                "surface_treatment 表面处理", "surface_cost 表面处理费", "processing_cost 加工费（含管理/利润）",
                "ordered_at 采购日期", "data_source 来源标记",
            ],
            "maintain": "python -m app.import_history 幂等导入（data_source=HISTORY_IMPORT_26115195）；拆分依据见 docs/历史成交成本拆分-2026-12-21.md",
            "used_by": "本页统计、成交明细列表、/api/history/*、AI 问数（只读）",
        },
    ]

    return {
        "summary": {
            "supplier_count": len(suppliers),
            "active_supplier_count": active_count,
            "inactive_supplier_count": len(suppliers) - active_count,
            "deal_count": total_deals,
            "total_excl_tax": round(total_excl, 2),
            "overall": all_stats,
        },
        "suppliers": supplier_items,
        "data_sources": data_sources,
    }
