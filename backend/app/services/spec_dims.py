"""材料规格档位的多维度规格定义与匹配工具。

不同毛坯形态的规格维度（与前端 src/utils/materialSpec.js 保持一致）：
- SQUARE 方件：长 × 宽 × 高（板件已并入方件，厚→高）
- ROD 圆件：高、直径
- TUBE 圆管：高、外直径、内直径
- LENGTH 按长度：直径（另按计费长度 mm × 元/mm 计费）

档位规格范围 spec_dims 结构：{"length": [0, 100000], "width": [3, 5], "height": [0, 100000]}
区间按 [下限, 上限) 匹配；0 ~ OPEN_MAX 视为「不限」。
"""
from __future__ import annotations

from typing import Any

OPEN_MAX = 100000.0

# 形态 -> 维度列表 (key, 中文标签)，顺序即展示顺序
SHAPE_DIMS: dict[str, list[tuple[str, str]]] = {
    "SQUARE": [("length", "长"), ("width", "宽"), ("height", "高")],
    "ROD": [("height", "高"), ("diameter", "直径")],
    "TUBE": [("height", "高"), ("outer_diameter", "外直径"), ("inner_diameter", "内直径")],
    "LENGTH": [("diameter", "直径")],
}

SHAPE_NAMES: dict[str, str] = {
    "SQUARE": "方件",
    "ROD": "圆件",
    "TUBE": "圆管",
    "LENGTH": "按长度",
}

# 形态内多维度之间的分隔符（方件用 ×，圆件 / 圆管用逗号）
SHAPE_SEP: dict[str, str] = {
    "SQUARE": " × ",
    "ROD": "，",
    "TUBE": "，",
    "LENGTH": "，",
}

# 兼容旧字段 spec_min / spec_max 的主维度
PRIMARY_DIM: dict[str, str] = {
    "SQUARE": "height",
    "ROD": "diameter",
    "TUBE": "outer_diameter",
    "LENGTH": "diameter",
}

ALL_DIMS = tuple(dict.fromkeys(k for dims in SHAPE_DIMS.values() for k, _ in dims))


def normalize_shape(shape: Any) -> str:
    return str(shape or "").strip().upper()


def is_open_range(lo: float, hi: float) -> bool:
    return float(lo) <= 0 and float(hi) >= OPEN_MAX


def legacy_spec_dims(shape: str, spec_min: float, spec_max: float) -> dict[str, list[float]]:
    """旧数据（单一 spec_min/spec_max）转换为多维度范围。

    - 圆件：直径 = 旧范围，高不限
    - 方件：旧「边长」映射为 宽/高，长不限
    - 圆管：外直径 = 旧范围，高/内直径不限
    - 按长度：直径 = 旧范围
    """
    sh = normalize_shape(shape) or "SQUARE"
    lo, hi = float(spec_min), float(spec_max)
    out: dict[str, list[float]] = {}
    for key, _ in SHAPE_DIMS.get(sh, [("spec", "规格")]):
        if sh == "SQUARE" and key in ("width", "height"):
            out[key] = [lo, hi]
        elif sh in ("ROD", "TUBE") and key in ("diameter", "outer_diameter"):
            out[key] = [lo, hi]
        elif sh == "LENGTH" and key == "diameter":
            out[key] = [lo, hi]
        else:
            out[key] = [0.0, OPEN_MAX]
    return out


def normalize_spec_dims(shape: str, raw: Any) -> dict[str, list[float]]:
    """校验并规范化 spec_dims，非法时抛 ValueError（中文提示）。"""
    sh = normalize_shape(shape)
    if sh not in SHAPE_DIMS:
        raise ValueError(f"形态不合法（{' / '.join(f'{k} {v}' for k, v in SHAPE_NAMES.items())}）")
    if not isinstance(raw, dict):
        raise ValueError("规格范围必须为各维度 {下限, 上限} 的字典")
    dims_defs = SHAPE_DIMS[sh]
    allowed = {k for k, _ in dims_defs}
    unknown = set(raw.keys()) - allowed
    if unknown:
        raise ValueError(f"{SHAPE_NAMES[sh]}不支持的规格维度：{'、'.join(sorted(unknown))}")
    out: dict[str, list[float]] = {}
    for key, label in dims_defs:
        val = raw.get(key)
        if not isinstance(val, (list, tuple)) or len(val) != 2:
            raise ValueError(f"请填写「{label}」的规格值")
        try:
            lo, hi = float(val[0]), float(val[1])
        except Exception:
            raise ValueError(f"「{label}」规格下限/上限必须为数字")
        if lo < 0 or hi < 0:
            raise ValueError(f"「{label}」规格下限/上限不能为负数")
        if hi < lo:
            raise ValueError(f"「{label}」规格上限不能小于下限")
        if hi <= 0:
            raise ValueError(f"「{label}」规格上限必须大于 0")
        if hi > OPEN_MAX or lo > OPEN_MAX:
            raise ValueError(f"「{label}」规格不能超过 {OPEN_MAX:g} mm（不限请填 0~{OPEN_MAX:g}）")
        out[key] = [lo, hi]
    return out


