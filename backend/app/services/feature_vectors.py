"""Deterministic numeric features for pgvector comparable-part retrieval."""
from __future__ import annotations

import math
import re
from typing import Any

VECTOR_DIMENSIONS = 11

# ---- 离散因素的有序编码（用于向量维度；检索精排层仍用精确/相似匹配） ----
# 形态编码按「毛坯截面几何语义」归并，避免成品是否空心/带孔导致形态维分裂。
# 圆柱类（CYLINDER）：圆棒 / 圆管 / 按长度 统一为一类——毛坯都是「Φ直径 × L长度」语义，
# 几何结构一致，仅「空心/实心」不同（由重量维与精排层的孔/特征计数体现），不再区分三套枚举。
# 方件（SQUARE，板件已并入）为另一档 0.0。
SHAPE_ORDER = {
    "SQUARE": 0.0,    # 方件（板件已并入）
    "CYLINDER": 1.0,  # 圆柱类（圆棒/圆管/按长度统一为一类）
}
SHAPE_DEFAULT = 0.0

# 圆柱类形态（有「直径 × 长度」语义，而非三边尺寸）
_ROUND_SHAPES = {"CYLINDER"}

# 方件类形态（「三边尺寸」语义的方料毛坯；板件已并入方件）
_FLAT_SHAPES = {"SQUARE"}

# 不规则/未知形态（钣金折弯件、装配体、无法判断的复杂形态）
# 此类零件没有可靠的三边/直径尺寸语义，尺寸维应统一置空（历史件也是留空的），
# 否则查询目标（误填了三边尺寸）与历史件（尺寸留空）会在前 3 维错位、相似度暴跌。
_IRREGULAR_SHAPES = {"IRREGULAR", "不规则", "不规则/未知", "未知"}

# 形态词 → 唯一标识（CYLINDER / SQUARE）归一化。
# 圆棒/圆管/按长度的旧枚举（ROD/TUBE/LENGTH）与中文说法全部归到 CYLINDER；
# 业务/计价域的 blank_shape 仍保留 ROD/TUBE/LENGTH（毛坯规格字段不同），
# 进入匹配语义层时在这里统一折叠为 CYLINDER。
_SHAPE_ALIAS = {
    "圆": "CYLINDER",
    "圆棒": "CYLINDER",
    "圆钢": "CYLINDER",
    "棒": "CYLINDER",
    "棒料": "CYLINDER",
    "圆管": "CYLINDER",
    "管": "CYLINDER",
    "管材": "CYLINDER",
    "圆柱": "CYLINDER",
    "圆柱类": "CYLINDER",
    "按长度": "CYLINDER",
    "ROD": "CYLINDER",
    "TUBE": "CYLINDER",
    "LENGTH": "CYLINDER",
    "方": "SQUARE",
    "方料": "SQUARE",
    "方棒": "SQUARE",
    "板": "SQUARE",   # 板件已并入方件
    "板件": "SQUARE",  # 板件已并入方件
    "板材": "SQUARE",  # 板件已并入方件
}


def _shape_key(value: Any) -> str:
    key = str(value or "").strip().upper()
    if key in _SHAPE_ALIAS:
        return _SHAPE_ALIAS[key]
    # 英文小写/混合 → 大写；含中文时按原始（中文已在 _SHAPE_ALIAS 处理）
    return key


def is_round_shape(value: Any) -> bool:
    """是否圆柱类形态（圆棒/圆管/按长度统一为 CYLINDER，需按「直径 + 长度」编码尺寸）。"""
    return _shape_key(value) in _ROUND_SHAPES


def is_irregular_shape(value: Any) -> bool:
    """是否「不规则/未知」形态（无可靠三边/直径尺寸语义，尺寸维置空）。"""
    return _shape_key(value) in _IRREGULAR_SHAPES


