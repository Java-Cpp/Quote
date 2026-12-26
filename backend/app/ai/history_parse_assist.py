"""AI 识图：历史价格报价页的图纸参数识别。

针对「历史采购价建议」页面（HistoryPriceQuote）所需的字段做多模态识图，
识别结果用于回填报价表单，再由 deterministic 的两层检索（向量 + 精排）查历史价。

与 quote_assist.py（新建零件估价）的区别：
- 本模块聚焦历史报价检索所需的「形态 / 尺寸 / 材料 / 公差 / 外观 / 螺纹 / 打码 / 工序」，
  不产出工艺路线工时，也不做金额估算。
- 尺寸要区分「圆棒/圆管」的直径 × 长度语义与「方件/板件」的三边语义。

设计边界：
- AI 只做识图与字段建议，输出必须结构化并在服务端做白名单校验；
- 所有枚举字段（材料 / 形态 / 公差 / 外观）必须落在当前配置/材料库范围内；
- 识别不清的字段 value=null，不编造。
"""
from __future__ import annotations

import base64
import json
import math
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.service import ai_service
from app.models.cost_base import Material
from app.services.instant_pricing import pricing_options

PROMPT_VERSION = "history-parse-v2"
MAX_IMAGE_SIDE = 1600

# 形态 → 代码（与前端 HistoryPriceQuote 的 shape 选项一致；圆棒/圆管/按长度统一为 CYLINDER）
SHAPE_CODES = {"SQUARE", "CYLINDER", "IRREGULAR"}
SHAPE_HINTS = {
    "SQUARE": "方形（方料/方块/方钢/薄板/平板/板材毛坯）",
    "CYLINDER": "圆柱类（圆棒/圆管/型材棒料，按直径 × 长度；不区分实心/空心）",
    "IRREGULAR": "不规则/未知（装配体/钣金组合件/焊接件/无法归入常规毛坯的复杂形态）",
}


class HistoryParseError(Exception):
    """AI 识图输入不合法。"""


