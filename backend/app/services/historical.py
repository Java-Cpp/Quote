"""历史价格检索与校准。

原则：校准幅度受规则约束；样本不足或相似度低时降低置信度并提示，不得过度外推。
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.supplier import HistoricalPrice

PRICE = Decimal("0.0001")


def _q(v: Decimal) -> Decimal:
    return v.quantize(PRICE, rounding=ROUND_HALF_UP)


def retrieve_similar(
    db: Session,
    *,
    category: str,
    material_code: str | None = None,
    limit: int = 10,
) -> list[dict]:
    """按类别 / 材料检索历史价格样本。后续可接入 RAG 向量检索增强相似度。"""
    stmt = select(HistoricalPrice).where(HistoricalPrice.category == category)
    if material_code:
        stmt = stmt.where(HistoricalPrice.material_code == material_code)
    stmt = stmt.order_by(HistoricalPrice.normalized_at.desc()).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return [
        {
            "id": str(r.id),
            "category": r.category,
            "material_code": r.material_code,
            "quantity": str(r.quantity),
            "unit_price": str(r.unit_price),
            "tax_basis": r.tax_basis,
            "normalized_at": r.normalized_at.isoformat(),
        }
        for r in rows
    ]


def calibrate(
    baseline_unit_price: Decimal,
    samples: list[dict],
    *,
    max_adjust_ratio: Decimal = Decimal("0.15"),
) -> dict:
    """基于历史样本对基准价做有边界校准。

    返回 {calibrated_price, confidence, note}。
    样本不足时置信度低，不做校准，直接返回基准价并提示。
    """
    if len(samples) < 3:
        return {
            "calibrated_price": baseline_unit_price,
            "confidence": Decimal("0.3"),
            "note": "历史样本不足（<3），暂不做校准，仅以成本基准价为准。",
        }

    prices = [Decimal(str(s["unit_price"])) for s in samples]
    avg = sum(prices, Decimal("0")) / len(prices)

    # 校准目标向历史均价靠拢，但幅度受 max_adjust_ratio 约束
    delta = avg - baseline_unit_price
    ratio = delta / baseline_unit_price if baseline_unit_price else Decimal("0")
    if ratio > max_adjust_ratio:
        ratio = max_adjust_ratio
    elif ratio < -max_adjust_ratio:
        ratio = -max_adjust_ratio

    calibrated = baseline_unit_price * (Decimal("1") + ratio)

    # 置信度：样本量越大越高，但封顶
    confidence = min(Decimal("0.9"), Decimal("0.5") + Decimal(len(samples)) * Decimal("0.05"))

    return {
        "calibrated_price": _q(calibrated),
        "confidence": confidence,
        "note": f"基于 {len(samples)} 条历史样本校准，幅度限制 ±{max_adjust_ratio*100}%。",
    }
