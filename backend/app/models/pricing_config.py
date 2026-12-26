"""计价配置：费率参数、工艺路线、公差等级、外观要求、表面处理工艺（后台可维护）。"""
from sqlalchemy import Boolean, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.db.types import JSONType
from app.models.base import UUIDPKMixin, TimestampMixin


class PricingParam(Base, TimestampMixin):
    """全局费率参数（管理费率 / 利润率 / 税率等），key-value 形式。"""
    __tablename__ = "pricing_params"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[float] = mapped_column(Numeric(14, 6), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 启停开关：停用后该费用项不计入预估价（如管理费/利润/税额暂时不开启）
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class ProcessRoutePreset(Base, UUIDPKMixin, TimestampMixin):
    """加工工序库（按加工类型分组）：时薪 / 默认装夹分钟 / 默认单件节拍分钟；估价时仅在人工选择工序后才计入加工成本。"""
    __tablename__ = "process_route_presets"

    category: Mapped[str] = mapped_column(String(30), nullable=False, index=True)  # CNC/LATHE/SHEET_METAL/THREAD
    process_name: Mapped[str] = mapped_column(String(120), nullable=False)
    hourly_rate: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    setup_minutes: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    cycle_minutes: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ToleranceGradeConfig(Base, TimestampMixin):
    """公差等级选项与工时系数。"""
    __tablename__ = "tolerance_grade_configs"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    factor: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)
    tolerance_range: Mapped[str | None] = mapped_column(String(80), nullable=True)
    roughness: Mapped[str | None] = mapped_column(String(80), nullable=True)
    equipment: Mapped[str | None] = mapped_column(String(160), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AppearanceConfig(Base, TimestampMixin):
    """外观要求选项与系数。"""
    __tablename__ = "appearance_configs"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    factor: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SurfaceTreatmentConfig(Base, TimestampMixin):
    """表面处理工艺：单价 元/kg、整单最低收费（元）、颜色光泽与加价（按单件重量计费）。"""
    __tablename__ = "surface_treatment_configs"

    code: Mapped[str] = mapped_column(String(60), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    per_kg: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False, default=0)
    min_fee: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False, default=0)  # 整单最低收费（元）
    colors: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    glosses: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    color_extra: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    gloss_extra: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    default_color: Mapped[str | None] = mapped_column(String(40), nullable=True)
    default_gloss: Mapped[str | None] = mapped_column(String(40), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PricingFactorSwitch(Base, TimestampMixin):
    """计价因子总开关（六个影响最终价格的因素：基本费率 / 工艺路线与工时 / 公差等级 / 外观要求 / 表面处理 / 激光打码）。

    某个因子停用后，该因素整体不计入预估价（费用类不计费，系数类按 1.0），
    因子内部的明细配置（如各工序启停、各档位系数）保留，重新启用即生效。
    """
    __tablename__ = "pricing_factor_switches"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

