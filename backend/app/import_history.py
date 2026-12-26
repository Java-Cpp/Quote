"""导入 SCA26115195F1 历史成交（111 笔）及其成本拆分（材料费 / 表面处理费 / 加工费）。

数据来源：
- 成交明细：C:/Users/Administrator/Desktop/报价/SCA26115195F1.xlsx（sheet1，111 行）
- 拆分结果：app/data/history_26115195_split.json（由图纸解析 STEP/DWG/PDF + 公司《材料核算表》《原材料价格》
  + 网络行情计算生成，计算口径见 docs/历史成交成本拆分-2026-12-21.md）

幂等：按（供应商 + 采购单号 + 料号）存在则跳过。
用法：python -m app.import_history
"""
from __future__ import annotations

import json
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.supplier import PurchaseOrder, Supplier

DATA = Path(__file__).parent / "data" / "history_26115195_split.json"
SOURCE = "HISTORY_IMPORT_26115195"

# 表面处理中文原文 → 枚举 code 显式映射（历史数据常见取值）
_SURFACE_ALIAS: dict[str, str] = {
    "喷砂阳极氧化（本色）": "SANDBLAST_ANODIZE",
    "拉丝（除毛刺）": "BRUSHED",
    "镀铬棒（材料已含镀铬 2 丝）": "CHROME_PLATE",
    "加硬镀铬棒（材料已含镀铬 2 丝）": "CHROME_PLATE",
    "烤漆（白皱纹 ZCJZ-1058）": "PAINT_BAKE",
    "喷漆": "PAINT_SPRAY",
    "包胶（PU）": "PU_COATING",
    "无": "NONE",
    "无（不氧化）": "NONE",
    "无（镀锌板自带镀锌层）": "NONE",
}


def _normalize_surface_treatment(raw) -> str:
    """把历史数据里的表面处理文本统一归一到枚举 code，杜绝「中文原文 vs code」两套语义。

    优先级：显式映射 → AI 语义匹配 → 原值兜底（匹配不上不臆造，保留原值以便人工核对）。
    """
    if raw is None:
        return "NONE"
    s = str(raw).strip()
    if not s:
        return "NONE"
    if s in _SURFACE_ALIAS:
        return _SURFACE_ALIAS[s]
    # 已是 code（如 NONE / SANDBLAST_ANODIZE）直接放行
    try:
        from app.services.instant_pricing import SURFACE_TREATMENTS

        codes = {t["code"] for t in SURFACE_TREATMENTS}
        if s in codes:
            return s
        surfaces = {t["code"]: t for t in SURFACE_TREATMENTS}
        from app.ai.history_parse_assist import _match_surface_treatment

        matched = _match_surface_treatment(s, surfaces)
        return matched or s
    except Exception:
        return s


def _d(v) -> Decimal | None:
    if v is None or v == "":
        return None
    return Decimal(str(v))


def _date(v) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def main() -> None:
    rows = json.loads(DATA.read_text(encoding="utf-8"))
    db = SessionLocal()
    try:
        suppliers = {s.name: s for s in db.execute(select(Supplier)).scalars().all()}
        created = skipped = 0
        for r in rows:
            sup = suppliers.get(r["供应商"])
            if sup is None:
                raise SystemExit(f"未找到供应商：{r['供应商']}（请先运行 python -m app.calibrate_company）")
            exists = db.execute(
                select(PurchaseOrder).where(
                    PurchaseOrder.supplier_code == sup.supplier_code,
                    PurchaseOrder.order_no == r["采购单号"],
                    PurchaseOrder.part_no == r["料号"],
                )
            ).scalars().first()
            if exists:
                skipped += 1
                continue
            po = PurchaseOrder(
                supplier_code=sup.supplier_code,
                order_no=r["采购单号"],
                part_no=r["料号"],
                part_name=r.get("品名"),
                shape=(r.get("规格") or None),
                quantity=_d(r["采购数"]),
                unit_price=_d(r["未税单价"]),
                quote_price=_d(r["报价单价"]),
                currency="CNY",
                tax_included=False,
                tax_rate=_d(r["税率"]) / Decimal("100") if r.get("税率") is not None else None,
                ordered_at=_date(r["采购日期"]),
                delivered_at=_date(r.get("需求日期")) if r.get("需求日期") else None,
                quality_status="HISTORY",
                data_source=SOURCE,
                notes=f"含税单价 {r.get('含税单价')}；合计 {r.get('合计')}；来源 SCA26115195F1.xlsx",
                material_code=r.get("材料"),
                material_price_basis=r.get("材料计价依据"),
                material_weight_kg=_d(r.get("材料重量kg")),
                material_cost=_d(r.get("材料费")),
                surface_treatment=_normalize_surface_treatment(r.get("表面处理")),
                surface_cost=_d(r.get("表面处理费")),
                processing_cost=_d(r.get("加工费(含管理利润)")),
                cost_basis={
                    "weight_basis": r.get("重量口径"),
                    "surface_basis": r.get("表面处理依据"),
                    "net_weight_kg": r.get("净重kg"),
                    "surface_area_m2": r.get("表面积m2"),
                    "price_excl_tax": r.get("未税单价"),
                    "price_incl_tax": r.get("含税单价"),
                    "material_share": r.get("材料占比"),
                    "surface_share": r.get("表面占比"),
                    "processing_share": r.get("加工占比"),
                    "processing_note": "加工费=未税单价-材料费-表面处理费，含供应商管理费与利润",
                },
            )
            db.add(po)
            created += 1
        db.commit()
        from app.services.historical_vector_store import sync_historical_price_vectors

        vector_rows = sync_historical_price_vectors(db)
        db.commit()
        print(f"purchase_orders 导入完成：新增 {created}，跳过已存在 {skipped}，总计 {len(rows)}")
        print(f"历史向量同步完成：新增或更新 {vector_rows} 条")

    finally:
        db.close()


if __name__ == "__main__":
    main()
