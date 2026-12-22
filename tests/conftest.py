"""Test ortami: gecici DATA_DIR + NullPool motor (her test kendi event loop'unda).

DIKKAT: server.* importlarindan ONCE ortam degiskenleri ayarlanmali; config
import aninda DATA_DIR klasorunu olusturur.
"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="localagent-test-")
os.environ["DATA_DIR"] = _TMP
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("COOKIE_SECURE", "false")
# Testler ana makinedeki Strata sunucularini yoklamasin/baslatmasin (test_strata.py acar).
os.environ.setdefault("STRATA_ENABLED", "false")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from server import database  # noqa: E402

# aiosqlite baglantilari event loop'a bagli; testler arasi havuz paylasilmasin.
database.engine = create_async_engine(
    database.DATABASE_URL,
    poolclass=NullPool,
    connect_args={"check_same_thread": False, "timeout": 30},
)
database.configure_sqlite_engine(database.engine)
database.async_session_maker = async_sessionmaker(database.engine, expire_on_commit=False)


@pytest.fixture(autouse=True)
async def _schema():
    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.drop_all)
        await conn.run_sync(database.Base.metadata.create_all)
    yield


@pytest.fixture(autouse=True)
def _content_check(monkeypatch):
    """Anlam denetimi gercek Ollama'ya gitmesin (kendi testleri: test_safety.py)."""
    from server.safety import classifier

    async def harmless(text, **kw):
        return classifier.Verdict(sexual=False, minor=False)

    monkeypatch.setattr(classifier, "classify", harmless)


@pytest.fixture
def sensitive_qwen21(monkeypatch):
    """Gercek SENSITIVE_PRESETS su an bos; admin-onayi mekanizmasini test etmek
    icin qwen21'i gecici olarak hassas say."""
    from server.routers import admin as admin_router
    from server.routers import images as images_router
    from server.safety import permissions
    from server.services import image_presets
    for mod in (image_presets, permissions, images_router, admin_router):
        monkeypatch.setattr(mod, "SENSITIVE_PRESETS", ("qwen21",))
    return ("qwen21",)