def infer_effective_shape(
    dims: list[float] | None,
    shape: Any,
    weight_basis: Any = None,
    volume_mm3: float | None = None,
) -> str | None:
    """推断「向量层实际编码时采用的形态」，供向量构建与精排层共用，保证两层一致。

    形态取值统一为三类：CYLINDER（圆柱类）/ SQUARE（方件）/ IRREGULAR（不规则），
    旧枚举 ROD/TUBE/LENGTH 经 ``_shape_key`` 归一为 CYLINDER。

    规则（与 ``build_feature_vector`` 内部完全一致）：
    1. ``weight_basis`` 文本含圆柱语义（Φ直径×L长度）→ CYLINDER；
    2. ``shape`` 本身是圆柱类（CYLINDER，或旧值 ROD/TUBE/LENGTH）→ 保持；
    3. 否则若 dims 呈「两短一长」且两个短边相等/接近（圆柱 bbox 特征，
       如 [6,6,110] 直径 6 × 长 110），并辅以体积判断（排除正方形截面方棒）→ CYLINDER；
    4. 其余返回归一化后的 shape（无则 None）。

    精排层 ``_similarity`` 必须用同一结果比较形态，否则向量层已把 SQUARE 纠正为
    CYLINDER、精排层却仍按 SQUARE vs CYLINDER 判 0 分，导致「明明几何一致却匹配不到」。
    """
    semantic_round = round_part_dims(weight_basis)
    round_shape = bool(semantic_round) or is_round_shape(shape)
    # 几何防御纠正：仅当 shape 完全未知（None/空）时才用 bbox「两短一长」+ 体积辅助判圆柱。
    # 当 shape 已有明确标注（SQUARE/CYLINDER/IRREGULAR）时信任标注，不再用几何覆盖——
    # 否则会把「正方形截面方棒」（如 15×15×276，标注 SQUARE）误判成圆柱（直径 15 长 276）。
    # AI 识图阶段已由 _reconcile_geometry_with_3d 用体积校正了误判，这里无需重复粗劣的几何纠正。
    shape_key = _shape_key(shape) if shape else None
    if not round_shape and not shape_key:
        round_shape = _is_cylinder_bbox(dims, volume_mm3)
    if round_shape and not is_round_shape(shape):
        return "CYLINDER"
    return shape_key


def resolve_effective_shape(blank_shape: Any, shape: Any, weight_basis: Any) -> str | None:
    """推断历史件的有效形态（匹配语义层枚举），供历史向量同步与几何回填共用。

    优先级：
    1. ``blank_shape``（业务枚举 ROD/TUBE/SQUARE/LENGTH 或 IRREGULAR，经 _shape_key 归一；
       ROD/TUBE/LENGTH → CYLINDER）；
    2. ``shape``（历史中文「圆/方」等，经 _shape_key 归一化）；
    3. ``weight_basis`` 文本语义（圆棒/圆管/按长度 → CYLINDER）。
    均无法判断时返回 None。
    """
    if blank_shape:
        return _shape_key(blank_shape)
    if shape:
        key = _shape_key(shape)
        if key in SHAPE_ORDER:
            return key
    if round_part_dims(weight_basis):
        return "CYLINDER"
    return None

# 公差等级：none / m / precision（f 兼容 precision，c/v 兼容 m）
TOLERANCE_ORDER = {"none": 0.0, "m": 0.5, "precision": 1.0, "f": 1.0, "c": 0.5, "v": 0.5}
TOLERANCE_DEFAULT = 0.0

# 外观要求：STANDARD / NO_BURR / NO_SCRATCH
APPEARANCE_ORDER = {"STANDARD": 0.0, "NO_BURR": 0.5, "NO_SCRATCH": 1.0}
APPEARANCE_DEFAULT = 0.0


def shape_code(value: Any) -> float:
    """形态 → 有序编码 [0, 1]，未知/缺失回退默认值。"""
    key = _shape_key(value)
    if not key:
        return SHAPE_DEFAULT
    return SHAPE_ORDER.get(key, SHAPE_DEFAULT)


def tolerance_code(value: Any) -> float:
    key = str(value or "").strip().lower()
    return TOLERANCE_ORDER.get(key, TOLERANCE_DEFAULT)


def appearance_code(value: Any) -> float:
    key = str(value or "").strip().upper()
    return APPEARANCE_ORDER.get(key, APPEARANCE_DEFAULT)


