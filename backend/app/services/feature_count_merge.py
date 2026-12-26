"""加工特征计数多来源交叉汇总。

复杂零件（孔 / 槽 / 螺纹孔 / 台阶）的数量，单一来源都不可靠：
- OCCT（3D 圆柱面）只能启发式猜孔，会把倒角/沉台误判为孔；
- OCR（2D 文字标注）依赖标注是否齐全；
- AI 识图（多模态）孔多时也会数错。

因此这里**不自动得出"最终孔数"**，而是：
1. 收集三个来源各自的「候选数量 + 置信度」；
2. 若多来源结果接近 → 合并出一个置信度较高的值，供前端自动预填；
3. 若来源间差异大 → 标记 status="confirm"（待人工确认），前端高亮提醒核价员。

本模块是纯函数，不落库、不依赖 DB 会话。
"""
from __future__ import annotations

import re
from typing import Any

# 支持的四个特征计数（与 docs/复杂零件参数记录方案-2026-12-24.md 对齐）
FEATURE_KEYS = ("hole_count", "slot_count", "threaded_hole_count", "step_count")

FEATURE_LABELS = {
    "hole_count": "孔数",
    "slot_count": "槽数",
    "threaded_hole_count": "螺纹孔数",
    "step_count": "台阶数",
}

# 差异阈值：来源间相对差超过该比例视为「分歧」
_DIVERGENCE_RATIO = 0.5
# 判定"接近"需要至少几个有效来源（低于此数量，置信度打折或直接交人工）
_MIN_SOURCES_FOR_AUTO = 2


def _as_int(v: Any) -> int | None:
    """把候选数量规整成非负整数；None/无效返回 None。"""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not (0 <= x <= 100000):
        return None
    return int(round(x))


def _as_conf(v: Any) -> float:
    """置信度规整到 0~1，缺失默认 0.5。"""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0.5
    return round(max(0.0, min(1.0, x)), 3)


def _sources_close(values: list[int]) -> bool:
    """多来源数量是否「接近」（两两相对差 ≤ 阈值）。"""
    if len(values) < 2:
        return True
    lo, hi = min(values), max(values)
    if hi == 0:
        return lo == 0
    return (hi - lo) / hi <= _DIVERGENCE_RATIO


def _merge_value(sources: list[dict[str, Any]]) -> tuple[int | None, float, bool]:
    """合并多个来源 → (建议值, 合并置信度, 是否分歧)。

    - 无有效来源 → (None, 0.0, False)
    - 单来源 → 直接用该值，置信度折半（单来源可信度有限）
    - 多来源接近 → 置信度加权平均，作为自动预填值
    - 多来源差异大 → 仍给出加权均值，但返回 divergence=True（交人工）
    """
    valid = [s for s in sources if s.get("value") is not None]
    if not valid:
        return None, 0.0, False

    values = [s["value"] for s in valid]
    confs = [s["confidence"] for s in valid]

    if len(valid) == 1:
        return values[0], round(confs[0] * 0.7, 3), False

    divergence = not _sources_close(values)
    # 置信度加权平均（相似度越高的来源权重越大）
    total_w = sum(confs)
    if total_w <= 0:
        merged = round(sum(values) / len(values))
    else:
        merged = round(sum(v * c for v, c in zip(values, confs)) / total_w)
    merged_conf = round(sum(confs) / len(confs), 3)
    return merged, merged_conf, divergence


def _decide_status(
    sources: list[dict[str, Any]],
    divergence: bool,
    merged_conf: float,
) -> str:
    """判定最终状态：auto=可自动预填，confirm=待人工确认，none=无数据。"""
    valid = [s for s in sources if s.get("value") is not None]
    if not valid:
        return "none"
    if divergence:
        return "confirm"
    if len(valid) < _MIN_SOURCES_FOR_AUTO:
        return "confirm"
    if merged_conf < 0.6:
        return "confirm"
    return "auto"


