from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field, field_validator


class ProfileCreate(BaseModel):
    nickname: str = "默认用户"
    home_location: str | None = None
    height_cm: float | None = None
    weight_kg: float | None = None
    bust_cm: float | None = None
    waist_cm: float | None = None
    hip_cm: float | None = None
    shoe_size: float | None = None
    shoe_size_system: str | None = "EU"
    measurements_consent: bool = False
    explicit_style: str | None = None

    @field_validator("explicit_style")
    @classmethod
    def normalize_style(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ProfileResponse(BaseModel):
    id: int
    email: str | None
    nickname: str
    height_cm: float | None
    weight_kg: float | None
    shoe_size: float | None
    shoe_size_system: str | None
    measurements_available: bool
    home_location: str | None
    measurements_masked: dict[str, str] | None
    explicit_style: str | None
    learned_style_weights: dict[str, float]


class AuthRegister(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    nickname: str = Field(default="新用户", min_length=1, max_length=80)


class AuthLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class AuthResponse(BaseModel):
    profile: ProfileResponse


class ProfileUpdate(BaseModel):
    nickname: str | None = None
    home_location: str | None = None
    explicit_style: str | None = None
    height_cm: float | None = Field(default=None, gt=0, le=300)
    weight_kg: float | None = Field(default=None, gt=0, le=500)
    bust_cm: float | None = Field(default=None, gt=0, le=300)
    waist_cm: float | None = Field(default=None, gt=0, le=300)
    hip_cm: float | None = Field(default=None, gt=0, le=300)
    shoe_size: float | None = Field(default=None, gt=0, le=70)
    shoe_size_system: str | None = None
    measurements_consent: bool | None = None


class WardrobeCreate(BaseModel):
    profile_id: int | None = None
    category: str
    name: str
    style_tags: list[str] = Field(default_factory=list)
    season_tags: list[str] = Field(default_factory=list)
    usage_tags: list[str] = Field(default_factory=list)
    color: str = "中性色"
    formality: int = Field(default=2, ge=1, le=5)
    layer_role: str = "base"
    favorite_score: int = Field(default=3, ge=1, le=5)
    rain_safe: bool = False
    image_path: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class WardrobeResponse(WardrobeCreate):
    id: int
    created_at: datetime


class WardrobeItemUpdate(BaseModel):
    name: str | None = None
    favorite_score: int | None = Field(default=None, ge=1, le=5)
    category: str | None = None
    color: str | None = None
    style_tags: list[str] | None = None
    season_tags: list[str] | None = None
    usage_tags: list[str] | None = None
    layer_role: str | None = None
    rain_safe: bool | None = None


class ClothingVisionResult(BaseModel):
    category: str
    name: str
    style_tags: list[str] = Field(default_factory=list)
    season_tags: list[str] = Field(default_factory=list)
    usage_tags: list[str] = Field(default_factory=list)
    color: str = "中性色"
    formality: int = Field(default=2, ge=1, le=5)
    layer_role: str = "base"
    description: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    rain_safe: bool = False

    @field_validator("color", mode="before")
    @classmethod
    def normalize_color(cls, value: Any) -> str:
        if isinstance(value, list):
            parts = [str(item).strip() for item in value if str(item).strip()]
            return "、".join(parts) or "中性色"
        return str(value).strip() if value is not None else "中性色"

    @field_validator("style_tags", "season_tags", "usage_tags", mode="before")
    @classmethod
    def normalize_vision_tags(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            return [part.strip() for part in value.replace("，", ",").split(",") if part.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    @field_validator("rain_safe", mode="before")
    @classmethod
    def normalize_vision_rain_safe(cls, value: Any) -> bool:
        if isinstance(value, str):
            return value.strip().lower() in {"true", "yes", "1", "是", "可", "适用"}
        return bool(value)


class RecommendationRequest(BaseModel):
    profile_id: int | None = None
    location: str | None = None
    goal: str | None = None
    style_override: str | None = None
    top_k: int = Field(default=5, ge=3, le=10)
    max_outfits: int = Field(default=3, ge=1, le=3)
    season_override: str | None = None


class CandidateDetail(BaseModel):
    item_id: int
    name: str
    score: float
    breakdown: dict[str, float]
    reasons: list[str]
    excluded: bool = False


class OutfitPart(BaseModel):
    layer: str
    item_id: int
    item_name: str
    reasons: list[str]
    image_path: str | None = None
    color: str | None = None
    style_tags: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    chunk_id: int
    title: str
    claim: str = ""
    source: str | None = None


class OutfitSuggestion(BaseModel):
    outfit_id: str
    parts: list[OutfitPart]
    score: float
    explanation: str
    is_fallback: bool = False
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    citations: list[Citation] = Field(default_factory=list)


class PurchaseSuggestion(BaseModel):
    category: str
    title: str = ""
    reason: str
    keywords: list[str]
    style: str = ""
    color: str = ""
    fit_advice: str | None = None
    body_advice: str | None = None
    image_url: str | None = None


class RecommendationResponse(BaseModel):
    profile_id: int
    weather: dict[str, Any]
    temperature_profile: dict[str, Any]
    outfits: list[OutfitSuggestion]
    candidates_by_category: dict[str, list[CandidateDetail]]
    purchase_suggestions: list[PurchaseSuggestion]
    rag_sources: list[str]
    rag_trace: dict[str, Any] = Field(default_factory=dict)
    trace_id: str
    llm_used: bool


class FeedbackCreate(BaseModel):
    profile_id: int | None = None
    recommendation_id: int
    action: str
    outfit_id: str | None = None
    reason: str | None = None


class ChatRecommendationRequest(BaseModel):
    profile_id: int | None = None
    message: str = Field(min_length=1, max_length=500)
    history: list[dict[str, str]] = Field(default_factory=list)
    previous_request: dict[str, Any] | None = None
    thread_id: str | None = Field(default=None, max_length=64)
    client_message_id: str | None = Field(default=None, max_length=80)
    resume: bool = False


class ChatRecommendationResponse(BaseModel):
    parsed_request: dict[str, Any]
    recommendation: "RecommendationResponse"
    thread_id: str | None = None
    run_id: str | None = None
    context_manifest: dict[str, Any] = Field(default_factory=dict)


class FavoriteOutfitCreate(BaseModel):
    profile_id: int | None = None
    outfit_id: str
    name: str | None = None
    outfit: dict[str, Any]


class FavoriteOutfitResponse(BaseModel):
    id: int
    profile_id: int
    outfit_id: str
    name: str | None
    outfit: dict[str, Any]
    created_at: datetime


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=160)


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=160)


class ConversationThreadResponse(BaseModel):
    id: str
    title: str
    status: str
    active_run_id: str | None = None
    current_request: dict[str, Any] = Field(default_factory=dict)
    summary_version: int = 0
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationMessageResponse(BaseModel):
    id: int
    thread_id: str
    role: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConversationRunResponse(BaseModel):
    id: str
    thread_id: str
    client_message_id: str | None = None
    status: str
    parsed_request: dict[str, Any] = Field(default_factory=dict)
    trace_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    result: dict[str, Any] | None = None
    created_at: datetime
    finished_at: datetime | None = None


class ToolExecutionResponse(BaseModel):
    id: int
    run_id: str
    tool_name: str
    tool_version: str
    status: str
    round_number: int
    duration_ms: float | None = None
    error_code: str | None = None
    result_summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    thread: ConversationThreadResponse
    messages: list[ConversationMessageResponse]
    runs: list[ConversationRunResponse]
    tool_executions: list[ToolExecutionResponse]


class MemoryItemResponse(BaseModel):
    id: int
    kind: str
    key: str
    value: dict[str, Any]
    text: str
    confidence: float
    status: str
    expires_at: datetime | None = None
    updated_at: datetime
