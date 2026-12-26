"""采购核价路由：成本计算、历史校准、审批状态机。"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.part import Drawing, Part
from app.models.quote import AiAnalysis, ProcessCost, ProcessRoute, QuoteRecord
from app.models.user import User
from app.schemas.schemas import (
    EstimateOut,
    InstantQuoteRequest,
    QuoteCalculateRequest,
    QuoteOut,
    SpecInput,
)
from app.services.audit import audit
from app.services.cost_engine import CostResult, cost_engine
from app.services.instant_pricing import RULE_VERSION as INSTANT_RULE_VERSION, estimate_spec

router = APIRouter(prefix="/quotes", tags=["quotes"])


def _gen_quote_no() -> str:
    return f"Q{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"


def _to_dict(q: QuoteRecord) -> dict:
    return QuoteOut.model_validate(q).model_dump()


def _persist_quote(
    db: Session,
    *,
    part: Part,
    drawing: Drawing,
    quantity: float,
    tax_basis: str,
    result: CostResult,
    cost_rule_version: str,
    material_code: str | None,
    user: User,
) -> QuoteRecord:
    """将成本引擎结果持久化为报价记录 + 工艺路线 / 工序成本快照。"""
    def _sum(ctype: str) -> float:
        return float(sum(i.amount for i in result.items if i.cost_type == ctype))

    quote = QuoteRecord(
        quote_no=_gen_quote_no(),
        part_id=part.id,
        drawing_id=drawing.id,
        quantity=quantity,
        tax_basis=tax_basis,
        material_cost=_sum("MATERIAL"),
        processing_cost=_sum("PROCESSING"),
        surface_treatment_cost=_sum("SURFACE_TREATMENT"),
        laser_mark_cost=_sum("LASER_MARK"),
        heat_treatment_cost=_sum("HEAT_TREATMENT"),
        outsource_cost=_sum("OUTSOURCE"),
        inspection_cost=_sum("INSPECTION"),
        overhead_cost=_sum("OVERHEAD"),
        profit_amount=_sum("PROFIT"),
        tax_amount=_sum("TAX"),
        baseline_unit_price=float(result.baseline_unit_price),
        status="DRAFT",
        cost_rule_version=cost_rule_version,
        created_by=user.id,
    )
    db.add(quote)
    db.flush()

    for i, item in enumerate(result.items):
        if item.cost_type == "PROCESSING":
            route = ProcessRoute(
                quote_id=quote.id,
                sequence_no=i + 1,
                process_name_snapshot=item.description,
                parameters={},
                review_status="PENDING",
            )
            db.add(route)
            db.flush()
        db.add(
            ProcessCost(
                quote_id=quote.id,
                cost_type=item.cost_type,
                description=item.description,
                amount=float(item.amount),
                currency="CNY",
                formula_snapshot=item.formula_snapshot,
                rule_version=item.rule_version,
            )
        )

    # 建议价 = 确定性成本引擎结果（图纸参数 + 计价配置）；不使用历史成交价校准/反推材料费与加工费
    quote.suggested_unit_price = float(result.baseline_unit_price)
    has_material = any(i.cost_type == "MATERIAL" for i in result.items)
    has_processing = any(i.cost_type == "PROCESSING" for i in result.items)
    quote.confidence = 0.9 if (has_material and has_processing) else (0.7 if (has_material or has_processing) else 0.5)

    db.commit()
    db.refresh(quote)
    return quote


@router.get("", response_model=list[QuoteOut])
def list_quotes(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(select(QuoteRecord).order_by(QuoteRecord.created_at.desc())).scalars().all()
    return rows


@router.get("/{quote_id}", response_model=QuoteOut)
def get_quote(quote_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = db.get(QuoteRecord, quote_id)
    if not q:
        raise HTTPException(status_code=404, detail="报价不存在")
    return q


@router.post("/estimate", response_model=EstimateOut)
def estimate_price(
    spec: SpecInput,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """按采购参数即时估价（不落库，用于新建零件页的预估价 / 参数弹窗联动）。"""
    return estimate_spec(db, spec.model_dump())


@router.post("/instant", response_model=QuoteOut)
def create_instant_quote(
    body: InstantQuoteRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """新建零件页：按参数化规格生成 DRAFT 报价（确定性成本引擎计算）。"""
    part = db.get(Part, body.part_id)
    if not part:
        raise HTTPException(status_code=404, detail="零件不存在")
    drawing = db.get(Drawing, body.drawing_id)
    if not drawing or drawing.part_id != part.id:
        raise HTTPException(status_code=404, detail="图纸不存在或不属于该零件")

    est = estimate_spec(db, body.spec.model_dump())
    cost_input = est["cost_input"]
    result = cost_engine.calculate(cost_input, INSTANT_RULE_VERSION)
    quote = _persist_quote(
        db,
        part=part,
        drawing=drawing,
        quantity=float(body.spec.quantity),
        tax_basis=body.spec.tax_basis,
        result=result,
        cost_rule_version=INSTANT_RULE_VERSION,
        material_code=(cost_input.get("material") or {}).get("code"),
        user=user,
    )
    audit(
        db,
        action="QUOTE_CREATE",
        entity_type="quote_record",
        entity_id=quote.id,
        user_id=user.id,
        after={"quote_no": quote.quote_no, "baseline": float(quote.baseline_unit_price), "source": "instant"},
        request=request,
    )
    return quote


@router.post("", response_model=QuoteOut)
def create_quote(
    body: QuoteCalculateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    part = db.get(Part, body.part_id)
    if not part:
        raise HTTPException(status_code=404, detail="零件不存在")
    drawing = db.get(Drawing, body.drawing_id)
    if not drawing:
        raise HTTPException(status_code=404, detail="图纸不存在")

    # 确定性成本引擎
    result = cost_engine.calculate(body.model_dump(), body.cost_rule_version)
    quote = _persist_quote(
        db,
        part=part,
        drawing=drawing,
        quantity=float(body.quantity),
        tax_basis=body.tax_basis,
        result=result,
        cost_rule_version=body.cost_rule_version,
        material_code=body.material.get("code") if body.material else None,
        user=user,
    )
    audit(db, action="QUOTE_CREATE", entity_type="quote_record", entity_id=quote.id, user_id=user.id,
          after={"quote_no": quote.quote_no, "baseline": float(quote.baseline_unit_price)}, request=request)
    return quote


@router.post("/{quote_id}/publish", response_model=QuoteOut)
def publish_quote(
    quote_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("COST_ADMIN")),
):
    """发布正式建议价（仅成本管理员）。"""
    q = db.get(QuoteRecord, quote_id)
    if not q:
        raise HTTPException(status_code=404, detail="报价不存在")
    # 关键字段缺失或低置信度时禁止发布
    if q.confidence is not None and q.confidence < 0.5:
        raise HTTPException(status_code=400, detail="置信度不足，需人工补充关键字段后再发布")
    q.status = "PUBLISHED"
    q.approved_by = user.id
    q.approved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(q)
    audit(db, action="QUOTE_PUBLISH", entity_type="quote_record", entity_id=q.id, user_id=user.id, request=request)
    return q


@router.post("/{quote_id}/void", response_model=QuoteOut)
def void_quote(
    quote_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("COST_ADMIN")),
):
    q = db.get(QuoteRecord, quote_id)
    if not q:
        raise HTTPException(status_code=404, detail="报价不存在")
    q.status = "VOID"
    db.commit()
    db.refresh(q)
    audit(db, action="QUOTE_VOID", entity_type="quote_record", entity_id=q.id, user_id=user.id, request=request)
    return q


@router.delete("/{quote_id}")
def delete_quote(
    quote_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """删除报价（级联清理工序成本 / 工艺路线 / AI 分析）。已发布报价仅成本管理员可删除。"""
    q = db.get(QuoteRecord, quote_id)
    if not q:
        raise HTTPException(status_code=404, detail="报价不存在")
    roles = {r.code for r in user.roles}
    if q.status == "PUBLISHED" and "COST_ADMIN" not in roles and "ADMIN" not in roles:
        raise HTTPException(status_code=403, detail="已发布报价仅成本管理员可删除")

    before = {
        "quote_no": q.quote_no,
        "part_id": str(q.part_id),
        "drawing_id": str(q.drawing_id),
        "quantity": float(q.quantity),
        "baseline_unit_price": float(q.baseline_unit_price),
        "status": q.status,
    }
    db.execute(delete(AiAnalysis).where(AiAnalysis.quote_id == quote_id))
    db.execute(delete(ProcessCost).where(ProcessCost.quote_id == quote_id))
    db.execute(delete(ProcessRoute).where(ProcessRoute.quote_id == quote_id))
    db.execute(delete(QuoteRecord).where(QuoteRecord.id == quote_id))
    db.commit()
    audit(
        db,
        action="QUOTE_DELETE",
        entity_type="quote_record",
        entity_id=quote_id,
        user_id=user.id,
        before=before,
        request=request,
    )
    return {"ok": True, "deleted": before}
