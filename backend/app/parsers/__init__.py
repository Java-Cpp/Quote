"""图纸解析适配器包。"""
from app.parsers.base import (
    ParsedAnnotation,
    ParsedFeature,
    ParsedPage,
    ParserAdapter,
    ParseResult,
)
from app.parsers.dwg_adapter import DwgAdapter, DxfAdapter, dwg_adapter, dxf_adapter
from app.parsers.pdf_adapter import PdfAdapter, pdf_adapter
from app.parsers.step_adapter import StepAdapter, step_adapter

ADAPTERS = {
    "STEP": step_adapter,
    "PDF": pdf_adapter,
    "DWG": dwg_adapter,
    "DXF": dxf_adapter,
}

__all__ = [
    "ParsedAnnotation",
    "ParsedFeature",
    "ParsedPage",
    "ParserAdapter",
    "ParseResult",
    "StepAdapter",
    "PdfAdapter",
    "DwgAdapter",
    "DxfAdapter",
    "step_adapter",
    "pdf_adapter",
    "dwg_adapter",
    "dxf_adapter",
    "ADAPTERS",
]
