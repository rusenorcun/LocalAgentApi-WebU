from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic.config import Config
from alembic.script import ScriptDirectory

from server import database

ROOT = Path(__file__).resolve().parent.parent


def test_alembic_has_single_head():
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    assert ScriptDirectory.from_config(cfg).get_heads() == ["c5d6e7f8a9b0"]


async def test_add_missing_columns_adds_allowed_image_presets(tmp_path):
    eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'old.db'}", poolclass=NullPool)
    async with eng.begin() as conn:
        await conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(32))"))
        await conn.execute(text("CREATE TABLE models (id INTEGER PRIMARY KEY)"))
        await database._add_missing_columns(conn)
        await database._add_missing_columns(conn)  # ikinci cagri zararsiz olmali
        cols = {r[1] for r in (await conn.execute(text("PRAGMA table_info(users)"))).all()}
    await eng.dispose()
    assert {"allowed_image_presets", "can_generate_images", "can_nsfw_images"} <= cols


def _cfg(db_path):
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


def _cols(db_path, table="users"):
    import sqlite3
    con = sqlite3.connect(db_path)
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_upgrade_from_scratch_reaches_head_with_new_column(tmp_path):
    from alembic import command
    db = tmp_path / "scratch.db"
    command.upgrade(_cfg(db), "head")
    assert "allowed_image_presets" in _cols(db) and "generated_images" in {
        r[0] for r in __import__("sqlite3").connect(db).execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_upgrade_keeps_existing_users_and_downgrade_is_lossless(tmp_path):
    import sqlite3
    from alembic import command
    db = tmp_path / "prev.db"
    cfg = _cfg(db)
    command.upgrade(cfg, "d1e2f3a4b5c6")
    assert "allowed_image_presets" not in _cols(db)
    con = sqlite3.connect(db)
    con.execute("INSERT INTO users (username, pass_hash, role, failed_attempts, can_generate_images, can_nsfw_images) "
                "VALUES ('eski', 'x', 'user', 0, 1, 0), ('kapali', 'x', 'user', 0, 0, 0)")
    con.commit()
    con.close()
    command.upgrade(cfg, "head")
    con = sqlite3.connect(db)
    assert con.execute("SELECT username, can_generate_images, allowed_image_presets FROM users").fetchall() == [("eski", 1, None), ("kapali", 1, None)]   # uretim herkese acilir
    con.close()
    command.downgrade(cfg, "d1e2f3a4b5c6")
    assert "allowed_image_presets" not in _cols(db)
    con = sqlite3.connect(db)
    assert con.execute("SELECT username, can_generate_images FROM users").fetchall() == [("eski", 1), ("kapali", 1)]
    con.close()


def test_model_columns_match_migrations(tmp_path):
    """ORM'deki users kolonlari ile migration sonrasi gercek sema ayni olmali (sessiz kayma yakalanir)."""
    from alembic import command
    db = tmp_path / "drift.db"
    command.upgrade(_cfg(db), "head")
    orm = {c.name for c in database.User.__table__.columns}
    assert orm <= _cols(db), f"migration'da eksik kolonlar: {orm - _cols(db)}"
    gi = {c.name for c in database.GeneratedImage.__table__.columns}
    assert gi <= _cols(db, "generated_images"), f"eksik: {gi - _cols(db, 'generated_images')}"
    msg = {c.name for c in database.Message.__table__.columns}
    assert msg <= _cols(db, "messages"), f"eksik: {msg - _cols(db, 'messages')}"
    proj = {c.name for c in database.Project.__table__.columns}
    assert proj <= _cols(db, "projects"), f"eksik: {proj - _cols(db, 'projects')}"
    pr = {c.name for c in database.PromptTemplate.__table__.columns}
    assert pr <= _cols(db, "prompts"), f"eksik: {pr - _cols(db, 'prompts')}"


def test_image_editing_migration_adds_columns_and_uploads_table(tmp_path):
    import sqlite3
    from alembic import command
    db = tmp_path / "edit.db"
    command.upgrade(_cfg(db), "head")
    assert {"mode", "source_json", "parent_id"} <= _cols(db, "generated_images")
    assert {"id", "user_id", "file_path", "width", "height"} <= _cols(db, "image_uploads")
    command.downgrade(_cfg(db), "f2a3b4c5d6e7")
    assert "mode" not in _cols(db, "generated_images")
    tables = {r[0] for r in sqlite3.connect(db).execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "image_uploads" not in tables


def test_video_migration_is_idempotent_and_reversible(tmp_path):
    import sqlite3
    from alembic import command
    db = tmp_path / "video.db"
    command.upgrade(_cfg(db), "a3b4c5d6e7f8")
    assert "duration_s" not in _cols(db, "generated_images")
    # init_db'nin additive ALTER'i migration'dan once calismis olabilir
    con = sqlite3.connect(db)
    con.execute("ALTER TABLE generated_images ADD COLUMN duration_s INTEGER")
    con.commit()
    con.close()
    command.upgrade(_cfg(db), "head")
    assert "duration_s" in _cols(db, "generated_images")
    command.downgrade(_cfg(db), "a3b4c5d6e7f8")
    assert "duration_s" not in _cols(db, "generated_images")
    command.upgrade(_cfg(db), "head")
    assert "duration_s" in _cols(db, "generated_images")
