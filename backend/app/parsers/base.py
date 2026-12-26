"""图纸解析器包：统一的解析结果结构 + 适配器接口。

规范（来自技术选型文档）：
- 解析器输出统一中间结构，不同格式通过适配器替换；
- 每个关键字段保留来源 / 置信度 / 解析器版本，供人工复核；
- 解析失败必须给出可读原因，不得伪造数据。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ParsedFeature:
    """单个解析出的几何 / 拓扑特征（候选，非人工确认）。"""
    feature_type: str          # CYLINDER / HOLE_CANDIDATE / CIRCLE ...
    feature_name: str | None
    value_num: float | None    # 主数值（如直径 mm）
    unit: str | None
    geometry_ref: str | None   # 几何引用（面序号 / 实体路径）
    source_bbox: dict[str, Any] | None = None
    confidence: float | None = None
    evidence: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParsedAnnotation:
    """图纸上的标注 / 文字（尺寸、公差、材料、粗糙度、螺纹等）。"""
    annotation_type: str       # DIMENSION / TOLERANCE / MATERIAL / ROUGHNESS / THREAD / TEXT
    raw_text: str
    normalized_value: float | None = None
    normalized_text: str | None = None
    unit: str | None = None
    source_bbox: dict[str, Any] | None = None
    source_ref: str | None = None
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParsedPage:
    """解析出的页面 / 视图（PDF 多页 / DWG 图纸空间）。"""
    page_no: int
    width: float | None = None
    height: float | None = None
    unit: str | None = "mm"
    raw_extract: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParseResult:
    """解析结果统一容器。"""
    ok: bool
    source_type: str
    parser_name: str
    parser_version: str
    error: str | None = None
    units: str | None = None
    page_width: float | None = None
    page_height: float | None = None
    features: list[ParsedFeature] = field(default_factory=list)
    annotations: list[ParsedAnnotation] = field(default_factory=list)
    pages: list[ParsedPage] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    raw_extract: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "source_type": self.source_type,
            "parser_name": self.parser_name,
            "parser_version": self.parser_version,
            "error": self.error,
            "units": self.units,
            "page_width": self.page_width,
            "page_height": self.page_height,
            "features": [f.to_dict() for f in self.features],
            "annotations": [a.to_dict() for a in self.annotations],
            "pages": [p.to_dict() for p in self.pages],
            "summary": self.summary,
        }


class ParserAdapter(ABC):
    """解析适配器接口（DWG / STEP / PDF 各自实现）。"""
    source_type: str = ""
    parser_name: str = ""
    parser_version: str = ""

    @abstractmethod
    def parse(self, file_path: str) -> ParseResult:
        """解析文件并返回统一结构结果。不得抛出未处理异常。"""