def _positive_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _is_cylinder_bbox(dims: list[float] | None, volume_mm3: float | None = None) -> bool:
    """判断 dims 包围盒是否「圆柱」——bbo bbox「两短一长 + 短边接近」基础上，用体积进一步区分圆柱 vs 方棒。

    纯 bbox 规则（两短一长）会把「正方形截面的方棒」（如 15×15×276）误判成圆柱（直径 15 长 276），
    因为两者包围盒完全相同。必须用体积区分：
    - 圆柱体积 ≈ π/4·d²·L ≈ 0.785 × bbox 体积；
    - 方棒体积 = bbox 体积。
    当提供了体积时，只有体积明显接近圆柱体积才判圆柱；未提供体积时退化为纯 bbox 规则。
    """
    if not dims:
        return False
    positive = sorted(v for v in (_positive_number(v) for v in dims) if v is not None)
    if len(positive) != 3:
        return False
    a, b, c = positive  # a ≤ b ≤ c
    if a <= 0 or not ((a / b) > 0.9 and (a / c) < 0.8):
        return False
    if volume_mm3 is None or volume_mm3 <= 0:
        return True  # 无体积信息，退化为纯 bbox 规则
    cyl_v = math.pi * (a / 2.0) ** 2 * c
    box_v = a * b * c
    if cyl_v <= 0:
        return False
    # 体积接近实心圆柱（允许孔/倒角略小），且明显小于方料体积 → 圆柱
    return abs(volume_mm3 - cyl_v) <= 0.15 * cyl_v or (
        volume_mm3 <= cyl_v * 1.15 and volume_mm3 < box_v * 0.92
    )


def dimensions_from_basis(weight_basis: Any) -> list[float]:
    text = str(weight_basis or "")
    aluminum = re.search(
        r"铝型材\s*([\d.]+)\s*[×xX*]\s*([\d.]+)\s*[×xX*]\s*壁厚\s*([\d.]+)\s*mm\s*[×xX*]\s*长\s*([\d.]+)",
        text,
    )
    if aluminum:
        values = [_positive_number(v) for v in (aluminum.group(1), aluminum.group(2), aluminum.group(4))]
        return sorted(v for v in values if v is not None)[:3]

    match = re.search(
        r"((?:[ΦφØ]\s*)?\d+(?:\.\d+)?(?:\s*[×xX*]\s*(?:[Ll]?\s*)?\d+(?:\.\d+)?){1,2})\s*mm",
        text,
    )
    values = [_positive_number(x) for x in re.findall(r"\d+(?:\.\d+)?", match.group(1))] if match else []
    thickness = re.search(r"厚度\s*([\d.]+)\s*mm", text)
    if thickness:
        values.append(_positive_number(thickness.group(1)))
    return sorted(x for x in values if x is not None)[:3]


def volume_from_basis(weight_basis: Any) -> float | None:
    """Convert historical STEP material volume in cm³ to mm³."""
    match = re.search(r"展开料体积\s*([\d.]+)\s*cm(?:\^?3|³)", str(weight_basis or ""), re.IGNORECASE)
    value = _positive_number(match.group(1)) if match else None
    return value * 1000.0 if value is not None else None


def round_part_dims(weight_basis: Any) -> list[float]:
    """从历史文本解析圆棒/圆管的「直径, 长度」语义尺寸。

    识别形如 ``Φ10×L300mm``、``Φ15 × 345 mm``、``Ø20 L326mm`` 等写法，
    返回 ``[直径, 长度]``（直径在前、长度在后，保持语义，不降序）。
    无法可靠区分直径/长度时返回空列表。
    """
    text = str(weight_basis or "")
    # 方料/板件等非回转体文本不含直径语义，直接返回空，避免兜底正则误判为圆棒。
    if re.search(r"方料|板件|板材|包围盒|方棒|方形", text):
        return []
    # 优先匹配带直径标记 Φ/φ/Ø/ф 且带长度标记 L/l 的写法：Φ直径 × L长度
    match = re.search(
        r"[ΦφØф]\s*(\d+(?:\.\d+)?)\s*[×xX*]\s*[Ll]?\s*(\d+(?:\.\d+)?)\s*mm",
        text,
    )
    if match:
        dia = _positive_number(match.group(1))
        length = _positive_number(match.group(2))
        if dia is not None and length is not None:
            # Φ 前缀是直径、L 前缀是长度，语义已明确，直接按 [直径, 长度] 返回。
            # 注意：短粗圆棒（如 Φ35.8×L21）直径可能大于长度，绝不能按数值大小对调。
            return [dia, length]

    # 兜底：仅当文本含「圆棒/圆管/按长度」等回转体语境时，才按「数字 × 数字 mm」推断直径/长度；
    # 否则（如纯方料三边、无明确语义）返回空，避免误判。
    if not re.search(r"圆棒|圆管|按长度|轴|辊|棒", text):
        return []
    m2 = re.search(r"(\d+(?:\.\d+)?)\s*[×xX*]\s*(\d+(?:\.\d+)?)\s*mm", text)
    if m2:
        a = _positive_number(m2.group(1))
        b = _positive_number(m2.group(2))
        if a is not None and b is not None:
            dia, length = (a, b) if a <= b else (b, a)
            return [dia, length]
    return []


