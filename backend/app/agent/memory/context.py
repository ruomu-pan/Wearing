from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings


_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")


def estimate_tokens(text: str) -> int:
    """Provider-independent conservative token estimate.

    CJK characters are counted individually; ASCII words and punctuation are
    counted by lexical units. The estimate is deterministic for tests and
    budget decisions without downloading a model tokenizer.
    """

    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    remainder = _CJK_RE.sub("", text)
    ascii_units = len(_ASCII_TOKEN_RE.findall(remainder))
    return cjk + ascii_units


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def summarize_history(
    messages: list[dict[str, Any]],
    *,
    max_chars: int,
) -> str:
    """Builds a loss-minimizing deterministic rolling summary.

    User messages are kept in preference to assistant prose because user
    corrections carry constraints. No model call is used, so compression cannot
    introduce new facts or hallucinated preferences.
    """

    if not messages:
        return ""
    lines: list[str] = []
    for message in messages[-16:]:
        role = "用户" if message.get("role") == "user" else "助手"
        content = _normalize_text(str(message.get("content", "")))
        if not content:
            continue
        limit = 180 if role == "用户" else 100
        if len(content) > limit:
            content = content[:limit].rstrip() + "…"
        lines.append(f"{role}：{content}")
    summary = "\n".join(lines)
    if len(summary) > max_chars:
        summary = "…" + summary[-max_chars:]
    return summary


def _pinned_constraints(request: dict[str, Any]) -> dict[str, Any]:
    return {
        "goal": request.get("goal"),
        "style_override": request.get("style_override"),
        "target_date": request.get("target_date"),
        "exclude_item_ids": sorted(
            {
                int(item_id)
                for item_id in request.get("exclude_item_ids", [])
                if str(item_id).isdigit()
            }
        ),
        "required_slots": list(request.get("required_slots", [])),
    }


@dataclass(frozen=True)
class PreparedContext:
    memory_summary: dict[str, Any]
    dialogue_context: list[dict[str, str]]
    manifest: dict[str, Any]
    summary_json: dict[str, Any]
    summary_changed: bool


def prepare_context(
    *,
    messages: list[dict[str, Any]],
    existing_summary: dict[str, Any] | None,
    long_term_memories: list[dict[str, Any]],
    current_request: dict[str, Any],
) -> PreparedContext:
    settings = get_settings()
    existing_summary = dict(existing_summary or {})
    recent_limit = max(2, settings.context_recent_messages)
    max_tokens = max(512, settings.context_max_tokens)
    threshold = int(max_tokens * settings.context_compaction_ratio)
    summary_max_chars = max(200, settings.context_summary_max_chars)

    recent = [
        {
            "id": message.get("id"),
            "role": str(message.get("role", "user")),
            "content": str(message.get("content", "")),
        }
        for message in messages[-recent_limit:]
    ]
    older = messages[:-recent_limit] if len(messages) > recent_limit else []
    full_text = "\n".join(
        str(message.get("content", "")) for message in messages
    )
    full_tokens = estimate_tokens(full_text)
    should_compress = bool(older) or full_tokens > threshold

    version = int(existing_summary.get("version") or 0)
    summary_text = str(existing_summary.get("summary") or "")
    covered_message_id = existing_summary.get("covered_message_id")
    summary_changed = False
    if should_compress:
        source = messages[:-recent_limit] if len(messages) > recent_limit else messages
        prior_summary = ""
        previous_covered = existing_summary.get("covered_message_id")
        first_loaded_id = (
            messages[0].get("id") if messages else None
        )
        if (
            existing_summary.get("summary")
            and previous_covered is not None
            and first_loaded_id is not None
            and int(previous_covered) < int(first_loaded_id)
        ):
            prior_summary = str(existing_summary["summary"])
        incremental = summarize_history(
            source,
            max_chars=summary_max_chars,
        )
        summary_text = "\n".join(
            value for value in (prior_summary, incremental) if value
        )[-summary_max_chars:]
        covered_message_id = (
            source[-1].get("id") if source else covered_message_id
        )
        version += 1
        summary_changed = True

    pinned = _pinned_constraints(current_request)
    compact_memories = [
        {
            "kind": item.get("kind"),
            "key": item.get("key"),
            "text": str(item.get("text", ""))[:240],
            "confidence": float(item.get("confidence", 1.0)),
        }
        for item in long_term_memories[:6]
    ]
    memory_summary = {
        "version": version,
        "summary": summary_text[:summary_max_chars],
        "covered_message_id": covered_message_id,
        "pinned_constraints": pinned,
        "long_term_memories": compact_memories,
        "compressed": should_compress,
        "updated_at": datetime.now(UTC).isoformat(),
    }

    summary_tokens = estimate_tokens(
        memory_summary["summary"]
        + "\n"
        + "\n".join(item["text"] for item in compact_memories)
    )
    pinned_tokens = estimate_tokens(str(pinned))
    dialogue = [
        {
            "role": item["role"],
            "content": item["content"],
        }
        for item in recent
    ]
    dialogue_tokens = estimate_tokens(
        "\n".join(item["content"] for item in dialogue)
    )
    trimmed: list[str] = []
    while dialogue and pinned_tokens + summary_tokens + dialogue_tokens > max_tokens:
        removed = dialogue.pop(0)
        trimmed.append("recent_dialogue")
        dialogue_tokens = estimate_tokens(
            "\n".join(item["content"] for item in dialogue)
        )
    if pinned_tokens + summary_tokens + dialogue_tokens > max_tokens:
        allowed = max(
            120,
            max_tokens - pinned_tokens - dialogue_tokens - 32,
        )
        memory_summary["summary"] = memory_summary["summary"][:allowed]
        summary_tokens = estimate_tokens(memory_summary["summary"])
        trimmed.append("summary")

    used_tokens = pinned_tokens + summary_tokens + dialogue_tokens
    manifest = {
        "max_tokens": max_tokens,
        "threshold_tokens": threshold,
        "used_tokens": used_tokens,
        "compression_ratio": settings.context_compaction_ratio,
        "compressed": should_compress,
        "sections": {
            "pinned_constraints": pinned_tokens,
            "summary": summary_tokens,
            "recent_dialogue": dialogue_tokens,
        },
        "omitted_message_count": len(older),
        "included_message_ids": [
            message.get("id") for message in recent[-len(dialogue):]
        ]
        if dialogue
        else [],
        "summary_version": version,
        "trimmed_sections": sorted(set(trimmed)),
        "token_estimator": "cjk_lexical_v1",
        "budget_utilization": round(
            used_tokens / max_tokens,
            4,
        ),
    }
    summary_json = {
        "version": version,
        "summary": memory_summary["summary"],
        "covered_message_id": covered_message_id,
        "pinned_constraints": pinned,
        "updated_at": memory_summary["updated_at"],
        "compressed": should_compress,
        "last_token_usage": {
            "used": used_tokens,
            "max": max_tokens,
        },
    }
    return PreparedContext(
        memory_summary=memory_summary,
        dialogue_context=dialogue,
        manifest=manifest,
        summary_json=summary_json,
        summary_changed=summary_changed,
    )
