from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AgentContext:
    """Run-scoped dependencies injected into tools and subgraphs."""

    session: Any
    profile_id: int
