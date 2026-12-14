from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    name: str
    version: str
    description: str
    permission: str
    args_schema: dict[str, Any]
    purpose: str
    side_effect: bool = False
    idempotent: bool = True
    requires_confirmation: bool = False
    planner_visible: bool = True
    timeout_seconds: float = 10.0
    max_output_chars: int = 6000

    def to_planner_dict(self) -> dict[str, Any]:
        return {
            "args": self.args_schema,
            "purpose": self.purpose,
            "permission": self.permission,
            "version": self.version,
            "side_effect": self.side_effect,
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ToolResultEnvelope:
    status: str
    tool: str
    tool_version: str
    duration_ms: float
    data: Any = None
    error_code: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "tool": self.tool,
            "tool_version": self.tool_version,
            "duration_ms": self.duration_ms,
            "data": self.data,
            "error_code": self.error_code,
            "error": self.error,
            "metadata": self.metadata,
        }
