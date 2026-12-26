"""AI 识图估价：上传的 2D/3D 图纸解析结果（必要时附 2D PDF 首页图片）→ 大模型识别参数并建议工艺路线/工时 → 确定性成本引擎算价。

设计边界：
1. 估算依据是「图纸本身 + 计价配置（材料价格/工艺时薪/费率）」；**不使用历史成交价作为材料费/加工费的估算依据**。
2. AI 只输出：参数建议（材料 / 表面处理 / 公差 / 外观 / 螺纹 / 重量 / 加工类型）+ 工艺路线与工时建议（setup/cycle 分钟）+ 风险与待确认问题；
   **AI 不计算、也不编造最终价格**；时薪与材料单价一律取当前计价配置，最终金额由 instant_pricing 的确定性引擎计算。
3. 所有输出经服务端校验（选项白名单 / 工序必须存在且启用 / 工时区间裁剪），并落 ai_analysis（task_type=DRAWING_QUOTE_ASSIST，auto_apply=False）。
"""
from __future__ import annotations

import base64
import json
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.prompt_config import get_effective_prompt
from app.ai.service import ai_service
from app.models.cost_base import Material
from app.services.instant_pricing import CATEGORY_NAMES, load_pricing_config

PROMPT_VERSION = "drawing-quote-v1"
MAX_IMAGE_SIDE = 1600
MAX_ANNOTATIONS = 110
MAX_FEATURES = 40


class QuoteAssistError(Exception):
    """AI 识图估价输入不合法。"""


SYSTEM_PROMPT = """你是资深机加工工艺工程师兼采购核价工程师。用户会提供 2D/3D 图纸的解析结果（文字标注、技术要求、3D 几何特征、标题栏提取值），可能还会附上 2D 图纸首页图片。请你识别零件参数，并给出工艺路线与工时建议。

【必须遵守】
1. 只依据用户提供的图纸解析文本、3D 几何特征和图纸图片判断，不得编造图纸中不存在的信息；看不清、没有依据或不确定的字段 value 填 null，并在 questions 中列出需人工确认的问题。
2. material_code 必须从「可选材料」的 code 中选择（可结合标题栏、材料牌号、表面处理/用途推断）；surface_treatment 必须从「可选表面处理」的 code 中选择（图纸写“无表面处理/不处理”填 "NONE"）；颜色 color、光泽 gloss 必须是该表面处理支持的选项或 null。
3. tolerance_grade、appearance、category 必须从给定选项的 code 中选择：公差等级 none=无（图纸未标注公差，默认）/ m=中等级 / precision=精密级；外观 STANDARD=常规 / NO_BURR=无毛刺 / NO_SCRATCH=无划伤无磕碰；加工类型 CNC=铣削类 / LATHE=车床轴套类 / SHEET_METAL=钣金折弯类。图纸未标注任何公差要求时填 "none"。
4. process_plan 只能使用「可用工序」中的 process_name，按合理加工顺序给出该零件需要的工序（一般 2~4 道）。为每道工序给出：
   - setup_minutes：装夹/编程/准备时间（分钟，单批一次），参考默认值并按复杂度调整；
   - cycle_minutes：单件节拍时间（分钟/件），参考默认值并按零件尺寸、结构复杂度、公差、材料特性调整；
   - reason：该工序与工时的依据（简短）。
   不要输出「可用工序」之外的工序名，不要给出极端工时（单道工序 setup ≤ 600、cycle ≤ 300）。
5. 重量 weight_kg：有 3D 体积或标题栏重量时按其结果/换算给值；否则仅在能由尺寸合理估算时给值并说明依据，否则 value=null。不要凭空编造。
6. 你不负责计算最终价格，不要输出任何金额、单价或合计；价格由系统确定性成本引擎按计价配置计算。
7. 只输出一个 JSON 对象，不要输出任何其他文字或 Markdown 代码块。

【输出 JSON 结构】
{
  "summary": "总体判断（80 字内，说明依据与主要工艺）",
  "confidence": 0.0 到 1.0 之间的总体置信度,
  "fields": {
    "material_code": {"value": "材料 code 或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "surface_treatment": {"value": "表面处理 code / NONE / null", "color": "颜色或 null", "gloss": "光泽或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "tolerance_grade": {"value": "none / m / precision 或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "appearance": {"value": "STANDARD / NO_BURR / NO_SCRATCH 或 null", "confidence": 0.0~1.0, "reason": "依据"},
    "thread": {"value": true 或 false 或 null, "confidence": 0.0~1.0, "reason": "依据"},
    "weight_kg": {"value": 0.123 或 null, "confidence": 0.0~1.0, "reason": "依据"},
    "category": {"value": "CNC / LATHE / SHEET_METAL 或 null", "confidence": 0.0~1.0, "reason": "依据"}
  },
  "process_plan": [
    {"process_name": "必须来自可用工序", "setup_minutes": 20, "cycle_minutes": 8, "reason": "依据"}
  ],
  "risks": ["影响报价或加工的风险/不确定项"],
  "questions": ["需要采购员或工艺工程师确认的问题"]
}"""


