"""历史成交成本拆分（材料费 / 表面处理费 / 加工费）查询接口。"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.adapters import LLMError
from app.ai.history_parse_assist import HistoryParseError, history_parse_assist
from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.supplier import PurchaseOrder, Supplier
from app.models.user import User
from app.services.history_recommendation import recommend_history_price

router = APIRouter(prefix="/history", tags=["history"])

SOURCE = "HISTORY_IMPORT_26115195"


@router.post("/price-recommendation")
def price_recommendation(
    payload: dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Recommend a tax-exclusive purchase-price range from similar historical deals."""
    try:
        return recommend_history_price(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/ai-parse")
def ai_parse_drawing(
    file_2d: UploadFile | None = File(default=None, description="2D 图纸（PDF/DWG/DXF/图片），后端渲染首页给多模态模型识图"),
    file_3d: UploadFile | None = File(default=None, description="3D 图纸（STEP），后端用 OCCT 提取几何量以文本形式提供给模型"),
    context: str | None = Form(default=None, description="图纸解析上下文 JSON 字符串（preview-parse 的 suggested/annotations/features）"),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """AI 识图：识别历史报价检索所需字段（材料 / 形态 / 尺寸 / 公差 / 外观 / 螺纹 / 打码 / 工序）。

    分工：
    - 2D 图纸渲染成图片给多模态模型「看」（材料/公差/螺纹/表面处理等语义标注）；
    - 3D 图纸（STEP）不渲染成图，由 OCCT 提取的几何量（长宽高/体积/表面积/孔候选）
      以文本上下文提供给模型「读」（精确几何量不靠 AI 看图猜）。

    AI 只做识图与字段建议，不做金额估算与历史价检索；前端将建议回填表单后，
    仍由 history/price-recommendation 的两层检索（向量 + 精排）给出建议价。
    """
    ctx: dict[str, Any] = {}
    if context:
        try:
            parsed = json.loads(context)
            if isinstance(parsed, dict):
                ctx = parsed
        except Exception:
            ctx = {}

    image_bytes = None
    image_name = None
    # 2D 图纸：渲染成图给模型看（优先）
    if file_2d is not None:
        image_bytes = file_2d.file.read()
        image_name = file_2d.filename or ""
    # 3D 图纸：不渲染，但把 STEP 文件内容标记进上下文（几何量已由 preview-parse 的 suggested 提供）
    step_hint = None
    if file_3d is not None:
        step_hint = f"3D 图纸已上传（{file_3d.filename or ''}），其几何量（长宽高/体积/表面积/孔候选）见解析上下文中的 suggested 字段，无需看图。"
    if step_hint:
        ctx = dict(ctx)
        ctx["step_hint"] = step_hint

    try:
        return history_parse_assist(db, image_bytes=image_bytes, image_name=image_name, context=ctx)
    except HistoryParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=f"AI 调用失败：{exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI 识图失败：{exc}") from exc


def _f(v) -> float | None:
    return round(float(v), 4) if v is not None else None


def _num_text(v: str) -> str:
    try:
        f = float(v)
        return f"{f:g}"
    except Exception:
        return v


def _spec_from_basis(basis: dict[str, Any]) -> str | None:
    """从历史成本依据的重量口径文本中提取毛坯规格（如 Φ55×342、30×77×120）。"""
    wb = str(basis.get("weight_basis") or "")
    if not wb:
        return None
    # 方料毛坯（包围盒）：30×77×120mm
    m = re.search(
        r"方料毛坯[^：:]*[:：]\s*([0-9.]+)\s*[×xX*]\s*([0-9.]+)\s*[×xX*]\s*([0-9.]+)",
        wb,
    )
    if m:
        return "×".join(_num_text(g) for g in m.groups())
    # 圆棒 / 镀铬棒：Φ55.0×L342mm、Φ15×L345mm
    m = re.search(r"[ΦφØ]\s*([0-9.]+)\s*[×xX*]\s*L?\s*([0-9.]+)", wb)
    if m:
        return f"Φ{_num_text(m.group(1))}×{_num_text(m.group(2))}"
    # 铝型材：40×80×壁厚2mm × 长 1000mm
    m = re.search(
        r"铝型材\s*([0-9.]+)\s*[×xX*]\s*([0-9.]+)\s*[×xX*]\s*壁厚\s*([0-9.]+)\s*mm\s*[×xX*]\s*长\s*([0-9.]+)",
        wb,
    )
    if m:
        return f"{_num_text(m.group(1))}×{_num_text(m.group(2))}×壁厚{_num_text(m.group(3))}×L{_num_text(m.group(4))}"
    # 图纸尺寸：940×870mm，按钣金常用厚度 1.2mm
    m = re.search(r"图纸尺寸\s*([0-9.]+)\s*[×xX*]\s*([0-9.]+)", wb)
    if m:
        t = re.search(r"厚度\s*([0-9.]+)\s*mm", wb)
        dims = [_num_text(m.group(1)), _num_text(m.group(2))]
        return (f"{_num_text(t.group(1))}×" + "×".join(dims)) if t else "×".join(dims)
    return None


def _row(po: PurchaseOrder, supplier_name: str | None) -> dict[str, Any]:
    basis = po.cost_basis or {}
    excl = float(po.unit_price) if po.unit_price is not None else None
    mat = float(po.material_cost) if po.material_cost is not None else None
    surf = float(po.surface_cost) if po.surface_cost is not None else None
    proc = float(po.processing_cost) if po.processing_cost is not None else None
    prefix = (po.part_no or "").split("-")[0] if po.part_no else None
    qty = float(po.quantity) if po.quantity is not None else None
    incl = basis.get("price_incl_tax")
    incl = float(incl) if incl is not None else None
    return {
        "id": str(po.id),
        "order_no": po.order_no,
        "ordered_at": po.ordered_at.isoformat() if po.ordered_at else None,
        "supplier": supplier_name,
        "supplier_code": po.supplier_code,
        "part_no": po.part_no,
        "part_name": po.part_name,
        "category": prefix,
        "shape": po.shape,
        "spec": _spec_from_basis(basis),
        "quantity": _f(po.quantity),
        "quote_price": _f(po.quote_price),
        "unit_price_excl_tax": _f(po.unit_price),
        "price_incl_tax": _f(incl),
        "tax_rate": _f(po.tax_rate),
        "amount_excl": round(excl * qty, 2) if (excl is not None and qty is not None) else None,
        "amount_incl": round(incl * qty, 2) if (incl is not None and qty is not None) else None,
        "material_code": po.material_code,
        "material_weight_kg": _f(po.material_weight_kg),
        "material_cost": _f(po.material_cost),
        "surface_treatment": po.surface_treatment,
        "surface_cost": _f(po.surface_cost),
        "processing_cost": _f(po.processing_cost),
        "material_share": round(mat / excl, 4) if (mat is not None and excl) else None,
        "surface_share": round(surf / excl, 4) if (surf is not None and excl) else None,
        "processing_share": round(proc / excl, 4) if (proc is not None and excl) else None,
        "material_price_basis": po.material_price_basis,
        "weight_basis": basis.get("weight_basis"),
        "surface_basis": basis.get("surface_basis"),
        "data_source": po.data_source,
    }


def _load(db: Session):
    rows = db.execute(
        select(PurchaseOrder, Supplier.name)
        .join(Supplier, Supplier.supplier_code == PurchaseOrder.supplier_code, isouter=True)
        .order_by(PurchaseOrder.ordered_at, PurchaseOrder.order_no, PurchaseOrder.part_no)
    ).all()
    return [_row(po, name) for po, name in rows]


@router.get("/deals")
def list_history_deals(
    supplier: str | None = Query(default=None, description="供应商名称，如 鹏顺 / 宗铭钣金"),
    category: str | None = Query(default=None, description="类别前缀 S / BJ"),
    material: str | None = Query(default=None, description="材料编码，如 6061-T6"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """历史成交明细（含材料费 / 表面处理费 / 加工费拆分）。"""
    rows = _load(db)
    if supplier:
        rows = [r for r in rows if r["supplier"] == supplier]
    if category:
        rows = [r for r in rows if (r["category"] or "").upper() == category.upper()]
    if material:
        rows = [r for r in rows if (r["material_code"] or "").lower() == material.lower()]
    return rows


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    excl = sum(r["unit_price_excl_tax"] or 0 for r in rows)
    mat = sum(r["material_cost"] or 0 for r in rows)
    surf = sum(r["surface_cost"] or 0 for r in rows)
    proc = sum(r["processing_cost"] or 0 for r in rows)
    return {
        "count": len(rows),
        "unit_price_excl_tax": round(excl, 2),
        "material_cost": round(mat, 2),
        "surface_cost": round(surf, 2),
        "processing_cost": round(proc, 2),
        "material_share": round(mat / excl, 4) if excl else None,
        "surface_share": round(surf / excl, 4) if excl else None,
        "processing_share": round(proc / excl, 4) if excl else None,
    }


@router.get("/splits/summary")
def history_split_summary(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """成本拆分汇总：整体 + 按供应商 / 类别 / 材料 / 表面处理。"""
    rows = _load(db)
    groups: dict[str, dict[str, list]] = {
        "by_supplier": defaultdict(list),
        "by_category": defaultdict(list),
        "by_material": defaultdict(list),
        "by_surface": defaultdict(list),
    }
    for r in rows:
        groups["by_supplier"][r["supplier"] or "-"].append(r)
        groups["by_category"][r["category"] or "-"].append(r)
        groups["by_material"][r["material_code"] or "-"].append(r)
        groups["by_surface"][r["surface_treatment"] or "-"].append(r)
    return {
        "overall": _summary(rows),
        **{k: {name: _summary(v) for name, v in sorted(d.items())} for k, d in groups.items()},
        "note": "加工费 = 未税单价 − 材料费 − 表面处理费，含供应商管理费与利润（暂未单独拆分）",
    }
