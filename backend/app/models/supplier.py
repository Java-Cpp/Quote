"""供应商、报价、订单、历史价格。"""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import VECTOR

from app.db.session import Base
from app.db.types import JSONType, UUIDType
from app.models.base import UUIDPKMixin, TimestampMixin, new_uuid, utcnow


class Supplier(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "suppliers"

    supplier_code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    region: Mapped[str | None] = mapped_column(String(100), nullable=True)
    capabilities: Mapped[list] = mapped_column(JSONType, default=list)
    tax_profile: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class SupplierQuote(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "supplier_quotes"

    supplier_code: Mapped[str] = mapped_column(
        String(80), ForeignKey("suppliers.supplier_code", onupdate="CASCADE"), nullable=False
    )
    part_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("parts.id"), nullable=True
    )
    drawing_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("drawings.id"), nullable=True
    )
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="CNY")
    tax_included: Mapped[bool] = mapped_column(Boolean, nullable=False)
    tax_rate: Mapped[float | None] = mapped_column(Numeric(7, 5), nullable=True)
    lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quoted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_file_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class PurchaseOrder(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("order_no", "part_no", name="uq_purchase_orders_order_part"),
    )

    supplier_code: Mapped[str] = mapped_column(
        String(80), ForeignKey("suppliers.supplier_code", onupdate="CASCADE"), nullable=False
    )
    part_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("parts.id"), nullable=True
    )
    drawing_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("drawings.id"), nullable=True
    )
    order_no: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="CNY")
    tax_included: Mapped[bool] = mapped_column(Boolean, nullable=False)
    tax_rate: Mapped[float | None] = mapped_column(Numeric(7, 5), nullable=True)
    ordered_at: Mapped[date] = mapped_column(Date, nullable=False)
    delivered_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    quality_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ---- 历史成交成本拆分（材料费 / 表面处理费 / 加工费，由图纸 + 公司价目表 + 行情估算） ----
    part_no: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    part_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    shape: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quote_price: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    material_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    material_price_basis: Mapped[str | None] = mapped_column(Text, nullable=True)
    material_weight_kg: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    material_cost: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    surface_treatment: Mapped[str | None] = mapped_column(String(100), nullable=True)
    surface_cost: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    processing_cost: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    cost_basis: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    data_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # ---- 相似检索新增因素（历史件可从 cost_basis / 图纸反推补录，暂可空） ----
    blank_shape: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tolerance_grade: Mapped[str | None] = mapped_column(String(30), nullable=True)
    appearance: Mapped[str | None] = mapped_column(String(30), nullable=True)
    thread: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    laser_mark: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    process_names: Mapped[list | None] = mapped_column(JSONType, nullable=True)


class HistoricalPrice(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "historical_prices"

    supplier_code: Mapped[str | None] = mapped_column(
        String(80), ForeignKey("suppliers.supplier_code", onupdate="CASCADE"), nullable=True
    )
    # 料号（全局唯一业务标识，作为历史价记录的业务唯一键）
    part_no: Mapped[str] = mapped_column(String(100), nullable=False, index=True, unique=True)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    material_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="CNY")
    tax_basis: Mapped[str] = mapped_column(String(20), nullable=False)
    feature_vector: Mapped[dict] = mapped_column(JSONType, nullable=False)
    # Normalized geometry/weight/quantity + shape/tolerance/appearance/thread vector used for pgvector search.
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(11), nullable=True)
    normalized_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    quality_flag: Mapped[str] = mapped_column(String(20), default="VALID")
