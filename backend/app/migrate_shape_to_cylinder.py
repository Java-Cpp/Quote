"""把历史价向量库里的旧形态枚举 ROD/TUBE/LENGTH 统一迁移为 CYLINDER（圆柱类）。

范围（仅匹配语义域，不动计价域）：
- historical_prices.feature_vector->>'shape'：ROD / TUBE / LENGTH → CYLINDER；
- purchase_orders.blank_shape（历史件的相似检索形态因素）：ROD / TUBE / LENGTH → CYLINDER。

不动的：
- parts.blank_shape、material_spec_tiers.shape、purchase_orders.shape（中文）/ 前端计价页：
  业务/计价域仍区分 ROD（高+直径）/ TUBE（高+外径+内径）/ LENGTH（按米计价）。

说明：
- embedding 不用重算——三类旧值本来就走同一条向量编码分支（[直径, 长度, 0]，体积/表面积置零），
  CYLINDER 的向量数值与 ROD/TUBE/LENGTH 完全一致。
- 幂等：可重复执行；写库前备份受影响行到 storage/backup/。

用法：python -m app.migrate_shape_to_cylinder [--apply]
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import select, text

from app.db.session import SessionLocal
from app.models.supplier import HistoricalPrice, PurchaseOrder

BACKUP_DIR = Path(__file__).resolve().parents[1] / "storage" / "backup"
_OLD_VALUES = ("ROD", "TUBE", "LENGTH")


def migrate(apply: bool) -> dict:
    db = SessionLocal()
    hp_rows = db.execute(
        select(HistoricalPrice).where(
            HistoricalPrice.feature_vector["shape"].as_string().in_(_OLD_VALUES)
        )
    ).scalars().all()
    po_rows = db.execute(
        select(PurchaseOrder).where(PurchaseOrder.blank_shape.in_(_OLD_VALUES))
    ).scalars().all()

    stat = {
        "historical_prices_before": len(hp_rows),
        "purchase_orders_before": len(po_rows),
    }
    print(f"待迁移 historical_prices: {len(hp_rows)} 行；purchase_orders: {len(po_rows)} 行")
    for hp in hp_rows[:10]:
        print(f"  hp {hp.id}: shape={hp.feature_vector.get('shape')}")
    for po in po_rows[:10]:
        print(f"  po {po.part_no}: blank_shape={po.blank_shape}")

    if not apply:
        print("dry-run：未写库。加 --apply 执行。")
        db.rollback()
        db.close()
        return stat

    if hp_rows or po_rows:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        backup = {
            "created_at": datetime.now().isoformat(),
            "historical_prices": [
                {"id": str(hp.id), "feature_vector": hp.feature_vector} for hp in hp_rows
            ],
            "purchase_orders": [
                {"id": str(po.id), "part_no": po.part_no, "blank_shape": po.blank_shape}
                for po in po_rows
            ],
        }
        out = BACKUP_DIR / f"shape_cylinder_rollback_{datetime.now():%Y%m%d_%H%M%S}.json"
        out.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"备份已写入: {out}")

        for hp in hp_rows:
            fv = dict(hp.feature_vector or {})
            fv["shape"] = "CYLINDER"
            hp.feature_vector = fv
        for po in po_rows:
            po.blank_shape = "CYLINDER"

        db.commit()
        stat["migrated"] = True
    else:
        stat["migrated"] = False
        db.rollback()
    db.close()
    return stat


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    stat = migrate(args.apply)
    print("=== 完成 ===")
    print(json.dumps(stat, ensure_ascii=False))


if __name__ == "__main__":
    main()
