"""零件主档与图纸文件。"""
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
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


class Part(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "parts"

    part_no: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)  # LATHE/SHEET_METAL/CNC
    material_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("materials.id"), nullable=True
    )
    drawing_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    revision: Mapped[str | None] = mapped_column(String(40), nullable=True)
    length_mm: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    width_mm: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    height_mm: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Numeric(14, 6), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 加工参数（与「选择加工参数」弹窗一致，供编辑页展示与重新估价）
    tolerance_grade: Mapped[str] = mapped_column(String(30), nullable=False, default="none")
    surface_treatment: Mapped[str] = mapped_column(String(40), nullable=False, default="NONE")
    surface_color: Mapped[str | None] = mapped_column(String(40), nullable=True)
    surface_gloss: Mapped[str | None] = mapped_column(String(40), nullable=True)
    appearance: Mapped[str] = mapped_column(String(30), nullable=False, default="STANDARD")
    thread: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # 是否激光打码（按件计费，单价读取计价配置 laser_mark_price）
    laser_mark: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # 加工工序（手动选择的工序清单，可多个；为空/None 时不计加工成本，不再自动使用默认工艺路线）
    # 结构：[{"process_name": "CNC 铣削", "setup_minutes": 20, "cycle_minutes": 8}, ...]
    process_plan: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    # 毛坯形态与规格（系统按图纸/3D 推荐 + 人工修改）：
    # blank_shape: SQUARE 方件（长×宽×高）/ ROD 圆件（高、直径）/ TUBE 圆管（高、外径、内径）/ LENGTH 按长度（直径 + 计费长度）
    # blank_dims: 各维度实际值 {"length": 100, "width": 20, "height": 10}；blank_spec_mm 保留主维度值兼容旧逻辑
    blank_shape: Mapped[str | None] = mapped_column(String(20), nullable=True)
    blank_dims: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    blank_spec_mm: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    blank_length_mm: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id"), nullable=True
    )

    drawings: Mapped[list["Drawing"]] = relationship(
        back_populates="part", lazy="selectin"
    )


class Drawing(Base, UUIDPKMixin):
    __tablename__ = "drawings"

    part_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("parts.id"), nullable=False, index=True
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_ext: Mapped[str] = mapped_column(String(20), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    revision: Mapped[str | None] = mapped_column(String(40), nullable=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)  # DWG/STEP/PDF
    parse_status: Mapped[str] = mapped_column(
        String(30), default="PENDING", nullable=False
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id"), nullable=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    parser_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONType, default=dict)

    part: Mapped[Part] = relationship(back_populates="drawings")

    __table_args__ = (
        Index("ix_drawings_part_uploaded", "part_id", "uploaded_at"),
    )
