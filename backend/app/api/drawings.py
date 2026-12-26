"""图纸上传与版本管理路由。"""
import hashlib
import re
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_user, require_roles
from app.core.config import settings
from app.db.session import get_db
from app.models.drawing import DrawingAnnotation, DrawingFeature
from app.models.part import Drawing, Part
from app.models.user import User
from app.parsers import ADAPTERS, step_adapter
from app.schemas.schemas import (
    DrawingOut,
    ParsedAnnotationOut,
    ParsedFeatureOut,
    ParseResultOut,
    PreviewParseOut,
)
from app.services.audit import audit
from app.services.drawing_parser import parse_drawing, parse_drawing_task

router = APIRouter(prefix="/drawings", tags=["drawings"])

ALLOWED_EXT = {".dwg", ".dxf", ".step", ".stp", ".pdf"}
PREVIEW_EXT = {".step", ".stp", ".pdf", ".dwg", ".dxf"}
MAX_SIZE = 100 * 1024 * 1024  # 100MB


def _ext_to_source(ext: str) -> str:
    ext = ext.lower()
    if ext == ".dwg":
        return "DWG"
    if ext == ".dxf":
        return "DXF"
    if ext in {".step", ".stp"}:
        return "STEP"
    return "PDF"


def _match_material_code(raw: str | None) -> str | None:
    """把图纸标注里的材料名称/牌号归一化为材料库 code。"""
    if not raw:
        return None
    s = raw.upper().replace(" ", "").replace("\u3000", "")
    # 明确牌号优先
    if "6061" in s:
        return "6061-T6"
    if "7075" in s:
        return "7075-T6"
    if "5052" in s:
        return "5052"
    if "Q235" in s:
        return "Q235"
    if "45#" in s or "45号钢" in s or "45钢" in s or s == "45":
        return "45#"
    if "40CR" in s:
        return "40Cr"
    if "316" in s:
        return "316L"
    if "304" in s:
        return "304"
    if "H62" in s or "黄铜" in s:
        return "H62"
    if "T2" in s or "紫铜" in s:
        return "T2"
    if "POM" in s or "赛钢" in s:
        return "POM"
    if "ABS" in s:
        return "ABS"
    if "SPCC" in s or "SPHC" in s:
        return "Q235"  # 冷轧钢板/热轧钢板（SPCC/SPHC），钣金件常用，本质 Q235 碳钢
    if "PC" in s or "聚碳酸酯" in s:
        return "PC"
    if "镀锌板" in s or "SECC" in s or "电镀锌" in s:
        return "镀锌板"
    if "201" in s:
        return "201"
    # 碳钢牌号/泛称兜底（钣金件常用「A3板/冷板/冷轧板/热轧板/方通/方管」等）
    if "A3" in s or "冷板" in s or "冷轧板" in s or "冷轧钢" in s or "热轧板" in s or "热轧钢" in s:
        return "Q235"
    if "方通" in s or "方管" in s or "矩形管" in s or "碳钢" in s or "碳素" in s:
        return "Q235"
    # 泛称兜底（图纸只写「铝棒 / 镀铬棒 / 不锈钢 / 碳钢」等）
    if "镀铬棒" in s or "铬棒" in s or "光轴" in s or "加硬镀铬棒" in s:
        return "镀铬棒"
    if "铝" in s:
        return "6061-T6"
    if "不锈钢" in s:
        return "304"
    if "碳钢" in s or "碳素" in s:
        return "Q235"
    return None