def merge_feature_counts(
    occt: dict[str, Any] | None = None,
    ocr: dict[str, Any] | None = None,
    ai: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """汇总三个来源的特征计数。

    参数：
    - occt: {"hole_count": n, "hole_confidence": c, ...}  来自 3D 圆柱面（孔为主）
    - ocr:  {"hole_count": n, "threaded_hole_count": n, ...} 来自 2D 文字标注
    - ai:   {"hole_count": n, "slot_count": n, ...}  来自 AI 识图（可覆盖四项）

    返回：
    {
        "features": {
            "hole_count": {
                "label": "孔数",
                "value": 3,            # 建议值（可能为 null）
                "confidence": 0.82,     # 合并置信度
                "status": "auto",       # auto / confirm / none
                "divergence": false,
                "sources": [            # 各来源候选（按置信度降序）
                    {"source": "occt", "value": 3, "confidence": 0.7},
                    {"source": "ai",   "value": 3, "confidence": 0.9},
                ],
            },
            ...
        },
        "pending_confirm": ["螺纹孔数", ...],  # 需要人工确认的特征名
    }
    """
    occt = occt or {}
    ocr = ocr or {}
    ai = ai or {}

    features: dict[str, Any] = {}
    pending_confirm: list[str] = []

    for key in FEATURE_KEYS:
        sources: list[dict[str, Any]] = []
        # 每个来源一个候选：值取 {key}，置信度取 {key}_confidence（缺省用来源级 confidence）
        # 注意：置信度字段约定为 {key}_confidence（如 hole_count_confidence）
        conf_key = f"{key}_confidence"
        for src_name, src in (("occt", occt), ("ocr", ocr), ("ai", ai)):
            val = _as_int(src.get(key))
            conf = _as_conf(src.get(conf_key) if src.get(conf_key) is not None else src.get("confidence"))
            if val is not None:
                sources.append(
                    {"source": src_name, "value": val, "confidence": conf}
                )

        merged, merged_conf, divergence = _merge_value(sources)
        status = _decide_status(sources, divergence, merged_conf)
        # 来源按置信度降序展示
        sources.sort(key=lambda s: s["confidence"], reverse=True)

        features[key] = {
            "label": FEATURE_LABELS[key],
            "value": merged,
            "confidence": merged_conf,
            "status": status,
            "divergence": divergence,
            "sources": sources,
        }
        if status == "confirm":
            pending_confirm.append(FEATURE_LABELS[key])

    return {"features": features, "pending_confirm": pending_confirm}


def extract_occt_candidates(context: dict[str, Any] | None) -> dict[str, Any]:
    """从 preview-parse 上下文提取 OCCT（3D 圆柱面）候选。

    - suggested_3d.hole_diameters（或兼容旧字段 suggested.hole_diameters）：
      圆柱面直径列表（HOLE_CANDIDATE），孔数 = 去重后的数量；
    - 注意 OCCT 只能启发式识别孔（可能含倒角/沉台误报），置信度取中低。
    """
    ctx = context or {}
    suggested = ctx.get("suggested_3d") or ctx.get("suggested") or {}
    hole_diameters = suggested.get("hole_diameters")
    hole_count = None
    if isinstance(hole_diameters, list) and hole_diameters:
        hole_count = len(hole_diameters)
    out: dict[str, Any] = {}
    if hole_count is not None:
        out["hole_count"] = hole_count
        # OCCT 启发式猜孔，置信度中低；孔数越多越不可靠
        out["hole_count_confidence"] = round(max(0.3, 0.7 - 0.05 * hole_count), 3)
    return out


def extract_ocr_candidates(context: dict[str, Any] | None) -> dict[str, Any]:
    """从 preview-parse 上下文提取 OCR（2D 文字标注）候选。

    - annotations 里 annotation_type == "HOLE" 的数量 → 孔数候选（含通孔/盲孔/孔深标注，可能重复计数同一种孔）；
    - annotation_type == "THREAD" 或 raw_text 匹配 M 螺纹 → 螺纹孔数候选。
    OCR 依赖标注齐全度，置信度中等。
    """
    ctx = context or {}
    annotations = ctx.get("annotations") or []
    out: dict[str, Any] = {}
    if not isinstance(annotations, list):
        return out

    hole_types = {"HOLE", "HOLE_CANDIDATE"}
    threaded = 0
    hole = 0
    # 数量前缀：如 3×Φ8、3-Φ8、3处、7-M5、2×M5
    qty_prefix = re.compile(r"(?:^|[^\d])(\d{1,3})\s*[×xX*\-]\s*[ΦØφ∅M]", re.IGNORECASE)

    def _parse_qty(raw: str, default: int = 1) -> int:
        m = qty_prefix.search(raw or "")
        if m:
            n = int(m.group(1))
            return n if n >= 1 else default
        return default

    for a in annotations:
        if not isinstance(a, dict):
            continue
        atype = str(a.get("annotation_type") or "").upper()
        raw = str(a.get("raw_text") or "") + " " + str(a.get("normalized_text") or "")
        if atype in hole_types:
            hole += _parse_qty(raw)
        if "THREAD" in atype or re.search(r"M\d+", raw):
            threaded += _parse_qty(raw)
    if hole:
        out["hole_count"] = hole
        out["hole_count_confidence"] = round(max(0.3, 0.65 - 0.04 * hole), 3)
    if threaded:
        out["threaded_hole_count"] = threaded
        out["threaded_hole_count_confidence"] = round(max(0.3, 0.7 - 0.05 * threaded), 3)
    return out


def extract_ai_candidates(suggestions: dict[str, Any] | None) -> dict[str, Any]:
    """从 AI 识图结果（suggestions.feature_counts）提取 AI 候选。"""
    suggestions = suggestions or {}
    fc = suggestions.get("feature_counts") or {}
    out: dict[str, Any] = {}
    if not isinstance(fc, dict):
        return out
    for key in FEATURE_KEYS:
        item = fc.get(key)
        if not isinstance(item, dict):
            continue
        val = item.get("value")
        if val is not None:
            out[key] = val
            out[f"{key}_confidence"] = _as_conf(item.get("confidence"))
    return out


def merge_from_context(
    context: dict[str, Any] | None,
    ai_suggestions: dict[str, Any] | None,
) -> dict[str, Any]:
    """一站式入口：从 preview-parse 上下文 + AI 结果汇总特征计数。"""
    return merge_feature_counts(
        occt=extract_occt_candidates(context),
        ocr=extract_ocr_candidates(context),
        ai=extract_ai_candidates(ai_suggestions),
    )