def get_tier_dims(tier: Any) -> dict[str, list[float]]:
    """读取档位的多维度规格，缺失时按旧字段推导。"""
    shape = normalize_shape(getattr(tier, "shape", None))
    raw = getattr(tier, "spec_dims", None)
    if isinstance(raw, dict) and raw:
        try:
            return normalize_spec_dims(shape, raw)
        except ValueError:
            pass
    return legacy_spec_dims(shape, float(tier.spec_min), float(tier.spec_max))


def dims_label(shape: str, dims: dict[str, list[float]]) -> str:
    """规格范围文案：如「长 100~200 × 宽 50~100 × 高 10~20mm」。"""
    sh = normalize_shape(shape)
    defs = SHAPE_DIMS.get(sh, [])
    if not defs:
        return ""
    sep = SHAPE_SEP.get(sh, "，")
    parts: list[str] = []
    for key, label in defs:
        rng = dims.get(key)
        if not rng:
            continue
        lo, hi = float(rng[0]), float(rng[1])
        if is_open_range(lo, hi):
            parts.append(f"{label} 不限")
        elif lo == hi:
            parts.append(f"{label} {lo:g}mm")
        else:
            parts.append(f"{label} {lo:g}~{hi:g}mm")
    if not parts:
        return ""
    return sep.join(parts)


def tier_label(shape: str, dims: dict[str, list[float]]) -> str:
    sh = normalize_shape(shape)
    return f"{SHAPE_NAMES.get(sh, sh)} {dims_label(sh, dims)}".strip()


def actual_dims_label(shape: str, values: dict[str, float] | None) -> str:
    """零件毛坯实际规格文案：如「方件 长 100 × 宽 20 × 高 10mm」。"""
    sh = normalize_shape(shape)
    defs = SHAPE_DIMS.get(sh, [])
    if not defs or not values:
        return SHAPE_NAMES.get(sh, sh)
    sep = SHAPE_SEP.get(sh, "，")
    parts: list[str] = []
    for key, label in defs:
        v = values.get(key)
        if v is None:
            parts.append(f"{label} 未填")
        else:
            parts.append(f"{label} {float(v):g}mm")
    return f"{SHAPE_NAMES.get(sh, sh)} " + sep.join(parts)


def primary_range(shape: str, dims: dict[str, list[float]]) -> tuple[float, float]:
    """取主维度范围（写入兼容字段 spec_min / spec_max）。"""
    sh = normalize_shape(shape)
    key = PRIMARY_DIM.get(sh)
    rng = dims.get(key) if key else None
    if not rng:
        first = next(iter(dims.values()), None)
        rng = first if first else [0.0, OPEN_MAX]
    return float(rng[0]), float(rng[1])


def _dim_overlap(a_lo: float, a_hi: float, b_lo: float, b_hi: float) -> bool:
    if a_lo == a_hi:
        return b_lo <= a_lo <= b_hi
    if b_lo == b_hi:
        return a_lo <= b_lo <= a_hi
    return a_lo < b_hi and b_lo < a_hi


def dims_overlap(a: dict[str, list[float]], b: dict[str, list[float]]) -> bool:
    """两个规格范围是否重叠（所有维度均重叠才算重叠）。"""
    for key in set(a.keys()) & set(b.keys()):
        a_lo, a_hi = float(a[key][0]), float(a[key][1])
        b_lo, b_hi = float(b[key][0]), float(b[key][1])
        if not _dim_overlap(a_lo, a_hi, b_lo, b_hi):
            return False
    return True


def tier_matches(
    shape: str, tier_dims: dict[str, list[float]], part_dims: dict[str, float], strict_upper: bool
) -> bool:
    """零件实际规格是否命中档位范围：维度为「不限」时跳过，缺失的受限维度视为不命中。"""
    sh = normalize_shape(shape)
    defs = SHAPE_DIMS.get(sh, [])
    for key, _ in defs:
        rng = tier_dims.get(key)
        if not rng:
            continue
        lo, hi = float(rng[0]), float(rng[1])
        if is_open_range(lo, hi):
            continue
        v = part_dims.get(key)
        if v is None or v <= 0:
            return False
        if v < lo:
            return False
        if strict_upper:
            if not v < hi:
                return False
        else:
            if not v <= hi:
                return False
    # 至少命中一个受限维度，避免「全开放」档位无意义匹配
    return any(
        (rng and not is_open_range(rng[0], rng[1])) for rng in tier_dims.values()
    )
