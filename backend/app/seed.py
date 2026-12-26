"""初始化脚本：建库 + 种子数据（默认角色与演示账号）。

用法：python -m app.seed
"""
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, inspect, select, text

from app.core.security import hash_password
from app.services.spec_dims import legacy_spec_dims
from app.db.session import Base, SessionLocal, engine
from app.models.user import Role, User, UserRole
from app.models.cost_base import Material, MaterialSpecTier, Process
from app.models.pricing_config import (
    AppearanceConfig,
    PricingFactorSwitch,
    PricingParam,
    ProcessRoutePreset,
    SurfaceTreatmentConfig,
    ToleranceGradeConfig,
)

ROLES = [
    ("ADMIN", "系统管理员", "账号、角色、字典、文件策略、系统配置"),
    ("BUYER", "采购员", "创建零件/报价任务、上传图纸、查看建议价"),
    ("PROCESS_REVIEWER", "工艺审核员", "审核材料、尺寸、公差、工艺路线"),
    ("COST_ADMIN", "成本管理员", "维护费率、成本规则、审核发布"),
    ("AUDITOR", "审计/只读", "查看授权范围内数据，不修改"),
]

MATERIALS = [
    # (code, name, 分类, 密度 kg/m³, 原材料单价 元/kg, 损耗率)
    # 2026-12-21 按公司价目表（2025-11 列）与材料核算表校准，详见 app/calibrate_company.py
    ("6061-T6", "铝合金 6061-T6", "铝合金", 2750.0, 30.5, 0.0),
    ("7075-T6", "铝合金 7075-T6", "铝合金", 2810.0, 36.0, 0.0),
    ("5052", "铝合金 5052", "铝合金", 2750.0, 30.5, 0.0),
    ("Q235", "Q235 碳素结构钢", "合金钢", 7850.0, 4.5, 0.0),
    ("45#", "45# 优质碳素钢", "合金钢", 7850.0, 7.0, 0.0),
    ("40Cr", "40Cr 合金结构钢", "合金钢", 7850.0, 5.1, 0.0),
    ("304", "304 不锈钢", "不锈钢", 7930.0, 19.0, 0.0),
    ("316L", "316L 不锈钢", "不锈钢", 7980.0, 30.0, 0.0),
    ("201", "201 不锈钢", "不锈钢", 7930.0, 19.0, 0.0),
    ("303", "303 不锈钢", "不锈钢", 7910.0, 22.0, 0.0),
    ("H62", "H62 黄铜", "铜合金", 8800.0, 61.0, 0.0),
    ("T2", "T2 紫铜", "铜合金", 8960.0, 62.0, 0.0),
    ("POM", "POM 赛钢（工程塑料）", "塑料", 1420.0, 20.0, 0.0),
    ("ABS", "ABS 工程塑料", "塑料", 1100.0, 18.0, 0.0),
    ("电木板", "电木板（酚醛）", "塑料", 1450.0, 18.0, 0.0),
    ("亚克力板", "亚克力板（PMMA）", "塑料", 1200.0, 23.0, 0.0),
    ("硅胶板", "硅胶板", "塑料", 1120.0, 35.0, 0.0),
    ("优力胶板", "优力胶板（PU）", "塑料", 1250.0, 28.0, 0.0),
    # 特殊品类（历史成交口径，按长度/件计价，price_per_kg 为基材参考价，实际按 LENGTH 规格档元/mm 计价）
    ("镀铬棒", "镀铬棒（45# 基材，含镀铬）", "合金钢", 7850.0, 7.0, 0.0),
    ("PC", "PC 聚碳酸酯板", "塑料", 1200.0, 24.0, 0.0),
    ("镀锌板", "镀锌板（SECC）", "合金钢", 7850.0, 5.4, 0.0),
]


def _ensure_part_columns() -> None:
    """为已存在的 parts 表补充加工参数字段（幂等，供编辑页参数区展示与重新估价）。"""
    insp = inspect(engine)
    if "parts" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("parts")}
    stmts: list[str] = []
    if "tolerance_grade" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN tolerance_grade VARCHAR(30) NOT NULL DEFAULT 'none'")
    if "surface_treatment" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN surface_treatment VARCHAR(40) NOT NULL DEFAULT 'NONE'")
    if "surface_color" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN surface_color VARCHAR(40)")
    if "surface_gloss" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN surface_gloss VARCHAR(40)")
    if "appearance" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN appearance VARCHAR(30) NOT NULL DEFAULT 'STANDARD'")
    if "thread" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN thread BOOLEAN NOT NULL DEFAULT false")
    if "laser_mark" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN laser_mark BOOLEAN NOT NULL DEFAULT false")
    json_type = "JSONB" if engine.dialect.name == "postgresql" else "JSON"
    if "process_plan" not in cols:
        stmts.append(f"ALTER TABLE parts ADD COLUMN process_plan {json_type}")
    if "blank_shape" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN blank_shape VARCHAR(20)")
    if "blank_dims" not in cols:
        stmts.append(f"ALTER TABLE parts ADD COLUMN blank_dims {json_type}")
    if "blank_spec_mm" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN blank_spec_mm NUMERIC(14, 3)")
    if "blank_length_mm" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN blank_length_mm NUMERIC(14, 3)")
    if "quantity" not in cols:
        stmts.append("ALTER TABLE parts ADD COLUMN quantity INTEGER NOT NULL DEFAULT 1")
    if stmts:
        with engine.begin() as conn:
            for s in stmts:
                conn.execute(text(s))


def _ensure_tier_dims() -> None:
    """规格档位表补充多维度规格 spec_dims，并把旧的单维度范围回填为多维度（幂等）。"""
    insp = inspect(engine)
    if "material_spec_tiers" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("material_spec_tiers")}
    if "spec_dims" not in cols:
        json_type = "JSONB" if engine.dialect.name == "postgresql" else "JSON"
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE material_spec_tiers ADD COLUMN spec_dims {json_type}"))
    db = SessionLocal()
    try:
        for t in db.execute(select(MaterialSpecTier)).scalars().all():
            if not t.spec_dims:
                t.spec_dims = legacy_spec_dims(t.shape, float(t.spec_min), float(t.spec_max))
        db.commit()
    finally:
        db.close()


def _ensure_quote_record_columns() -> None:
    """为已存在的 quote_records 表补充激光打码成本字段（幂等）。"""
    insp = inspect(engine)
    if "quote_records" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("quote_records")}
    if "laser_mark_cost" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE quote_records ADD COLUMN laser_mark_cost NUMERIC(18, 2) DEFAULT 0"))


def _ensure_purchase_order_columns() -> None:
    """为已存在的 purchase_orders 表补充历史成交成本拆分子段（幂等）。"""
    insp = inspect(engine)
    if "purchase_orders" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("purchase_orders")}
    json_type = "JSONB" if engine.dialect.name == "postgresql" else "JSON"
    stmts: list[str] = []
    if "part_no" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN part_no VARCHAR(100)")
    if "part_name" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN part_name VARCHAR(200)")
    if "shape" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN shape VARCHAR(20)")
    if "quote_price" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN quote_price NUMERIC(18, 4)")
    if "material_code" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN material_code VARCHAR(50)")
    if "material_price_basis" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN material_price_basis TEXT")
    if "material_weight_kg" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN material_weight_kg NUMERIC(14, 4)")
    if "material_cost" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN material_cost NUMERIC(18, 4)")
    if "surface_treatment" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN surface_treatment VARCHAR(100)")
    if "surface_cost" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN surface_cost NUMERIC(18, 4)")
    if "processing_cost" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN processing_cost NUMERIC(18, 4)")
    if "cost_basis" not in cols:
        stmts.append(f"ALTER TABLE purchase_orders ADD COLUMN cost_basis {json_type}")
    if "data_source" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN data_source VARCHAR(30)")
    if "blank_shape" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN blank_shape VARCHAR(20)")
    if "tolerance_grade" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN tolerance_grade VARCHAR(30)")
    if "appearance" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN appearance VARCHAR(30)")
    if "thread" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN thread BOOLEAN")
    if "laser_mark" not in cols:
        stmts.append("ALTER TABLE purchase_orders ADD COLUMN laser_mark BOOLEAN")
    if "process_names" not in cols:
        stmts.append(f"ALTER TABLE purchase_orders ADD COLUMN process_names {json_type}")
    if stmts:
        with engine.begin() as conn:
            for s in stmts:
                conn.execute(text(s))
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_purchase_orders_part_no ON purchase_orders (part_no)"))


