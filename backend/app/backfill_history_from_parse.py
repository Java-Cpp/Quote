"""用 2D/3D 图纸解析结果回填历史采购记录缺失的字段。

背景：
- 历史记录的 dims_mm 来自 weight_basis 文本解析（如「方料毛坯：20×60×260mm」）。
  当 weight_basis 只写「STEP 实际体积 × 密度」时解析不出尺寸，向量前三维为 0，
  与目标向量距离被拉大，同款零件也匹配不上（如 S-054 / S-068）。
- 历史记录的公差/外观/螺纹/表面处理多为占位值（none / None），
  2D 图纸其实已经读到（如 S-072 的「镀硬铬」「4×M6」）。

做法：
1. 2D（DWG > DXF > PDF）：走解析适配器 + api.drawings 的 suggested；
   对标注原文再兜底扫描一次螺纹（M6 等）与表面处理（镀硬铬 等）；
2. 3D（STEP）：包围盒三边尺寸、体积、表面积；
3. 回填 purchase_orders 对应字段，并重建 historical_prices.feature_vector + embedding；
4. 默认 dry-run 只打印计划；--apply 才写库，写库前把原值备份到 storage/backup/。

用法：
    python -m app.backfill_history_from_parse \
        --parts S-A26115195F1-054,S-A26115195F1-068,S-A26115195F1-072 --apply
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.api.drawings import _detect_surface, _suggest_from_annotations
from app.db.session import SessionLocal
from app.models.supplier import HistoricalPrice, PurchaseOrder
from app.parsers import ADAPTERS
from app.parsers.text_rules import _THREAD_RE
from app.services.feature_vectors import (
    build_feature_vector,
    feature_payload,
    resolve_effective_shape,
)

DEFAULT_SOURCE_ROOT = Path(r"C:\Users\Administrator\Desktop\报价\SCA26115195F1 -加工图")
BACKUP_DIR = Path(__file__).resolve().parents[1] / "storage" / "backup"
_TWO_D_EXT = (".dwg", ".dxf", ".pdf")
_THREE_D_EXT = (".step", ".stp")


def _index_files(root: Path) -> dict[str, dict[str, Path]]:
    """part_no（casefold）→ {"2d": path, "3d": path}；2D 优先级 DWG > DXF > PDF。"""
    found: dict[str, dict[str, Path]] = {}
    if not root.is_dir():
        return found
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        slot = found.setdefault(p.stem.casefold(), {})
        if ext in _THREE_D_EXT:
            slot.setdefault("3d", p)
        elif ext in _TWO_D_EXT:
            cur = slot.get("2d")
            if cur is None or _TWO_D_EXT.index(ext) < _TWO_D_EXT.index(cur.suffix.lower()):
                slot["2d"] = p
    return found


def _parse_2d(path: Path) -> dict[str, Any]:
    source = {".dwg": "DWG", ".dxf": "DXF", ".pdf": "PDF"}[path.suffix.lower()]
    result = ADAPTERS[source].parse(str(path))
    if not result.ok:
        raise RuntimeError(f"2D 解析失败: {result.error}")
    suggested = _suggest_from_annotations(result.annotations)
    raw_texts = [a.raw_text or "" for a in result.annotations]
    # 尺寸标注的文字覆盖里可能带螺纹（如「4 x M6」），原文兜底扫一遍
    thread_text = any(_THREAD_RE.search(t) for t in raw_texts)
    surface = suggested.get("surface_treatment") or _detect_surface(raw_texts).get(
        "surface_treatment"
    )
    return {
        "tolerance_grade": suggested.get("tolerance_grade"),
        "appearance": suggested.get("appearance"),
        "thread": True if (suggested.get("thread") or thread_text) else None,
        "surface_treatment": surface,
        "material_code": suggested.get("material_code"),
    }


def _parse_3d(path: Path) -> dict[str, Any]:
    result = ADAPTERS["STEP"].parse(str(path))
    if not result.ok:
        raise RuntimeError(f"3D 解析失败: {result.error}")
    summary = result.summary or {}
    bbox = summary.get("bbox_mm") or {}
    dims = sorted(float(bbox[k]) for k in ("size_x", "size_y", "size_z") if bbox.get(k))
    return {
        "dims": dims if len(dims) == 3 else [],
        "volume_mm3": summary.get("volume_mm3"),
        "surface_area_mm2": summary.get("surface_area_mm2"),
    }


def _plan_for_order(
    po: PurchaseOrder, hp: HistoricalPrice, p2: dict[str, Any], p3: dict[str, Any]
) -> dict[str, Any]:
    fv = dict(hp.feature_vector or {})
    old = {
        "dims_mm": fv.get("dims_mm") or [],
        "volume_mm3": fv.get("volume_mm3"),
        "surface_area_mm2": fv.get("surface_area_mm2"),
        "tolerance_grade": po.tolerance_grade,
        "appearance": po.appearance,
        "thread": po.thread,
        "surface_treatment": po.surface_treatment,
    }
    new_vals = {
        "dims_mm": p3["dims"] or old["dims_mm"],
        "volume_mm3": p3["volume_mm3"] if p3["volume_mm3"] is not None else old["volume_mm3"],
        "surface_area_mm2": (
            p3["surface_area_mm2"] if p3["surface_area_mm2"] is not None else old["surface_area_mm2"]
        ),
        "tolerance_grade": p2["tolerance_grade"] or old["tolerance_grade"],
        "appearance": p2["appearance"] or old["appearance"],
        "thread": p2["thread"] if p2["thread"] is not None else old["thread"],
        "surface_treatment": p2["surface_treatment"] or old["surface_treatment"],
    }

    weight = float(po.material_weight_kg) if po.material_weight_kg is not None else None
    qty = float(po.quantity) if po.quantity is not None else None
    weight_basis = (po.cost_basis or {}).get("weight_basis") or ""
    shape = resolve_effective_shape(po.blank_shape, po.shape, weight_basis)

    embedding = build_feature_vector(
        dims=new_vals["dims_mm"],
        weight_kg=weight,
        volume_mm3=new_vals["volume_mm3"],
        quantity=qty,
        surface_area_mm2=new_vals["surface_area_mm2"],
        shape=shape,
        tolerance_grade=new_vals["tolerance_grade"],
        appearance=new_vals["appearance"],
        thread=new_vals["thread"],
        weight_basis=weight_basis,
    )
    new_fv = feature_payload(
        dims=new_vals["dims_mm"],
        weight_kg=weight,
        volume_mm3=new_vals["volume_mm3"],
        quantity=qty,
        surface_area_mm2=new_vals["surface_area_mm2"],
        material_code=po.material_code,
        surface_treatment=new_vals["surface_treatment"],
        category=(po.part_no or "").split("-")[0].upper(),
        shape=shape,
        tolerance_grade=new_vals["tolerance_grade"],
        appearance=new_vals["appearance"],
        thread=new_vals["thread"],
        laser_mark=po.laser_mark,
        processes=list(po.process_names or []),
    )
    changes = {k: (old[k], new_vals[k]) for k in old if old[k] != new_vals[k]}
    return {
        "old": old,
        "new": new_vals,
        "changes": changes,
        "embedding": embedding,
        "feature_vector": new_fv,
    }


def backfill(parts: list[str], source_root: Path, apply: bool) -> dict[str, Any]:
    files = _index_files(source_root)
    db = SessionLocal()
    stat = {"total": len(parts), "updated": 0, "unchanged": 0, "skipped": 0}
    backup: list[dict[str, Any]] = []
    try:
        for part_no in parts:
            slot = files.get(part_no.casefold()) or {}
            if "2d" not in slot or "3d" not in slot:
                print(f"[skip] {part_no}: 缺图纸文件 ({'2d' if '2d' not in slot else ''}{'3d' if '3d' not in slot else ''})")
                stat["skipped"] += 1
                continue
            po = db.execute(
                select(PurchaseOrder).where(PurchaseOrder.part_no == part_no)
            ).scalars().first()
            hp = None
            if po is not None:
                hp = db.execute(
                    select(HistoricalPrice).where(
                        HistoricalPrice.part_no == po.part_no,
                    )
                ).scalars().first()
            if po is None or hp is None:
                print(f"[skip] {part_no}: 无历史采购记录")
                stat["skipped"] += 1
                continue

            p2 = _parse_2d(slot["2d"])
            p3 = _parse_3d(slot["3d"])
            plan = _plan_for_order(po, hp, p2, p3)
            print(f"== {part_no}  (2D={slot['2d'].name}, 3D={slot['3d'].name})")
            if plan["changes"]:
                for k, (ov, nv) in plan["changes"].items():
                    print(f"   {k}: {ov!r} -> {nv!r}")
                print(f"   embedding: {[round(x, 3) for x in plan['embedding']]}")
            else:
                print("   无变化")

            if apply and plan["changes"]:
                backup.append(
                    {
                        "part_no": part_no,
                        "purchase_order": {
                            "tolerance_grade": po.tolerance_grade,
                            "appearance": po.appearance,
                            "thread": po.thread,
                            "surface_treatment": po.surface_treatment,
                        },
                        "historical_price": {
                            "feature_vector": hp.feature_vector,
                            "embedding": list(hp.embedding) if hp.embedding is not None else None,
                        },
                    }
                )
                po.tolerance_grade = plan["new"]["tolerance_grade"]
                po.appearance = plan["new"]["appearance"]
                po.thread = plan["new"]["thread"]
                po.surface_treatment = plan["new"]["surface_treatment"]
                hp.feature_vector = plan["feature_vector"]
                hp.embedding = plan["embedding"]
                stat["updated"] += 1
            elif plan["changes"]:
                stat["updated"] += 1
            else:
                stat["unchanged"] += 1

        if apply and backup:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            out = BACKUP_DIR / f"history_supplement_rollback_{datetime.now():%Y%m%d_%H%M%S}.json"
            out.write_text(
                json.dumps(
                    {"created_at": datetime.now().isoformat(), "items": backup},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"备份已写入: {out}")
        if apply:
            db.commit()
        else:
            db.rollback()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return stat


def main() -> None:
    parser = argparse.ArgumentParser(description="用 2D/3D 解析结果回填历史采购记录")
    parser.add_argument("--parts", required=True, help="逗号分隔的 part_no")
    parser.add_argument("--source-root", default=str(DEFAULT_SOURCE_ROOT), help="图纸根目录")
    parser.add_argument("--apply", action="store_true", help="写库（默认 dry-run）")
    args = parser.parse_args()
    stat = backfill(
        [p.strip() for p in args.parts.split(",") if p.strip()],
        Path(args.source_root),
        args.apply,
    )
    print("=== 完成 ===")
    print(json.dumps(stat, ensure_ascii=False))


if __name__ == "__main__":
    main()