def _detect_blank_shape(raw_texts: list[str], material_code: str | None) -> str | None:
    """从图纸标注文本推断匹配语义形态（SQUARE / CYLINDER / IRREGULAR）。

    圆柱类（CYLINDER）已合并圆棒/圆管/按长度（毛坯都是「Φ直径 × 长度」语义）。
    优先级：装配体/组合件关键词（→IRREGULAR）> 文本显式形态关键词 > 材料品类推断。
    返回 None 表示无法判断（前端保持空，由用户手选）。
    """
    joined = " ".join(t for t in raw_texts if t)

    # 装配体/钣金组合件：机架/方通拼装/焊接组件等，无单一毛坯形态 → 不规则/未知
    # 须在「板材/钣金 → SQUARE」之前判断，否则「方通+冷板+A3板」这类装配体文字会被误判成方形
    if any(k in joined for k in ("装配", "组件", "组合", "焊接", "机架", "机箱", "方通", "拼装", "铆接")):
        return "IRREGULAR"

    # 显式形态关键词 → 圆柱类（不再区分圆棒/圆管/按长度）
    if any(k in joined for k in ("圆管", "管材", "空心管", "无缝管")):
        return "CYLINDER"
    if any(k in joined for k in ("圆棒", "光轴", "棒料", "圆钢", "镀铬棒", "铬棒")):
        return "CYLINDER"
    if any(k in joined for k in ("铝型材", "型材")):
        return "CYLINDER"
    if any(k in joined for k in ("方料", "方棒", "方钢", "方块", "方件")):
        return "SQUARE"
    if any(k in joined for k in ("板材", "板件", "薄板", "钣金", "镀锌板")):
        return "SQUARE"  # 板件已并入方件

    # 材料品类推断兜底
    if material_code == "镀铬棒":
        return "CYLINDER"

    return None


_TOL_GRADE_TEXT_RE = re.compile(
    r"(?:GB\s*/?\s*T\s*1804[^\n]{0,16}?|未注(?:尺寸)?公差[^\n]{0,16}?)([fmcv])(?![A-Za-z])",
    re.IGNORECASE,
)


def _grade_from_text(text: str | None) -> str | None:
    """从「未注公差按 GB/T1804-m」等文字中提取公差等级（统一归并为 m / precision 两档）。"""
    if not text:
        return None
    m = _TOL_GRADE_TEXT_RE.search(text)
    if m:
        code = m.group(1).lower()
        return "precision" if code == "f" else "m"
    if "精密级" in text or "精密公差" in text:
        return "precision"
    if "中等级" in text or "中等公差" in text:
        return "m"
    return None


def _grade_from_tolerance(v: float | None) -> str | None:
    """按尺寸公差数值归并两档：≤±0.05 → 精密级，其余 → 中等级。"""
    if v is None:
        return None
    if v <= 0.05:
        return "precision"
    return "m"


def _detect_surface(texts: list[str]) -> dict[str, str | None]:
    joined = " ".join(t for t in texts if t)
    code = None
    if "硬质阳极" in joined or "硬氧" in joined:
        code = "HARD_ANODIZE"
    elif "阳极" in joined or "氧化处理" in joined:
        code = "SANDBLAST_ANODIZE"
    elif "发黑" in joined or "发蓝" in joined:
        code = "BLACK_OXIDE"
    elif "镀铬" in joined or "硬铬" in joined:
        code = "CHROME_PLATE"
    elif "镀镍" in joined or "化学镍" in joined:
        code = "NICKEL_PLATE"
    elif "镀锌" in joined:
        code = "ZINC_PLATE"
    elif "喷塑" in joined or "喷粉" in joined or "粉末喷涂" in joined:
        code = "POWDER_COAT"
    elif "烤漆" in joined or "皱纹漆" in joined or "烤白" in joined or "喷烤" in joined:
        code = "PAINT_BAKE"
    elif "喷漆" in joined or "喷油" in joined:
        code = "PAINT_SPRAY"
    elif "拉丝" in joined:
        code = "BRUSHED"
    elif "喷砂" in joined or "喷丸" in joined:
        code = "BEAD_BLAST"
    color = None
    gloss = None
    if code:
        if code == "POWDER_COAT":
            if "哑光黑" in joined or ("黑" in joined and "银" not in joined):
                color = "哑光黑"
            elif "灰" in joined:
                color = "灰白"
        elif code == "ZINC_PLATE":
            if "彩锌" in joined:
                color = "彩锌"
            elif "蓝白锌" in joined:
                color = "蓝白锌"
        elif code == "NICKEL_PLATE":
            pass
        elif code == "CHROME_PLATE":
            pass
        else:
            if "黑色" in joined or "喷黑" in joined:
                color = "黑色"
            elif "银白" in joined:
                color = "银白"
            elif "本色" in joined:
                color = "本色"
        if "亮光" in joined or "光亮" in joined:
            gloss = "亮光"
        elif "哑光" in joined or "亚光" in joined:
            gloss = "哑光"
    return {"surface_treatment": code, "surface_color": color, "surface_gloss": gloss}