def _render_pdf_first_page(file_bytes: bytes) -> tuple[str | None, str]:
    """把 2D PDF 图纸首页渲染为 JPEG data URL（给多模态模型看）。"""
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(stream=file_bytes, filetype="pdf")
        if doc.page_count <= 0:
            return None, "PDF 没有页面，仅使用解析文本"
        page = doc.load_page(0)
        rect = page.rect
        longest = max(float(rect.width), float(rect.height), 1.0)
        zoom = max(0.8, min(2.6, MAX_IMAGE_SIDE / longest))
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        if max(pix.width, pix.height) > MAX_IMAGE_SIDE:
            scale = MAX_IMAGE_SIDE / max(pix.width, pix.height)
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom * scale, zoom * scale), alpha=False)
        img = pix.tobytes("jpeg", jpg_quality=82)
        return "data:image/jpeg;base64," + base64.b64encode(img).decode(), f"已附加 PDF 首页图片 {pix.width}×{pix.height}"
    except Exception as exc:  # 渲染失败不影响文本解析
        return None, f"PDF 渲染预览图失败（仅用解析文本）：{exc}"


def _render_image(file_bytes: bytes, filename: str) -> tuple[str | None, str]:
    if file_bytes[:4] == b"%PDF":
        return _render_pdf_first_page(file_bytes)
    lower = (filename or "").lower()
    if lower.endswith((".png", ".jpg", ".jpeg", ".webp")):
        if len(file_bytes) > 6 * 1024 * 1024:
            return None, "图片超过 6MB，未发送给模型（仅用解析文本）"
        mime = "image/png" if lower.endswith(".png") else "image/jpeg"
        return f"data:{mime};base64," + base64.b64encode(file_bytes).decode(), "已附加上传的图纸图片"
    return None, "非 PDF/图片文件，未渲染预览图（仅用解析文本与 3D 特征）"


