from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def naive_utcnow() -> datetime:
    """UTC value for legacy TIMESTAMP WITHOUT TIME ZONE columns."""

    return datetime.now(UTC).replace(tzinfo=None)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str | None] = mapped_column(
        String(320), nullable=True, unique=True, index=True
    )
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    nickname: Mapped[str] = mapped_column(String(80), default="默认用户")
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    bust_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    waist_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    hip_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    shoe_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    shoe_size_system: Mapped[str | None] = mapped_column(String(16), default="EU")
    measurements_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    home_location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    explicit_style: Mapped[str | None] = mapped_column(String(120), nullable=True)
    learned_style_weights: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=naive_utcnow)

    wardrobe_items: Mapped[list["WardrobeItem"]] = relationship(back_populates="profile")


class WardrobeItem(Base):
    __tablename__ = "wardrobe_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id"))
    category: Mapped[str] = mapped_column(String(24), index=True)
    name: Mapped[str] = mapped_column(String(120))
    style_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    season_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    usage_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    color: Mapped[str] = mapped_column(String(40), default="中性色")
    formality: Mapped[int] = mapped_column(Integer, default=2)  # 1=休闲 5=正式
    layer_role: Mapped[str] = mapped_column(String(24), default="base")
    favorite_score: Mapped[int] = mapped_column(Integer, default=3)
    rain_safe: Mapped[bool] = mapped_column(Boolean, default=False)
    image_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=naive_utcnow)

    profile: Mapped["UserProfile"] = relationship(back_populates="wardrobe_items")


class RecommendationRecord(Base):
    __tablename__ = "recommendation_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id"))
    request_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    trace_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=naive_utcnow)


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id"))
    recommendation_id: Mapped[int | None] = mapped_column(
        ForeignKey("recommendation_records.id"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(24))  # liked / rejected / regenerated
    outfit_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=naive_utcnow)


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(255))
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    embedding: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    embedding_v2: Mapped[list[float] | None] = mapped_column(
        Vector(512).with_variant(JSON, "sqlite"),
        nullable=True,
    )
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=naive_utcnow)


class FavoriteOutfit(Base):
    __tablename__ = "favorite_outfits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id"), index=True)
    outfit_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    outfit_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=naive_utcnow)


class UsageEvent(Base):
    __tablename__ = "usage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id"), index=True)
    action: Mapped[str] = mapped_column(String(40), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=naive_utcnow, index=True)


class ConversationThread(Base):
    __tablename__ = "conversation_threads"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("user_profiles.id"),
        index=True,
    )
    title: Mapped[str] = mapped_column(String(160), default="新的穿搭会话")
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    active_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_request_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    summary_version: Mapped[int] = mapped_column(Integer, default=0)
    summary_covered_message_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_threads.id"),
        index=True,
    )
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("user_profiles.id"),
        index=True,
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        index=True,
    )


class ConversationRun(Base):
    __tablename__ = "conversation_runs"
    __table_args__ = (
        UniqueConstraint(
            "thread_id",
            "client_message_id",
            name="uq_conversation_run_client_message",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_threads.id"),
        index=True,
    )
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("user_profiles.id"),
        index=True,
    )
    client_message_id: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        default="running",
        index=True,
    )
    request_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    parsed_request_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class ToolExecutionRecord(Base):
    __tablename__ = "tool_execution_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_runs.id"),
        index=True,
    )
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_threads.id"),
        index=True,
    )
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("user_profiles.id"),
        index=True,
    )
    tool_name: Mapped[str] = mapped_column(String(80))
    tool_version: Mapped[str] = mapped_column(String(20), default="1.0")
    status: Mapped[str] = mapped_column(String(24), default="success")
    round_number: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        index=True,
    )


class MemoryItem(Base):
    __tablename__ = "memory_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("user_profiles.id"),
        index=True,
    )
    thread_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversation_threads.id"),
        nullable=True,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(32), index=True)
    key: Mapped[str] = mapped_column(String(80), index=True)
    value_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    text: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    source_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversation_messages.id"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )


class ConversationCheckpointMeta(Base):
    """Tracks checkpoint thread ownership and size metadata."""

    __tablename__ = "conversation_checkpoint_meta"

    thread_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_threads.id"),
        primary_key=True,
    )
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("user_profiles.id"),
        index=True,
    )
    latest_checkpoint_id: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
    )
    payload_bytes: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )
