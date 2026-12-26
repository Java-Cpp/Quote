"""AI 估价区间：把 2D/3D 图纸解析出的参数 JSON 交给大模型，输出单件未税单价参考区间。

只做参考区间（整数元、无小数），不写业务数据；每次调用均写入 ai_analysis（AI_PRICE_RANGE）。
"""
from __future__ import annotations

import json
import math
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.adapters import LLMError
from app.ai.prompt_config import get_effective_prompt
from app.ai.service import ai_service
from app.core.config import settings
from app.models.cost_base import Material

PROMPT_VERSION = "price-range-v4"

SYSTEM_PROMPT = """你是机加工采购报价分析师。用户会提供 2D/3D 图纸解析得到的参数 JSON（尺寸、体积/表面积/孔位等 3D 特征、材料/表面处理/技术要求/公差等 2D 标注、当前选用的材料与数量）、原材料单价表、当前计价配置，以及系统确定性成本引擎的试算结果（含总价与成本明细）。

请以**系统确定性引擎试算总价为基准**，结合图纸特征做小幅校准，估算该零件**本批次总价参考区间**（未税，人民币整数元，不要小数点；总价 = 单件未税价 × 数量）：
1. low / high 必须是整数（如 680、750），表示该数量的**总价**而非单件价；low <= high，且均为正整数；
2. 精度要求：以系统试算总价为基准，最终区间**必须尽量落在 [系统试算总价 × 0.9, 系统试算总价 × 1.1] 以内**，并尽量收窄（如 ±5% 内），不要给过宽的区间；
3. 只有当图纸解析 JSON 中有明确证据（如特殊材料、复杂型腔/薄壁、超精密公差、特殊表面处理、明显超出常规的尺寸/工时）时才偏离试算值，并说明依据；没有证据时围绕试算值小幅浮动；
4. 请重点结合 spec 中的公差等级 tolerance_grade（precision 精密级工时/检测成本更高）、外观要求 appearance（NO_SCRATCH 无划伤 / NO_BURR 无毛刺会增加钳工/保护成本）、是否有螺纹 thread（有螺纹时加工费 × 螺纹系数）以及数量 quantity 进行估算；只使用输入 JSON、单价表与计价配置中出现的信息，不编造图纸没有的工艺；信息不足时在 risks 中说明；
5. 不使用历史成交价反推；
6. 只输出一个 JSON 对象，不要输出任何多余文字、代码块或解释，格式：
{"low": 整数, "high": 整数, "confidence": 0.0~1.0, "reason": "不超过120字的定价依据（材料、加工工序/工时、表面处理、批量）", "risks": ["待确认风险，最多3条"]}
"""


class PriceRangeError(Exception):
    """AI 估价区间失败 / 输出无法解析。"""


def _to_int(v: Any) -> int | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        try:
            return int(round(float(v)))
        except Exception:
            return None
    s = str(v).strip().replace("¥", "").replace("￥", "").replace(",", "").replace("元", "").strip()
    if not s:
        return None
    try:
        return int(round(float(s)))
    except Exception:
        return None


def _materials_for_prompt(db: Session) -> list[dict[str, Any]]:
    rows = (
        db.execute(
            select(Material)
            .where(Material.is_active == True)  # noqa: E712
            .order_by(Material.material_group, Material.code)
        )
        .scalars()
        .all()
    )
    return [
        {
            "code": m.code,
            "name": m.name,
            "group": m.material_group,
            "price_per_kg": float(m.price_per_kg) if m.price_per_kg is not None else None,
        }
        for m in rows
    ]


