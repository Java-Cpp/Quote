"""AI 配置：系统提示词的后台维护（数据库覆盖 + 内置默认回退）。

- 每个 AI 任务对应一条提示词配置（ask_sql / ask_summary / price_range / drawing_assist）；
- 未初始化、被停用或内容为空时回退代码内置默认提示词；
- 保存后立即生效（下一次 AI 调用即读取最新内容），并在 ai_analysis.prompt_version 中留存版本号。
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ai_config import AiPromptConfig

MAX_PROMPT_LEN = 30000

# 提示词注册表：顺序即页面展示顺序
PROMPT_SPECS: list[dict[str, str]] = [
    {
        "code": "PRICE_RANGE",
        "name": "AI 区间总价",
        "description": "「AI 区间总价」列的「AI 识图估价」：根据 3D/2D 图纸解析 JSON、当前参数与系统试算，生成该批次整数的未税总价参考区间（服务端会强制收敛到试算总价的 ±10%）。",
        "base_version": "price-range-v4",
    },
    {
        "code": "DRAWING_ASSIST",
        "name": "AI 识图工艺建议",
        "description": "根据图纸解析结果（必要时附 2D 首页图）识别材料 / 表面处理 / 公差 / 外观 / 螺纹等参数，并给出工艺路线与工时建议（不输出金额）。",
        "base_version": "drawing-quote-v1",
    },
]

_SPEC_BY_CODE = {s["code"]: s for s in PROMPT_SPECS}
_table_ready = False


def _default_prompt(code: str) -> str:
    """内置默认提示词（从各业务模块懒加载，避免循环导入）。"""
    if code == "PRICE_RANGE":
        from app.ai.price_range import SYSTEM_PROMPT

        return SYSTEM_PROMPT
    if code == "DRAWING_ASSIST":
        from app.ai.quote_assist import SYSTEM_PROMPT

        return SYSTEM_PROMPT
    raise KeyError(f"未知的 AI 提示词编码：{code}")


def _ensure_table(db: Session) -> None:
    global _table_ready
    if _table_ready:
        return
    AiPromptConfig.__table__.create(bind=db.get_bind(), checkfirst=True)
    _table_ready = True


def ensure_prompts(db: Session) -> list[AiPromptConfig]:
    """确保四类提示词在数据库中各有一行（缺则按内置默认补齐）。"""
    _ensure_table(db)
    rows = db.execute(select(AiPromptConfig)).scalars().all()
    by_code = {r.code: r for r in rows}
    created = False
    for spec in PROMPT_SPECS:
        if spec["code"] not in by_code:
            row = AiPromptConfig(
                code=spec["code"],
                name=spec["name"],
                description=spec["description"],
                system_prompt=_default_prompt(spec["code"]),
                is_enabled=True,
                version=1,
            )
            db.add(row)
            by_code[spec["code"]] = row
            created = True
    if created:
        db.commit()
    return [by_code[s["code"]] for s in PROMPT_SPECS]


def prompt_version(code: str, row: AiPromptConfig | None) -> str:
    base = (_SPEC_BY_CODE.get(code) or {}).get("base_version") or code
    if row is None or not row.is_enabled:
        return base
    try:
        customized = (row.system_prompt or "").strip() != _default_prompt(code).strip()
    except Exception:
        customized = True
    return f"{base}-cfg{int(row.version or 1)}" if customized else base


def _serialize(row: AiPromptConfig) -> dict[str, Any]:
    spec = _SPEC_BY_CODE.get(row.code) or {}
    default = _default_prompt(row.code)
    effective = (row.system_prompt or "").strip() if row.is_enabled else default
    customized = bool(effective) and effective != default.strip()
    return {
        "code": row.code,
        "name": spec.get("name") or row.name,
        "description": spec.get("description") or row.description,
        "system_prompt": row.system_prompt,
        "default_prompt": default,
        "is_enabled": bool(row.is_enabled),
        "is_customized": customized,
        "version": int(row.version or 1),
        "effective_version": prompt_version(row.code, row),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by_name": row.updated_by_name,
        "max_length": MAX_PROMPT_LEN,
    }


def list_prompts(db: Session) -> list[dict[str, Any]]:
    return [_serialize(r) for r in ensure_prompts(db)]


def get_effective_prompt(db: Session, code: str) -> tuple[str, str]:
    """返回 (system_prompt, prompt_version)：优先数据库启用中的自定义提示词，否则内置默认。

    只读查询，不创建配置行、不提交事务；表不存在或查询异常时安全回退内置默认。
    """
    default = _default_prompt(code)
    base = (_SPEC_BY_CODE.get(code) or {}).get("base_version") or code
    try:
        _ensure_table(db)
        row = db.execute(
            select(AiPromptConfig).where(AiPromptConfig.code == code)
        ).scalars().first()
    except Exception:
        return default, base
    if row is not None and row.is_enabled and (row.system_prompt or "").strip():
        return row.system_prompt, prompt_version(code, row)
    return default, base


def _get_row(db: Session, code: str) -> AiPromptConfig:
    if code not in _SPEC_BY_CODE:
        raise KeyError(f"未知的 AI 提示词编码：{code}")
    ensure_prompts(db)
    row = db.execute(select(AiPromptConfig).where(AiPromptConfig.code == code)).scalars().first()
    if row is None:
        raise KeyError(f"AI 提示词不存在：{code}")
    return row


def update_prompt(
    db: Session,
    code: str,
    *,
    system_prompt: str,
    is_enabled: bool,
    updated_by_name: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """更新提示词配置；返回 (before, after) 用于审计。"""
    row = _get_row(db, code)
    before = _serialize(row)
    text = (system_prompt or "").strip()
    if not text:
        raise ValueError("提示词不能为空")
    if len(text) > MAX_PROMPT_LEN:
        raise ValueError(f"提示词过长（{len(text)} 字），最多 {MAX_PROMPT_LEN} 字")
    row.system_prompt = text
    row.is_enabled = bool(is_enabled)
    row.version = int(row.version or 1) + 1
    row.updated_by_name = updated_by_name
    db.flush()
    db.expire(row)
    after = _serialize(row)
    return before, after


def reset_prompt(
    db: Session, code: str, *, updated_by_name: str | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """恢复内置默认提示词并重新启用。"""
    row = _get_row(db, code)
    before = _serialize(row)
    row.system_prompt = _default_prompt(code)
    row.is_enabled = True
    row.version = int(row.version or 1) + 1
    row.updated_by_name = updated_by_name
    db.flush()
    db.expire(row)
    after = _serialize(row)
    return before, after
