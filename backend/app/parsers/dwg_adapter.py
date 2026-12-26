"""DWG 适配器（ODA File Converter + ezdxf）。

说明（对应技术选型文档）：
- DWG 为二进制闭源格式，正式解析依赖 **ODA Drawings SDK / ODA File Converter**（商业授权，需采购前核实）；
- 本适配器采用可插拔后端策略：
  1) 检测到 ODA File Converter（配置 ODA_CONVERTER_PATH 或标准安装目录 / PATH）→ 调用命令行
     将 DWG 转为 DXF（ACAD2018 等可配置），再用 ezdxf 读取图层、块、实体、文字、标注；
  2) 未安装 ODA 时 → 只读取 DWG 文件头识别版本，返回明确可读的失败原因（不伪造数据）。
"""
from __future__ import annotations

import glob
import importlib.metadata as md
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.parsers.base import ParseResult, ParsedAnnotation, ParsedFeature, ParsedPage, ParserAdapter
from app.parsers.encrypted import detect_dlp_encryption, dlp_encrypted_message
from app.parsers.text_rules import extract_annotations, summarize_annotation_types

# DWG 文件头魔数（前 6 字节）→ 版本
DWG_VERSIONS: dict[str, str] = {
    "AC1012": "AutoCAD R13",
    "AC1014": "AutoCAD R14",
    "AC1015": "AutoCAD 2000",
    "AC1018": "AutoCAD 2004",
    "AC1021": "AutoCAD 2007",
    "AC1024": "AutoCAD 2010",
    "AC1027": "AutoCAD 2013",
    "AC1032": "AutoCAD 2018",
}

INSUNITS_TO_MM: dict[int, tuple[str, float]] = {
    0: ("unitless", 1.0),
    1: ("inch", 25.4),
    2: ("foot", 304.8),
    3: ("mile", 1609344.0),
    4: ("mm", 1.0),
    5: ("cm", 10.0),
    6: ("m", 1000.0),
}


def _version_of(pkg: str) -> str:
    try:
        return md.version(pkg)
    except Exception:
        return "unknown"


def _read_dwg_version(path: Path) -> tuple[str | None, str | None]:
    try:
        with open(path, "rb") as f:
            head = f.read(6)
        code = head.decode("ascii", errors="ignore")
        if code in DWG_VERSIONS:
            return code, DWG_VERSIONS[code]
        return None, None
    except Exception:
        return None, None


def find_oda_converter() -> str | None:
    """查找本机 ODA File Converter 可执行文件。"""
    # 1) 显式配置
    cfg = (settings.oda_converter_path or "").strip().strip('"')
    if cfg and Path(cfg).exists():
        return cfg
    # 2) PATH
    which = shutil.which("ODAFileConverter") or shutil.which("ODAFileConverter.exe")
    if which:
        return which
    # 3) 常见安装目录
    patterns = [
        r"C:\Program Files\ODA\ODAFileConverter*\ODAFileConverter.exe",
        r"C:\Program Files (x86)\ODA\ODAFileConverter*\ODAFileConverter.exe",
        r"C:\Program Files\ODA\ODAFileConverter*\ODAFileConverter*.exe",
    ]
    for pat in patterns:
        hits = sorted(glob.glob(pat), reverse=True)
        if hits:
            return hits[0]
    return None