def ai_price_range(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """payload: {parsed: {...2D/3D解析参数JSON...}, spec: {...}, estimate: {...}可选}。"""
    if not isinstance(payload, dict):
        raise PriceRangeError("请求体必须是 JSON 对象")
    system_prompt, prompt_version = get_effective_prompt(db, "PRICE_RANGE")
    parsed = payload.get("parsed")
    if parsed is None:
        raise PriceRangeError("缺少 parsed（3D/2D 图纸解析参数 JSON）")
    if not isinstance(parsed, dict):
        raise PriceRangeError("parsed 必须是 JSON 对象")

    spec = payload.get("spec") if isinstance(payload.get("spec"), dict) else {}
    estimate = payload.get("estimate") if isinstance(payload.get("estimate"), dict) else None
    materials = _materials_for_prompt(db)

    # 当前计价配置参考（材料单价 / 表面处理单价 / 工艺路线时薪与默认工时）
    config_ref: dict[str, Any] = {}
    try:
        from app.services.instant_pricing import load_pricing_config  # 延迟导入避免循环依赖

        cfg = load_pricing_config(db, include_inactive=False)
        code = str(spec.get("material_code") or "").strip().upper()
        mat_row = next((m for m in materials if str(m.get("code") or "").upper() == code), None)
        if mat_row:
            config_ref["selected_material"] = mat_row
        st_code = str(spec.get("surface_treatment") or "NONE")
        surf = next((x for x in (cfg.get("surfaces") or []) if x.get("code") == st_code), None)
        if surf:
            config_ref["selected_surface"] = {
                "code": surf.get("code"),
                "name": surf.get("name"),
                "per_kg": surf.get("per_kg"),
                "min_fee": surf.get("min_fee"),
            }
        cat = str(spec.get("category") or "CNC")
        routes = (cfg.get("routes") or {}).get(cat) or []
        config_ref["process_routes"] = [
            {
                "process_name": r.get("process_name"),
                "hourly_rate": r.get("hourly_rate"),
                "setup_minutes": r.get("setup_minutes"),
                "cycle_minutes": r.get("cycle_minutes"),
            }
            for r in routes
        ]
    except Exception:
        config_ref = {}

    # 控制送模体量：只保留与估价相关的解析字段，去掉超长原始文本
    parsed_compact = {
        "files": parsed.get("files"),
        "dims": parsed.get("dims"),
        "volume_mm3": parsed.get("volume_mm3"),
        "surface_area_mm2": parsed.get("surface_area_mm2"),
        "annotations": parsed.get("annotations"),
        "features": parsed.get("features"),
        "parsed_suggested": parsed.get("parsed_suggested"),
    }
    parsed_json = json.dumps(parsed_compact, ensure_ascii=False, default=str)
    if len(parsed_json) > 20000:
        parsed_json = parsed_json[:20000] + "…(已截断)"

    est_brief = None
    if estimate:
        est_brief = {
            "quantity": estimate.get("quantity"),
            "unit_price": estimate.get("unit_price"),
            "total_price": estimate.get("total_price"),
            "unit_price_low": estimate.get("unit_price_low"),
            "unit_price_high": estimate.get("unit_price_high"),
            "breakdown": [
                {"cost_type": b.get("cost_type"), "description": b.get("description"), "amount": b.get("amount")}
                for b in (estimate.get("breakdown") or [])[:12]
                if isinstance(b, dict)
            ],
        }

    user_prompt = (
        "【3D/2D 图纸解析参数 JSON】\n"
        + parsed_json
        + "\n\n【当前参数（重点参考 material_code 材料、surface_treatment 表面处理、tolerance_grade 公差等级 none=无(图纸未标注)/m=中等级/precision=精密级、appearance 外观要求 STANDARD/NO_BURR/NO_SCRATCH、thread 是否有螺纹、quantity 数量）】\n"
        + json.dumps(spec, ensure_ascii=False, default=str)
        + "\n\n【原材料单价表（元/kg）】\n"
        + json.dumps(materials, ensure_ascii=False, default=str)
        + ("\n\n【当前计价配置参考（选中材料 / 表面处理 / 工艺路线默认时薪与工时）】\n" + json.dumps(config_ref, ensure_ascii=False, default=str) if config_ref else "")
        + ("\n\n【系统确定性成本引擎试算参考（基准；请以此为锚并尽量落在 ±10% 内）】\n" + json.dumps(est_brief, ensure_ascii=False, default=str) if est_brief else "")
        + "\n\n请据此给出该零件本批次未税总价参考区间（整数、无小数点；总价 = 单件未税价 × 数量；以试算总价为基准尽量控制在 ±10% 内并收窄）。"
    )

    snapshot = {
        "spec": spec,
        "file_count": len(parsed.get("files") or []) if isinstance(parsed.get("files"), list) else None,
        "annotation_count": len(parsed.get("annotations") or []) if isinstance(parsed.get("annotations"), list) else None,
        "feature_count": len(parsed.get("features") or []) if isinstance(parsed.get("features"), list) else None,
        "has_estimate": bool(estimate),
        "parsed_json_chars": len(parsed_json),
    }

    t0 = time.perf_counter()
    try:
        result = ai_service.run_task(
            db,
            task_type="AI_PRICE_RANGE",
            payload={
                "prompt": user_prompt,
                "system_prompt": system_prompt,
                "snapshot": snapshot,
                "prompt_version": prompt_version,
                "max_tokens": 1024,
                "thinking": "disabled",
                "timeout": 90,
            },
            json_mode=True,
        )
    except LLMError as exc:
        raise PriceRangeError(f"AI 调用失败：{exc}") from exc

    out = result.output if isinstance(result.output, dict) else {}
    low = _to_int(out.get("low", out.get("low_price", out.get("min"))))
    high = _to_int(out.get("high", out.get("high_price", out.get("max"))))
    if low is None or high is None:
        raise PriceRangeError(f"AI 返回的区间格式无效：{str(out)[:200]}")
    if low > high:
        low, high = high, low
    low = max(1, low)
    high = max(low, min(high, 10_000_000))

    # 精度收敛：若系统已有确定性试算总价，将 AI 区间限制在其 ±10% 内（尽量不超过 10% 误差）
    base_total: int | None = None
    raw_low, raw_high = low, high
    clamped = False
    if estimate:
        base_val = estimate.get("total_price")
        if base_val is None and estimate.get("unit_price") is not None:
            try:
                qty = int(spec.get("quantity") or estimate.get("quantity") or 1)
                base_val = float(estimate.get("unit_price")) * max(1, qty)
            except Exception:
                base_val = None
        if base_val is not None:
            try:
                bf = float(base_val)
                if bf > 0:
                    base_total = int(round(bf))
                    lo_lim = max(1, int(math.ceil(bf * 0.9)))
                    hi_lim = max(lo_lim, int(math.floor(bf * 1.1)))
                    if raw_high < lo_lim or raw_low > hi_lim:
                        low, high = lo_lim, hi_lim
                        clamped = True
                    else:
                        nlow = max(raw_low, lo_lim)
                        nhigh = min(raw_high, hi_lim)
                        if (nlow, nhigh) != (raw_low, raw_high):
                            clamped = True
                        low, high = min(nlow, nhigh), max(nlow, nhigh)
            except Exception:
                base_total = None

    conf = out.get("confidence")
    try:
        conf = max(0.0, min(1.0, float(conf))) if conf is not None else None
    except Exception:
        conf = None
    reason = str(out.get("reason") or out.get("summary") or "").strip()[:400]
    risks_raw = out.get("risks") or out.get("questions") or []
    risks = [str(x).strip() for x in risks_raw if str(x).strip()][:5] if isinstance(risks_raw, list) else []

    return {
        "low": low,
        "high": high,
        "confidence": conf,
        "reason": reason,
        "risks": risks,
        "reference_total": base_total,
        "clamped_to_10pct": clamped,
        "unit": "元（本批次总价，未税，整数区间，相对系统试算 ±10% 内）",
        "provider": result.provider,
        "model_name": result.model_name or settings.ai_model_name,
        "prompt_version": prompt_version,
        "analysis_id": result.analysis_id,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "auto_apply": False,
    }
