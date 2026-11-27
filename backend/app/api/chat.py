from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import run_outfit_agent
from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import UserProfile
from app.domain.schemas import (
    CandidateDetail,
    ChatRecommendationRequest,
    ChatRecommendationResponse,
    OutfitPart,
    OutfitSuggestion,
    PurchaseSuggestion,
    RecommendationResponse,
)
from app.services.intent import parse_user_request
from app.services.repositories import list_wardrobe_items, save_recommendation
from app.services.quota import enforce_daily_quota, record_usage


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/recommendation", response_model=ChatRecommendationResponse)
async def chat_recommendation(
    payload: ChatRecommendationRequest,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    wardrobe = await list_wardrobe_items(session, current_user.id)
    if not wardrobe:
        raise HTTPException(status_code=400, detail="衣橱为空，请先上传衣物")
    await enforce_daily_quota(session, current_user.id, "recommendation")
    wardrobe_payload = [
        {
            "id": item.id,
            "name": item.name,
            "description": (item.metadata_json or {}).get("description", ""),
            "category": item.category,
            "layer_role": item.layer_role,
        }
        for item in wardrobe
    ]
    parsed = await parse_user_request(
        payload.message,
        wardrobe=wardrobe_payload,
        history=payload.history,
        previous_request=payload.previous_request,
    )
    request = {
            "profile_id": current_user.id,
        "location": current_user.home_location or "广州, 广东省, 中国",
        "goal": parsed["goal"],
        "style_override": parsed["style_override"],
        "target_date": parsed["target_date"],
        "exclude_item_ids": parsed["exclude_item_ids"],
        "required_slots": parsed.get("required_slots", []),
        "top_k": 5,
        "max_outfits": 3,
    }
    result = await run_outfit_agent(current_user, wardrobe, request, session)
    await record_usage(session, current_user.id, "recommendation")
    outfits = [
        OutfitSuggestion(
            outfit_id=outfit["outfit_id"],
            parts=[OutfitPart(**part) for part in outfit["parts"]],
            score=outfit["score"],
            explanation=outfit.get("explanation", ""),
            is_fallback=outfit.get("is_fallback", False),
            score_breakdown=outfit.get("score_breakdown", {}),
            citations=outfit.get("citations", []),
        )
        for outfit in result.get("outfits", [])
    ]
    candidates = {
        category: [CandidateDetail(**candidate) for candidate in values]
        for category, values in result.get("candidate_details", {}).items()
    }
    purchase = [PurchaseSuggestion(**item) for item in result.get("purchase_suggestions", [])]
    recommendation = RecommendationResponse(
        profile_id=current_user.id,
        weather=result.get("weather", {}),
        temperature_profile=result.get("temperature_profile", {}),
        outfits=outfits,
        candidates_by_category=candidates,
        purchase_suggestions=purchase,
        rag_sources=[source.get("title", "") for source in result.get("rag_sources", [])],
        rag_trace=result.get("rag_trace", {}),
        trace_id=result.get("trace_id", ""),
        llm_used=result.get("llm_used", False),
    )
    await save_recommendation(
        session,
        current_user.id,
        request,
        recommendation.model_dump(),
        {
            **result.get("trace", {}),
            "rag_trace": result.get("rag_trace", {}),
            "tool_rounds": result.get("tool_rounds", 0),
            "repair_rounds": result.get("repair_rounds", 0),
        },
    )
    return ChatRecommendationResponse(parsed_request=parsed, recommendation=recommendation)
