from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


AGENT_STATE_SCHEMA_VERSION = "2.0"


class ContextBudgetReport(BaseModel):
    """Serializable context usage report stored in graph state and traces."""

    max_tokens: int = Field(ge=256)
    used_tokens: int = Field(ge=0)
    threshold_tokens: int = Field(ge=0)
    compressed: bool = False
    sections: dict[str, int] = Field(default_factory=dict)
    trimmed_sections: list[str] = Field(default_factory=list)


class MemorySummary(BaseModel):
    """Rolling conversation summary plus pinned constraints."""

    version: int = 1
    summary: str = ""
    covered_message_id: int | None = None
    pinned_constraints: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ToolTraceEntry(BaseModel):
    tool: str
    round: int = 0
    status: str = "success"
    duration_ms: float | None = None
    error_code: str | None = None


class DurableAgentState(BaseModel):
    """Validates the checkpoint-safe subset of graph state."""

    schema_version: str = AGENT_STATE_SCHEMA_VERSION
    run_id: str | None = None
    thread_id: str | None = None
    request: dict[str, Any] = Field(default_factory=dict)
    profile: dict[str, Any] = Field(default_factory=dict)
    wardrobe_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    weather: dict[str, Any] = Field(default_factory=dict)
    temperature_profile: dict[str, Any] = Field(default_factory=dict)
    preferred_styles: list[str] = Field(default_factory=list)
    rag_sources: list[dict[str, Any]] = Field(default_factory=list)
    rag_trace: dict[str, Any] = Field(default_factory=dict)
    memory_summary: dict[str, Any] = Field(default_factory=dict)
    dialogue_context: list[dict[str, str]] = Field(default_factory=list)
    context_manifest: dict[str, Any] = Field(default_factory=dict)
    tool_trace: list[ToolTraceEntry] = Field(default_factory=list)
    outfits: list[dict[str, Any]] = Field(default_factory=list)
    purchase_suggestions: list[dict[str, Any]] = Field(default_factory=list)
    llm_used: bool = False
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
    ] = "gather_context"