def _ensure_pricing_param_columns() -> None:
    """为已存在的 pricing_params 表补充 is_enabled 启停开关（幂等）。"""
    insp = inspect(engine)
    if "pricing_params" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("pricing_params")}
    if "is_enabled" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE pricing_params ADD COLUMN is_enabled BOOLEAN NOT NULL DEFAULT true"))


def _rollback_retired_modules() -> None:
    """回滚已下线的「材料加工系数」与「供应商/地区画像」模块：清理遗留列 / 表 / 因子行（幂等）。"""
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    stmts: list[str] = []
    if "materials" in tables:
        if "machining_factor" in {c["name"] for c in insp.get_columns("materials")}:
            stmts.append("ALTER TABLE materials DROP COLUMN machining_factor")
    if "parts" in tables:
        if "supplier_profile_id" in {c["name"] for c in insp.get_columns("parts")}:
            stmts.append("ALTER TABLE parts DROP COLUMN supplier_profile_id")
    if "pricing_factor_switches" in tables:
        stmts.append("DELETE FROM pricing_factor_switches WHERE code = 'MATERIAL_FACTOR'")
    if "supplier_profiles" in tables:
        stmts.append("DROP TABLE supplier_profiles")
    if stmts:
        with engine.begin() as conn:
            for s_ in stmts:
                conn.execute(text(s_))


def _ensure_surface_per_kg() -> None:
    """表面处理改为按重量(kg)计费：列 per_dm2 → per_kg，并把旧的按面积单价迁移为按 kg 的价目表校准值（幂等，仅执行一次）。"""
    insp = inspect(engine)
    if "surface_treatment_configs" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("surface_treatment_configs")}
    if "per_dm2" not in cols or "per_kg" in cols:
        return
    from pathlib import Path

    backup_dir = Path(__file__).resolve().parent.parent / "storage" / "backup"
    backup_dir.mkdir(parents=True, exist_ok=True)
    with engine.begin() as conn:
        rows = conn.execute(text("SELECT * FROM surface_treatment_configs")).mappings().all()
        payload = [dict(r) for r in rows]
        (backup_dir / "surface_per_kg_rollback_20261222.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        conn.execute(text("ALTER TABLE surface_treatment_configs RENAME COLUMN per_dm2 TO per_kg"))
    # 旧值按 dm² 计价，迁移为按 kg 的价目表校准值（内置默认；自定义工艺保留原数值并视作元/kg）
    from app.services.instant_pricing import SURFACE_TREATMENTS

    db = SessionLocal()
    try:
        for sdef in SURFACE_TREATMENTS:
            row = db.get(SurfaceTreatmentConfig, sdef["code"])
            if row is None:
                continue
            row.per_kg = sdef.get("per_kg", row.per_kg)
            row.min_fee = sdef.get("min_fee", row.min_fee)
            if "color_extra" in sdef:
                row.color_extra = dict(sdef.get("color_extra") or {})
            if sdef.get("note"):
                row.note = sdef["note"]
        db.commit()
    finally:
        db.close()
    print("表面处理计费已切换为按重量(kg)：per_dm2 → per_kg，旧数据已备份到 storage/backup/surface_per_kg_rollback_20261222.json")


def _ensure_material_columns() -> None:
    """为已存在的 materials 表补充原材料费字段（幂等）。"""
    insp = inspect(engine)
    if "materials" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("materials")}
    ts_type = "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "TIMESTAMP"
    stmts: list[str] = []
    if "price_per_kg" not in cols:
        stmts.append("ALTER TABLE materials ADD COLUMN price_per_kg NUMERIC(14, 4)")
    if "scrap_rate" not in cols:
        stmts.append("ALTER TABLE materials ADD COLUMN scrap_rate NUMERIC(8, 5)")
    if "price_updated_at" not in cols:
        stmts.append(f"ALTER TABLE materials ADD COLUMN price_updated_at {ts_type}")
    if stmts:
        with engine.begin() as conn:
            for s in stmts:
                conn.execute(text(s))

