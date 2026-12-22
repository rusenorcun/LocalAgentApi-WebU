"""image generation open to every role: users.can_generate_images = 1

Mevcut kullanicilar da acilir. Yetiskin icerik izni artik yalniz admin rolunden gelir
(server/safety/permissions.py); can_nsfw_images kolonu okunmaz, veri kaybi olmasin diye durur.

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-12-22
"""
from typing import Sequence, Union

from alembic import op

revision: str = "c5d6e7f8a9b0"
down_revision: Union[str, None] = "b4c5d6e7f8a9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Kolonun SQL varsayilani degistirilmez (SQLite'ta tum tabloyu yeniden kurmak gerekir);
    # yeni kullanicilarda degeri ORM varsayilani (True) yazar.
    op.execute("UPDATE users SET can_generate_images = 1")


def downgrade() -> None:
    # Kimin onceden kapali oldugu bilinmez; veri degistirilmez.
    pass