_LABEL_STRIP_RE = re.compile(r"[\s:：]+")


def _nearby_texts(annotations, labels: tuple[str, ...], max_dist: float = 90.0) -> list[str]:
    """在标题栏中按坐标找「标签」周围最近的若干文本（按距离排序）。

    CAD 标题栏的标签和值常是独立文字实体，布局不固定（值可能在标签右侧/下方）。
    返回候选文本列表，由调用方按字段语义校验后选用。
    """
    label_set = set(labels)
    label_ann = None
    for a in annotations:
        if _LABEL_STRIP_RE.sub("", a.raw_text or "") not in label_set:
            continue
        b = a.source_bbox if isinstance(a.source_bbox, dict) else None
        if b and "x" in b and "y" in b:
            label_ann = a
            break
    if label_ann is None:
        return []
    b = label_ann.source_bbox
    lx, ly = float(b["x"]), float(b["y"])
    scored: list[tuple[float, str]] = []
    for a in annotations:
        if a is label_ann:
            continue
        nb = a.source_bbox if isinstance(a.source_bbox, dict) else None
        if not nb or "x" not in nb or "y" not in nb:
            continue
        dx = float(nb["x"]) - lx
        dy = float(nb["y"]) - ly
        score = dx * dx + (dy * 4.0) ** 2
        if score > max_dist * max_dist:
            continue
        txt = (a.raw_text or "").strip()
        if not txt or len(txt) > 60:
            continue
        if _LABEL_STRIP_RE.sub("", txt) in label_set:
            continue
        scored.append((score, txt))
    scored.sort(key=lambda x: x[0])
    seen: set[str] = set()
    out: list[str] = []
    for _, t in scored:
        if t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


_WEIGHT_LABEL_RE = re.compile(
    r"(?:单件重量|零件重量|重量|单重|质量|净重)(?:[\(（]\s*(kg|g|千克|克)\s*[\)）])?|weight(?:[\(（]\s*(kg|g)\s*[\)）])?",
    re.IGNORECASE,
)
_WEIGHT_VALUE_RE = re.compile(r"^[~≈约]?\s*([0-9]+(?:\.[0-9]+)?)\s*(kg|g|千克|克)?$", re.IGNORECASE)


def _to_kg(value: float, unit: str | None) -> float | None:
    u = (unit or "kg").strip().lower()
    v = float(value)
    if u in ("g", "克"):
        v /= 1000.0
    if v <= 0 or v > 100000:
        return None
    return round(v, 4)


def _weight_inline(text: str) -> float | None:
    """匹配「重量 0.015kg」「单重(kg): 0.015」这类标签和值写在一起的文本。"""
    m = re.search(
        r"(?:单件重量|零件重量|重量|单重|质量|净重|weight)\s*(?:[\(（]\s*(kg|g|千克|克)\s*[\)）])?\s*[:：=＝]?\s*"
        r"([0-9]+(?:\.[0-9]+)?)\s*(kg|g|千克|克)?",
        text or "",
        re.IGNORECASE,
    )
    if not m:
        return None
    unit = m.group(1) or m.group(3)
    return _to_kg(float(m.group(2)), unit)