PROCESSES = [
    ("LATHE-01", "粗车", "LATHE"),
    ("LATHE-02", "精车", "LATHE"),
    ("CNC-01", "CNC 铣削", "CNC"),
    ("CNC-02", "钻孔攻丝", "CNC"),
    ("SM-01", "激光下料", "SHEET_METAL"),
    ("SM-02", "折弯", "SHEET_METAL"),
    ("SM-03", "焊接", "SHEET_METAL"),
    ("COMMON-01", "表面处理", "COMMON"),
    ("COMMON-02", "热处理", "COMMON"),
    ("COMMON-03", "检验", "COMMON"),
]


def _seed_pricing_config(db) -> None:
    """初始化计价配置默认值（已存在的记录不覆盖后台修改）。"""
    from app.services.instant_pricing import (
        APPEARANCES,
        ROUTE_PRESETS,
        SURFACE_TREATMENTS,
        THREAD_ROUTE,
        TOLERANCE_GRADES,
    )

    defaults = [
        ("overhead_rate", 0.15, "管理费用率", "按成本小计计提的管理费率（0~1，如 0.15 = 15%）"),
        ("profit_rate", 0.10, "利润率", "按成本小计计提的利润率（0~1，如 0.10 = 10%）"),
        ("tax_rate", 0.13, "税率", "增值税率（0~1，如 0.13 = 13%）"),
        ("laser_mark_price", 1.0, "激光打码（元/件）", "按件计费：选择「是否激光打码：是」时，激光打码费 = 单价 × 数量"),
        ("thread_factor", 1.0, "螺纹系数", "选择「是否有螺纹：是」时，加工费 × 螺纹系数（1.0 表示无影响，如 1.2 表示有螺纹加工费上浮 20%）"),
    ]
    for key, value, label, desc in defaults:
        if db.get(PricingParam, key) is None:
            db.add(PricingParam(key=key, value=value, label=label, description=desc))

    # 计价因子总开关（影响最终价格的因素：可整体启用/禁用）
    from app.services.instant_pricing import PRICING_FACTORS

    for idx, f in enumerate(PRICING_FACTORS):
        row = db.get(PricingFactorSwitch, f["code"])
        if row is None:
            enabled = True
            if f["code"] == "LASER_MARK":
                # 激光打码因子开关与参数开关对齐（兼容旧数据只写了 laser_mark_price.is_enabled）
                prow = db.get(PricingParam, "laser_mark_price")
                enabled = bool(getattr(prow, "is_enabled", True)) if prow is not None else True
            db.add(
                PricingFactorSwitch(
                    code=f["code"],
                    name=f["name"],
                    description=f.get("description"),
                    is_enabled=enabled,
                    sort_order=idx,
                )
            )
        else:
            # 名称 / 说明 / 排序以代码内置定义为准（只同步文案，不动启停状态）
            changed = False
            if row.name != f["name"]:
                row.name = f["name"]
                changed = True
            if (row.description or None) != (f.get("description") or None):
                row.description = f.get("description")
                changed = True
            if row.sort_order != idx:
                row.sort_order = idx
                changed = True
            if changed:
                db.add(row)

    for idx, t in enumerate(TOLERANCE_GRADES):
        if db.get(ToleranceGradeConfig, t["code"]) is None:
            db.add(
                ToleranceGradeConfig(
                    code=t["code"],
                    name=t["name"],
                    factor=t["factor"],
                    tolerance_range=t.get("tolerance_range"),
                    roughness=t.get("roughness"),
                    equipment=t.get("equipment"),
                    sort_order=idx,
                    is_active=True,
                )
            )

    for idx, a in enumerate(APPEARANCES):
        if db.get(AppearanceConfig, a["code"]) is None:
            db.add(AppearanceConfig(code=a["code"], name=a["name"], factor=a["factor"], sort_order=idx, is_active=True))

    for idx, sdef in enumerate(SURFACE_TREATMENTS):
        if db.get(SurfaceTreatmentConfig, sdef["code"]) is None:
            db.add(
                SurfaceTreatmentConfig(
                    code=sdef["code"],
                    name=sdef["name"],
                    per_kg=sdef.get("per_kg", 0),
                    min_fee=sdef.get("min_fee", 0),
                    colors=list(sdef.get("colors") or []),
                    glosses=list(sdef.get("glosses") or []),
                    color_extra=dict(sdef.get("color_extra") or {}),
                    gloss_extra=dict(sdef.get("gloss_extra") or {}),
                    default_color=sdef.get("default_color"),
                    default_gloss=sdef.get("default_gloss"),
                    note=sdef.get("note"),
                    sort_order=idx,
                    is_active=True,
                )
            )

    existing_routes = db.execute(select(ProcessRoutePreset)).scalars().all()
    if not existing_routes:
        for cat, items in ROUTE_PRESETS.items():
            for idx, r in enumerate(items):
                db.add(
                    ProcessRoutePreset(
                        category=cat,
                        process_name=r["process_name"],
                        hourly_rate=r["hourly_rate"],
                        setup_minutes=r["setup_minutes"],
                        cycle_minutes=r["cycle_minutes"],
                        sort_order=idx,
                        is_active=True,
                    )
                )
        db.add(
            ProcessRoutePreset(
                category="THREAD",
                process_name=THREAD_ROUTE["process_name"],
                hourly_rate=THREAD_ROUTE["hourly_rate"],
                setup_minutes=THREAD_ROUTE["setup_minutes"],
                cycle_minutes=THREAD_ROUTE["cycle_minutes"],
                sort_order=0,
                is_active=True,
            )
        )
    db.commit()


