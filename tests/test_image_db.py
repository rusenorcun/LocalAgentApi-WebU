from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from server import database
from server.database import GeneratedImage, User
from server.services.image_perms import can_generate, can_nsfw


async def test_user_flags_default_false_and_image_row_roundtrip():
    async with database.async_session_maker() as s:
        u = User(username="ayse", pass_hash="x")
        s.add(u)
        await s.flush()
        s.add(GeneratedImage(id="a" * 32, user_id=u.id, user_prompt="kedi"))
        await s.commit()
        await s.refresh(u)
        assert u.can_generate_images is False and u.can_nsfw_images is False
        row = await s.get(GeneratedImage, "a" * 32)
        assert (row.status, row.quality, row.nsfw, row.skip_craft) == ("queued", "quality", False, False)


def test_perms_admin_always_allowed():
    admin = User(username="a", pass_hash="x", role="admin", can_generate_images=False, can_nsfw_images=False)
    user = User(username="b", pass_hash="x", role="user", can_generate_images=True, can_nsfw_images=False)
    assert can_generate(admin) and can_nsfw(admin)
    assert can_generate(user) and not can_nsfw(user)


def test_alembic_single_head_is_image_migration():
    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    assert ScriptDirectory.from_config(cfg).get_heads() == ["a3b4c5d6e7f8"]
