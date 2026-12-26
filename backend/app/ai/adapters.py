"""AI/RAG 可插拔适配层。

设计原则（来自技术选型文档）：
- 大模型不得直接编造最终价格；AI 仅用于图纸理解、工艺辅助、数据问答、异常解释等。
- 确定性成本引擎是价格主干，AI 输出必须结构化并要求证据引用。
- 通过适配层替换供应商，避免绑定单一模型 / 向量库。

当前实现：
- MockLLMProvider           占位实现（不产生真实推理）
- OpenAICompatibleProvider  OpenAI 兼容 Chat Completions 接入（默认对接火山方舟豆包大模型）
"""
from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

import requests

from app.core.config import settings


class LLMError(RuntimeError):
    """大模型调用失败（网络 / 鉴权 / 限流 / 服务端错误）。"""


class LLMFormatError(LLMError):
    """大模型返回内容不符合要求的格式（如 json_mode 未返回合法 JSON）。"""


@dataclass
class AiResult:
    """AI 结构化输出统一容器。"""
    task_type: str
    output: dict[str, Any]
    confidence: Optional[float] = None
    provider: str = ""
    model_name: str = ""
    model_version: str = ""
    prompt_version: str = ""
    evidence: list[dict[str, Any]] = field(default_factory=list)
    # 是否允许参与自动决策；最终定价类任务恒为 False
    auto_apply: bool = False
    # 调用状态：SUCCESS / FAILED
    status: str = "SUCCESS"
    usage: dict[str, Any] = field(default_factory=dict)
    latency_ms: Optional[int] = None
    # 落库 ai_analysis 后的记录 ID（由 service 填充）
    analysis_id: str | None = None


class LLMProvider(ABC):
    """大模型服务抽象。实现一个具体 Provider（本地 / 云端 / 混合）。"""

    name: str = "base"

    @abstractmethod
    def complete(
        self,
        *,
        task_type: str,
        prompt: str,
        messages: Optional[list[dict[str, str]]] = None,
        json_mode: bool = False,
        **kwargs: Any,
    ) -> AiResult:
        """调用模型，返回结构化 AiResult。"""


class RAGRetriever(ABC):
    """检索增强生成（RAG）检索器抽象。

    用于历史相似件检索、工艺知识、供应商报价等内部知识召回。
    文档基线要求：原始图纸默认留内网，向量检索仅基于脱敏结构化特征。
    """

    name: str = "base"

    @abstractmethod
    def retrieve(
        self, query: dict[str, Any], top_k: int = 10, **kwargs: Any
    ) -> list[dict[str, Any]]:
        """根据结构化查询返回相似记录，含相似度与来源引用。"""


# ---------------------------------------------------------------------------
# Mock 实现（占位，AI_PROVIDER=mock 时使用）
# ---------------------------------------------------------------------------
class MockLLMProvider(LLMProvider):
    """占位 Provider：不产生真实推理，仅回显结构化空结果，标记待人工确认。"""

    name = "mock"

    def complete(
        self,
        *,
        task_type: str,
        prompt: str,
        messages: Optional[list[dict[str, str]]] = None,
        json_mode: bool = False,
        **kwargs: Any,
    ) -> AiResult:
        return AiResult(
            task_type=task_type,
            output={
                "note": "AI 能力尚未接入，当前为占位结果，请人工确认。",
                "prompt": prompt[:500],
            },
            confidence=None,
            provider=self.name,
            model_name=settings.ai_model_name or "mock",
            prompt_version="mock-v1",
            auto_apply=False,
        )


class MockRAGRetriever(RAGRetriever):
    """占位 Retriever：返回空列表，后续替换为真实向量检索。"""

    name = "mock"

    def retrieve(
        self, query: dict[str, Any], top_k: int = 10, **kwargs: Any
    ) -> list[dict[str, Any]]:
        return []


# ---------------------------------------------------------------------------
# OpenAI 兼容实现（火山方舟豆包 / DeepSeek / Qwen / 本地 vLLM 等）
# ---------------------------------------------------------------------------
_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")


def _strip_code_fence(text: str) -> str:
    t = (text or "").strip()
    if t.startswith("```"):
        t = _FENCE_RE.sub("", t).strip()
    return t


