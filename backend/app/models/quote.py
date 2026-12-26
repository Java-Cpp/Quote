"""报价记录、工艺路线、工序成本、AI 分析、审计日志。"""
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import JSONType, UUIDType
from app.models.base import UUIDPKMixin, TimestampMixin, new_uuid, utcnow


class QuoteRecord(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "quote_records"

    quote_no: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    part_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("parts.id"), nullable=False
    )
    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("drawings.id"), nullable=False
    )
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="CNY")
    tax_basis: Mapped[str] = mapped_column(String(20), nullable=False)

    # 成本构成
    material_cost: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    processing_cost: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    surface_treatment_cost: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    laser_mark_cost: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    heat_treatment_cost: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    outsource_cost: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    inspection_cost: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    overhead_cost: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    profit_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    tax_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0)

    # 结果
    baseline_unit_price: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    suggested_unit_price: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    range_low: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    range_high: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)

    status: Mapped[str] = mapped_column(String(30), default="DRAFT", nullable=False)
    cost_rule_version: Mapped[str] = mapped_column(String(40), nullable=False)
    price_model_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id"), nullable=True
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    routes: Mapped[list["ProcessRoute"]] = relationship(
        back_populates="quote", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_quote_records_part_created", "part_id", "created_at"),
    )


class ProcessRoute(Base, UUIDPKMixin):
    __tablename__ = "process_routes"

    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("quote_records.id"), nullable=False
    )
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    process_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("processes.id"), nullable=True
    )
    process_name_snapshot: Mapped[str] = mapped_column(String(160), nullable=False)
    machine_rate_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("machine_rates.id"), nullable=True
    )
    setup_minutes: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)
    cycle_minutes_per_piece: Mapped[float | None] = mapped_column(Numeric(12, 4), nullable=True)
    batch_quantity: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    scrap_rate: Mapped[float | None] = mapped_column(Numeric(8, 5), nullable=True)
    parameters: Mapped[dict] = mapped_column(JSONType, default=dict)
    reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    review_status: Mapped[str] = mapped_column(String(20), default="PENDING")

    quote: Mapped[QuoteRecord] = relationship(back_populates="routes")


class ProcessCost(Base, UUIDPKMixin):
    __tablename__ = "process_costs"

    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("quote_records.id"), nullable=False
    )
    route_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("process_routes.id"), nullable=True
    )
    cost_type: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    unit_price: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="CNY")
    formula_snapshot: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    rule_version: Mapped[str | None] = mapped_column(String(40), nullable=True)


class AiAnalysis(Base, UUIDPKMixin):
    __tablename__ = "ai_analysis"

    drawing_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("drawings.id"), nullable=True
    )
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("quote_records.id"), nullable=True
    )
    task_type: Mapped[str] = mapped_column(String(50), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    input_snapshot: Mapped[dict] = mapped_column(JSONType, nullable=False)
    output_json: Mapped[dict] = mapped_column(JSONType, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class AuditLog(Base, UUIDPKMixin):
    __tablename__ = "audit_logs"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUIDType, nullable=True)
    before_data: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    after_data: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
