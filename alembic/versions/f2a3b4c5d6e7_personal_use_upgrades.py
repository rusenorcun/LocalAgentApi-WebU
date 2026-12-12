"""personal use upgrades: message bookmarks/eval_ms, project instructions/color, prompts table

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f2a3b4c5d6e7"
down_revision: Union[str, None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _cols(inspector, table: str) -> set[str]:
    return {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "messages" in tables:
        msg_cols = _cols(insp, "messages")
        with op.batch_alter_table("messages", schema=None) as b:
            if "bookmarked" not in msg_cols:
                b.add_column(sa.Column("bookmarked", sa.Boolean(), nullable=False, server_default="0"))
            if "eval_ms" not in msg_cols:
                b.add_column(sa.Column("eval_ms", sa.Integer(), nullable=True))

    if "projects" in tables:
        proj_cols = _cols(insp, "projects")
        with op.batch_alter_table("projects", schema=None) as b:
            if "system_prompt" not in proj_cols:
                b.add_column(sa.Column("system_prompt", sa.Text(), nullable=True))
            if "color" not in proj_cols:
                b.add_column(sa.Column("color", sa.String(24), nullable=True))

    if "prompts" not in tables:
        op.create_table(
            "prompts",
            sa.Column("id", sa.String(36), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("shortcut", sa.String(32), nullable=True),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("category", sa.String(48), nullable=True),
            sa.Column("is_system", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("pinned", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("use_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_prompts_user_id", "prompts", ["user_id"], unique=False)
        op.create_index("ix_prompts_user_shortcut", "prompts", ["user_id", "shortcut"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "prompts" in tables:
        existing_idx = {ix["name"] for ix in insp.get_indexes("prompts")}
        if "ix_prompts_user_shortcut" in existing_idx:
            op.drop_index("ix_prompts_user_shortcut", table_name="prompts")
        if "ix_prompts_user_id" in existing_idx:
            op.drop_index("ix_prompts_user_id", table_name="prompts")
        op.drop_table("prompts")

    if "projects" in tables:
        proj_cols = _cols(insp, "projects")
        with op.batch_alter_table("projects", schema=None) as b:
            if "color" in proj_cols:
                b.drop_column("color")
            if "system_prompt" in proj_cols:
                b.drop_column("system_prompt")

    if "messages" in tables:
        msg_cols = _cols(insp, "messages")
        with op.batch_alter_table("messages", schema=None) as b:
            if "eval_ms" in msg_cols:
                b.drop_column("eval_ms")
            if "bookmarked" in msg_cols:
                b.drop_column("bookmarked")