class DwgAdapter(ParserAdapter):
    """DWG 适配器（ODA 转换后端可插拔）。"""

    source_type = "DWG"
    parser_name = "ODA-FileConverter+ezdxf"
    parser_version = f"ezdxf {_version_of('ezdxf')}"

    def parse(self, file_path: str) -> ParseResult:
        try:
            return self._parse_impl(file_path)
        except Exception as e:
            return ParseResult(
                ok=False,
                source_type=self.source_type,
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                error=f"DWG 解析异常：{type(e).__name__}: {e}",
            )

    # ------------------------------------------------------------------
    def _parse_impl(self, file_path: str) -> ParseResult:
        p = Path(file_path)
        if not p.exists():
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error="图纸文件不存在于存储目录",
            )

        ver_code, ver_label = _read_dwg_version(p)
        if ver_code is None:
            dlp = detect_dlp_encryption(p)
            if dlp:
                return ParseResult(
                    ok=False, source_type=self.source_type,
                    parser_name=self.parser_name, parser_version=self.parser_version,
                    error=dlp_encrypted_message("DWG", dlp),
                    summary={
                        "dlp_encrypted": True,
                        "dlp_product": dlp["product"],
                        "original_version": dlp.get("original_version"),
                    },
                )
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error="不是有效的 DWG 文件（未识别到 AC10xx 文件头）",
            )

        converter = find_oda_converter()
        if not converter:
            return ParseResult(
                ok=False,
                source_type=self.source_type,
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                error=(
                    f"未检测到 ODA File Converter（已识别 DWG 版本：{ver_label} / {ver_code}）。"
                    "DWG 为闭源格式，需安装 ODA File Converter（商业授权）后在 backend/.env 配置 "
                    "ODA_CONVERTER_PATH 指向 ODAFileConverter.exe，再重新解析。"
                ),
                summary={"dwg_version": ver_code, "dwg_version_label": ver_label, "oda_detected": False},
            )

        # ODA 转换 DWG → DXF（ODA 偶尔会异常退出如 exit=5，自动重试）
        import time as _time

        with tempfile.TemporaryDirectory(prefix="dwg_conv_") as tmp:
            in_dir = Path(tmp) / "in"
            out_dir = Path(tmp) / "out"
            in_dir.mkdir()
            out_dir.mkdir()
            src = in_dir / ("input" + p.suffix.lower())
            shutil.copyfile(p, src)

            dxf_files: list[Path] = []
            last_rc: int | None = None
            last_tail = ""
            for attempt in range(3):
                try:
                    proc = subprocess.run(
                        [
                            converter,
                            str(in_dir),
                            str(out_dir),
                            settings.oda_output_version or "ACAD2018",
                            "DXF",
                            "0",          # 不递归子目录
                            "1",          # Audit
                            "*.DWG",
                        ],
                        capture_output=True,
                        timeout=180,
                    )
                except subprocess.TimeoutExpired:
                    return ParseResult(
                        ok=False, source_type=self.source_type,
                        parser_name=self.parser_name, parser_version=self.parser_version,
                        error="ODA File Converter 转换超时（>180s），请检查文件是否过大或版本不受支持",
                    )

                dxf_files = list(out_dir.glob("*.dxf")) + list(out_dir.glob("*.DXF"))
                last_rc = proc.returncode
                last_tail = (proc.stderr or proc.stdout or b"").decode("gbk", errors="ignore")[-300:].strip()
                if dxf_files:
                    break
                # 清理可能残留的半成品输出后重试
                for f in out_dir.iterdir():
                    try:
                        if f.is_file():
                            f.unlink()
                    except Exception:
                        pass
                if attempt < 2:
                    _time.sleep(0.8 * (attempt + 1))

            if not dxf_files:
                hint = ""
                if last_rc == 5:
                    hint = "（转换器进程异常退出，常见于与其他实例并发冲突或桌面会话受限，已自动重试 3 次仍失败）"
                elif last_rc is not None and last_rc != 0:
                    hint = f"（exit={last_rc}，已自动重试 3 次仍失败）"
                return ParseResult(
                    ok=False, source_type=self.source_type,
                    parser_name=self.parser_name, parser_version=self.parser_version,
                    error=f"ODA File Converter 未能生成 DXF{hint}：{last_tail}".rstrip("："),
                )

            result = self.parse_dxf_file(str(dxf_files[0]))
            result.summary["dwg_version"] = ver_code
            result.summary["dwg_version_label"] = ver_label
            result.summary["oda_detected"] = True
            return result

    # ------------------------------------------------------------------
    def parse_dxf_file(self, dxf_path: str) -> ParseResult:
        """解析（已由 ODA 转出的）DXF 文件；独立方法便于测试。"""
        import ezdxf
        from ezdxf import bbox as dxf_bbox

        try:
            doc = ezdxf.readfile(dxf_path)
        except Exception as e:
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error=f"DXF 读取失败：{type(e).__name__}: {e}",
            )

        msp = doc.modelspace()
        insunits = int(doc.header.get("$INSUNITS", 0) or 0)
        unit_name, factor = INSUNITS_TO_MM.get(insunits, ("mm", 1.0))

        # 实体统计
        type_counts: dict[str, int] = {}
        for e in msp:
            t = e.dxftype()
            type_counts[t] = type_counts.get(t, 0) + 1

        # 包围盒
        bbox_mm: dict[str, float] | None = None
        try:
            ext = dxf_bbox.extents(msp, fast=True)
            if ext is not None and getattr(ext, "has_data", False):
                mn, mx = ext.extmin, ext.extmax
                xmin, ymin = float(mn[0]) * factor, float(mn[1]) * factor
                xmax, ymax = float(mx[0]) * factor, float(mx[1]) * factor
                bbox_mm = {
                    "size_x": round(abs(xmax - xmin), 4),
                    "size_y": round(abs(ymax - ymin), 4),
                    "x_min": round(min(xmin, xmax), 4), "y_min": round(min(ymin, ymax), 4),
                    "x_max": round(max(xmin, xmax), 4), "y_max": round(max(ymin, ymax), 4),
                }
        except Exception:
            bbox_mm = None

        annotations: list[ParsedAnnotation] = []
        features: list[ParsedFeature] = []

        # 圆 → 特征候选（按直径聚合）
        circle_groups: dict[float, dict[str, Any]] = {}
        for e in msp.query("CIRCLE"):
            r = float(e.dxf.radius) * factor
            d = round(r * 2.0, 4)
            grp = circle_groups.setdefault(d, {"count": 0, "layers": set(), "handles": []})
            grp["count"] += 1
            grp["layers"].add(str(e.dxf.layer))
            grp["handles"].append(str(e.dxf.handle))
        for d, grp in sorted(circle_groups.items(), key=lambda kv: -kv[0]):
            features.append(
                ParsedFeature(
                    feature_type="CIRCLE_CANDIDATE",
                    feature_name=f"Ø{d:g} 圆（孔/轴候选）",
                    value_num=d,
                    unit="mm",
                    geometry_ref=",".join(f"CIRCLE#{h}" for h in grp["handles"][:20]),
                    confidence=0.75,
                    evidence={
                        "diameter_mm": d,
                        "count": grp["count"],
                        "layers": sorted(grp["layers"]),
                        "note": "2D 图纸圆实体，可能是孔/轴/圆角，需工艺确认",
                    },
                )
            )

        # 文字 / 多行文字 / 块属性 → 标注抽取
        for e in msp.query("TEXT MTEXT"):
            t = e.dxftype()
            layer = str(e.dxf.layer)
            handle = str(e.dxf.handle)
            text = ""
            try:
                if t == "MTEXT":
                    text = e.plain_text() if hasattr(e, "plain_text") else e.text
                else:
                    text = e.dxf.text
            except Exception:
                text = ""
            text = (text or "").strip()
            if not text:
                continue
            # 记录文字插入点（mm），供标题栏「材料 / 表面处理」等标签邻近取值
            insert_pt = None
            try:
                ins = e.dxf.insert
                insert_pt = {
                    "x": round(float(ins.x) * factor, 2),
                    "y": round(float(ins.y) * factor, 2),
                }
            except Exception:
                insert_pt = None
            annotations.extend(
                extract_annotations(
                    text,
                    bbox=insert_pt,
                    source_ref=f"{t} layer={layer} #{handle}",
                    confidence=0.9 if t == "TEXT" else 0.85,
                )
            )

        # 块属性（标题栏常见）
        for e in msp.query("INSERT"):
            for attrib in getattr(e, "attribs", []):
                text = (getattr(attrib.dxf, "text", "") or "").strip()
                if not text:
                    continue
                attr_pt = None
                try:
                    ains = attrib.dxf.insert
                    attr_pt = {
                        "x": round(float(ains.x) * factor, 2),
                        "y": round(float(ains.y) * factor, 2),
                    }
                except Exception:
                    attr_pt = None
                annotations.extend(
                    extract_annotations(
                        text,
                        bbox=attr_pt,
                        source_ref=f"ATTRIB layer={attrib.dxf.layer} #{attrib.dxf.handle}",
                        confidence=0.88,
                    )
                )

        # DIMENSION 标注
        for e in msp.query("DIMENSION"):
            handle = str(e.dxf.handle)
            layer = str(e.dxf.layer)
            raw = (e.dxf.get("text", "") or "").strip()
            measurement: float | None = None
            try:
                m = e.get_measurement()
                if isinstance(m, (int, float)):
                    measurement = round(float(m) * factor, 4)
            except Exception:
                measurement = None
            if measurement is not None:
                annotations.append(
                    ParsedAnnotation(
                        annotation_type="DIMENSION",
                        raw_text=raw if raw and raw != "<>" else f"{measurement}",
                        normalized_value=measurement,
                        normalized_text=raw if raw and raw != "<>" else None,
                        unit="mm",
                        source_bbox=None,
                        source_ref=f"DIMENSION layer={layer} #{handle}",
                        confidence=0.92,
                    )
                )
            elif raw and raw != "<>":
                annotations.extend(
                    extract_annotations(raw, source_ref=f"DIMENSION layer={layer} #{handle}", confidence=0.85)
                )

        # 图层 / 块
        layer_names = [layer.dxf.name for layer in doc.layers]
        block_names = [b.name for b in doc.blocks if not b.name.startswith("*")]

        w = bbox_mm["size_x"] if bbox_mm else None
        h = bbox_mm["size_y"] if bbox_mm else None

        summary: dict[str, Any] = {
            "units_in_file": unit_name,
            "insunits": insunits,
            "units_output": "mm",
            "bbox_mm": bbox_mm,
            "entity_counts": type_counts,
            "entity_total": sum(type_counts.values()),
            "layer_count": len(layer_names),
            "layers": layer_names[:30],
            "block_definition_count": len(block_names),
            "blocks": block_names[:30],
            "circle_groups": len(circle_groups),
            "annotation_counts": summarize_annotation_types(annotations),
            "annotation_total": len(annotations),
            "dxf_version": getattr(doc, "dxfversion", None),
        }

        raw_extract = {
            "entity_counts": type_counts,
            "layers": layer_names,
            "blocks": block_names[:50],
            "bbox_mm": bbox_mm,
            "parser": {"name": self.parser_name, "version": self.parser_version},
        }

        pages = [
            ParsedPage(
                page_no=1,
                width=w,
                height=h,
                unit="mm",
                raw_extract=raw_extract,
            )
        ]

        return ParseResult(
            ok=True,
            source_type=self.source_type,
            parser_name=self.parser_name,
            parser_version=self.parser_version,
            units="mm",
            page_width=w,
            page_height=h,
            features=features,
            annotations=annotations,
            pages=pages,
            summary=summary,
            raw_extract=raw_extract,
        )


class DxfAdapter(DwgAdapter):
    """DXF 适配器：直接使用 ezdxf 解析（无需 ODA 转换）。"""

    source_type = "DXF"
    parser_name = "ezdxf"
    parser_version = f"ezdxf {_version_of('ezdxf')}"

    def parse(self, file_path: str) -> ParseResult:
        try:
            return self.parse_dxf_file(file_path)
        except Exception as e:
            return ParseResult(
                ok=False,
                source_type=self.source_type,
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                error=f"DXF 解析异常：{type(e).__name__}: {e}",
            )


dwg_adapter = DwgAdapter()
dxf_adapter = DxfAdapter()
