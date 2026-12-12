"""image editing: generated_images.mode/source_json/parent_id + image_uploads table

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a3b4c5d6e7f8"
down_revision: Union[str, None] = "f2a3b4c5d6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _cols(inspector, table: str) -> set[str]:
    return {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "generated_images" in tables:
        cols = _cols(insp, "generated_images")
        with op.batch_alter_table("generated_images", schema=None) as b:
            if "mode" not in cols:
                b.add_column(sa.Column("mode", sa.String(16), nullable=False, server_default="generate"))
            if "source_json" not in cols:
                b.add_column(sa.Column("source_json", sa.Text(), nullable=True))
            if "parent_id" not in cols:
                b.add_column(sa.Column("parent_id", sa.String(36), nullable=True))
                b.create_index("ix_generated_images_parent_id", ["parent_id"], unique=False)

    if "image_uploads" not in tables:
        op.create_table(
            "image_uploads",
            sa.Column("id", sa.String(36), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("file_path", sa.String(512), nullable=False),
            sa.Column("width", sa.Integer(), nullable=False),
            sa.Column("height", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"),
                      nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_image_uploads_user_id", "image_uploads", ["user_id"], unique=False)
        op.create_index("ix_image_uploads_created_at", "image_uploads", ["created_at"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "image_uploads" in tables:
        op.drop_index("ix_image_uploads_created_at", table_name="image_uploads")
        op.drop_index("ix_image_uploads_user_id", table_name="image_uploads")
        op.drop_table("image_uploads")

    if "generated_images" in tables:
        cols = _cols(insp, "generated_images")
        idx = {ix["name"] for ix in insp.get_indexes("generated_images")}
        with op.batch_alter_table("generated_images", schema=None) as b:
            if "ix_generated_images_parent_id" in idx:
                b.drop_index("ix_generated_images_parent_id")
            for name in ("parent_id", "source_json", "mode"):
                if name in cols:
                    b.drop_column(name)