def _title_weight_kg(annotations) -> float | None:
    """从 2D 图纸标注（含标题栏）识别单件重量（kg）。

    支持：
    - 同一文本：重量 0.015kg / 单重(kg): 0.015 / Weight 15 g
    - 标题栏分离文本：标签「重量」「单重(kg)」「净重」+ 邻近坐标处的数值
    """
    # 1) 同一文本内直接带标签
    for a in annotations:
        raw = (a.raw_text or "").strip()
        if not raw or len(raw) > 80:
            continue
        if _WEIGHT_LABEL_RE.fullmatch(re.sub(r"[\s:：]+", "", raw)):
            continue
        v = _weight_inline(raw)
        if v is not None:
            return v

    # 2) 标题栏「标签 + 邻近值」配对
    for a in annotations:
        raw = (a.raw_text or "").strip()
        norm = re.sub(r"[\s:：]+", "", raw)
        m = _WEIGHT_LABEL_RE.fullmatch(norm)
        if not m:
            continue
        unit_hint = None
        for g in m.groups():
            if g:
                unit_hint = g
                break
        b = a.source_bbox if isinstance(a.source_bbox, dict) else None
        if not b or "x" not in b or "y" not in b:
            continue
        lx, ly = float(b["x"]), float(b["y"])
        scored: list[tuple[float, str]] = []
        for cand in annotations:
            if cand is a:
                continue
            # 重量值只能是标题栏里的独立文字（TEXT），绝不可能是尺寸标注（DIMENSION）
            # 或公差/粗糙度等数值类标注——否则会把邻近的尺寸数字（如 497.02mm）误当重量，
            # 造成重量被放大数百倍、历史价相似度暴跌。
            if cand.annotation_type != "TEXT":
                continue
            nb = cand.source_bbox if isinstance(cand.source_bbox, dict) else None
            if not nb or "x" not in nb or "y" not in nb:
                continue
            dx = float(nb["x"]) - lx
            dy = float(nb["y"]) - ly
            score = dx * dx + (dy * 4.0) ** 2
            if score > 120 * 120:
                continue
            txt = (cand.raw_text or "").strip()
            if not txt or len(txt) > 40:
                continue
            scored.append((score, txt))
        scored.sort(key=lambda x: x[0])
        for _, txt in scored[:6]:
            m2 = _WEIGHT_VALUE_RE.match(txt)
            if not m2:
                continue
            v = _to_kg(float(m2.group(1)), m2.group(2) or unit_hint)
            if v is not None:
                return v
    return None


def _category_from_stem(stem: str | None) -> str | None:
    """从文件名/图号前缀推导历史报价类别。

    - `S-`  → 机加件 S
    - `BJ-` → 钣金件 BJ
    其它（无前缀、无法识别）返回 None，由用户手选。
    """
    if not stem:
        return None
    s = stem.strip()
    # 直接取首个 `-` 前的大写前缀（兼容 S-A261... / BJ-A261...）
    prefix = s.split("-")[0].upper() if "-" in s else s.upper()
    if prefix in ("S",):
        return "S"
    if prefix in ("BJ",):
        return "BJ"
    return None


