from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import run_outfit_agent
from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import UserProfile
from app.domain.schemas import (
    CandidateDetail,
    OutfitPart,
    OutfitSuggestion,
    PurchaseSuggestion,
    RecommendationRequest,
    RecommendationResponse,
)
from app.services.repositories import list_wardrobe_items, save_recommendation
from app.services.quota import enforce_daily_quota, record_usage


router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.post("", response_model=RecommendationResponse)
async def recommend(
    payload: RecommendationRequest,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    wardrobe = await list_wardrobe_items(session, current_user.id)
    await enforce_daily_quota(session, current_user.id, "recommendation")
    request_data = payload.model_dump(exclude={"profile_id"})
    request_data["location"] = (
        payload.location or current_user.home_location or "广州, 广东省, 中国"
    )
    result = await run_outfit_agent(
        profile=current_user,
        wardrobe=wardrobe,
        request=request_data,
        session=session,
    )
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
    trace_id = result.get("trace_id", "")
    rag_sources = [item.get("title", "") for item in result.get("rag_sources", [])]

    response_payload = {
        "profile_id": current_user.id,
        "weather": result.get("weather", {}),
        "temperature_profile": result.get("temperature_profile", {}),
        "outfits": [outfit.model_dump() for outfit in outfits],
        "candidates_by_category": {key: [item.model_dump() for item in value] for key, value in candidates.items()},
        "purchase_suggestions": [item.model_dump() for item in purchase],
        "rag_sources": rag_sources,
        "rag_trace": result.get("rag_trace", {}),
        "trace_id": trace_id,
        "llm_used": result.get("llm_used", False),
    }
    await save_recommendation(
        session,
        current_user.id,
        request_data,
        response_payload,
        {
            **result.get("trace", {}),
            "rag_trace": result.get("rag_trace", {}),
            "tool_rounds": result.get("tool_rounds", 0),
            "repair_rounds": result.get("repair_rounds", 0),
        },
    )
    await record_usage(session, current_user.id, "recommendation")
    return RecommendationResponse(**response_payload)
