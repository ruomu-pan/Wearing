from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from app.agent.state_models import AGENT_STATE_SCHEMA_VERSION


class AgentState(TypedDict, total=False):
    """Checkpoint-safe graph state.

    ORM entities, AsyncSession objects and clients live in AgentContext.
    All values in this TypedDict must be JSON/msgpack-serializable.
    """

    schema_version: str
    run_id: str | None
    thread_id: str | None
    messages: Annotated[list[AnyMessage], add_messages]
    context_messages: list[Any]
    profile: dict[str, Any]
    request: dict[str, Any]
    wardrobe_snapshot: list[dict[str, Any]]
    weather: dict[str, Any]
    temperature_profile: dict[str, Any]
    memory_summary: dict[str, Any]
    dialogue_context: list[dict[str, str]]
    context_manifest: dict[str, Any]
    rag_sources: list[dict[str, Any]]
    rag_hits: list[dict[str, Any]]
    rag_trace: dict[str, Any]
    preferred_styles: list[str]
    candidate_details: dict[str, list[dict[str, Any]]]
    outfits: list[dict[str, Any]]
    purchase_suggestions: list[dict[str, Any]]
    constraint_violations: list[str]
    attempted_signatures: list[str]
    tool_trace: list[dict[str, Any]]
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
