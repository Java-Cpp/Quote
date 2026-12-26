"""PDF 适配器（PyMuPDF + OCR / RapidOCR）。

能力：
- 提取页面尺寸（mm）、文字层（带坐标）、矢量路径与图片统计；
- 文字层稀少（扫描件）时自动 OCR（RapidOCR / onnxruntime，离线），
  OCR 结果的置信度低于文字层并保留原图坐标，供人工复核；
- 按规则抽取 尺寸 / 公差 / 材料 / 粗糙度 / 螺纹 等标注，统一落 drawing_annotations。
"""
from __future__ import annotations

import importlib.metadata as md
import threading
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import settings
from app.parsers.base import ParseResult, ParsedAnnotation, ParsedPage, ParserAdapter
from app.parsers.encrypted import detect_dlp_encryption, dlp_encrypted_message
from app.parsers.text_rules import extract_annotations, summarize_annotation_types

PT_TO_MM = 25.4 / 72.0

_ocr_lock = threading.Lock()
_ocr_engine = None


def _version_of(pkg: str) -> str:
    try:
        return md.version(pkg)
    except Exception:
        return "unknown"


def _get_ocr_engine():
    """懒加载 RapidOCR（线程安全，进程内单例）。"""
    global _ocr_engine
    if _ocr_engine is None:
        with _ocr_lock:
            if _ocr_engine is None:
                from rapidocr import RapidOCR

                _ocr_engine = RapidOCR()
    return _ocr_engine


def _pixmap_to_bgr(pix) -> np.ndarray:
    """pymupdf Pixmap -> numpy 数组（BGR/RGB 均可）。"""
    if pix.n == 1:
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        return np.stack([img, img, img], axis=-1)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n >= 3:
        return img[:, :, :3]
    return img


