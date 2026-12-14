from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AgentContext:
    """Dependencies injected at runtime and excluded from checkpoints."""

    session: Any
    profile_id: int
    thread_id: str | None = None
    run_id: str | None = None
