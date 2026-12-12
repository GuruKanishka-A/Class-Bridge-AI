"""Create Phase 0 tables and enable pgvector.

Revision ID: 0001_initial
Revises:
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the initial schema on an empty PostgreSQL database."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "users",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "classrooms",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column("lecturer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("course", sa.String(length=160), nullable=False),
        sa.Column("topic", sa.String(length=240), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("join_code", sa.String(length=6), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "duration_minutes > 0", name="ck_classrooms_duration_positive"
        ),
        sa.CheckConstraint(
            "status IN ('waiting', 'in_progress', 'ended')",
            name="ck_classrooms_status",
        ),
        sa.ForeignKeyConstraint(["lecturer_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("join_code", name="uq_classrooms_join_code"),
    )
    op.create_index("ix_classrooms_lecturer_id", "classrooms", ["lecturer_id"])
    op.create_table(
        "participants",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column("classroom_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("display_name", sa.String(length=80), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["classroom_id"], ["classrooms.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_participants_classroom_id", "participants", ["classroom_id"])
    op.create_index("ix_participants_token_hash", "participants", ["token_hash"])


def downgrade() -> None:
    """Drop Phase 0 tables; keep the shared PostgreSQL extension installed."""
    op.drop_index("ix_participants_token_hash", table_name="participants")
    op.drop_index("ix_participants_classroom_id", table_name="participants")
    op.drop_table("participants")
    op.drop_index("ix_classrooms_lecturer_id", table_name="classrooms")
    op.drop_table("classrooms")
    op.drop_table("users")