SYSTEM_PROMPT = """你是资深机加工工艺工程师兼采购核价工程师。用户会提供一张机械零件图纸的图片（可能附有图纸文字解析结果与 3D 几何信息）。请你识别该零件用于「历史采购价检索」所需的参数。

【必须遵守】
1. 只依据图纸图片和提供的解析文本判断，不得编造图纸中不存在的信息；看不清、没有依据或不确定的字段 value 填 null，并在 questions 中列出需人工确认的问题。
2. material_code 必须从「可选材料」的 code 中选择（结合标题栏材料牌号、表面处理、用途推断）；无法确定填 null。
3. shape（毛坯形态）必须从「可选形态」中选择一个 code，判断依据：
   - 圆棒/圆钢/实心棒料/空心圆管/管材/型材棒料（按直径 × 长度）→ CYLINDER（圆柱类，不区分实心/空心）
   - 方料/方块/方钢/块状/薄板/平板/板材 → SQUARE
   - 装配体/钣金组合件/焊接组件/机架/由多种型材与板材拼装、无单一毛坯形态 → IRREGULAR
   无法判断填 null。
4. dims（尺寸）：
   - 若 shape 为 CYLINDER，给出直径与长度：{"diameter": 直径mm, "length": 长度mm}（直径可能大于长度，短粗棒是正常的，不要颠倒）。
   - 若 shape 为 SQUARE，给出三边：{"length": 长mm, "width": 宽mm, "height": 高mm}。
   - 读不到具体尺寸时对应字段填 null。
5. tolerance_grade 从「可选公差等级」选择：none=无（未标注公差，默认）/ m=中等级 / precision=精密级。图纸未标注任何公差要求时填 "none"。
6. appearance 从「可选外观要求」选择：STANDARD=常规 / NO_BURR=无毛刺 / NO_SCRATCH=无划伤无磕碰。未特别要求填 "STANDARD"。
7. surface_treatment 从「可选表面处理」的 code 中选择，判断依据是图纸标题栏或技术要求的表面处理标注（如「喷砂阳极氧化」「硬质氧化」「发黑」「镀锌」「镀镍」「镀铬」「喷塑」「拉丝」等）；颜色/光泽（本色、黑色、哑光、亮光）只是附加说明，不影响工艺选择。图纸未标注任何表面处理时填 "NONE"。识别到的表面处理文字如与可选名称不完全一致，也要归一到语义最接近的 code。
8. thread：图纸上有螺纹（如 M8、G1/4、内螺纹、外螺纹）填 true，否则 false；不确定填 null。
9. laser_mark：图纸要求激光打码/打标/刻字填 true，否则 false；不确定填 null。
10. processes：从「可选工序」中选择该零件需要的加工工序名（如 CNC 铣削、车削、线切割、钻孔、攻丝等），一般 1~4 道，按加工顺序排列；图纸看不出工序时给空数组 []。
11. feature_counts（加工特征计数，只做候选，不要求精确）：数出图纸上可见的加工特征数量，作为候选值交给系统与 OCCT/OCR 结果交叉核对：
   - hole_count 孔数：普通光孔（通孔/盲孔）的数量；
   - slot_count 槽数：腰形槽/长槽/键槽等开槽数量；
   - threaded_hole_count 螺纹孔数：标注 M 规格的内螺纹孔数量；
   - step_count 台阶数：明显台阶/沉台/退刀槽形成的台阶数量。
   只数图纸上清晰可见、有依据的特征；看不清或数量无法确定时 value 填 null，并把该项写进 questions。每项都要给 confidence（你对这个数量的把握，0~1），孔多/图复杂时置信度要相应降低。
12. 你不负责计算价格，不要输出任何金额。
13. 只输出一个 JSON 对象，不要输出任何其他文字或 Markdown 代码块。

【输出 JSON 结构】
{
  "summary": "总体判断（80 字内，说明主要形态、材料与工艺）",
  "confidence": 0.0 到 1.0 之间的总体置信度,
  "fields": {
    "material_code": {"value": "材料 code 或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "shape": {"value": "SQUARE/CYLINDER/IRREGULAR 或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "dims": {"value": {"diameter": 0.0, "length": 0.0, "width": 0.0, "height": 0.0} 或 null, "confidence": 0.0~1.0, "reason": "依据"},
    "tolerance_grade": {"value": "none/m/precision 或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "appearance": {"value": "STANDARD/NO_BURR/NO_SCRATCH 或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "surface_treatment": {"value": "表面处理 code 或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "thread": {"value": true/false/null, "confidence": 0.0~1.0, "reason": "依据"},
    "laser_mark": {"value": true/false/null, "confidence": 0.0~1.0, "reason": "依据"},
    "processes": {"value": ["工序名"], "confidence": 0.0~1.0, "reason": "依据"},
    "feature_counts": {
      "hole_count": {"value": 整数或 null, "confidence": 0.0~1.0, "reason": "依据"},
      "slot_count": {"value": 整数或 null, "confidence": 0.0~1.0, "reason": "依据"},
      "threaded_hole_count": {"value": 整数或 null, "confidence": 0.0~1.0, "reason": "依据"},
      "step_count": {"value": 整数或 null, "confidence": 0.0~1.0, "reason": "依据"}
    }
  },
  "risks": ["影响历史价检索的风险/不确定项"],
  "questions": ["需要人工确认的问题"]
}"""


def _render_image(file_bytes: bytes, filename: str) -> tuple[str | None, str]:
    """把上传的图纸文件渲染成多模态模型可看的图片 data URL。"""
    try:
        if file_bytes[:4] == b"%PDF":
            return _render_pdf_first_page(file_bytes)
    except Exception as exc:
        return None, f"PDF 渲染失败（仅用解析文本）：{exc}"
    lower = (filename or "").lower()
    if lower.endswith((".png", ".jpg", ".jpeg", ".webp")):
        if len(file_bytes) > 6 * 1024 * 1024:
            return None, "图片超过 6MB，未发送给模型"
        mime = "image/png" if lower.endswith(".png") else "image/jpeg"
        return f"data:{mime};base64," + base64.b64encode(file_bytes).decode(), "已附加上传的图纸图片"
    return None, "非 PDF/图片文件，未渲染预览图（仅用解析文本与 3D 特征）"


