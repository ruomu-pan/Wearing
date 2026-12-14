from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.checkpoint import checkpointer_manager
from app.agent.graph import get_recommendation_graph, run_outfit_agent
from app.agent.memory.context import prepare_context
from app.agent.memory.store import (
    list_active_memories,
    memory_to_context,
    record_explicit_preferences,
)
from app.core.config import get_settings
from app.db.models import (
    ConversationCheckpointMeta,
    ConversationMessage,
    ConversationRun,
    ConversationThread,
    RecommendationRecord,
    ToolExecutionRecord,
    UsageEvent,
    UserProfile,
    WardrobeItem,
)
from app.domain.schemas import (
    CandidateDetail,
    ChatRecommendationRequest,
    ChatRecommendationResponse,
    OutfitPart,
    OutfitSuggestion,
    PurchaseSuggestion,
    RecommendationResponse,
)
from app.repositories.conversations import (
    claim_thread_run,
    create_thread,
    find_run_by_client_id,
    get_thread,
    list_messages,
    release_thread_run,
)
from app.services.intent import parse_user_request
from app.services.quota import enforce_daily_quota
from app.services.repositories import list_wardrobe_items


logger = logging.getLogger(__name__)


class RecommendationApplicationService:
    def __init__(self) -> None:
        self._active_runs: set[str] = set()

    async def execute(
        self,
        *,
        payload: ChatRecommendationRequest,
        current_user: UserProfile,
        session: AsyncSession,
    ) -> ChatRecommendationResponse:
        wardrobe = await list_wardrobe_items(session, current_user.id)
        if not wardrobe:
            raise HTTPException(
                status_code=400,
                detail="衣橱为空，请先上传衣物",
            )

        thread = await self._resolve_thread(
            session=session,
            payload=payload,
            profile_id=current_user.id,
        )
        await self._release_stale_run(
            session=session,
            thread=thread,
            profile_id=current_user.id,
        )

        if payload.client_message_id:
            existing = await find_run_by_client_id(
                session,
                thread_id=thread.id,
                client_message_id=payload.client_message_id,
            )
            if existing is not None:
                return await self._handle_existing_run(
                    session=session,
                    thread=thread,
                    run=existing,
                    payload=payload,
                    current_user=current_user,
                    wardrobe=wardrobe,
                )

        await enforce_daily_quota(
            session,
            current_user.id,
            "recommendation",
        )
        run_id = uuid.uuid4().hex
        user_message = ConversationMessage(
            thread_id=thread.id,
            profile_id=current_user.id,
            role="user",
            content=payload.message.strip(),
            metadata_json={
                "client_message_id": payload.client_message_id,
                "run_id": run_id,
            },
        )
        session.add(user_message)
        run = ConversationRun(
            id=run_id,
            thread_id=thread.id,
            profile_id=current_user.id,
            client_message_id=payload.client_message_id,
            status="running",
            request_json={},
            parsed_request_json={},
        )
        session.add(run)
        await session.flush()

        claimed = await claim_thread_run(
            session,
            thread_id=thread.id,
            profile_id=current_user.id,
            run_id=run_id,
        )
        if not claimed:
            await session.rollback()
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "thread_run_in_progress",
                    "message": "该会话已有运行中的请求",
                    "active_run_id": thread.active_run_id,
                },
            )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            if payload.client_message_id:
                existing = await find_run_by_client_id(
                    session,
                    thread_id=thread.id,
                    client_message_id=payload.client_message_id,
                )
                if existing is not None:
                    return await self._handle_existing_run(
                        session=session,
                        thread=thread,
                        run=existing,
                        payload=payload,
                        current_user=current_user,
                        wardrobe=wardrobe,
                    )
            raise HTTPException(
                status_code=409,
                detail="请求发生并发冲突，请重试",
            ) from exc

        return await self._run_turn(
            session=session,
            thread=thread,
            run=run,
            user_message=user_message,
            payload=payload,
            current_user=current_user,
            wardrobe=wardrobe,
            resume=False,
        )

    async def _resolve_thread(
        self,
        *,
        session: AsyncSession,
        payload: ChatRecommendationRequest,
        profile_id: int,
    ) -> ConversationThread:
        if payload.thread_id:
            thread = await get_thread(
                session,
                thread_id=payload.thread_id,
                profile_id=profile_id,
            )
            if thread is None:
                raise HTTPException(
                    status_code=404,
                    detail="会话不存在",
                )
            return thread
        title = payload.message.strip()[:48] or "新的穿搭会话"
        return await create_thread(
            session,
            thread_id=uuid.uuid4().hex,
            profile_id=profile_id,
            title=title,
        )

    async def _release_stale_run(
        self,
        *,
        session: AsyncSession,
        thread: ConversationThread,
        profile_id: int,
    ) -> None:
        if not thread.active_run_id:
            return
        if thread.active_run_id in self._active_runs:
            return
        active_run = await session.get(
            ConversationRun,
            thread.active_run_id,
        )
        if (
            active_run is None
            or active_run.profile_id != profile_id
            or active_run.status != "running"
        ):
            await release_thread_run(
                session,
                thread_id=thread.id,
                profile_id=profile_id,
                run_id=thread.active_run_id,
            )
            await session.commit()
            thread.active_run_id = None
            return
        updated_at = active_run.updated_at
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=UTC)
        age_seconds = (
            datetime.now(UTC) - updated_at
        ).total_seconds()
        if age_seconds < get_settings().stale_run_seconds:
            return
        active_run.status = "failed"
        active_run.error_code = "run_lease_expired"
        active_run.error_message = "运行租约已过期，可重新发起请求"
        active_run.updated_at = datetime.now(UTC)
        active_run.finished_at = datetime.now(UTC)
        await release_thread_run(
            session,
            thread_id=thread.id,
            profile_id=profile_id,
            run_id=active_run.id,
        )
        await session.commit()
        thread.active_run_id = None

    async def _handle_existing_run(
        self,
        *,
        session: AsyncSession,
        thread: ConversationThread,
        run: ConversationRun,
        payload: ChatRecommendationRequest,
        current_user: UserProfile,
        wardrobe: list[WardrobeItem],
    ) -> ChatRecommendationResponse:
        if run.status == "completed" and run.result_json:
            return ChatRecommendationResponse.model_validate(
                run.result_json
            )
        if run.id in self._active_runs:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "run_already_active",
                    "message": "该请求仍在运行",
                    "run_id": run.id,
                },
            )
        if not payload.resume:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "run_can_resume",
                    "message": "检测到未完成请求，可携带 resume=true 恢复",
                    "run_id": run.id,
                    "status": run.status,
                },
            )
        if not (run.request_json or {}).get("agent_request"):
            await self._mark_failed(
                session,
                thread_id=thread.id,
                profile_id=current_user.id,
                run_id=run.id,
                error_code="missing_checkpoint_request",
                error_message="运行中没有可恢复的请求快照",
            )
            raise HTTPException(
                status_code=409,
                detail="该请求没有可恢复的 Checkpoint，请新建请求",
            )

        claimed = await claim_thread_run(
            session,
            thread_id=thread.id,
            profile_id=current_user.id,
            run_id=run.id,
        )
        if not claimed and thread.active_run_id != run.id:
            raise HTTPException(
                status_code=409,
                detail="该会话已有其他运行中的请求",
            )
        run.status = "running"
        run.error_code = None
        run.error_message = None
        run.updated_at = datetime.now(UTC)
        await session.commit()
        return await self._run_turn(
            session=session,
            thread=thread,
            run=run,
            user_message=None,
            payload=payload,
            current_user=current_user,
            wardrobe=wardrobe,
            resume=True,
        )

    async def _run_turn(
        self,
        *,
        session: AsyncSession,
        thread: ConversationThread,
        run: ConversationRun,
        user_message: ConversationMessage | None,
        payload: ChatRecommendationRequest,
        current_user: UserProfile,
        wardrobe: list[WardrobeItem],
        resume: bool,
    ) -> ChatRecommendationResponse:
        run_id = run.id
        thread_id = thread.id
        profile_id = current_user.id
        self._active_runs.add(run_id)
        try:
            if resume:
                saved = dict(run.request_json or {})
                agent_request = saved["agent_request"]
                parsed = dict(run.parsed_request_json or {})
                memory_summary = saved.get("memory_summary", {})
                dialogue_context = saved.get(
                    "dialogue_context",
                    [],
                )
                context_manifest = saved.get(
                    "context_manifest",
                    {},
                )
            else:
                if user_message is None:
                    raise RuntimeError(
                        "new run requires a user message"
                    )
                history = await list_messages(
                    session,
                    thread_id=thread_id,
                    profile_id=profile_id,
                    limit=80,
                )
                wardrobe_payload = [
                    {
                        "id": item.id,
                        "name": item.name,
                        "description": (
                            item.metadata_json or {}
                        ).get("description", ""),
                        "category": item.category,
                        "layer_role": item.layer_role,
                    }
                    for item in wardrobe
                ]
                previous_request = (
                    thread.current_request_json
                    or payload.previous_request
                    or {}
                )
                parsed = await parse_user_request(
                    payload.message,
                    wardrobe=wardrobe_payload,
                    history=[
                        {
                            "role": message.role,
                            "content": message.content,
                        }
                        for message in history
                    ],
                    previous_request=previous_request,
                )
                agent_request = {
                    "profile_id": current_user.id,
                    "location": current_user.home_location
                    or "广州, 广东省, 中国",
                    "goal": parsed["goal"],
                    "style_override": parsed["style_override"],
                    "target_date": parsed["target_date"],
                    "exclude_item_ids": parsed.get(
                        "exclude_item_ids",
                        [],
                    ),
                    "required_slots": parsed.get(
                        "required_slots",
                        [],
                    ),
                    "top_k": 5,
                    "max_outfits": 3,
                }
                memory_items = [
                    memory_to_context(item)
                    for item in await list_active_memories(
                        session,
                        current_user.id,
                    )
                ]
                prepared = prepare_context(
                    messages=[
                        {
                            "id": message.id,
                            "role": message.role,
                            "content": message.content,
                        }
                        for message in history
                    ],
                    existing_summary=thread.summary_json,
                    long_term_memories=memory_items,
                    current_request=agent_request,
                )
                memory_summary = prepared.memory_summary
                dialogue_context = prepared.dialogue_context
                context_manifest = prepared.manifest
                run.request_json = {
                    "agent_request": agent_request,
                    "memory_summary": memory_summary,
                    "dialogue_context": dialogue_context,
                    "context_manifest": context_manifest,
                }
                run.parsed_request_json = parsed
                await record_explicit_preferences(
                    session,
                    profile_id=current_user.id,
                    thread_id=thread_id,
                    parsed_request=parsed,
                    source_message_id=user_message.id,
                )
                if prepared.summary_changed:
                    thread.summary_json = prepared.summary_json
                    thread.summary_version = int(
                        prepared.summary_json.get("version") or 0
                    )
                    thread.summary_covered_message_id = (
                        prepared.summary_json.get(
                            "covered_message_id"
                        )
                    )
                thread.current_request_json = parsed
                thread.updated_at = datetime.now(UTC)
                if thread.title == "新的穿搭会话":
                    thread.title = payload.message.strip()[:48]
                await session.commit()

            result = await run_outfit_agent(
                current_user,
                wardrobe,
                agent_request,
                session,
                thread_id=thread.id,
                run_id=run_id,
                checkpointer=checkpointer_manager.get(),
                resume=resume,
                memory_summary=memory_summary,
                dialogue_context=dialogue_context,
                context_manifest=context_manifest,
            )
            response = self._build_response(
                profile_id=current_user.id,
                parsed=parsed,
                result=result,
                thread_id=thread_id,
                run_id=run_id,
            )
            await self._complete_run(
                session=session,
                thread=thread,
                run=run,
                response=response,
                result=result,
                agent_request=agent_request,
            )
            return response
        except asyncio.CancelledError:
            logger.warning(
                "recommendation run cancelled run_id=%s",
                run_id,
            )
            await session.rollback()
            await asyncio.shield(
                self._mark_failed(
                    session,
                    thread_id=thread_id,
                    profile_id=profile_id,
                    run_id=run_id,
                    error_code="request_cancelled",
                    error_message="请求被取消，可使用 resume=true 恢复",
                )
            )
            raise
        except HTTPException as exc:
            await session.rollback()
            await self._mark_failed(
                session,
                thread_id=thread_id,
                profile_id=profile_id,
                run_id=run_id,
                error_code="http_error",
                error_message=str(exc.detail)[:1000],
            )
            raise
        except Exception as exc:
            logger.exception(
                "recommendation run failed run_id=%s",
                run_id,
            )
            await session.rollback()
            await self._mark_failed(
                session,
                thread_id=thread_id,
                profile_id=profile_id,
                run_id=run_id,
                error_code=type(exc).__name__,
                error_message=str(exc)[:1000],
            )
            raise HTTPException(
                status_code=500,
                detail={
                    "code": "recommendation_run_failed",
                    "message": "推荐生成失败，可使用相同 client_message_id 和 resume=true 重试",
                    "run_id": run_id,
                },
            ) from exc
        finally:
            self._active_runs.discard(run_id)

    def _build_response(
        self,
        *,
        profile_id: int,
        parsed: dict[str, Any],
        result: dict[str, Any],
        thread_id: str,
        run_id: str,
    ) -> ChatRecommendationResponse:
        outfits = [
            OutfitSuggestion(
                outfit_id=outfit["outfit_id"],
                parts=[
                    OutfitPart(**part)
                    for part in outfit["parts"]
                ],
                score=outfit["score"],
                explanation=outfit.get("explanation", ""),
                is_fallback=outfit.get(
                    "is_fallback",
                    False,
                ),
                score_breakdown=outfit.get(
                    "score_breakdown",
                    {},
                ),
                citations=outfit.get("citations", []),
            )
            for outfit in result.get("outfits", [])
        ]
        candidates = {
            category: [
                CandidateDetail(**candidate)
                for candidate in values
            ]
            for category, values in result.get(
                "candidate_details",
                {},
            ).items()
        }
        purchase = [
            PurchaseSuggestion(**item)
            for item in result.get(
                "purchase_suggestions",
                [],
            )
        ]
        recommendation = RecommendationResponse(
            profile_id=profile_id,
            weather=result.get("weather", {}),
            temperature_profile=result.get(
                "temperature_profile",
                {},
            ),
            outfits=outfits,
            candidates_by_category=candidates,
            purchase_suggestions=purchase,
            rag_sources=[
                source.get("title", "")
                for source in result.get("rag_sources", [])
            ],
            rag_trace=result.get("rag_trace", {}),
            trace_id=result.get("trace_id", ""),
            llm_used=result.get("llm_used", False),
        )
        return ChatRecommendationResponse(
            parsed_request=parsed,
            recommendation=recommendation,
            thread_id=thread_id,
            run_id=run_id,
            context_manifest=result.get(
                "context_manifest",
                {},
            ),
        )

    async def _complete_run(
        self,
        *,
        session: AsyncSession,
        thread: ConversationThread,
        run: ConversationRun,
        response: ChatRecommendationResponse,
        result: dict[str, Any],
        agent_request: dict[str, Any],
    ) -> None:
        now = datetime.now(UTC)
        response_payload = response.model_dump(mode="json")
        assistant_text = self._assistant_summary(response)
        assistant_message = ConversationMessage(
            thread_id=thread.id,
            profile_id=run.profile_id,
            role="assistant",
            content=assistant_text,
            metadata_json={
                "run_id": run.id,
                "trace_id": result.get("trace_id"),
            },
        )
        session.add(assistant_message)
        session.add(
            RecommendationRecord(
                profile_id=run.profile_id,
                request_json=agent_request,
                response_json=response_payload,
                trace_json={
                    **result.get("trace", {}),
                    "rag_trace": result.get(
                        "rag_trace",
                        {},
                    ),
                    "tool_rounds": result.get(
                        "tool_rounds",
                        0,
                    ),
                    "repair_rounds": result.get(
                        "repair_rounds",
                        0,
                    ),
                    "context_manifest": result.get(
                        "context_manifest",
                        {},
                    ),
                },
            )
        )
        session.add(
            UsageEvent(
                profile_id=run.profile_id,
                action="recommendation",
            )
        )
        for trace in result.get("tool_trace", []):
            session.add(
                ToolExecutionRecord(
                    run_id=run.id,
                    thread_id=thread.id,
                    profile_id=run.profile_id,
                    tool_name=str(
                        trace.get("tool", "unknown")
                    ),
                    tool_version=str(
                        trace.get("tool_version", "1.0")
                    ),
                    status=str(trace.get("status", "success")),
                    round_number=int(trace.get("round", 0)),
                    duration_ms=trace.get("duration_ms"),
                    error_code=trace.get("error_code"),
                    result_summary_json=dict(
                        trace.get("result_summary") or {}
                    ),
                )
            )
        run.status = "completed"
        run.result_json = response_payload
        run.trace_id = result.get("trace_id")
        run.updated_at = now
        run.finished_at = now
        await release_thread_run(
            session,
            thread_id=thread.id,
            profile_id=run.profile_id,
            run_id=run.id,
        )
        thread.updated_at = now
        await self._update_checkpoint_meta(
            session=session,
            thread=thread,
            result=result,
        )
        await session.commit()

    async def _update_checkpoint_meta(
        self,
        *,
        session: AsyncSession,
        thread: ConversationThread,
        result: dict[str, Any],
    ) -> None:
        checkpointer = checkpointer_manager.get()
        latest_checkpoint_id: str | None = None
        if checkpointer is not None:
            try:
                graph = get_recommendation_graph(checkpointer)
                snapshot = await graph.aget_state(
                    {
                        "configurable": {
                            "thread_id": thread.id
                        }
                    }
                )
                latest_checkpoint_id = (
                    snapshot.config.get("configurable", {}).get(
                        "checkpoint_id"
                    )
                )
            except Exception:
                logger.debug(
                    "checkpoint_meta_lookup_failed thread_id=%s",
                    thread.id,
                    exc_info=True,
                )
        payload_bytes = len(
            json.dumps(
                result,
                ensure_ascii=False,
                default=str,
            ).encode("utf-8")
        )
        meta = await session.get(
            ConversationCheckpointMeta,
            thread.id,
        )
        if meta is None:
            meta = ConversationCheckpointMeta(
                thread_id=thread.id,
                profile_id=thread.profile_id,
                latest_checkpoint_id=latest_checkpoint_id,
                payload_bytes=payload_bytes,
            )
            session.add(meta)
        else:
            meta.latest_checkpoint_id = latest_checkpoint_id
            meta.payload_bytes = payload_bytes
            meta.updated_at = datetime.now(UTC)

    def _assistant_summary(
        self,
        response: ChatRecommendationResponse,
    ) -> str:
        rec = response.recommendation
        weather = rec.weather
        return (
            f"已生成 {len(rec.outfits)} 套方案；"
            f"天气 {weather.get('condition', '未知')}，"
            f"{rec.temperature_profile.get('label', '温度待确认')}。"
        )

    async def _mark_failed(
        self,
        session: AsyncSession,
        *,
        thread_id: str,
        profile_id: int,
        run_id: str,
        error_code: str,
        error_message: str,
    ) -> None:
        run = await session.get(ConversationRun, run_id)
        if run is not None and run.profile_id == profile_id:
            run.status = "failed"
            run.error_code = error_code
            run.error_message = error_message
            run.updated_at = datetime.now(UTC)
        await release_thread_run(
            session,
            thread_id=thread_id,
            profile_id=profile_id,
            run_id=run_id,
        )
        await session.commit()


recommendation_service = RecommendationApplicationService()
