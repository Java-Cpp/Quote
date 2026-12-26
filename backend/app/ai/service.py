"""AI 分析服务：统一调用入口，结果落库 ai_analysis（成功 / 失败均留痕）。"""
import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.ai.adapters import AiResult, LLMError, get_llm_provider, get_rag_retriever
from app.core.config import settings
from app.models.quote import AiAnalysis


class AiService:
    """业务层 AI 门面。核心调用逻辑与具体模型解耦（通过 LLMProvider 适配层）。"""

    def analyze_drawing_understanding(self, db: Session, drawing_id: uuid.UUID, payload: dict[str, Any]) -> AiResult:
        return self.run_task(db, task_type="DRAWING_UNDERSTANDING", drawing_id=drawing_id, payload=payload)

    def suggest_process(self, db: Session, quote_id: uuid.UUID, payload: dict[str, Any]) -> AiResult:
        return self.run_task(db, task_type="PROCESS_SUGGESTION", quote_id=quote_id, payload=payload)

    def explain_anomaly(self, db: Session, quote_id: uuid.UUID, payload: dict[str, Any]) -> AiResult:
        return self.run_task(db, task_type="ANOMALY_EXPLANATION", quote_id=quote_id, payload=payload)

    def retrieve_similar(self, query: dict[str, Any], top_k: int = 10) -> list[dict[str, Any]]:
        """RAG：相似件 / 历史价格检索。"""
        return get_rag_retriever().retrieve(query, top_k=top_k)

    def run_task(
        self,
        db: Session,
        *,
        task_type: str,
        payload: dict[str, Any],
        drawing_id: Optional[uuid.UUID] = None,
        quote_id: Optional[uuid.UUID] = None,
        json_mode: bool = True,
    ) -> AiResult:
        """调用大模型并写入 ai_analysis；失败时同样落 FAILED 记录后抛出 LLMError。"""
        provider = get_llm_provider()
        prompt = str(payload.get("prompt") or "")
        system_prompt = payload.get("system_prompt")
        snapshot = payload.get("snapshot")
        if not isinstance(snapshot, dict):
            snapshot = {"prompt": prompt[:4000]}
            if system_prompt:
                snapshot["system_prompt"] = str(system_prompt)[:1200]

        images = payload.get("images") or None
        extra_kwargs: dict[str, Any] = {}
        if payload.get("max_tokens"):
            try:
                extra_kwargs["max_tokens"] = int(payload["max_tokens"])
            except Exception:
                pass
        if payload.get("thinking"):
            extra_kwargs["thinking"] = str(payload["thinking"])
        if payload.get("timeout"):
            try:
                extra_kwargs["timeout"] = float(payload["timeout"])
            except Exception:
                pass
        try:
            result = provider.complete(
                task_type=task_type,
                prompt=prompt,
                json_mode=json_mode,
                system_prompt=system_prompt,
                prompt_version=payload.get("prompt_version") or "v1",
                images=images,
                **extra_kwargs,
            )
        except Exception as exc:  # 网络 / 鉴权 / 格式 / 解析等异常
            record = AiAnalysis(
                drawing_id=drawing_id,
                quote_id=quote_id,
                task_type=task_type,
                provider=provider.name,
                model_name=getattr(provider, "model", None) or settings.ai_model_name or provider.name,
                model_version="",
                prompt_version=str(payload.get("prompt_version") or "v1"),
                input_snapshot=snapshot,
                output_json={"error": str(exc)},
                confidence=None,
                status="FAILED",
            )
            db.add(record)
            db.commit()
            if isinstance(exc, LLMError):
                raise
            raise LLMError(str(exc)) from exc

        record = AiAnalysis(
            drawing_id=drawing_id,
            quote_id=quote_id,
            task_type=task_type,
            provider=result.provider or provider.name,
            model_name=result.model_name or getattr(provider, "model", ""),
            model_version=result.model_version or "",
            prompt_version=result.prompt_version or "v1",
            input_snapshot=snapshot,
            output_json=result.output,
            confidence=result.confidence,
            status=result.status or "SUCCESS",
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        result.analysis_id = str(record.id)
        return result


ai_service = AiService()
