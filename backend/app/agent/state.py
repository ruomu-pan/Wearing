from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    profile: dict[str, Any]
    profile_object: Any
    request: dict[str, Any]
    session: Any
    wardrobe_objects: list[Any]
    weather: dict[str, Any]
    temperature_profile: dict[str, Any]
    wardrobe: list[dict[str, Any]]
    rag_sources: list[dict[str, Any]]
    preferred_styles: set[str]
    candidate_details: dict[str, list[dict[str, Any]]]
    outfits: list[dict[str, Any]]
    purchase_suggestions: list[dict[str, Any]]
    constraint_violations: list[str]
    llm_used: bool
    trace_id: str
    trace: dict[str, Any]
