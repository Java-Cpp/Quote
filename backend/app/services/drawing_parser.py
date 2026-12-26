"""图纸解析落库服务：调用适配器并把结果写入 drawings / drawing_pages / drawing_features / drawing_annotations。"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.cost_base import Material
from app.models.drawing import DrawingAnnotation, DrawingFeature, DrawingPage
from app.models.part import Drawing, Part
from app.parsers import ADAPTERS
from app.parsers.base import ParseResult


def parse_drawing(db: Session, drawing: Drawing) -> ParseResult:
    """同步解析一张图纸并落库。对未实现适配器的类型返回 ok=False 的说明结果（不改状态）。"""
    adapter = ADAPTERS.get(drawing.source_type)
    if adapter is None:
        return ParseResult(
            ok=False,
            source_type=drawing.source_type,
            parser_name="",
            parser_version="",
            error=f"{drawing.source_type} 解析适配器尚未实现",
        )

    drawing.parse_status = "RUNNING"
    db.commit()

    file_path = Path(settings.storage_root) / "drawings" / drawing.storage_key
    result = adapter.parse(str(file_path))

    # 幂等：清理旧的解析页 / 特征 / 标注
    db.execute(delete(DrawingFeature).where(DrawingFeature.drawing_id == drawing.id))
    db.execute(delete(DrawingAnnotation).where(DrawingAnnotation.drawing_id == drawing.id))
    db.execute(delete(DrawingPage).where(DrawingPage.drawing_id == drawing.id))

    now = datetime.now(timezone.utc)
    if not result.ok:
        drawing.parse_status = "FAILED"
        drawing.parser_name = result.parser_name or adapter.parser_name
        drawing.parser_version = result.parser_version or adapter.parser_version
        meta = dict(drawing.metadata_ or {})
        meta["parse"] = {
            "ok": False,
            "error": result.error,
            "parsed_at": now.isoformat(),
            "parser": {"name": drawing.parser_name, "version": drawing.parser_version},
            "summary": result.summary or None,
        }
        drawing.metadata_ = meta
        db.commit()
        return result

    drawing.parse_status = "SUCCEEDED"
    drawing.parser_name = result.parser_name
    drawing.parser_version = result.parser_version
    meta = dict(drawing.metadata_ or {})
    meta["parse"] = {
        "ok": True,
        "parsed_at": now.isoformat(),
        "summary": result.summary,
        "parser": {"name": result.parser_name, "version": result.parser_version},
        "units": result.units,
    }
    drawing.metadata_ = meta

    # 页面（多页 PDF 按页落库；STEP/DWG 等单页）
    pages = list(result.pages) if result.pages else []
    if not pages:
        from app.parsers.base import ParsedPage

        pages = [
            ParsedPage(
                page_no=1,
                width=result.page_width,
                height=result.page_height,
                unit=result.units,
                raw_extract=result.raw_extract,
            )
        ]

    first_page_id: uuid.UUID | None = None
    for pinfo in pages:
        page = DrawingPage(
            drawing_id=drawing.id,
            page_no=pinfo.page_no,
            width=pinfo.width,
            height=pinfo.height,
            unit=pinfo.unit,
            raw_extract=pinfo.raw_extract,
        )
        db.add(page)
        db.flush()
        if first_page_id is None:
            first_page_id = page.id

    for f in result.features:
        db.add(
            DrawingFeature(
                drawing_id=drawing.id,
                page_id=first_page_id,
                feature_type=f.feature_type,
                feature_name=f.feature_name,
                value_num=f.value_num,
                unit=f.unit,
                geometry_ref=f.geometry_ref,
                source_bbox=f.source_bbox,
                confidence=f.confidence,
                evidence=f.evidence,
                is_confirmed=False,
            )
        )

    for a in result.annotations:
        db.add(
            DrawingAnnotation(
                drawing_id=drawing.id,
                page_id=first_page_id,
                annotation_type=a.annotation_type,
                raw_text=a.raw_text,
                normalized_value=a.normalized_value,
                normalized_text=a.normalized_text,
                unit=a.unit,
                source_bbox=a.source_bbox,
                source_ref=a.source_ref,
                confidence=a.confidence,
                review_status="PENDING",
            )
        )

    # 回填零件尺寸 / 理论重量（仅在字段为空时，不覆盖人工值）
    _backfill_part_from_bbox(db, drawing.part_id, result)

    db.commit()
    return result


def _backfill_part_from_bbox(db: Session, part_id: uuid.UUID, result: ParseResult) -> None:
    bbox = (result.summary or {}).get("bbox_mm") or {}
    size_x = bbox.get("size_x")
    size_y = bbox.get("size_y")
    size_z = bbox.get("size_z")
    if size_x is None:
        return
    part = db.get(Part, part_id)
    if not part:
        return
    updated = False
    if part.length_mm is None:
        part.length_mm = round(float(size_x), 4)
        updated = True
    if part.width_mm is None and size_y is not None:
        part.width_mm = round(float(size_y), 4)
        updated = True
    if part.height_mm is None and size_z is not None:
        part.height_mm = round(float(size_z), 4)
        updated = True
    if part.weight_kg is None and part.material_id:
        material = db.get(Material, part.material_id)
        density = material.density_kg_m3 if material else None
        volume_mm3 = (result.summary or {}).get("volume_mm3")
        if density and volume_mm3:
            # volume_mm3 * 1e-9 m^3 * density kg/m^3
            part.weight_kg = round(float(volume_mm3) * 1e-9 * float(density), 6)
            updated = True
    if updated:
        db.add(part)


def parse_drawing_task(drawing_id: uuid.UUID) -> None:
    """后台任务入口：独立会话解析。"""
    db = SessionLocal()
    try:
        drawing = db.get(Drawing, drawing_id)
        if not drawing:
            return
        parse_drawing(db, drawing)
    finally:
        db.close()
