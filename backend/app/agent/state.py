from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    profile: dict[str, Any]
    profile_object: Any
    request: dict[str, Any]
    session: Any
    wardrobe_objects: list[Any]
    weather: dict[str, Any]
    temperature_profile: dict[str, Any]
    wardrobe: list[dict[str, Any]]
    rag_sources: list[dict[str, Any]]
    rag_hits: list[dict[str, Any]]
    rag_trace: dict[str, Any]
    preferred_styles: set[str]
    candidate_details: dict[str, list[dict[str, Any]]]
    outfits: list[dict[str, Any]]
    purchase_suggestions: list[dict[str, Any]]
    constraint_violations: list[str]
    attempted_signatures: list[str]
    tool_rounds: int
    repair_rounds: int
    route: Literal[
        "gather_context",
        "tools",
        "finalize_context",
        "score",
        "compose",
        "validate",
        "repair",
        "purchase",
        "explain",
        "end",
    ]
    llm_used: bool
    trace_id: str
    trace: dict[str, Any]
