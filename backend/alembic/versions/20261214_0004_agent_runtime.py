"""Add persistent conversation, tool trace and memory tables.

Revision ID: 20261214_0004
Revises: 20261125_0003
"""

from alembic import op
import sqlalchemy as sa


revision = "20261214_0004"
down_revision = "20261125_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 0001 intentionally uses Base.metadata.create_all(). On a brand-new
    # database that baseline sees the current models and already creates these
    # tables; on existing databases only this migration creates them.
    existing_tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "conversation_threads" in existing_tables:
        return
    op.create_table(
        "conversation_threads",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("user_profiles.id"),
            nullable=False,
        ),
        sa.Column(
            "title",
            sa.String(length=160),
            nullable=False,
            server_default="新的穿搭会话",
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="active",
        ),
        sa.Column("active_run_id", sa.String(length=64), nullable=True),
        sa.Column("current_request_json", sa.JSON(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("summary_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary_covered_message_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_conversation_threads_profile_id",
        "conversation_threads",
        ["profile_id"],
    )
    op.create_index(
        "ix_conversation_threads_status",
        "conversation_threads",
        ["status"],
    )

    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "thread_id",
            sa.String(length=64),
            sa.ForeignKey("conversation_threads.id"),
            nullable=False,
        ),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("user_profiles.id"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_conversation_messages_thread_id",
        "conversation_messages",
        ["thread_id"],
    )
    op.create_index(
        "ix_conversation_messages_profile_id",
        "conversation_messages",
        ["profile_id"],
    )
    op.create_index(
        "ix_conversation_messages_created_at",
        "conversation_messages",
        ["created_at"],
    )

    op.create_table(
        "conversation_runs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "thread_id",
            sa.String(length=64),
            sa.ForeignKey("conversation_threads.id"),
            nullable=False,
        ),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("user_profiles.id"),
            nullable=False,
        ),
        sa.Column("client_message_id", sa.String(length=80), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="running",
        ),
        sa.Column("request_json", sa.JSON(), nullable=False),
        sa.Column("parsed_request_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "thread_id",
            "client_message_id",
            name="uq_conversation_run_client_message",
        ),
    )
    op.create_index(
        "ix_conversation_runs_thread_id",
        "conversation_runs",
        ["thread_id"],
    )
    op.create_index(
        "ix_conversation_runs_profile_id",
        "conversation_runs",
        ["profile_id"],
    )
    op.create_index(
        "ix_conversation_runs_status",
        "conversation_runs",
        ["status"],
    )

    op.create_table(
        "tool_execution_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(length=64),
            sa.ForeignKey("conversation_runs.id"),
            nullable=False,
        ),
        sa.Column(
            "thread_id",
            sa.String(length=64),
            sa.ForeignKey("conversation_threads.id"),
            nullable=False,
        ),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("user_profiles.id"),
            nullable=False,
        ),
        sa.Column("tool_name", sa.String(length=80), nullable=False),
        sa.Column("tool_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="success"),
        sa.Column("round_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("input_hash", sa.String(length=64), nullable=True),
        sa.Column("result_summary_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_tool_execution_records_run_id",
        "tool_execution_records",
        ["run_id"],
    )
    op.create_index(
        "ix_tool_execution_records_thread_id",
        "tool_execution_records",
        ["thread_id"],
    )
    op.create_index(
        "ix_tool_execution_records_profile_id",
        "tool_execution_records",
        ["profile_id"],
    )
    op.create_index(
        "ix_tool_execution_records_created_at",
        "tool_execution_records",
        ["created_at"],
    )

    op.create_table(
        "memory_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("user_profiles.id"),
            nullable=False,
        ),
        sa.Column(
            "thread_id",
            sa.String(length=64),
            sa.ForeignKey("conversation_threads.id"),
            nullable=True,
        ),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("value_json", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column(
            "source_message_id",
            sa.Integer(),
            sa.ForeignKey("conversation_messages.id"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_memory_items_profile_id", "memory_items", ["profile_id"])
    op.create_index("ix_memory_items_thread_id", "memory_items", ["thread_id"])
    op.create_index("ix_memory_items_kind", "memory_items", ["kind"])
    op.create_index("ix_memory_items_key", "memory_items", ["key"])
    op.create_index("ix_memory_items_status", "memory_items", ["status"])

    op.create_table(
        "conversation_checkpoint_meta",
        sa.Column(
            "thread_id",
            sa.String(length=64),
            sa.ForeignKey("conversation_threads.id"),
            primary_key=True,
        ),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("user_profiles.id"),
            nullable=False,
        ),
        sa.Column("latest_checkpoint_id", sa.String(length=120), nullable=True),
        sa.Column("payload_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_conversation_checkpoint_meta_profile_id",
        "conversation_checkpoint_meta",
        ["profile_id"],
    )


def downgrade() -> None:
    op.drop_table("conversation_checkpoint_meta")
    op.drop_table("memory_items")
    op.drop_table("tool_execution_records")
    op.drop_table("conversation_runs")
    op.drop_table("conversation_messages")
    op.drop_table("conversation_threads")