def _render_pdf_first_page(file_bytes: bytes) -> tuple[str | None, str]:
    import pymupdf  # PyMuPDF（fitz 为新版别名）

    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    if doc.page_count <= 0:
        return None, "PDF 没有页面，仅使用解析文本"
    page = doc.load_page(0)
    rect = page.rect
    longest = max(float(rect.width), float(rect.height), 1.0)
    zoom = max(0.8, min(2.6, MAX_IMAGE_SIDE / longest))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    if max(pix.width, pix.height) > MAX_IMAGE_SIDE:
        scale = MAX_IMAGE_SIDE / max(pix.width, pix.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom * scale, zoom * scale), alpha=False)
    img = pix.tobytes("jpeg", jpg_quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(img).decode(), f"已附加 PDF 首页图片 {pix.width}×{pix.height}"


def _load_options(db: Session) -> dict[str, Any]:
    """读取材料库与计价配置，作为 AI 可选范围与校验白名单。"""
    mats = (
        db.execute(select(Material).where(Material.is_active == True).order_by(Material.code))  # noqa: E712
        .scalars()
        .all()
    )
    materials = [
        {"code": m.code, "name": m.name, "group": m.material_group}
        for m in mats
    ]
    opts = pricing_options(db)
    processes = sorted(
        {r["process_name"] for r in (opts.get("routes") or []) if r.get("process_name")}
    )
    return {
        "materials": materials,
        "tolerances": opts.get("tolerances") or [],
        "appearances": opts.get("appearances") or [],
        "surface_treatments": opts.get("surface_treatments") or [],
        "processes": processes,
    }


# ---- 归一化工具（复用 quote_assist 的匹配思路，独立实现避免耦合） ----

def _text(v: Any) -> str:
    return str(v).strip() if v is not None else ""


def _conf(v: Any) -> float | None:
    try:
        x = float(v)
    except Exception:
        return None
    return round(max(0.0, min(1.0, x)), 3)


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except Exception:
        return None


def _entry(fields: dict[str, Any], key: str) -> dict[str, Any]:
    e = fields.get(key)
    return e if isinstance(e, dict) else {}


def _match_code(raw: str, candidates: dict[str, Any]) -> str | None:
    if not raw:
        return None
    up = raw.upper().strip()
    if up in candidates:
        return up
    compact = up.replace(" ", "").replace("_", "").replace("-", "")
    for code in candidates:
        if code.upper().replace(" ", "").replace("_", "").replace("-", "") == compact:
            return code
    hits = [code for code in candidates if code.upper() in up or up in code.upper()]
    if hits:
        hits.sort(key=len, reverse=True)
        return hits[0]
    return None


def _match_material(raw: str, materials: list[dict[str, Any]]) -> str | None:
    if not raw:
        return None
    # 先精确匹配 code，再匹配 name（如「镀铬棒」既是 code 也是 name）
    codes = {m["code"]: m for m in materials}
    got = _match_code(raw, codes)
    if got:
        return got
    # 名称匹配
    for m in materials:
        if _text(m.get("name")) and (_text(m["name"]) in raw or raw in _text(m["name"])):
            return m["code"]
    return None


def _match_shape(raw: str) -> str | None:
    if not raw:
        return None
    s = raw.upper().strip()
    if s in SHAPE_CODES:
        return s
    # 兼容旧枚举：圆棒/圆管/按长度统一归为圆柱类
    if s in {"ROD", "TUBE", "LENGTH"}:
        return "CYLINDER"
    # 中文/描述容错
    # 装配体/组合件优先判定为不规则，避免被「板/方」等关键词误判成方形
    if any(k in raw for k in ("装配", "组件", "组合", "焊接", "机架", "机箱", "方通", "不规则", "未知", "拼装", "铆接")):
        return "IRREGULAR"
    if any(k in raw for k in ("圆棒", "圆钢", "棒料", "实心圆", "棒材", "圆管", "管材", "空心", "钢管", "圆柱", "型材", "按长", "按米", "管", "棒", "轴")):
        return "CYLINDER"
    if any(k in raw for k in ("板", "薄板", "平板", "钣金", "板材")):
        return "SQUARE"  # 板件已并入方件
    if any(k in raw for k in ("方", "方块", "方钢", "方料", "块")):
        return "SQUARE"
    return None


def _match_tolerance(raw: str, tolerances: dict[str, dict[str, Any]]) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if s in tolerances:
        return s
    if any(k in s for k in ("无", "未标", "未注", "一般公差", "不要求", "none")):
        return "none" if "none" in tolerances else None
    if any(k in s for k in ("精密", "precision", "f")):
        return "precision" if "precision" in tolerances else None
    if any(k in s for k in ("中", "m", "medium")):
        return "m" if "m" in tolerances else None
    return _match_code(s, tolerances)


def _match_appearance(raw: str, appearances: dict[str, dict[str, Any]]) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if s in appearances:
        return s
    if any(k in s for k in ("划伤", "划痕", "刮伤", "磕碰", "NO_SCRATCH")):
        return "NO_SCRATCH" if "NO_SCRATCH" in appearances else None
    if any(k in s for k in ("毛刺", "飞边", "NO_BURR")):
        return "NO_BURR" if "NO_BURR" in appearances else None
    if any(k in s for k in ("常规", "标准", "STANDARD")):
        return "STANDARD" if "STANDARD" in appearances else None
    return _match_code(s, appearances)


def _match_surface_treatment(raw: str, surfaces: dict[str, dict[str, Any]]) -> str | None:
    """把图纸/OCR 的表面处理文本（如「喷砂阳极氧化（本色）」）归一到表面处理枚举 code。

    表面处理文本常带颜色/光泽等附加描述（本色、黑色、哑光等），与枚举 name 不完全一致，
    需按「工艺关键词」做语义匹配，而非纯字符串相等。
    """
    if not raw:
        return None
    s = raw.strip()
    # 精确命中 code 或 name
    if s in surfaces:
        return s
    for code, item in surfaces.items():
        name = _text(item.get("name"))
        if name and (name in s or s in name):
            return code
    # 关键词语义匹配（按工艺特征，优先级从高到低）
    keywords: list[tuple[str, str]] = [
        # (匹配特征词列表, code)
        ("HARD_ANODIZE", ("硬质", "硬氧", "hard")),
        ("SANDBLAST_ANODIZE", ("喷砂", "喷沙", "砂")),  # 喷砂+阳极氧化（含「喷砂阳极氧化」）
        ("BEAD_BLAST", ("抛丸", "喷丸")),
        ("BLACK_OXIDE", ("发黑", "发蓝", "black_oxide")),
        ("CHROME_PLATE", ("镀铬", "硬铬", "chrome")),
        ("NICKEL_PLATE", ("镀镍", "化学镍", "nickel")),
        ("ZINC_PLATE", ("镀锌", "蓝白锌", "彩锌", "zinc")),
        ("POWDER_COAT", ("喷塑", "喷粉", "粉末", "powder")),
        ("BRUSHED", ("拉丝", "brushed")),
        ("POLISH", ("抛光", "镜面", "polish")),
        ("PASSIVATE", ("钝化", "passivate")),
    ]
    upper = s.upper()
    for code, kws in keywords:
        if any(kw.upper() in upper for kw in kws):
            if code in surfaces:
                return code
    # 兜底：与 code/name 做包含匹配
    return _match_code(s, surfaces)


def _parse_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "1", "yes", "是", "有", "含", "需要"):
            return True
        if s in ("false", "0", "no", "否", "无", "不需要", "没有"):
            return False
    return None


