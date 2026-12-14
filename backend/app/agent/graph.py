"""Backward-compatible public API for the recommendation graph.

Implementation is split across ``graph_builder`` and ``nodes/*``.
"""

from __future__ import annotations

from app.agent.graph_builder import (
    build_recommendation_graph as build_graph,
)
from app.agent.graph_builder import (
    extract_tool_trace,
    get_recommendation_graph,
    outfit_agent,
    resolve_context as load_context,
    retrieve_knowledge,
    run_outfit_agent,
    serialize_profile,
    serialize_wardrobe_item,
)
from app.agent.nodes.composition import (
    compose_outfits,
    has_usable_candidate as _has_usable_candidate,
    pick_candidate as _pick_candidate,
    repair_outfits,
)
from app.agent.nodes.explanation import (
    explain_outfits,
    fallback_explanations as _fallback_explanations,
)
from app.agent.nodes.scoring import score_candidates
from app.agent.nodes.validation import (
    purchase_advice,
    route_after_validation,
    validate_constraints,
)
from app.services.llm import LLMService

__all__ = [
    "_fallback_explanations",
    "_has_usable_candidate",
    "_pick_candidate",
    "build_graph",
    "compose_outfits",
    "explain_outfits",
    "extract_tool_trace",
    "get_recommendation_graph",
    "load_context",
    "outfit_agent",
    "purchase_advice",
    "repair_outfits",
    "retrieve_knowledge",
    "route_after_validation",
    "run_outfit_agent",
    "score_candidates",
    "serialize_profile",
    "serialize_wardrobe_item",
    "validate_constraints",
    "LLMService",
]
