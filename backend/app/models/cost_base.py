"""成本基础数据：材料、工序、设备费率、成本规则。"""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import JSONType, UUIDType
from app.models.base import UUIDPKMixin, TimestampMixin, new_uuid, utcnow


class Material(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "materials"

    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    material_group: Mapped[str | None] = mapped_column(String(80), nullable=True)
    density_kg_m3: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    # 原材料费：单价（元/kg）与默认损耗率（0~1），由「原材料费管理」模块维护
    price_per_kg: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    scrap_rate: Mapped[float | None] = mapped_column(Numeric(8, 5), nullable=True)
    price_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    unit: Mapped[str] = mapped_column(String(20), default="kg")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    spec_tiers: Mapped[list["MaterialSpecTier"]] = relationship(
        back_populates="material",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="MaterialSpecTier.shape, MaterialSpecTier.spec_min",
    )


class MaterialSpecTier(Base, UUIDPKMixin, TimestampMixin):
    """材料规格价目档位：材料 + 形态 + 多维度规格区间 → 单价。

    - 方件 SQUARE：长 × 宽 × 高(mm)，按重量计费（元/kg）（板件已并入方件）
    - 圆件 ROD：高、直径(mm)，按重量计费（元/kg）
    - 圆管 TUBE：高、外直径、内直径(mm)，按重量计费（元/kg）
    - 按长度 LENGTH：直径(mm)，按长度计费（元/mm）；重量仅作辅助校验，不参与材料费

    spec_dims 存各维度范围：{"length": [0, 100000], "width": [3, 5], ...}；
    spec_min / spec_max 保留为主维度兼容字段。
    """
    __tablename__ = "material_spec_tiers"

    material_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("materials.id", ondelete="CASCADE"), nullable=False, index=True
    )
    shape: Mapped[str] = mapped_column(String(20), nullable=False)  # SQUARE / ROD / TUBE / LENGTH
    spec_dims: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    spec_min: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    spec_max: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    # 单价：SQUARE/ROD/TUBE 为 元/kg；LENGTH 为 元/mm
    price: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    material = relationship("Material", back_populates="spec_tiers")

    @property
    def billing(self) -> str:
        """计费方式：LENGTH=按长度（元/mm），其余=按重量（元/kg）。"""
        return "LENGTH" if (self.shape or "").upper() == "LENGTH" else "WEIGHT"


class Process(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "processes"

    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_parameters: Mapped[dict] = mapped_column(JSONType, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class MachineRate(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "machine_rates"

    machine_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    machine_name: Mapped[str] = mapped_column(String(160), nullable=False)
    process_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("processes.id"), nullable=True
    )
    hourly_rate: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    labor_rate: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="CNY")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    region: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CostRule(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "cost_rules"

    rule_code: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    parameters: Mapped[dict] = mapped_column(JSONType, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id"), nullable=True
    )