def _match_processes(raw: Any, allowed: list[str]) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    allowed_set = set(allowed)
    for item in raw:
        name = _text(item)
        if not name:
            continue
        # 精确
        if name in allowed_set:
            out.append(name)
            continue
        # 包含匹配（唯一命中）
        cands = [p for p in allowed if name in p or p in name]
        if len(cands) == 1:
            out.append(cands[0])
    # 去重保序
    seen: set[str] = set()
    result = []
    for p in out:
        if p not in seen:
            seen.add(p)
            result.append(p)
    return result


def _validate_output(raw: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
    materials = options["materials"]
    tolerances = {t["code"]: t for t in options["tolerances"]}
    appearances = {a["code"]: a for a in options["appearances"]}
    surfaces = {s["code"]: s for s in options["surface_treatments"]}
    allowed_procs = options["processes"]
    fields = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
    warnings: list[str] = []
    suggestions: dict[str, dict[str, Any]] = {}

    # 材料
    e = _entry(fields, "material_code")
    raw_v = _text(e.get("value"))
    code = _match_material(raw_v, materials) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别材料「{raw_v}」不在材料库中，已忽略")
    suggestions["material_code"] = {
        "value": code,
        "label": next((f"{m['name']}（{m['code']}）" for m in materials if m["code"] == code), None),
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 形态
    e = _entry(fields, "shape")
    raw_v = _text(e.get("value"))
    code = _match_shape(raw_v)
    if raw_v and not code:
        warnings.append(f"AI 识别形态「{raw_v}」无效，已忽略")
    suggestions["shape"] = {
        "value": code,
        "label": SHAPE_HINTS.get(code),
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 尺寸
    e = _entry(fields, "dims")
    raw_dims = e.get("value") if isinstance(e.get("value"), dict) else {}
    dims: dict[str, float | None] = {}
    if raw_dims:
        for k in ("diameter", "length", "width", "height"):
            v = _num(raw_dims.get(k))
            dims[k] = round(v, 3) if (v is not None and 0 < v <= 100000) else None
    suggestions["dims"] = {
        "value": dims,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 公差
    e = _entry(fields, "tolerance_grade")
    raw_v = _text(e.get("value"))
    code = _match_tolerance(raw_v, tolerances) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别公差「{raw_v}」无效，已忽略")
    suggestions["tolerance_grade"] = {
        "value": code,
        "label": tolerances[code]["name"] if code else None,
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 外观
    e = _entry(fields, "appearance")
    raw_v = _text(e.get("value"))
    code = _match_appearance(raw_v, appearances) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别外观「{raw_v}」无效，已忽略")
    suggestions["appearance"] = {
        "value": code,
        "label": appearances[code]["name"] if code else None,
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 表面处理
    e = _entry(fields, "surface_treatment")
    raw_v = _text(e.get("value"))
    code = _match_surface_treatment(raw_v, surfaces) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别表面处理「{raw_v}」不在表面处理库中，已忽略")
    suggestions["surface_treatment"] = {
        "value": code,
        "label": surfaces[code]["name"] if code else None,
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 螺纹 / 打码
    for key in ("thread", "laser_mark"):
        e = _entry(fields, key)
        bval = _parse_bool(e.get("value"))
        suggestions[key] = {
            "value": bval,
            "raw_value": e.get("value"),
            "confidence": _conf(e.get("confidence")),
            "reason": _text(e.get("reason"))[:300],
        }

    # 工序
    e = _entry(fields, "processes")
    procs = _match_processes(e.get("value"), allowed_procs)
    suggestions["processes"] = {
        "value": procs,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 加工特征计数（候选，供多来源交叉汇总）
    fc = fields.get("feature_counts")
    fc = fc if isinstance(fc, dict) else {}
    feature_counts: dict[str, dict[str, Any]] = {}
    for key in ("hole_count", "slot_count", "threaded_hole_count", "step_count"):
        fe = fc.get(key) if isinstance(fc.get(key), dict) else {}
        raw_num = fe.get("value")
        val = None
        if raw_num is not None:
            n = _num(raw_num)
            val = int(round(n)) if (n is not None and 0 <= n <= 100000) else None
        feature_counts[key] = {
            "value": val,
            "confidence": _conf(fe.get("confidence")),
            "reason": _text(fe.get("reason"))[:200],
        }
    suggestions["feature_counts"] = feature_counts

    def _str_list(v: Any, limit: int = 6) -> list[str]:
        if not isinstance(v, list):
            return []
        out: list[str] = []
        for x in v:
            s = _text(x)
            if s and s not in out:
                out.append(s[:240])
            if len(out) >= limit:
                break
        return out

    return {
        "summary": _text(raw.get("summary"))[:500],
        "confidence": _conf(raw.get("confidence")),
        "suggestions": suggestions,
        "risks": _str_list(raw.get("risks")),
        "questions": _str_list(raw.get("questions")),
        "warnings": warnings[:8],
    }


def _reconcile_geometry_with_3d(suggestions: dict[str, Any], context: dict[str, Any] | None, warnings: list[str]) -> None:
    """用 3D（STEP）实测几何校正 AI 的形态与尺寸（原地修改 suggestions）。

    AI 识图可能「脑补」出图纸/模型上并不存在的尺寸（典型案例 S-042：3D 包围盒
    6×110×6 的圆柱，AI 给出 110×30×6 并判为方形），这会让向量前三维与真实几何
    错位、导致明明有历史记录却匹配不到。3D 的包围盒与体积是实测值，优先级高于
    AI 推断；两者不一致时以 3D 为准并给出 warning。
    """
    s3 = ((context or {}).get("suggested_3d") or {}) if isinstance(context, dict) else {}
    if not isinstance(s3, dict):
        return
    try:
        bbox = sorted(
            float(s3.get(k))
            for k in ("length_mm", "width_mm", "height_mm")
            if _num(s3.get(k)) is not None and float(s3.get(k)) > 0
        )
    except (TypeError, ValueError):
        return
    if len(bbox) != 3:
        return
    a, b, c = bbox  # a ≤ b ≤ c
    if a <= 0 or c <= 0:
        return
    volume = _num(s3.get("volume_mm3"))

    # 1) 判断 3D 外形是否为圆柱类：包围盒「两短一长」且两短相等/接近
    is_cylinder = False
    if (a / b) > 0.9 and (a / c) < 0.8:
        if volume and volume > 0:
            cyl_v = math.pi * (a / 2.0) ** 2 * c
            box_v = a * b * c
            # 体积接近实心圆柱（允许孔/倒角略小），且明显小于方料体积 → 圆柱
            if cyl_v > 0 and (abs(volume - cyl_v) <= 0.15 * cyl_v or (volume <= cyl_v * 1.15 and volume < box_v * 0.92)):
                is_cylinder = True
        else:
            is_cylinder = True

    ai_shape = (suggestions.get("shape") or {}).get("value")
    ai_dims = (suggestions.get("dims") or {}).get("value") or {}
    if not isinstance(ai_dims, dict):
        ai_dims = {}

    # 2) 把 AI 尺寸折算成三边做一致性比对（圆柱用 直径×2 + 长度；方件用 长/宽/高）
    def _ai_triple() -> list[float] | None:
        sq = [v for v in (_num(ai_dims.get(k)) for k in ("length", "width", "height")) if v and v > 0]
        if len(sq) == 3:
            return sorted(sq)
        dia, ln = _num(ai_dims.get("diameter")), _num(ai_dims.get("length"))
        if dia and ln and dia > 0 and ln > 0:
            return sorted([dia, dia, ln])
        return None

    def _close(x: list[float] | None) -> bool:
        if not x:
            return False
        return all(abs(u - v) <= 0.1 * max(v, 1e-6) for u, v in zip(x, bbox))

    triple = _ai_triple()
    if is_cylinder:
        dia = round((a + b) / 2.0, 3)
        ln = round(c, 3)
        if ai_shape != "CYLINDER" or not _close(triple):
            changed = []
            if ai_shape != "CYLINDER":
                changed.append(f"形态 {ai_shape or '空'} → CYLINDER")
            if not _close(triple):
                changed.append("尺寸改用 3D 实测")
            warnings.append(
                "3D 实测为圆柱类（Φ%s × L%s），已按 3D 校正 AI 结果：%s"
                % (dia, ln, "，".join(changed))
            )
        suggestions["shape"] = {
            **(suggestions.get("shape") or {}),
            "value": "CYLINDER",
            "label": SHAPE_HINTS.get("CYLINDER"),
        }
        suggestions["dims"] = {
            **(suggestions.get("dims") or {}),
            "value": {"diameter": dia, "length": ln, "width": None, "height": None},
        }
        return

    # 3) 非圆柱：AI 尺寸与 3D 包围盒不一致时以 3D 为准
    if triple and not _close(triple):
        warnings.append(
            "AI 尺寸 %s 与 3D 实测 %s 不一致，已改用 3D 实测尺寸"
            % ([round(v, 2) for v in triple], [round(v, 2) for v in bbox])
        )
        suggestions["dims"] = {
            **(suggestions.get("dims") or {}),
            "value": {"diameter": None, "length": round(c, 3), "width": round(b, 3), "height": round(a, 3)},
        }


def history_parse_assist(
    db: Session,
    *,
    image_bytes: bytes | None = None,
    image_name: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """AI 识图主入口：识别历史报价检索所需字段，返回结构化建议（不落库金额、不做检索）。"""
    t0 = time.perf_counter()
    options = _load_options(db)

    image_url = None
    image_note = "未提供图纸预览图（仅使用图纸解析文本）"
    if image_bytes:
        image_url, image_note = _render_image(image_bytes, image_name or "")

    context = context or {}
    options_for_prompt = {
        "materials": options["materials"],
        "tolerances": options["tolerances"],
        "appearances": options["appearances"],
        "surface_treatments": options["surface_treatments"],
        "processes": options["processes"],
        "shapes": [{"code": c, "name": SHAPE_HINTS[c]} for c in SHAPE_CODES],
    }
    user_prompt = (
        "【图纸解析上下文（辅助参考，可能有误，以图纸图片为准）】\n"
        + json.dumps(context, ensure_ascii=False, default=str)
        + "\n\n【可选材料 / 公差 / 外观 / 表面处理 / 工序 / 形态（只能从中选择）】\n"
        + json.dumps(options_for_prompt, ensure_ascii=False, default=str)
        + "\n\n请综合以上信息"
        + ("和附带的图纸图片" if image_url else "")
        + "，输出符合要求的 JSON 建议。"
    )

    result = ai_service.run_task(
        db,
        task_type="HISTORY_PARSE_ASSIST",
        payload={
            "prompt": user_prompt,
            "system_prompt": SYSTEM_PROMPT,
            "snapshot": {
                "has_image": bool(image_url),
                "image_note": image_note,
                "context_keys": list(context.keys()),
            },
            "prompt_version": PROMPT_VERSION,
            "images": [image_url] if image_url else None,
            "max_tokens": 4096,
            "thinking": "disabled",
            "timeout": 120,
        },
        json_mode=True,
    )
    validated = _validate_output(result.output, options)
    # 用 3D 实测几何校正 AI 的形态/尺寸（防止 AI 编造尺寸导致向量错位、匹配不到）
    _reconcile_geometry_with_3d(
        validated.get("suggestions") or {},
        context,
        validated["warnings"],
    )
    validated["warnings"] = validated["warnings"][:8]
    # 加工特征计数多来源交叉汇总（OCCT 圆柱面 + OCR 标注 + AI 识图）
    try:
        from app.services.feature_count_merge import merge_from_context
        validated["feature_counts"] = merge_from_context(context, validated.get("suggestions"))
    except Exception:  # 汇总失败不阻断识图主流程
        validated["feature_counts"] = {"features": {}, "pending_confirm": []}
    validated.update(
        {
            "analysis_id": result.analysis_id,
            "provider": result.provider,
            "model_name": result.model_name,
            "prompt_version": PROMPT_VERSION,
            "auto_apply": False,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            "image_used": bool(image_url),
            "image_note": image_note,
        }
    )
    return validated
