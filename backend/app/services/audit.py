"""审计日志工具。"""
import uuid
from typing import Any, Optional

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.models.quote import AuditLog


def _safe(data: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """将 UUID / Decimal / datetime 等转为可写入 JSON 列的类型。"""
    if data is None:
        return None
    return jsonable_encoder(data)


def audit(
    db: Session,
    *,
    action: str,
    entity_type: str,
    user_id: Optional[uuid.UUID] = None,
    entity_id: Optional[uuid.UUID] = None,
    before: Optional[dict[str, Any]] = None,
    after: Optional[dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> None:
    ip = None
    ua = None
    if request is not None:
        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before_data=_safe(before),
            after_data=_safe(after),
            ip_address=ip,
            user_agent=ua,
        )
    )
    db.commit()
