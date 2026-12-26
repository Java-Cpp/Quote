"""图纸文字 / 标注规则抽取（PDF 文字层、OCR 结果、DWG 文本实体共用）。

只做规则匹配与标准化，输出原文 + 标准化值 + 置信度，供人工复核。
"""
from __future__ import annotations

import re
from typing import Any

from app.parsers.base import ParsedAnnotation

# --- 材料牌号（常见钢/铝/铜牌号）---
_MATERIAL_LABEL_RE = re.compile(
    r"(?:材料|材质|Material)\s*[:：]?\s*([A-Za-z0-9#\-]{2,20})", re.IGNORECASE
)
_MATERIAL_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:"
    r"Q235[A-E]?|Q345[A-E]?|Q390[A-E]?|"
    r"45#|20#|35#|40Cr|20CrMnTi|65Mn|Cr12MoV|H13|SKD11|"
    r"45号钢|45钢|20号钢|20钢|35号钢|35钢|"
    r"SUS\s?304|SUS\s?316L?|304\s*不锈钢|316L?\s*不锈钢|201\s*不锈钢|"
    r"6061(?:-T6)?|5052|7075|HT200|QT\d{3}-\d{2,3}|"
    r"镀铬棒|加硬镀铬棒|光轴|镀锌板|SECC|电镀锌|PC\s*(?:透明)?板?|聚碳酸酯|"
    r"铝合金|铝棒|铝排|铝管|铝块|铝料|铝材|铝件|铝型材|铝板|碳素结构钢|碳素钢|碳钢|不锈钢"
    r")(?![A-Za-z0-9])"
)

_ROUGHNESS_RE = re.compile(r"Ra\s*=?\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_THREAD_RE = re.compile(r"(?<![A-Za-z0-9])M(\d+(?:\.\d+)?)(?:[×xX*](\d+(?:\.\d+)?))?(?![A-Za-z0-9])")
_DIAMETER_RE = re.compile(r"[ØΦφ∅⌀]\s*(\d+(?:\.\d+)?)")
_RADIUS_RE = re.compile(r"(?<![A-Za-z0-9])R\s*(\d+(?:\.\d+)?)")
_TOL_PM_RE = re.compile(r"[±]\s*(\d+(?:\.\d+)?)")
_TOL_ASYM_RE = re.compile(r"\+\s*(\d+(?:\.\d+)?)\s*[/,]\s*[-−]\s*(\d+(?:\.\d+)?)")
# 配合公差代号 H7/g6、公差 H7
_FIT_TOL_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z]{1,2}\d{1,2}\s*/\s*[a-z]{1,2}\d{1,2})(?![A-Za-z0-9])")
_FIT_LABEL_RE = re.compile(r"(?:公差|配合|精度)\s*[:：]?\s*([A-Za-z]{1,2}\d{1,2}(?:\s*/\s*[A-Za-z]{1,2}\d{1,2})?)")
_NUM_TOL_RE = re.compile(r"(\d+(?:\.\d+)?)\s*±\s*\d+(?:\.\d+)?")
_PURE_NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:mm)?\s*$", re.IGNORECASE)

# --- 热处理（调质 / 淬火 / 回火 / 渗碳 / 氮化 + 硬度）---
_HEAT_TREAT_RE = re.compile(
    r"(?:调质|淬火|回火|正火|退火|渗碳|渗氮|硬氮化|氮化|高频淬火|固溶处理|时效处理)"
    r"(?:\s*(?:处理))?"
    r"(?:\s*[（(]?\s*(?:HRC|HRB|HV|HB)?\s*(\d{2,3}(?:\s*[-~～至]\s*\d{2,3})?)\s*(?:HRC|HRB|HV|HB)?\s*[）)]?)?",
    re.IGNORECASE,
)
# --- 表面处理（阳极氧化 / 发黑 / 镀锌 / 喷塑 / 喷砂 / 钝化 ...）---
_SURFACE_TREAT_RE = re.compile(
    r"(?:硬质阳极氧化|普通阳极氧化|阳极氧化|发黑|发蓝|镀锌|镀镍|镀硬铬|镀铬|镀锡|"
    r"喷塑|喷粉|粉末喷涂|静电喷涂|喷砂|钝化|电泳|热浸锌|达克罗)"
)
_SURF_THICK_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:μm|um|µM|UM|微米)")
# --- 形位公差（平面度 / 同轴度 / 垂直度 / 平行度 ...）---
_GDT_RE = re.compile(
    r"(?:平面度|同轴度|垂直度|平行度|圆度|圆柱度|对称度|位置度|圆跳动|全跳动|直线度|倾斜度|轮廓度)"
    r"(?:\s*[:：]?\s*(\d+(?:\.\d+)?))?"
)
# --- 技术要求（去毛刺 / 倒角 / 未注公差 / 未注圆角 ...）---
_TECH_REQ_RE = re.compile(
    r"(?:去除?毛刺|去毛刺|去锐边|锐边倒钝|未注公差|未注圆角|未注倒角|未注尺寸公差|未注形位公差|"
    r"倒角\s*[C]?\d+(?:\.\d+)?|倒角)"
)
# --- 孔加工（通孔 / 盲孔 / 孔深）---
_HOLE_KIND_RE = re.compile(r"(?:通孔|盲孔|螺纹通孔|螺纹盲孔|螺钉孔|螺纹孔)")
_HOLE_DEPTH_RE = re.compile(r"(?:孔深|深度|深)\s*[:：]?\s*(\d+(?:\.\d+)?)")


