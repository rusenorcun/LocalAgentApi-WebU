"""add image generation (generated_images + user image flags)

Revision ID: d1e2f3a4b5c6
Revises: c4873443e05f
Create Date: 2026-10-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d1e2f3a4b5c6"
down_revision: Union[str, None] = "c4873443e05f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as b:
        b.add_column(sa.Column("can_generate_images", sa.Boolean(), nullable=False, server_default="0"))
        b.add_column(sa.Column("can_nsfw_images", sa.Boolean(), nullable=False, server_default="0"))
    op.create_table(
        "generated_images",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("preset", sa.String(length=16), nullable=True),
        sa.Column("quality", sa.String(length=16), nullable=False, server_default="quality"),
        sa.Column("aspect", sa.String(length=8), nullable=True),
        sa.Column("user_prompt", sa.Text(), nullable=False),
        sa.Column("final_prompt", sa.Text(), nullable=True),
        sa.Column("negative_prompt", sa.Text(), nullable=True),
        sa.Column("title", sa.String(length=120), nullable=True),
        sa.Column("seed", sa.BigInteger(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("loras_json", sa.Text(), nullable=True),
        sa.Column("workflow_json", sa.Text(), nullable=True),
        sa.Column("file_path", sa.String(length=512), nullable=True),
        sa.Column("thumb_path", sa.String(length=512), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("nsfw", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("skip_craft", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("elapsed_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("generated_images", schema=None) as b:
        b.create_index(b.f("ix_generated_images_user_id"), ["user_id"], unique=False)
        b.create_index(b.f("ix_generated_images_created_at"), ["created_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("generated_images", schema=None) as b:
        b.drop_index(b.f("ix_generated_images_created_at"))
        b.drop_index(b.f("ix_generated_images_user_id"))
    op.drop_table("generated_images")
    with op.batch_alter_table("users", schema=None) as b:
        b.drop_column("can_nsfw_images")
        b.drop_column("can_generate_images")