def _load_options(db: Session) -> dict[str, Any]:
    """读取当前计价配置与材料库，作为 AI 的可选范围与校验白名单。"""
    mats = (
        db.execute(select(Material).where(Material.is_active == True).order_by(Material.code))  # noqa: E712
        .scalars()
        .all()
    )
    cfg = load_pricing_config(db, include_inactive=False)
    materials = [
        {
            "code": m.code,
            "name": m.name,
            "group": m.material_group,
            "price_per_kg": float(m.price_per_kg) if m.price_per_kg is not None else None,
        }
        for m in mats
    ]
    tolerances = [
        {"code": t["code"], "name": t["name"], "factor": t["factor"]}
        for t in (cfg.get("tolerances") or [])
    ]
    appearances = [
        {"code": a["code"], "name": a["name"], "factor": a.get("factor", 1)}
        for a in (cfg.get("appearances") or [])
    ]
    surfaces = []
    for s in cfg.get("surfaces") or []:
        surfaces.append(
            {
                "code": s["code"],
                "name": s["name"],
                "per_kg": s.get("per_kg"),
                "min_fee": s.get("min_fee"),
                "colors": list(s.get("colors") or []),
                "glosses": list(s.get("glosses") or []),
                "default_color": s.get("default_color"),
                "default_gloss": s.get("default_gloss"),
            }
        )
    routes: list[dict[str, Any]] = []
    for cat, items in (cfg.get("routes") or {}).items():
        for r in items:
            routes.append(
                {
                    "process_name": r["process_name"],
                    "category": cat,
                    "category_name": CATEGORY_NAMES.get(cat, cat),
                    "hourly_rate": float(r["hourly_rate"]),
                    "default_setup_minutes": float(r["setup_minutes"]),
                    "default_cycle_minutes": float(r["cycle_minutes"]),
                }
            )
    tr = cfg.get("thread_route")
    if tr:
        routes.append(
            {
                "process_name": tr["process_name"],
                "category": "THREAD",
                "category_name": CATEGORY_NAMES.get("THREAD", "攻丝"),
                "hourly_rate": float(tr["hourly_rate"]),
                "default_setup_minutes": float(tr["setup_minutes"]),
                "default_cycle_minutes": float(tr["cycle_minutes"]),
            }
        )
    return {
        "materials": materials,
        "tolerances": tolerances,
        "appearances": appearances,
        "surfaces": surfaces,
        "categories": [
            {"code": c, "name": n} for c, n in CATEGORY_NAMES.items() if c != "THREAD"
        ],
        "routes": routes,
    }


