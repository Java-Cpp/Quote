"""图纸特征、标注、页面。"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.db.types import JSONType, UUIDType
from app.models.base import UUIDPKMixin, new_uuid, utcnow


class DrawingPage(Base, UUIDPKMixin):
    __tablename__ = "drawing_pages"

    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("drawings.id"), nullable=False
    )
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    height: Mapped[float | None] = mapped_column(Numeric(14, 4), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    preview_storage_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_extract: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class DrawingFeature(Base, UUIDPKMixin):
    __tablename__ = "drawing_features"

    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("drawings.id"), nullable=False, index=True
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("drawing_pages.id"), nullable=True
    )
    feature_type: Mapped[str] = mapped_column(String(60), index=True, nullable=False)
    feature_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    value_num: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    geometry_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_bbox: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    evidence: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id"), nullable=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index("ix_drawing_features_drawing_type", "drawing_id", "feature_type"),
    )


class DrawingAnnotation(Base, UUIDPKMixin):
    __tablename__ = "drawing_annotations"

    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("drawings.id"), nullable=False, index=True
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("drawing_pages.id"), nullable=True
    )
    annotation_type: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_value: Mapped[float | None] = mapped_column(Numeric(18, 6), nullable=True)
    normalized_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_bbox: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    source_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    review_status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType, ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index("ix_drawing_annotations_drawing_type", "drawing_id", "annotation_type"),
    )