def _round_shape_dims(dims: list[float] | None, weight_basis: Any) -> list[float]:
    """圆棒/圆管类的语义尺寸：优先取文本解析的「直径, 长度」，否则从 dims 推断。

    无文本时从三边 bbox 推断：圆柱/圆管的 bbox 三边是「直径, 直径, 长度」
    （两个相等或相近的是直径，剩下的是长度），据此判断，而非简单取最小/最大。
    """
    semantic = round_part_dims(weight_basis)
    if semantic:
        return semantic
    vals = sorted(
        (v for v in (_positive_number(v) for v in (dims or [])) if v is not None)
    )
    if len(vals) >= 3:
        a, b, c = vals
        # 三个值里有两个相近（相对差 < 10%）→ 那是直径，剩下的是长度
        if b > 0 and (a / b) > 0.9:
            return [a, c]  # a≈b 是直径，c 是长度
        if c > 0 and (b / c) > 0.9:
            return [c, a]  # b≈c 是直径，a 是长度
        return [a, c]  # 三边都不等（非标准圆棒），退化为最小=直径、最大=长度
    if len(vals) == 2:
        return [vals[0], vals[1]]
    return []


def _log_scale(value: float | None, cap: float) -> float:
    if value is None or value <= 0:
        return 0.0
    return max(0.0, min(1.0, math.log1p(value) / math.log1p(cap)))