def _trim_annotations(annotations: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for a in annotations or []:
        if not isinstance(a, dict):
            continue
        text = str(a.get("raw_text") or a.get("text") or a.get("normalized_text") or "").strip()
        if not text:
            continue
        atype = str(a.get("annotation_type") or a.get("type") or "TEXT")
        key = (atype, text)
        if key in seen:
            continue
        seen.add(key)
        item: dict[str, Any] = {"type": atype, "text": text[:120]}
        if a.get("normalized_value") is not None:
            item["value"] = a.get("normalized_value")
        if a.get("normalized_text"):
            item["normalized"] = str(a.get("normalized_text"))[:100]
        if a.get("unit"):
            item["unit"] = a.get("unit")
        out.append(item)
        if len(out) >= MAX_ANNOTATIONS:
            break
    return out


def _trim_features(features: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in features or []:
        if not isinstance(f, dict):
            continue
        name = str(f.get("feature_name") or f.get("name") or "").strip()
        ftype = str(f.get("feature_type") or f.get("type") or "").strip()
        val = f.get("value_num") if f.get("value_num") is not None else f.get("value")
        if not name and not ftype:
            continue
        item: dict[str, Any] = {"type": ftype or name}
        if name:
            item["name"] = name[:80]
        if val is not None:
            item["value"] = val
        if f.get("unit"):
            item["unit"] = f.get("unit")
        out.append(item)
        if len(out) >= MAX_FEATURES:
            break
    return out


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


def _text(v: Any) -> str:
    return str(v).strip() if v is not None else ""


def _match_code(raw: str, candidates: dict[str, Any]) -> str | None:
    """把模型输出的名称/牌号归一到选项 code（精确 → 忽略大小写/空格 → 包含匹配）。"""
    if not raw:
        return None
    up = raw.upper().strip()
    if up in candidates:
        return up
    compact = up.replace(" ", "").replace("_", "").replace("-", "")
    for code in candidates:
        c_up = code.upper()
        if c_up.replace(" ", "").replace("_", "").replace("-", "") == compact:
            return code
    # 包含匹配（取最长 code，避免 45# 误匹配 45 之类）
    hits = [code for code in candidates if code.upper() in up or up in code.upper()]
    if hits:
        hits.sort(key=len, reverse=True)
        return hits[0]
    return None


def _match_surface(raw: str, surfaces: dict[str, dict[str, Any]]) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if s in ("无", "无处理", "不处理", "不做处理", "不做表面处理", "无表面处理", "不需要"):
        return "NONE" if "NONE" in surfaces else None
    return _match_code(s, surfaces)


def _match_tolerance(raw: str, tolerances: dict[str, dict[str, Any]]) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if s in tolerances:
        return s
    if any(k in s for k in ("无", "未标注", "未标", "未注明", "无公差", "不要求", "一般公差", "未注公差", "none", "NONE")):
        if "none" in tolerances:
            return "none"
    if "精密" in s or s.lower() in ("f", "precision", "精密级"):
        if "precision" in tolerances:
            return "precision"
    if "中" in s or s.lower() in ("m", "medium", "中等级"):
        if "m" in tolerances:
            return "m"
    return _match_code(s, tolerances)


def _match_appearance(raw: str, appearances: dict[str, dict[str, Any]]) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if s in appearances:
        return s
    if any(k in s for k in ("划伤", "划痕", "刮伤", "磕碰", "NO_SCRATCH")):
        if "NO_SCRATCH" in appearances:
            return "NO_SCRATCH"
    if any(k in s for k in ("毛刺", "飞边", "NO_BURR")):
        if "NO_BURR" in appearances:
            return "NO_BURR"
    if any(k in s for k in ("常规", "标准", "STANDARD")):
        if "STANDARD" in appearances:
            return "STANDARD"
    return _match_code(s, appearances)


def _match_category(raw: str, allowed: list[str]) -> str | None:
    if not raw:
        return None
    s = raw.strip().upper()
    if s in allowed:
        return s
    if "车" in raw or s in ("LATHE", "TURNING"):
        return "LATHE" if "LATHE" in allowed else None
    if "钣金" in raw or "折弯" in raw or s in ("SHEET_METAL", "SHEET"):
        return "SHEET_METAL" if "SHEET_METAL" in allowed else None
    if "铣" in raw or "CNC" in s or "加工中心" in raw:
        return "CNC" if "CNC" in allowed else None
    return None


def _parse_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "1", "yes", "是", "有", "有螺纹", "含螺纹"):
            return True
        if s in ("false", "0", "no", "否", "无", "无螺纹", "不含螺纹"):
            return False
    return None


def _validate_output(raw: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
    """校验并归一化模型输出：所有建议必须落在当前配置/材料库范围内。"""
    mats = {m["code"]: m for m in options["materials"]}
    surfaces = {s["code"]: s for s in options["surfaces"]}
    tolerances = {t["code"]: t for t in options["tolerances"]}
    appearances = {a["code"]: a for a in options["appearances"]}
    cats = [c["code"] for c in options["categories"]]
    routes = {r["process_name"]: r for r in options["routes"]}
    fields = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
    warnings: list[str] = []
    suggestions: dict[str, dict[str, Any]] = {}

    # 材料
    e = _entry(fields, "material_code")
    raw_v = _text(e.get("value"))
    code = _match_code(raw_v, mats) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别材料「{raw_v}」不在材料库中，已忽略")
    suggestions["material_code"] = {
        "value": code,
        "label": f"{mats[code]['name']}（{code}）" if code else None,
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 表面处理
    e = _entry(fields, "surface_treatment")
    raw_v = _text(e.get("value"))
    code = _match_surface(raw_v, surfaces) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别表面处理「{raw_v}」不在配置中，已忽略")
    if code == "NONE":
        color = gloss = None
    else:
        preset = surfaces.get(code) if code else None
        raw_color = _text(e.get("color"))
        raw_gloss = _text(e.get("gloss"))
        color = raw_color if (preset and raw_color in (preset.get("colors") or [])) else None
        gloss = raw_gloss if (preset and raw_gloss in (preset.get("glosses") or [])) else None
        if color is None and preset and preset.get("default_color"):
            color = preset["default_color"]
        if gloss is None and preset and preset.get("default_gloss"):
            gloss = preset["default_gloss"]
    surf_label = None
    if code:
        if code == "NONE":
            surf_label = "表面不做处理"
        else:
            surf_label = surfaces[code]["name"] + (f"（{color or ''}{(' / ' + gloss) if gloss else ''}）" if (color or gloss) else "")
    suggestions["surface_treatment"] = {
        "value": code,
        "label": surf_label,
        "color": color,
        "gloss": gloss,
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 公差等级
    e = _entry(fields, "tolerance_grade")
    raw_v = _text(e.get("value"))
    code = _match_tolerance(raw_v, tolerances) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别公差等级「{raw_v}」无效，已忽略")
    suggestions["tolerance_grade"] = {
        "value": code,
        "label": tolerances[code]["name"] if code else None,
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 外观要求
    e = _entry(fields, "appearance")
    raw_v = _text(e.get("value"))
    code = _match_appearance(raw_v, appearances) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别外观要求「{raw_v}」无效，已忽略")
    suggestions["appearance"] = {
        "value": code,
        "label": appearances[code]["name"] if code else None,
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 螺纹
    e = _entry(fields, "thread")
    tval = _parse_bool(e.get("value"))
    suggestions["thread"] = {
        "value": tval,
        "label": ("有螺纹" if tval else "无螺纹") if tval is not None else None,
        "raw_value": e.get("value"),
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 重量
    e = _entry(fields, "weight_kg")
    w = _num(e.get("value"))
    if w is not None and not (0 < w <= 50000):
        warnings.append(f"AI 估算重量 {w} kg 超出合理范围，已忽略")
        w = None
    suggestions["weight_kg"] = {
        "value": round(w, 4) if w is not None else None,
        "label": f"{round(w, 4)} kg" if w is not None else None,
        "raw_value": e.get("value"),
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 加工类型
    e = _entry(fields, "category")
    raw_v = _text(e.get("value"))
    code = _match_category(raw_v, cats) if raw_v else None
    if raw_v and not code:
        warnings.append(f"AI 识别加工类型「{raw_v}」无效，已忽略")
    suggestions["category"] = {
        "value": code,
        "label": CATEGORY_NAMES.get(code) if code else None,
        "raw_value": raw_v or None,
        "confidence": _conf(e.get("confidence")),
        "reason": _text(e.get("reason"))[:300],
    }

    # 工艺路线与工时
    plan_out: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    raw_plan = raw.get("process_plan") if isinstance(raw.get("process_plan"), list) else []
    for item in raw_plan[:8]:
        if not isinstance(item, dict):
            continue
        raw_name = _text(item.get("process_name"))
        matched = routes.get(raw_name)
        if matched is None and raw_name:
            # 容错：包含匹配（如模型写「CNC 铣削加工」）
            cands = [r for name, r in routes.items() if name and (name in raw_name or raw_name in name)]
            if len(cands) == 1:
                matched = cands[0]
        if matched is None:
            warnings.append(f"AI 建议工序「{raw_name or '未命名'}」不在当前启用的工艺路线中，已忽略")
            continue
        name = matched["process_name"]
        if name in seen_names:
            continue
        seen_names.add(name)
        setup = _num(item.get("setup_minutes"))
        cycle = _num(item.get("cycle_minutes"))
        if setup is None:
            setup = matched["default_setup_minutes"]
        if cycle is None:
            cycle = matched["default_cycle_minutes"]
        setup = round(max(0.0, min(600.0, setup)), 1)
        cycle = round(max(0.0, min(300.0, cycle)), 1)
        plan_out.append(
            {
                "process_name": name,
                "category": matched["category"],
                "category_name": matched["category_name"],
                "hourly_rate": matched["hourly_rate"],
                "setup_minutes": setup,
                "cycle_minutes": cycle,
                "default_setup_minutes": matched["default_setup_minutes"],
                "default_cycle_minutes": matched["default_cycle_minutes"],
                "reason": _text(item.get("reason"))[:300],
            }
        )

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
        "process_plan": plan_out,
        "risks": _str_list(raw.get("risks")),
        "questions": _str_list(raw.get("questions")),
        "warnings": warnings[:8],
    }


def drawing_quote_assist(
    db: Session,
    payload: dict[str, Any],
    image_bytes: bytes | None = None,
    image_name: str | None = None,
) -> dict[str, Any]:
    """AI 识图估价主入口（不做金额计算；返回参数与工艺建议，供前端确认后调用确定性引擎重新估价）。"""
    t0 = time.perf_counter()
    if not isinstance(payload, dict):
        raise QuoteAssistError("payload 必须是 JSON 对象")
    system_prompt, prompt_version = get_effective_prompt(db, "DRAWING_ASSIST")
    options = _load_options(db)

    image_url = None
    image_note = "未提供图纸预览图（仅使用图纸解析文本与 3D 特征）"
    if image_bytes:
        image_url, image_note = _render_image(image_bytes, image_name or "")

    annotations = _trim_annotations(payload.get("annotations"))
    features = _trim_features(payload.get("features"))
    context = {
        "part": payload.get("part") or {},
        "current_spec": payload.get("current_spec") or {},
        "files": payload.get("files") or [],
        "parsed_suggested": payload.get("parsed_suggested") or {},
        "annotations": annotations,
        "features_3d": features,
    }
    options_for_prompt = {
        "materials": options["materials"],
        "surfaces": options["surfaces"],
        "tolerances": options["tolerances"],
        "appearances": options["appearances"],
        "categories": options["categories"],
        "routes": options["routes"],
    }
    user_prompt = (
        "【图纸与零件解析上下文】\n"
        + json.dumps(context, ensure_ascii=False, default=str)
        + "\n\n【可选材料 / 表面处理 / 公差 / 外观 / 加工类型 / 可用工序（只能从中选择）】\n"
        + json.dumps(options_for_prompt, ensure_ascii=False, default=str)
        + "\n\n请综合以上图纸解析信息"
        + ("和附带的图纸图片" if image_url else "")
        + "，输出符合要求的 JSON 建议。"
    )
    snapshot = {
        "part": payload.get("part"),
        "current_spec": payload.get("current_spec"),
        "files": [str((f or {}).get("name") or "")[:120] for f in (payload.get("files") or [])[:20]],
        "annotation_count": len(annotations),
        "feature_count": len(features),
        "has_image": bool(image_url),
        "image_note": image_note,
    }

    result = ai_service.run_task(
        db,
        task_type="DRAWING_QUOTE_ASSIST",
        payload={
            "prompt": user_prompt,
            "system_prompt": system_prompt,
            "snapshot": snapshot,
            "prompt_version": prompt_version,
            "images": [image_url] if image_url else None,
            "max_tokens": 4096,
            "thinking": "disabled",
            "timeout": 120,
        },
        json_mode=True,
    )
    validated = _validate_output(result.output, options)
    validated.update(
        {
            "analysis_id": result.analysis_id,
            "provider": result.provider,
            "model_name": result.model_name,
            "prompt_version": prompt_version,
            "auto_apply": False,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            "image_used": bool(image_url),
            "image_note": image_note,
            "option_meta": {
                "materials": len(options["materials"]),
                "surfaces": len(options["surfaces"]),
                "routes": len(options["routes"]),
                "tolerances": len(options["tolerances"]),
                "appearances": len(options["appearances"]),
            },
        }
    )
    return validated
