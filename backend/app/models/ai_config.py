"""AI 配置模型：系统提示词（可后台维护，未配置或停用时回退内置默认）。"""
from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.base import UUIDPKMixin, TimestampMixin


class AiPromptConfig(Base, UUIDPKMixin, TimestampMixin):
    """单个 AI 任务的系统提示词配置。"""
    __tablename__ = "ai_prompt_configs"

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    # False 时该任务回退内置默认提示词（编辑内容保留，重新启用即生效）
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