def _suggest_from_annotations(annotations) -> dict:
    """从解析标注推导材料 / 表面处理 / 公差等级 / 外观要求 / 螺纹 / 热处理等建议。

    按参考对照表：2D 图纸提供材料牌号、螺纹、尺寸公差、形位公差、粗糙度、
    热处理、表面处理、技术要求；标题栏采用「标签 + 邻近坐标」配对取值。
    """
    material_code = None
    tolerance_grade = None
    tolerances: list[float] = []
    thread = False
    heat_treatment = None
    roughness_ra = None
    surface_treatment_text = None
    gdt: list[str] = []
    tech_reqs: list[str] = []
    raw_texts: list[str] = []
    surf_texts: list[str] = []
    for a in annotations:
        raw_texts.append(a.raw_text or "")
        if a.annotation_type == "TOLERANCE" and a.normalized_value is not None:
            tolerances.append(float(a.normalized_value))
        elif a.annotation_type == "THREAD":
            thread = True
        elif a.annotation_type == "HEAT_TREATMENT" and heat_treatment is None:
            heat_treatment = a.normalized_text
        elif a.annotation_type == "ROUGHNESS" and a.normalized_value is not None:
            roughness_ra = (
                a.normalized_value if roughness_ra is None else min(roughness_ra, a.normalized_value)
            )
        elif a.annotation_type == "SURFACE_TREATMENT":
            txt = (a.normalized_text or a.raw_text or "").strip()
            if txt:
                surf_texts.append(txt)
                if surface_treatment_text is None:
                    surface_treatment_text = txt
        elif a.annotation_type == "GEOMETRIC_TOLERANCE":
            if a.normalized_text and a.normalized_text not in gdt and len(gdt) < 5:
                gdt.append(a.normalized_text)
        elif a.annotation_type == "TECHNICAL_REQUIREMENT":
            if a.normalized_text and a.normalized_text not in tech_reqs and len(tech_reqs) < 6:
                tech_reqs.append(a.normalized_text)

    # 标题栏「标签 → 邻近值」（CAD 图框的文字是独立实体，按坐标取候选再语义校验）
    title_material_code = None
    for t in _nearby_texts(annotations, ("材料", "材质", "材料牌号")):
        mc = _match_material_code(t)
        if mc:
            title_material_code = mc
            break

    surf_cands = _nearby_texts(annotations, ("表面处理", "表面处理要求", "表面处理方式"))
    title_surface = None
    title_surface_none = False
    if surf_cands and _LABEL_STRIP_RE.sub("", surf_cands[0]) in ("无", "不做处理", "不处理", "无要求", "/", "-", "—"):
        title_surface_none = True
    else:
        for t in surf_cands[:3]:
            if _detect_surface([t]).get("surface_treatment"):
                title_surface = t
                break

    title_tolerance_grade = None
    for t in _nearby_texts(annotations, ("公差等级", "未注公差", "公差")):
        g = _grade_from_text(t)
        if g:
            title_tolerance_grade = g
            break

    title_hardness = None
    for t in _nearby_texts(annotations, ("硬度", "热处理")):
        if re.search(r"(HRC|HRB|HV|HB|调质|淬火|回火|正火|退火|渗碳|渗氮|氮化)", t, re.IGNORECASE):
            title_hardness = t.strip()
            break

    # ---- 材料：标题栏邻近值优先（图框里的材料才是该零件材料）→ 明确「材料: xxx」→ 其它 MATERIAL 标注 → 全文兜底 ----
    if title_material_code:
        material_code = title_material_code
    for a in annotations:
        if material_code:
            break
        if a.annotation_type == "MATERIAL" and any(k in (a.raw_text or "") for k in ("材料", "材质")):
            material_code = _match_material_code(a.normalized_text or a.raw_text)
    if not material_code:
        for a in annotations:
            if a.annotation_type == "MATERIAL":
                material_code = _match_material_code(a.normalized_text or a.raw_text)
                if material_code:
                    break
    if not material_code:
        for t in raw_texts:
            material_code = _match_material_code(t)
            if material_code:
                break

    # ---- 公差等级：优先具体数值公差，其次标题栏 / 未注公差标准（GB/T1804-m 等） ----
    if tolerances:
        tolerance_grade = _grade_from_tolerance(min(tolerances))
    if not tolerance_grade and title_tolerance_grade:
        tolerance_grade = title_tolerance_grade
    if not tolerance_grade:
        for t in raw_texts:
            tolerance_grade = _grade_from_text(t or "")
            if tolerance_grade:
                break

    # ---- 表面处理：标题栏「表面处理」值优先（先标题值，再标注，最后全文） ----
    if title_surface_none:
        surf = {"surface_treatment": "NONE", "surface_color": None, "surface_gloss": None}
        if surface_treatment_text is None:
            surface_treatment_text = "无"
    else:
        if title_surface:
            surface_treatment_text = title_surface
            surf = _detect_surface([title_surface])
        else:
            surf = {"surface_treatment": None, "surface_color": None, "surface_gloss": None}
        if not surf.get("surface_treatment"):
            if not surf_texts:
                surf_texts = raw_texts
            surf = _detect_surface(surf_texts)

    # ---- 外观要求：从技术要求文字推断 ----
    joined_raw = " ".join(t for t in raw_texts if t)
    appearance = None
    if any(k in joined_raw for k in ("划伤", "划痕", "刮伤", "擦伤", "磕碰", "碰伤", "表面缺陷", "损伤零件表面")):
        appearance = "NO_SCRATCH"
    elif any(k in joined_raw for k in ("去毛刺", "去除毛刺", "无毛刺", "去飞边", "毛刺", "倒钝")):
        appearance = "NO_BURR"

    weight_kg = _title_weight_kg(annotations)

    # ---- 形态推断：标题栏/标注文本 → 圆棒/圆管/板件/方件/按长度 ----
    blank_shape = _detect_blank_shape(raw_texts, material_code)

    return {
        "material_code": material_code,
        "tolerance_grade": tolerance_grade,
        "appearance": appearance,
        "thread": thread or None,
        "heat_treatment": heat_treatment,
        "roughness_ra": roughness_ra,
        "weight_kg": weight_kg,
        "surface_treatment_text": surface_treatment_text,
        "geometric_tolerances": gdt,
        "technical_requirements": tech_reqs,
        "blank_shape": blank_shape,
        **surf,
    }