class PdfAdapter(ParserAdapter):
    """PDF 图纸适配器。"""

    source_type = "PDF"
    parser_name = "PyMuPDF+OCR"
    parser_version = f"PyMuPDF {_version_of('pymupdf')} / RapidOCR {_version_of('rapidocr')}"

    def parse(self, file_path: str) -> ParseResult:
        try:
            return self._parse_impl(file_path)
        except Exception as e:
            return ParseResult(
                ok=False,
                source_type=self.source_type,
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                error=f"PDF 解析异常：{type(e).__name__}: {e}",
            )

    # ------------------------------------------------------------------
    def _parse_impl(self, file_path: str) -> ParseResult:
        import pymupdf

        p = Path(file_path)
        if not p.exists():
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error="图纸文件不存在于存储目录",
            )

        try:
            with p.open("rb") as fh:
                pdf_head = fh.read(8)
        except OSError:
            pdf_head = b""
        if not pdf_head.startswith(b"%PDF"):
            dlp = detect_dlp_encryption(p)
            if dlp:
                return ParseResult(
                    ok=False, source_type=self.source_type,
                    parser_name=self.parser_name, parser_version=self.parser_version,
                    error=dlp_encrypted_message("PDF", dlp),
                    summary={"dlp_encrypted": True, "dlp_product": dlp["product"]},
                )

        try:
            doc = pymupdf.open(str(p))
        except Exception as e:
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error=f"PDF 文件无法打开：{type(e).__name__}: {e}",
            )

        if doc.needs_pass:
            doc.close()
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error="PDF 已加密，需先移除密码后再上传",
            )

        annotations: list[ParsedAnnotation] = []
        pages: list[ParsedPage] = []
        page_infos: list[dict[str, Any]] = []
        ocr_any = False
        ocr_error: str | None = None

        try:
            for page_index in range(doc.page_count):
                page = doc.load_page(page_index)
                page_no = page_index + 1
                rect = page.rect
                w_mm = round(rect.width * PT_TO_MM, 2)
                h_mm = round(rect.height * PT_TO_MM, 2)

                # 1) 文字层
                text_lines: list[tuple[str, dict[str, float], str, float]] = []
                raw_chars = 0
                try:
                    tdict = page.get_text("dict")
                    for block in tdict.get("blocks", []):
                        if block.get("type") != 0:
                            continue
                        for line in block.get("lines", []):
                            line_text = "".join(
                                span.get("text", "") for span in line.get("spans", [])
                            ).strip()
                            if not line_text:
                                continue
                            raw_chars += len(line_text)
                            x0, y0, x1, y1 = line.get("bbox", (0, 0, 0, 0))
                            bbox_mm = {
                                "x0": round(x0 * PT_TO_MM, 2),
                                "y0": round(y0 * PT_TO_MM, 2),
                                "x1": round(x1 * PT_TO_MM, 2),
                                "y1": round(y1 * PT_TO_MM, 2),
                            }
                            text_lines.append((line_text, bbox_mm, f"TEXT p{page_no}", 0.95))
                except Exception:
                    pass

                # 2) 矢量与图片统计
                try:
                    drawings = page.get_drawings()
                    vector_paths = len(drawings)
                    vector_items = sum(len(d.get("items", [])) for d in drawings)
                except Exception:
                    vector_paths, vector_items = 0, 0
                try:
                    images = len(page.get_images(full=True))
                except Exception:
                    images = 0

                # 3) 扫描件 → OCR
                ocr_used = False
                ocr_lines = 0
                text_chars = sum(len(t) for t, *_ in text_lines)
                if settings.ocr_enabled and text_chars < settings.pdf_ocr_min_chars:
                    try:
                        dpi = settings.ocr_dpi
                        pix = page.get_pixmap(dpi=dpi)
                        img = _pixmap_to_bgr(pix)
                        engine = _get_ocr_engine()
                        res = engine(img)
                        txts = getattr(res, "txts", None) or ()
                        boxes = getattr(res, "boxes", None)
                        scores = getattr(res, "scores", None) or ()
                        px_to_mm = 25.4 / dpi
                        for i, txt in enumerate(txts):
                            txt = (txt or "").strip()
                            if not txt:
                                continue
                            bbox_mm = None
                            try:
                                if boxes is not None and i < len(boxes):
                                    arr = np.asarray(boxes[i], dtype=float)
                                    xs, ys = arr[:, 0], arr[:, 1]
                                    bbox_mm = {
                                        "x0": round(float(xs.min()) * px_to_mm, 2),
                                        "y0": round(float(ys.min()) * px_to_mm, 2),
                                        "x1": round(float(xs.max()) * px_to_mm, 2),
                                        "y1": round(float(ys.max()) * px_to_mm, 2),
                                    }
                            except Exception:
                                bbox_mm = None
                            score = float(scores[i]) if i < len(scores) else 0.5
                            conf = round(max(0.3, min(0.95, score * 0.85)), 4)
                            text_lines.append(
                                (txt, bbox_mm, f"OCR p{page_no}#{i}", conf)
                            )
                            ocr_used = True
                            ocr_lines += 1
                        if ocr_used:
                            ocr_any = True
                    except Exception as e:
                        ocr_error = f"{type(e).__name__}: {e}"

                # 4) 行文字 → 标注规则
                page_annos: list[ParsedAnnotation] = []
                for line_text, bbox_mm, source_ref, conf in text_lines:
                    page_annos.extend(
                        extract_annotations(
                            line_text, bbox=bbox_mm, source_ref=source_ref, confidence=conf
                        )
                    )
                annotations.extend(page_annos)

                page_infos.append(
                    {
                        "page_no": page_no,
                        "width_mm": w_mm,
                        "height_mm": h_mm,
                        "text_chars": text_chars,
                        "vector_paths": vector_paths,
                        "vector_items": vector_items,
                        "images": images,
                        "ocr_used": ocr_used,
                        "ocr_lines": ocr_lines,
                        "annotations": len(page_annos),
                    }
                )
                pages.append(
                    ParsedPage(
                        page_no=page_no,
                        width=w_mm,
                        height=h_mm,
                        unit="mm",
                        raw_extract={
                            "text_chars": text_chars,
                            "vector_paths": vector_paths,
                            "vector_items": vector_items,
                            "images": images,
                            "ocr_used": ocr_used,
                            "text_sample": [t for t, *_ in text_lines][:60],
                        },
                    )
                )
        finally:
            page_count = doc.page_count
            doc.close()

        summary: dict[str, Any] = {
            "page_count": page_count,
            "page_size": "A4 210×297" if page_infos and abs(page_infos[0]["width_mm"] - 210) < 1 else None,
            "pages": page_infos,
            "annotation_counts": summarize_annotation_types(annotations),
            "annotation_total": len(annotations),
            "ocr_engine": "RapidOCR (onnxruntime)" if ocr_any else None,
            "ocr_error": ocr_error,
            "units_output": "mm",
        }

        first = pages[0] if pages else None
        return ParseResult(
            ok=True,
            source_type=self.source_type,
            parser_name=self.parser_name,
            parser_version=self.parser_version,
            units="mm",
            page_width=first.width if first else None,
            page_height=first.height if first else None,
            features=[],
            annotations=annotations,
            pages=pages,
            summary=summary,
            raw_extract={
                "pages": [pi for pi in page_infos],
                "annotation_counts": summary["annotation_counts"],
                "parser": {"name": self.parser_name, "version": self.parser_version},
            },
        )


pdf_adapter = PdfAdapter()
