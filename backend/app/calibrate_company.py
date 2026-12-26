"""按公司真实报价数据校准材料单价、密度、表面处理与供应商备注（幂等）。

数据来源（2026-12-21 读取用户提供的文件）：
1. 原材料价格(.xls → 「材料价格」sheet 第 H 列「2025年11月份更新后的不含税时价」（最新版）
2. 材料核算表.xls → Sheet1 方件/圆件/圆管/镀铬棒/钣金 分块（密度、材料费口径：重量×单价，无损耗列）
3. SCA26115195F1.xlsx → 历史成交 111 笔（供应商、数量、报价/未税/含税单价、税率 13%）

校准原则：
- 有数据支撑的字段才写入（材料单价、密度、损耗率按核算表口径置 0、钣金喷粉单价、供应商成交统计备注）
- 无数据支撑的字段保持空/默认：人工费、管理费、利润、加工工时、公差/外观系数均未校准
- 仅维护供应商档案备注统计（鹏顺 / 宗铭钣金）；计价配置全国统一，无供应商/地区画像

用法：python -m app.calibrate_company
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.cost_base import Material
from app.models.pricing_config import SurfaceTreatmentConfig
from app.models.supplier import Supplier
from app.models.user import User
from app.services.audit import audit

NOW = datetime.now(timezone.utc)

# code -> 校准值（price=None 表示价目表无此材料，保持原价；note 写清依据与替代价格）
MATERIAL_CALIBRATION: dict[str, dict] = {
    "6061-T6": {
        "price": 30.5,
        "density": 2750,
        "note": "2025-11 公司原材料价目表：贴膜板6061（15-25厚）30.5 元/kg（8cm以下 28.8；铝板/铝棒/铝排 26.5）；密度按材料核算表 2.75e-6",
    },
    "7075-T6": {
        "price": 36.0,
        "density": 2810,
        "note": "2025-11 价目表：铝板7075（15厚以上）36 元/kg；密度保持标准值 2810",
    },
    "5052": {
        "price": 30.5,
        "density": 2750,
        "note": "2025-11 价目表：贴膜板5052（15-25厚）30.5 元/kg；密度按材料核算表 2.75e-6",
    },
    "Q235": {
        "price": 4.5,
        "density": 7850,
        "note": "2025-11 价目表：A3板 4.5 元/kg（A3 对应 Q235）",
    },
    "45#": {
        "price": 7.0,
        "density": 7850,
        "note": "2025-11 价目表：45钢板材 7 元/kg（45圆钢按规格 4.5~7.5）",
    },
    "40Cr": {
        "price": 5.1,
        "density": 7850,
        "note": "2025-11 价目表：40cr 20-90 5.1 元/kg（按规格 5.1~8.7）",
    },
    "304": {
        "price": 19.0,
        "density": 7930,
        "note": "2025-11 价目表：304板 19 元/kg（304棒/管 16.5）",
    },
    "316L": {
        "price": 30.0,
        "density": 7980,
        "note": "2025-11 价目表：316棒 30 元/kg",
    },
    "H62": {
        "price": 61.0,
        "density": 8800,
        "note": "2025-11 价目表：黄铜板/黄铜棒 61 元/kg；密度按材料核算表 8.8e-6",
    },
    "T2": {
        "price": None,
        "density": 8960,
        "note": "公司价目表仅列黄铜 61、青铜 80，未列紫铜；T2 单价保持原值，待供应商确认",
    },
    "POM": {
        "price": 20.0,
        "density": 1420,
        "note": "2025-11 价目表：POM赛钢 20 元/kg；密度按材料核算表 1.42e-6",
    },
    "ABS": {
        "price": 18.0,
        "density": 1100,
        "note": "2025-11 价目表：ABS板/棒 18 元/kg；密度按材料核算表 1.1e-6",
    },
}

# 核算表材料费 = 重量 × 单价（无损耗列）→ 损耗率按 0 校准；后续可在原材料费管理调整
SCRAP_CALIBRATED = 0.0

# 价目表与核算表均有数据、但系统原本没有的材料
NEW_MATERIALS: list[tuple[str, str, str, float, float, str]] = [
    ("201", "201 不锈钢", "不锈钢", 7930.0, 19.0, "2025-11 价目表：201板 19 元/kg（201棒 18）；密度按材料核算表 7.93e-6"),
    ("303", "303 不锈钢", "不锈钢", 7910.0, 22.0, "2025-11 价目表：303棒 22 元/kg；密度按材料核算表 7.91e-6"),
    ("电木板", "电木板（酚醛）", "塑料", 1450.0, 18.0, "2025-11 价目表：电木板 18 元/kg；密度按材料核算表 1.45e-6"),
    ("亚克力板", "亚克力板（PMMA）", "塑料", 1200.0, 23.0, "2025-11 价目表：亚克力板 23 元/kg；密度按材料核算表 1.2e-6"),
    ("硅胶板", "硅胶板", "塑料", 1120.0, 35.0, "2025-11 价目表：硅胶板 35 元/kg；密度按材料核算表 1.12e-6"),
    ("优力胶板", "优力胶板（PU）", "塑料", 1250.0, 28.0, "2025-11 价目表：优力胶板 28 元/kg；密度按材料核算表 1.25e-6"),
]

# 表面处理：按重量(kg)计价（2026-12-22 由按面积 dm² 改为按 kg）
# 公司价目表：喷砂氧化大件 白 8 / 黑 10 元/kg、小件最低 1 元/件；硬质氧化 18 元/kg；发黑 2 元/kg；
# 镀铬 特大件 3 元/kg、大/中/小件 3/2.5/2 元/件；钣金喷粉 20 元/m²（按 1mm 钢板 7.85kg/m² 折算≈2.55 元/kg，暂取 3）
SURFACE_CALIBRATION: dict[str, dict] = {
    "SANDBLAST_ANODIZE": {
        "per_kg": 8.0,
        "min_fee": 1.0,
        "note": "公司价目表：喷砂氧化大件 白 8 / 黑 10 元/kg（黑色加价 2 元/kg），小件最低 1 元（整单最低收费）",
    },
    "HARD_ANODIZE": {
        "per_kg": 18.0,
        "min_fee": 1.0,
        "note": "公司价目表：硬质氧化 18 元/kg；整单最低收费 1 元",
    },
    "BLACK_OXIDE": {
        "per_kg": 2.0,
        "min_fee": 1.0,
        "note": "公司价目表：发黑 2 元/kg；整单最低收费 1 元",
    },
    "CHROME_PLATE": {
        "per_kg": 3.0,
        "min_fee": 2.0,
        "note": "公司价目表：镀铬 特大件 3 元/kg，大/中/小件 3/2.5/2 元；按 kg 计 3 元/kg、整单最低收费 2 元",
    },
    "POWDER_COAT": {
        "per_kg": 3.0,
        "min_fee": 0.0,
        "note": "公司价目表按面积：钣金喷粉 20 元/m²；按 1mm 钢板 7.85kg/m² 折算≈2.55 元/kg，暂取 3 元/kg（请按实际核对）",
    },
}

# 历史成交 111 笔统计（2026-12-03）：供应商 → 供应商档案（仅写备注；计价全国统一，无画像）
SUPPLIER_CALIBRATION: list[dict] = [
    {
        "supplier": {
            "supplier_code": "SUP-PS",
            "name": "鹏顺",
            "region": None,
            "capabilities": ["CNC"],
            "notes": "历史成交（2026-12-03）：77 笔机加件（料号前缀 S），采购数 1~12 件，含税单价中位 56 元、均值 87.08 元，成交/报价中位 0.933；未提供成本拆分",
        },
    },
    {
        "supplier": {
            "supplier_code": "SUP-ZM",
            "name": "宗铭钣金",
            "region": None,
            "capabilities": ["SHEET_METAL"],
            "notes": "历史成交（2026-12-03）：30 笔（钣金 BJ 30），含税单价中位 45 元、均值 438.12 元，成交/报价中位 0.895；未提供成本拆分",
        },
    },
]


def _money(v) -> float | None:
    return round(float(v), 4) if v is not None else None


def _calibrate_materials(db) -> dict:
    before, after = {}, {}
    for code, cfg in MATERIAL_CALIBRATION.items():
        mat = db.execute(select(Material).where(Material.code == code)).scalar_one_or_none()
        if mat is None:
            continue
        before[code] = {
            "price_per_kg": _money(mat.price_per_kg),
            "density_kg_m3": _money(mat.density_kg_m3),
            "scrap_rate": _money(mat.scrap_rate),
        }
        if cfg["price"] is not None:
            mat.price_per_kg = cfg["price"]
            mat.price_updated_at = NOW
        mat.density_kg_m3 = cfg["density"]
        mat.scrap_rate = SCRAP_CALIBRATED
        mat.notes = cfg["note"]
        after[code] = {
            "price_per_kg": _money(mat.price_per_kg),
            "density_kg_m3": _money(mat.density_kg_m3),
            "scrap_rate": _money(mat.scrap_rate),
        }

    added = []
    for code, name, group, density, price, note in NEW_MATERIALS:
        mat = db.execute(select(Material).where(Material.code == code)).scalar_one_or_none()
        if mat is None:
            mat = Material(
                code=code,
                name=name,
                material_group=group,
                density_kg_m3=density,
                price_per_kg=price,
                scrap_rate=SCRAP_CALIBRATED,
                price_updated_at=NOW,
                is_active=True,
                notes=note,
            )
            db.add(mat)
            added.append(code)
        else:
            before.setdefault(code, {"price_per_kg": _money(mat.price_per_kg), "density_kg_m3": _money(mat.density_kg_m3)})
            mat.density_kg_m3 = density
            mat.price_per_kg = price
            mat.scrap_rate = SCRAP_CALIBRATED
            mat.notes = note
            mat.price_updated_at = NOW
            after[code] = {"price_per_kg": price, "density_kg_m3": density, "scrap_rate": SCRAP_CALIBRATED}
    db.flush()
    return {"before": before, "after": after, "added": added}


def _calibrate_surfaces(db) -> dict:
    before, after = {}, {}
    for code, cfg in SURFACE_CALIBRATION.items():
        row = db.get(SurfaceTreatmentConfig, code)
        if row is None:
            continue
        before[code] = {"per_kg": _money(row.per_kg), "min_fee": _money(row.min_fee)}
        row.per_kg = cfg["per_kg"]
        row.min_fee = cfg["min_fee"]
        row.note = cfg["note"]
        after[code] = {"per_kg": cfg["per_kg"], "min_fee": cfg["min_fee"]}
    db.flush()
    return {"before": before, "after": after}


def _calibrate_suppliers(db) -> dict:
    before, after = {}, {}
    for item in SUPPLIER_CALIBRATION:
        s_cfg = item["supplier"]
        sup = db.execute(select(Supplier).where(Supplier.supplier_code == s_cfg["supplier_code"])).scalar_one_or_none()
        if sup is None:
            sup = Supplier(
                supplier_code=s_cfg["supplier_code"],
                name=s_cfg["name"],
                region=s_cfg["region"],
                capabilities=s_cfg["capabilities"],
                is_active=True,
                notes=s_cfg["notes"],
            )
            db.add(sup)
            db.flush()
            after.setdefault("suppliers", {})[s_cfg["supplier_code"]] = {"name": s_cfg["name"]}
        else:
            before.setdefault("suppliers", {})[s_cfg["supplier_code"]] = {"name": sup.name, "notes": sup.notes}
            sup.name = s_cfg["name"]
            sup.capabilities = s_cfg["capabilities"]
            sup.notes = s_cfg["notes"]
            sup.is_active = True
            after.setdefault("suppliers", {})[s_cfg["supplier_code"]] = {"name": s_cfg["name"]}

    db.flush()
    return {"before": before, "after": after}


def main() -> None:
    db = SessionLocal()
    try:
        admin = db.execute(select(User).where(User.username == "admin")).scalar_one_or_none()
        uid = admin.id if admin else None

        mat_res = _calibrate_materials(db)
        surf_res = _calibrate_surfaces(db)
        sup_res = _calibrate_suppliers(db)
        db.commit()

        audit(db, action="CALIBRATION_MATERIALS", entity_type="calibration", entity_id=None, user_id=uid,
              after={"source": "原材料价格(.xls 2025-11列 + 材料核算表.xls", **mat_res})
        audit(db, action="CALIBRATION_SURFACE", entity_type="calibration", entity_id=None, user_id=uid,
              after={"source": "原材料价格(.xls 表面处理sheet", **surf_res})
        audit(db, action="CALIBRATION_SUPPLIERS", entity_type="calibration", entity_id=None, user_id=uid,
              after={"source": "SCA26115195F1.xlsx 历史成交111笔", **sup_res})

        print("材料校准：")
        for code, a in mat_res["after"].items():
            b = mat_res["before"].get(code, {})
            print(f"  {code}: 单价 {b.get('price_per_kg')} -> {a['price_per_kg']} | 密度 {b.get('density_kg_m3')} -> {a['density_kg_m3']} | 损耗 {b.get('scrap_rate')} -> {a['scrap_rate']}")
        print("  新增材料：", mat_res["added"])
        print("表面处理校准：", surf_res["after"])
        print("供应商校准：", sup_res["after"])
    finally:
        db.close()


if __name__ == "__main__":
    main()
