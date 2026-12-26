"""AI 路由：模型状态、AI 识图估价、通用 AI 分析、AI 问数（自然语言查数据）。"""
import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app.ai.adapters import LLMError, ai_provider_info
from app.ai.price_range import PriceRangeError, ai_price_range
from app.ai.prompt_config import list_prompts, reset_prompt, update_prompt
from app.ai.quote_assist import QuoteAssistError, drawing_quote_assist
from app.ai.service import ai_service
from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.user import User
from app.schemas.schemas import AiPriceRangeRequest, AiPromptUpdate, AiRequest, AiResponse
from app.services.audit import audit

router = APIRouter(prefix="/ai", tags=["ai"])

_AI_ADMIN = ("COST_ADMIN", "ADMIN")


@router.get("/info")
def get_ai_info(user: User = Depends(get_current_user)):
    """当前 AI 配置概览（Provider / 模型 / 是否就绪；不返回密钥）。"""
    return ai_provider_info()


@router.get("/prompts")
def get_ai_prompts(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """AI 提示词配置列表（含内置默认、启用状态、生效版本；所有登录用户可查看）。"""
    return list_prompts(db)


def _prompt_audit_brief(data: dict) -> dict:
    return {
        "code": data.get("code"),
        "version": data.get("version"),
        "is_enabled": data.get("is_enabled"),
        "is_customized": data.get("is_customized"),
        "prompt_chars": len(data.get("system_prompt") or ""),
    }


@router.put("/prompts/{code}")
def save_ai_prompt(
    code: str,
    body: AiPromptUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_AI_ADMIN)),
):
    """保存提示词（仅成本管理员 / 系统管理员）；保存后下一次 AI 调用即时生效。"""
    try:
        before, after = update_prompt(
            db,
            code,
            system_prompt=body.system_prompt,
            is_enabled=body.is_enabled,
            updated_by_name=user.display_name or user.username,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    audit(
        db,
        action="AI_PROMPT_UPDATE",
        entity_type="ai_prompt_config",
        user_id=user.id,
        before=_prompt_audit_brief(before),
        after=_prompt_audit_brief(after),
        request=request,
    )
    return after


@router.post("/prompts/{code}/reset")
def reset_ai_prompt(
    code: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*_AI_ADMIN)),
):
    """恢复内置默认提示词并重新启用（仅成本管理员 / 系统管理员）。"""
    try:
        before, after = reset_prompt(db, code, updated_by_name=user.display_name or user.username)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    audit(
        db,
        action="AI_PROMPT_RESET",
        entity_type="ai_prompt_config",
        user_id=user.id,
        before=_prompt_audit_brief(before),
        after=_prompt_audit_brief(after),
        request=request,
    )
    return after


@router.post("/analyze", response_model=AiResponse)
def analyze(
    body: AiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """通用 AI 分析入口（按 task_type 调用大模型，结果落 ai_analysis）。"""
    try:
        result = ai_service.run_task(
            db,
            task_type=body.task_type,
            drawing_id=body.drawing_id,
            quote_id=body.quote_id,
            payload=body.payload,
        )
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=f"AI 调用失败：{exc}") from exc
    return AiResponse(
        task_type=result.task_type,
        output=result.output,
        provider=result.provider,
        model_name=result.model_name,
        confidence=result.confidence,
        auto_apply=result.auto_apply,
    )


@router.post("/retrieve")
def retrieve(query: dict, user: User = Depends(get_current_user)):
    """RAG 检索相似件 / 历史价格（当前为占位实现）。"""
    return {"results": ai_service.retrieve_similar(query, top_k=query.get("top_k", 10))}


@router.post("/drawing-quote")
def drawing_quote(
    payload: str = Form(..., description="图纸解析上下文 JSON 字符串（零件信息/标注/3D 特征/当前参数）"),
    file: UploadFile | None = File(default=None, description="可选：2D 图纸 PDF/图片，后端渲染首页给多模态模型"),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """AI 识图估价：2D/3D 图纸解析 + 2D 预览图 → 参数建议 + 工艺路线/工时建议。

    AI 只做识图与建议（不计算金额、不使用历史成交价）；前端勾选应用后由确定性成本引擎按计价配置重新估价。
    结果自动写入 ai_analysis（DRAWING_QUOTE_ASSIST），auto_apply 恒为 False。
    """
    try:
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError("payload 必须是 JSON 对象")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"payload 解析失败：{exc}") from exc

    image_bytes = None
    image_name = None
    if file is not None:
        image_bytes = file.file.read()
        image_name = file.filename or ""

    try:
        return drawing_quote_assist(db, data, image_bytes=image_bytes, image_name=image_name)
    except QuoteAssistError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=f"AI 调用失败：{exc}") from exc



@router.post("/price-range")
def price_range(
    body: AiPriceRangeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("BUYER", "COST_ADMIN")),
):
    """AI 估价区间：把 3D/2D 图纸解析参数 JSON 发给大模型，返回整数元参考区间（单件未税）。

    结果写入 ai_analysis（AI_PRICE_RANGE），auto_apply=False，仅作参考，不写业务数据。
    """
    try:
        return ai_price_range(db, body.model_dump())
    except PriceRangeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=f"AI 调用失败：{exc}") from exc