def build_feature_vector(
    *,
    dims: list[float] | None = None,
    weight_kg: float | None = None,
    volume_mm3: float | None = None,
    quantity: float | None = None,
    surface_area_mm2: float | None = None,
    shape: Any = None,
    tolerance_grade: Any = None,
    appearance: Any = None,
    thread: bool | None = None,
    weight_basis: Any = None,
) -> list[float]:
    """构建 11 维归一化特征向量。

    尺寸维（前 3 维）按形态编码：
    - 圆柱类（CYLINDER，圆棒/圆管/按长度）：``[直径, 长度, 0]``（直径与长度语义不同，分开编码）
    - 方件/板件（SQUARE）：三边降序（长/宽/高语义无关，降序可保证形状不变性）

    圆柱类判定优先级：① ``weight_basis`` 文本含 ``Φ直径×L长度`` 语义标记
    ② ``shape`` 属于 CYLINDER（旧值 ROD/TUBE/LENGTH 经别名归一）。任一命中即按圆柱类编码。
    """
    semantic_round = round_part_dims(weight_basis)
    round_shape = bool(semantic_round) or is_round_shape(shape)

    # 形态缺失或误判时的防御推断：dims 呈现「两短一长」且两个短边相等/接近（圆柱 bbox 特征），
    # 判为圆柱类（CYLINDER）。必须先用「原始 dims」判断——若 AI/规则把圆柱件误判成 IRREGULAR 或
    # SQUARE，但其 bbox 明显是圆柱（如 [55,55,342]），应先纠正为 CYLINDER，再决定是否置空尺寸，
    # 否则「不规则置空尺寸」会抢在防御推断之前把 dims 清空，导致推断失效、尺寸维错位。
    irregular_shape = is_irregular_shape(shape)
    # 几何防御纠正：仅当 shape 完全未知（None/空）时才用 bbox「两短一长」+ 体积辅助判圆柱。
    # shape 已有明确标注（SQUARE/CYLINDER/IRREGULAR）时信任标注，避免把「正方形截面方棒」
    # （如 15×15×276，标注 SQUARE）误判成圆柱。AI 识图阶段已由 _reconcile_geometry_with_3d
    # 用体积校正，这里无需重复粗劣的几何纠正。
    if not round_shape and not _shape_key(shape):
        round_shape = _is_cylinder_bbox(dims, volume_mm3)

    # 不规则/未知形态：无可靠尺寸语义，尺寸维（前 3 维）统一置空，
    # 与历史件（不规则件尺寸留空）保持一致，避免误填的三边尺寸污染向量距离。
    # 注意：若上面已判定为圆柱（圆棒/圆管），则不是不规则，不置空尺寸。
    if irregular_shape:
        dims = []

    # 形态维编码：若文本已识别为圆柱语义但 shape 字段缺失/误判，归一化为 CYLINDER，
    # 避免历史件（blank_shape 为空）与查询目标（shape=CYLINDER）在第 8 维错位。
    effective_shape = infer_effective_shape(dims, shape, weight_basis)

    if round_shape:
        semantic = semantic_round or _round_shape_dims(dims, weight_basis)
        # 前两维：直径、长度（各自 log 归一）；第三维补 0
        size_vec = [
            _log_scale(semantic[0], 1000.0) if len(semantic) > 0 else 0.0,
            _log_scale(semantic[1], 1000.0) if len(semantic) > 1 else 0.0,
            0.0,
        ]
        # 圆棒/圆管/按长度：体积、表面积与「直径×长度」强冗余，历史侧与目标侧统一置空，
        # 避免一侧有值、一侧为 0 导致向量第 4/6 维错位拉爆距离。
        volume_mm3 = None
        surface_area_mm2 = None
    else:
        # 方形件（SQUARE，三边尺寸语义）：历史件回填时 volume_mm3 全部为空（仅回填了
        # 尺寸/重量/表面积），而查询目标带 STEP 时能算出体积。若目标侧填体积、历史侧为 0，
        # 向量第 5 维（体积）会错位，把相似度拉到 90% 阈值以下 → 「明明有零件却匹配不到」。
        # 因此方形件与历史件保持一致：体积维统一置空（规模区分度由表面积维承担，表面积
        # 历史件有值、目标侧也有值，不会错位，故保留）。
        # 不规则/未知形态（IRREGULAR）历史侧体积有值（展开料体积），保留体积维，不在此处置空。
        if not irregular_shape:
            volume_mm3 = None
        ordered = sorted(
            (v for v in (_positive_number(v) for v in (dims or [])) if v is not None),
            reverse=True,
        )[:3]
        ordered += [None] * (3 - len(ordered))
        size_vec = [
            _log_scale(ordered[0], 1000.0),
            _log_scale(ordered[1], 1000.0),
            _log_scale(ordered[2], 1000.0),
        ]

    return [
        *size_vec,
        _log_scale(_positive_number(weight_kg), 100.0),
        _log_scale(_positive_number(volume_mm3), 1_000_000_000.0),
        # 批量（采购数量）不参与相似度：同款零件买 1 件还是 N 件，几何/形态特征完全一致，
        # 数量对价格的影响属于「数量折扣」，应在定价阶段单独处理，而非污染相似件召回的向量距离。
        # 该维恒置 0，保留维度占位以兼容已存的 11 维向量索引。
        0.0,
        _log_scale(_positive_number(surface_area_mm2), 10_000_000.0),
        # 以下 4 维（形态/公差/外观/螺纹）是「工艺/语义」软特征，不放入几何相似度向量：
        # ① 形态已通过前 3 维的尺寸编码方式（圆棒 [直径,长度,0] vs 方件三边降序）隐式体现；
        # ② 公差/外观/螺纹是「加工要求」，若以 0/0.5/1 硬档位进向量，会使「精度 vs 无公差」
        #    这种软差异在向量里贡献 1.0 距离（与直径差 10 倍等效），几何完全一致的零件因
        #    公差/外观标注不同就被拉到 √2 距离、相似度暴跌。这些差异应由精排层 _similarity
        #    用软加权（权重 0.18/0.14/0.04 + 部分分）处理，而非污染向量召回。
        # 该 4 维恒置 0，保留维度占位以兼容已存的 11 维向量索引与 pgvector 列宽。
        0.0,
        0.0,
        0.0,
        0.0,
    ]


def feature_payload(
    *,
    dims: list[float] | None,
    weight_kg: float | None,
    volume_mm3: float | None,
    quantity: float | None,
    surface_area_mm2: float | None,
    material_code: str | None,
    surface_treatment: str | None,
    category: str,
    shape: Any = None,
    tolerance_grade: Any = None,
    appearance: Any = None,
    thread: bool | None = None,
    laser_mark: bool | None = None,
    processes: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": 2,
        "category": category,
        "material_code": material_code,
        "surface_treatment": surface_treatment,
        "dims_mm": dims or [],
        "weight_kg": weight_kg,
        "volume_mm3": volume_mm3,
        "quantity": quantity,
        "surface_area_mm2": surface_area_mm2,
        "shape": shape,
        "tolerance_grade": tolerance_grade,
        "appearance": appearance,
        "thread": bool(thread),
        "laser_mark": bool(laser_mark),
        "processes": processes or [],
    }