def main() -> None:
    if engine.dialect.name == "postgresql":
        from sqlalchemy import text

        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    _rollback_retired_modules()
    _ensure_material_columns()
    _ensure_tier_dims()
    _ensure_part_columns()
    _ensure_purchase_order_columns()
    _ensure_quote_record_columns()
    _ensure_pricing_param_columns()
    _ensure_surface_per_kg()
    db = SessionLocal()
    try:
        # 角色
        for code, name, desc in ROLES:
            if not db.execute(select(Role).where(Role.code == code)).scalar_one_or_none():
                db.add(Role(code=code, name=name, description=desc))
        db.commit()

        # 演示账号（首次部署后请修改密码）
        demo_users = [
            ("admin", "admin123", "系统管理员", "ADMIN"),
            ("buyer", "buyer123", "采购员小王", "BUYER"),
            ("cost", "cost123", "成本管理员", "COST_ADMIN"),
        ]
        role_map = {r.code: r for r in db.execute(select(Role)).scalars().all()}
        for username, pwd, name, role_code in demo_users:
            if not db.execute(select(User).where(User.username == username)).scalar_one_or_none():
                u = User(
                    username=username,
                    password_hash=hash_password(pwd),
                    display_name=name,
                    is_active=True,
                )
                db.add(u)
                db.flush()
                db.add(UserRole(user_id=u.id, role_id=role_map[role_code].id))
        db.commit()

        # AI 提示词配置（缺则按内置默认补齐，不覆盖后台已修改内容）
        from app.ai.prompt_config import ensure_prompts

        ensure_prompts(db)

        # 材料（不存在则新增；已存在则更新分类/密度；原材料单价仅在未维护时写入默认值，不覆盖后台调价）
        now = datetime.now(timezone.utc)
        for code, name, group, density, price, scrap in MATERIALS:
            mat = db.execute(select(Material).where(Material.code == code)).scalar_one_or_none()
            if mat is None:
                db.add(
                    Material(
                        code=code,
                        name=name,
                        material_group=group,
                        density_kg_m3=density,
                        price_per_kg=price,
                        scrap_rate=scrap,
                        price_updated_at=now,
                    )
                )
            else:
                changed = False
                if mat.material_group != group:
                    mat.material_group = group
                    changed = True
                if mat.density_kg_m3 != density:
                    mat.density_kg_m3 = density
                    changed = True
                if mat.price_per_kg is None:
                    mat.price_per_kg = price
                    mat.price_updated_at = now
                    changed = True
                if mat.scrap_rate is None:
                    mat.scrap_rate = scrap
                    changed = True
                if changed:
                    db.add(mat)
        db.commit()

        _seed_pricing_config(db)

        # 工序
        for code, name, category in PROCESSES:
            if not db.execute(select(Process).where(Process.code == code)).scalar_one_or_none():
                db.add(Process(code=code, name=name, category=category))
        db.commit()

        print("初始化完成：角色 / 演示账号 / 材料 / 工序已就绪")
        print("演示账号：admin/admin123, buyer/buyer123, cost/cost123")
    finally:
        db.close()


if __name__ == "__main__":
    main()
