"""从 STEP 图纸目录回填历史采购记录的几何量（体积/表面积/重量/公差）。

用途：
- 遍历 STEP 目录，用 OCCT（StepAdapter）解析每个 STEP 的包围盒/体积/表面积；
- 重量 = 材料密度 × STEP 实际体积（覆盖 weight_basis 里的包围盒估算重量）；
- 公差默认补 none（本期不做公差标注解析，后续可扩展）；
- 缺 STEP 文件的记录：体积/表面积/公差按 0/none 处理，重量保持原值。

幂等：可重复运行。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.cost_base import Material
from app.models.supplier import HistoricalPrice, PurchaseOrder
from app.parsers.step_adapter import step_adapter
from app.services.feature_vectors import (
    build_feature_vector,
    feature_payload,
    is_round_shape,
    resolve_effective_shape,
    round_part_dims,
)

STEP_DIR = Path(r"C:\Users\Administrator\Desktop\报价\SCA26115195F1 -加工图\STEP图")

# 匹配 part_no 里的尾号，如 S-A26115195F1-005 -> 005
_PART_NO_RE = re.compile(r"-(\d{3,4})$")


def _part_no_suffix(part_no: str) -> str | None:
    m = _PART_NO_RE.search(str(part_no or ""))
    return m.group(1) if m else None


def _iter_unique_step_files() -> list[Path]:
    """列出 STEP 目录去重后的文件（Windows 文件系统大小写不敏感，避免 .step/.STEP 重复）。"""
    seen: set[str] = set()
    files: list[Path] = []
    if STEP_DIR.is_dir():
        for p in sorted(STEP_DIR.iterdir()):
            if p.suffix.lower() not in (".step", ".stp"):
                continue
            key = p.stem.lower()
            if key not in seen:
                seen.add(key)
                files.append(p)
    return files


def _find_step_file(part_no: str) -> Path | None:
    """按 part_no 尾号匹配 STEP 目录里的文件（S-A26115195F1-005 <-> S-A26115195F1-005.step）。"""
    suffix = _part_no_suffix(part_no)
    if not suffix:
        return None
    for p in _iter_unique_step_files():
        if suffix in p.stem:
            return p
    return None


def material_density(db: Any, material_code: str | None) -> float | None:
    if not material_code:
        return None
    row = db.execute(select(Material).where(Material.code == material_code)).scalar_one_or_none()
    if row is None or row.density_kg_m3 is None:
        return None
    return float(row.density_kg_m3)


def _weight_from_density_volume(density_kg_m3: float | None, volume_mm3: float | None) -> float | None:
    if density_kg_m3 is None or volume_mm3 is None or volume_mm3 <= 0:
        return None
    # 体积 mm³ -> m³ -> 重量 kg
    return density_kg_m3 * volume_mm3 / 1e9


def backfill_geometry(db: Any) -> dict[str, Any]:
    orders = db.execute(
        select(PurchaseOrder).where(PurchaseOrder.part_no.like("S-%")).order_by(PurchaseOrder.part_no)
    ).scalars().all()

    stats = {"total": len(orders), "step_found": 0, "step_parsed": 0, "step_failed": 0,
             "weight_filled": 0, "weight_default_kept": 0, "tol_filled": 0, "no_step": 0}

    for po in orders:
        basis = po.cost_basis or {}
        weight_basis = basis.get("weight_basis") or ""
        material_code = po.material_code
        density = material_density(db, material_code)

        # 形态：统一走 resolve_effective_shape（blank_shape → shape 中文 → weight_basis 文本语义）
        effective_shape = resolve_effective_shape(po.blank_shape, po.shape, weight_basis)

        # 找 STEP 文件并解析
        step_file = _find_step_file(po.part_no)
        volume_mm3: float | None = None
        surface_area_mm2: float | None = None
        dims_bbox: list[float] = []
        if step_file is not None:
            stats["step_found"] += 1
            result = step_adapter.parse(str(step_file))
            if result.ok:
                stats["step_parsed"] += 1
                summary = result.summary or {}
                volume_mm3 = summary.get("volume_mm3")
                surface_area_mm2 = summary.get("surface_area_mm2")
                bbox = summary.get("bbox_mm") or {}
                for k in ("size_x", "size_y", "size_z"):
                    v = bbox.get(k)
                    if v:
                        dims_bbox.append(float(v))
            else:
                stats["step_failed"] += 1
                print(f"  [WARN] {po.part_no}: STEP 解析失败 -> {result.error}")
        else:
            stats["no_step"] += 1

        # 重量 = 密度 × 体积（覆盖）
        new_weight = _weight_from_density_volume(density, volume_mm3)
        if new_weight is not None:
            po.material_weight_kg = round(new_weight, 4)
            stats["weight_filled"] += 1
        else:
            # 无密度或无体积：保持原重量（若原重量也为 None 则维持 None）
            stats["weight_default_kept"] += 1

        # 公差：默认 none（本期不做公差标注解析）
        if po.tolerance_grade is None:
            po.tolerance_grade = "none"
            stats["tol_filled"] += 1

        # 体积/表面积：圆棒类体积/表面积在向量里置空（与 build_feature_vector 口径一致），
        # 但 feature_vector 里仍存真实值供展示/后续计算；此处存真实值。
        qty = float(po.quantity) if po.quantity is not None else None
        weight = float(po.material_weight_kg) if po.material_weight_kg is not None else None

        # 重新构建 embedding（体积/表面积按形态规则，圆棒类置空）
        embedding = build_feature_vector(
            dims=dims_bbox if dims_bbox else None,
            weight_kg=weight,
            volume_mm3=volume_mm3,
            quantity=qty,
            surface_area_mm2=surface_area_mm2,
            shape=effective_shape,
            tolerance_grade=po.tolerance_grade,
            appearance=po.appearance,
            thread=po.thread,
            weight_basis=weight_basis,
        )
        fv = feature_payload(
            dims=dims_bbox if dims_bbox else None,
            weight_kg=weight,
            volume_mm3=volume_mm3,
            quantity=qty,
            surface_area_mm2=surface_area_mm2,
            material_code=po.material_code,
            surface_treatment=po.surface_treatment,
            category=(po.part_no or "").split("-")[0].upper(),
            shape=effective_shape,
            tolerance_grade=po.tolerance_grade,
            appearance=po.appearance,
            thread=po.thread,
            laser_mark=po.laser_mark,
            processes=list(po.process_names or []),
        )

        # 写 HistoricalPrice
        hp = db.execute(
            select(HistoricalPrice).where(
                HistoricalPrice.part_no == po.part_no,
            )
        ).scalar_one_or_none()
        if hp is None:
            hp = HistoricalPrice(part_no=po.part_no)
            db.add(hp)
        hp.supplier_code = po.supplier_code
        hp.category = (po.part_no or "").split("-")[0].upper()
        hp.material_code = po.material_code
        hp.quantity = po.quantity
        hp.unit_price = po.unit_price
        hp.currency = po.currency or "CNY"
        hp.tax_basis = "TAX_INCLUDED" if po.tax_included else "TAX_EXCLUDED"
        hp.feature_vector = fv
        hp.embedding = embedding
        hp.quality_flag = "VALID"

    return stats


def main() -> None:
    db = SessionLocal()
    try:
        stats = backfill_geometry(db)
        db.commit()
        print("=== 回填完成 ===")
        for k, v in stats.items():
            print(f"  {k}: {v}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