def _build_parse_result(db: Session, drawing: Drawing, error: str | None = None) -> ParseResultOut:
    meta = dict(drawing.metadata_ or {}).get("parse", {}) or {}
    features = (
        db.execute(
            select(DrawingFeature)
            .where(DrawingFeature.drawing_id == drawing.id)
            .order_by(DrawingFeature.feature_type, DrawingFeature.feature_name)
        )
        .scalars()
        .all()
    )
    annotations = (
        db.execute(
            select(DrawingAnnotation)
            .where(DrawingAnnotation.drawing_id == drawing.id)
            .order_by(DrawingAnnotation.annotation_type)
        )
        .scalars()
        .all()
    )
    view_meta = dict(drawing.metadata_ or {}).get("view", {}) or {}
    suggested: dict = {}
    if annotations:
        try:
            suggested = _suggest_from_annotations(annotations)
        except Exception:
            suggested = {}
    return ParseResultOut(
        drawing_id=drawing.id,
        parse_status=drawing.parse_status,
        parser_name=drawing.parser_name,
        parser_version=drawing.parser_version,
        units=meta.get("units") or view_meta.get("units"),
        summary=meta.get("summary") or {},
        features=features,
        annotations=annotations,
        suggested=suggested,
        error=error if error is not None else meta.get("error"),
    )


@router.get("", response_model=list[DrawingOut])
def list_drawings(
    part_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Drawing).order_by(Drawing.uploaded_at.desc())
    if part_id:
        stmt = stmt.where(Drawing.part_id == part_id)
    return db.execute(stmt).scalars().all()


