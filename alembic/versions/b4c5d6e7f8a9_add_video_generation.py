"""video generation: generated_images.duration_s

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-12-22
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b4c5d6e7f8a9"
down_revision: Union[str, None] = "a3b4c5d6e7f8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column() -> bool | None:
    """None = tablo yok."""
    insp = sa.inspect(op.get_bind())
    if "generated_images" not in insp.get_table_names():
        return None
    return "duration_s" in {c["name"] for c in insp.get_columns("generated_images")}


def upgrade() -> None:
    if _has_column() is False:
        with op.batch_alter_table("generated_images", schema=None) as b:
            b.add_column(sa.Column("duration_s", sa.Integer(), nullable=True))


def downgrade() -> None:
    if _has_column():
        with op.batch_alter_table("generated_images", schema=None) as b:
            b.drop_column("duration_s")