def extract_annotations(
    text: str,
    *,
    bbox: dict[str, Any] | None = None,
    source_ref: str | None = None,
    confidence: float = 0.95,
) -> list[ParsedAnnotation]:
    """从一段文字中抽取标注，返回 0..N 条 ParsedAnnotation。"""
    raw = (text or "").strip()
    if not raw:
        return []

    out: list[ParsedAnnotation] = []
    seen: set[tuple[str, str]] = set()

    def add(
        atype: str,
        norm_text: str | None,
        norm_value: float | None,
        unit: str | None,
        conf: float | None = None,
    ) -> None:
        key = (atype, norm_text if norm_text is not None else raw)
        if key in seen:
            return
        seen.add(key)
        out.append(
            ParsedAnnotation(
                annotation_type=atype,
                raw_text=raw,
                normalized_value=norm_value,
                normalized_text=norm_text,
                unit=unit,
                source_bbox=bbox,
                source_ref=source_ref,
                confidence=conf if conf is not None else confidence,
            )
        )

    # 材料
    for m in _MATERIAL_LABEL_RE.finditer(raw):
        add("MATERIAL", m.group(1).strip(), None, None, confidence)
    for m in _MATERIAL_RE.finditer(raw):
        code = re.sub(r"\s+", "", m.group(0))
        add("MATERIAL", code, None, None, confidence)

    # 粗糙度 Ra
    for m in _ROUGHNESS_RE.finditer(raw):
        add("ROUGHNESS", f"Ra {m.group(1)}", float(m.group(1)), "μm", confidence)

    # 螺纹 M8 / M8×1.25
    for m in _THREAD_RE.finditer(raw):
        add("THREAD", m.group(0), float(m.group(1)), "mm", confidence)

    # 直径 / 半径
    dim_found = False
    for m in _DIAMETER_RE.finditer(raw):
        add("DIMENSION", f"Ø{m.group(1)}", float(m.group(1)), "mm", confidence)
        dim_found = True
    for m in _RADIUS_RE.finditer(raw):
        add("DIMENSION", m.group(0), float(m.group(1)), "mm", confidence)
        dim_found = True
    if not dim_found:
        for m in _NUM_TOL_RE.finditer(raw):
            add("DIMENSION", m.group(1), float(m.group(1)), "mm", confidence)
            dim_found = True

    # 公差 ±0.05 / +0.02/-0.01
    for m in _TOL_PM_RE.finditer(raw):
        add("TOLERANCE", f"±{m.group(1)}", float(m.group(1)), "mm", confidence)
    for m in _TOL_ASYM_RE.finditer(raw):
        add("TOLERANCE", f"+{m.group(1)}/-{m.group(2)}", None, "mm", confidence)
    # 配合公差代号 H7/g6 等
    for m in _FIT_TOL_RE.finditer(raw):
        add("TOLERANCE", re.sub(r"\s+", "", m.group(1)), None, None, confidence)
    for m in _FIT_LABEL_RE.finditer(raw):
        add("TOLERANCE", re.sub(r"\s+", "", m.group(1)), None, None, confidence)

    # 热处理（调质 / 淬火 + 硬度）
    for m in _HEAT_TREAT_RE.finditer(raw):
        norm = re.sub(r"\s+", " ", m.group(0).strip())
        if norm:
            add("HEAT_TREATMENT", norm, None, None, confidence)

    # 表面处理（阳极氧化 / 发黑 / 镀锌 ...）
    thick_m = _SURF_THICK_RE.search(raw)
    thick_val = float(thick_m.group(1)) if thick_m else None
    for m in _SURFACE_TREAT_RE.finditer(raw):
        norm = m.group(0)
        if thick_val is not None:
            norm = f"{norm} {thick_val:g}μm"
        add("SURFACE_TREATMENT", norm, thick_val, "μm" if thick_val is not None else None, confidence)

    # 形位公差（平面度 / 同轴度 ...）
    for m in _GDT_RE.finditer(raw):
        val = float(m.group(1)) if m.group(1) else None
        norm = re.sub(r"\s+", " ", m.group(0).strip())
        add("GEOMETRIC_TOLERANCE", norm, val, "mm" if val is not None else None, confidence)

    # 技术要求（去毛刺 / 倒角 / 未注公差 ...）
    for m in _TECH_REQ_RE.finditer(raw):
        norm = re.sub(r"\s+", " ", m.group(0).strip())
        add("TECHNICAL_REQUIREMENT", norm, None, None, confidence)

    # 孔加工（通孔 / 盲孔 / 孔深）
    for m in _HOLE_KIND_RE.finditer(raw):
        add("HOLE", m.group(0), None, None, confidence)
    for m in _HOLE_DEPTH_RE.finditer(raw):
        add("HOLE", f"深 {m.group(1)}", float(m.group(1)), "mm", confidence)

    # 纯数字文本 → 尺寸候选（置信度略低）
    if not dim_found:
        m = _PURE_NUM_RE.match(raw)
        if m:
            add("DIMENSION", m.group(1), float(m.group(1)), "mm", confidence * 0.85)

    # 未命中任何规则 → 普通文本
    if not out:
        add("TEXT", None, None, None, confidence * 0.85)

    return out


def summarize_annotation_types(annotations: list[ParsedAnnotation]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for a in annotations:
        counts[a.annotation_type] = counts.get(a.annotation_type, 0) + 1
    return counts