@router.post("/preview-parse", response_model=PreviewParseOut)
async def preview_parse_step(
    file: UploadFile,
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """新建零件前上传图纸（STEP/STP/PDF/DWG/DXF），解析并返回可回填的参数字段（不落库）。

    文件先落盘到临时中转目录 settings.temp_dir（cpolar 公网穿透上传后由本机后端识别），
    解析完成后文件保留不自动删除，便于排查 / 复用原始图纸。
    """
    file_name = file.filename or "drawing.step"
    ext = Path(file_name).suffix.lower()
    if ext not in PREVIEW_EXT:
        raise HTTPException(status_code=400, detail="仅支持 STEP/STP、PDF、DWG、DXF 文件")

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=400, detail="文件超过 100MB 限制")

    source_type = _ext_to_source(ext)
    adapter = ADAPTERS[source_type]

    # 落盘到临时中转目录（保留原文件名 + 时间戳，避免重名覆盖）
    temp_dir = settings.temp_dir_path
    stem = Path(file_name).stem or "drawing"
    safe_stem = re.sub(r"[^\w\-\.\u4e00-\u9fff]+", "_", stem)[:120]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    tmp_path = temp_dir / f"{safe_stem}_{ts}{ext}"
    tmp_path.write_bytes(content)

    try:
        result = await run_in_threadpool(adapter.parse, str(tmp_path))
    except Exception as e:  # 适配器内部已有兜底，这里防御异常
        return PreviewParseOut(
            ok=False,
            file_name=file_name,
            source_type=source_type,
            parser_name=getattr(adapter, "parser_name", None),
            parser_version=getattr(adapter, "parser_version", None),
            error=f"解析异常：{type(e).__name__}: {e}",
            suggested={"name": stem, "drawing_no": stem},
        )

    if not result.ok:
        return PreviewParseOut(
            ok=False,
            file_name=file_name,
            source_type=source_type,
            error=result.error,
            parser_name=result.parser_name,
            parser_version=result.parser_version,
            annotations=[
                ParsedAnnotationOut(
                    id=None,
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
                for a in result.annotations
            ],
            suggested={"name": stem, "drawing_no": stem},
        )

    summary = result.summary or {}
    bbox = summary.get("bbox_mm") or {}
    products = summary.get("products") or []
    suggest_name = stem or (products[0] if products else "")
    annotation_suggest = _suggest_from_annotations(result.annotations)
    category = _category_from_stem(stem)
    suggested = {
        "name": suggest_name,
        "drawing_no": stem or None,
        "page_count": summary.get("page_count"),
        "annotation_total": len(result.annotations),
        "schema": summary.get("schema"),
        "category": category,
        **annotation_suggest,
    }
    # 几何尺寸/体积/表面积/孔位只来自 3D（STEP）；2D 的 bbox 是图框/页面幅面，不能当毛坯尺寸
    if source_type == "STEP":
        suggested.update(
            {
                "length_mm": bbox.get("size_x"),
                "width_mm": bbox.get("size_y"),
                "height_mm": bbox.get("size_z"),
                "volume_mm3": summary.get("volume_mm3"),
                "volume_cm3": summary.get("volume_cm3"),
                "surface_area_mm2": summary.get("surface_area_mm2"),
                "hole_diameters": [
                    f.value_num for f in result.features if f.feature_type == "HOLE_CANDIDATE" and f.value_num
                ],
            }
        )

    features_out = [
        ParsedFeatureOut(
            id=None,
            feature_type=f.feature_type,
            feature_name=f.feature_name,
            value_num=f.value_num,
            unit=f.unit,
            geometry_ref=f.geometry_ref,
            confidence=f.confidence,
            evidence=f.evidence,
            is_confirmed=False,
        )
        for f in result.features
    ]
    annotations_out = [
        ParsedAnnotationOut(
            id=None,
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
        for a in result.annotations
    ]

    return PreviewParseOut(
        ok=True,
        file_name=file_name,
        source_type=source_type,
        parser_name=result.parser_name,
        parser_version=result.parser_version,
        units=result.units,
        summary=summary,
        features=features_out,
        annotations=annotations_out,
        suggested=suggested,
    )


@router.post("/{part_id}", response_model=DrawingOut)
async def upload_drawing(
    part_id: uuid.UUID,
    file: UploadFile,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    part = db.get(Part, part_id)
    if not part:
        raise HTTPException(status_code=404, detail="零件不存在")

    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型 {ext}，仅支持 DWG/DXF/STEP/PDF")

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=400, detail="文件超过 50MB 限制")

    sha256 = hashlib.sha256(content).hexdigest()

    # 重复文件识别（仅同一零件内去重；同文件不同零件各自归档）
    dup = db.execute(
        select(Drawing).where(Drawing.sha256 == sha256, Drawing.part_id == part_id)
    ).scalars().first()
    if dup:
        return dup

    # 写入内网存储目录
    upload_dir = settings.upload_dir
    upload_dir.mkdir(parents=True, exist_ok=True)
    storage_key = f"{part_id}/{sha256}{ext}"
    dest = Path(settings.storage_root) / "drawings" / storage_key
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)

    drawing = Drawing(
        part_id=part_id,
        file_name=file.filename,
        file_ext=ext,
        mime_type=file.content_type,
        file_size_bytes=len(content),
        sha256=sha256,
        storage_key=storage_key,
        source_type=_ext_to_source(ext),
        parse_status="PENDING",
        uploaded_by=user.id,
    )
    db.add(drawing)
    db.commit()
    db.refresh(drawing)
    audit(db, action="DRAWING_UPLOAD", entity_type="drawing", entity_id=drawing.id, user_id=user.id,
          after={"file_name": file.filename, "sha256": sha256, "size": len(content)}, request=request)

    # 上传后自动后台解析（STEP→OCCT / PDF→PyMuPDF+OCR / DWG→ODA）
    if drawing.source_type in ADAPTERS:
        background_tasks.add_task(parse_drawing_task, drawing.id)

    return drawing


@router.post("/{drawing_id}/parse", response_model=ParseResultOut)
def parse_drawing_now(
    drawing_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN", "PROCESS_REVIEWER")),
):
    """同步解析（STEP）。用于手动重试 / 首次解析。"""
    drawing = db.get(Drawing, drawing_id)
    if not drawing:
        raise HTTPException(status_code=404, detail="图纸不存在")
    result = parse_drawing(db, drawing)
    db.refresh(drawing)
    audit(
        db,
        action="DRAWING_PARSE",
        entity_type="drawing",
        entity_id=drawing.id,
        user_id=user.id,
        after={"ok": result.ok, "status": drawing.parse_status, "error": result.error},
        request=request,
    )
    return _build_parse_result(db, drawing, error=result.error)


@router.get("/{drawing_id}/parse-result", response_model=ParseResultOut)
def get_parse_result(
    drawing_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    drawing = db.get(Drawing, drawing_id)
    if not drawing:
        raise HTTPException(status_code=404, detail="图纸不存在")
    return _build_parse_result(db, drawing)