def _extract_json(text: str) -> Any:
    """从模型输出中解析 JSON（兼容 ```json 围栏 / 前后夹杂说明文字）。"""
    t = _strip_code_fence(text)
    try:
        return json.loads(t)
    except Exception:
        pass
    start, end = t.find("{"), t.rfind("}")
    if start >= 0 and end > start:
        return json.loads(t[start : end + 1])
    raise LLMFormatError(f"模型未返回合法 JSON：{t[:200]}")


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI 兼容 Chat Completions Provider。

    适配火山方舟（豆包）、DeepSeek、通义、OpenAI 及本地 vLLM/Ollama（OpenAI 兼容端口）。
    只需要 AI_API_BASE / AI_API_KEY / AI_MODEL_NAME 三项配置。
    """

    def __init__(
        self,
        api_base: str,
        api_key: str,
        model: str,
        *,
        timeout: float = 90.0,
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> None:
        self.api_base = (api_base or "").strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.timeout = timeout
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.name = "ark_doubao" if "volces.com" in self.api_base else "openai_compatible"

    @property
    def chat_url(self) -> str:
        base = self.api_base
        if base.endswith("/chat/completions"):
            return base
        return base + "/chat/completions"

    def _check_config(self) -> None:
        missing = []
        if not self.api_base:
            missing.append("AI_API_BASE")
        if not self.api_key:
            missing.append("AI_API_KEY")
        if not self.model:
            missing.append("AI_MODEL_NAME")
        if missing:
            raise LLMError(f"大模型未配置：缺少 {', '.join(missing)}（请在 backend/.env 中配置）")

    def complete(
        self,
        *,
        task_type: str,
        prompt: str = "",
        messages: Optional[list[dict[str, str]]] = None,
        json_mode: bool = False,
        system_prompt: Optional[str] = None,
        images: Optional[list[str]] = None,
        thinking: Optional[str] = None,
        timeout: Optional[float] = None,
        **kwargs: Any,
    ) -> AiResult:
        self._check_config()
        if messages:
            msgs = [dict(m) for m in messages]
        else:
            msgs = []
            if system_prompt:
                msgs.append({"role": "system", "content": system_prompt})
            if images:
                # 多模态消息：文本 + 图片（data URL 或纯 base64）
                content: list[dict[str, Any]] = [{"type": "text", "text": prompt or ""}]
                for img in images[:3]:
                    url = img if str(img).startswith("data:") else f"data:image/png;base64,{img}"
                    content.append({"type": "image_url", "image_url": {"url": url}})
                msgs.append({"role": "user", "content": content})
            else:
                msgs.append({"role": "user", "content": prompt or ""})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "temperature": kwargs.get("temperature", self.temperature),
            "max_tokens": kwargs.get("max_tokens", self.max_tokens),
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if thinking in ("enabled", "disabled", "auto"):
            payload["thinking"] = {"type": thinking}

        t0 = time.time()
        req_timeout = float(timeout) if timeout else self.timeout
        try:
            resp = requests.post(
                self.chat_url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=req_timeout,
            )
        except requests.Timeout as exc:
            raise LLMError(f"大模型请求超时（>{req_timeout:g}s）") from exc
        except requests.RequestException as exc:
            raise LLMError(f"大模型网络请求失败：{exc}") from exc
        latency_ms = int((time.time() - t0) * 1000)

        if resp.status_code != 200:
            detail = (resp.text or "")[:400]
            hint = {
                401: "API Key 无效或已过期",
                403: "无权限访问该模型",
                404: "模型名称不存在或接口地址有误",
                429: "请求过于频繁或额度不足",
            }.get(resp.status_code, "模型服务返回错误")
            raise LLMError(f"{hint}（HTTP {resp.status_code}）：{detail}")

        try:
            data = resp.json()
            choice = data["choices"][0]
            message = choice.get("message") or {}
            content = message.get("content")
            if content is None:
                content = message.get("reasoning_content") or ""
            if isinstance(content, list):
                content = "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
            content = _strip_code_fence(str(content))
        except Exception as exc:
            raise LLMError(f"大模型响应解析失败：{str(resp.text)[:300]}") from exc

        output: dict[str, Any]
        if json_mode:
            parsed = _extract_json(content)
            if not isinstance(parsed, dict):
                raise LLMFormatError("模型返回的 JSON 不是对象类型")
            output = parsed
        else:
            output = {"text": content}

        return AiResult(
            task_type=task_type,
            output=output,
            confidence=None,
            provider=self.name,
            model_name=self.model,
            model_version=str(data.get("model") or ""),
            prompt_version=str(kwargs.get("prompt_version") or "v1"),
            auto_apply=False,
            status="SUCCESS",
            usage=dict(data.get("usage") or {}),
            latency_ms=latency_ms,
        )


# ---------------------------------------------------------------------------
# 工厂
# ---------------------------------------------------------------------------
_REAL_PROVIDERS = ("openai_compatible", "openai", "ark", "doubao")


def get_llm_provider() -> LLMProvider:
    """按配置返回 LLM Provider：mock 为占位；其余走 OpenAI 兼容真实模型。"""
    provider = (settings.ai_provider or "mock").strip().lower()
    if provider in _REAL_PROVIDERS:
        return OpenAICompatibleProvider(
            api_base=settings.ai_api_base,
            api_key=settings.ai_api_key,
            model=settings.ai_model_name,
            timeout=settings.ai_timeout_s,
            temperature=settings.ai_temperature,
            max_tokens=settings.ai_max_tokens,
        )
    return MockLLMProvider()


def get_rag_retriever() -> RAGRetriever:
    """按配置返回 RAG Retriever。后续在此增加真实检索分支。"""
    store = (settings.rag_vector_store or "mock").strip().lower()
    if store == "mock":
        return MockRAGRetriever()
    # 预留：return PgVectorRetriever(...) / ChromaRetriever(...)
    return MockRAGRetriever()


def ai_provider_info() -> dict[str, Any]:
    """当前 AI 配置概览（供前端展示，不返回密钥）。"""
    provider = (settings.ai_provider or "mock").strip().lower()
    real = provider in _REAL_PROVIDERS
    return {
        "provider": provider,
        "ready": bool(real and settings.ai_api_base and settings.ai_api_key and settings.ai_model_name),
        "api_base": settings.ai_api_base,
        "model_name": settings.ai_model_name,
        "is_mock": not real,
        "vendor": "豆包大模型（火山方舟）" if "volces.com" in (settings.ai_api_base or "") else "",
        "temperature": settings.ai_temperature,
        "max_tokens": settings.ai_max_tokens,
        "timeout_s": settings.ai_timeout_s,
        "prompt_config_hint": "模型连接参数在 backend/.env（AI_PROVIDER / AI_API_BASE / AI_API_KEY / AI_MODEL_NAME 等），修改后需重启后端；提示词可在「AI 配置」页面在线修改并即时生效。",
    }
