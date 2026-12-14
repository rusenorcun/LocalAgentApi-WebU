"""ComfyUI baska makinedeyken kopyalarin oradaki ajana sildirilmesi (/comfy/discard)."""
import asyncio
import importlib.util
from pathlib import Path

import httpx
import pytest

from server import config
from server.services import comfy_client
from server.services.comfy_client import ComfyClient

ROOT = Path(__file__).resolve().parent.parent


def _agent():
    spec = importlib.util.spec_from_file_location("strata_agent_t", ROOT / "scripts" / "strata_agent.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── Ajan tarafi ──────────────────────────────────────────────────────────────

def test_agent_discard_deletes_only_localagent_files(tmp_path, monkeypatch):
    agent = _agent()
    monkeypatch.setattr(agent, "COMFY_DIR", tmp_path)
    for kind in ("output", "input"):
        (tmp_path / kind / "localagent").mkdir(parents=True)
    (tmp_path / "output" / "localagent" / "img_00001_.png").write_bytes(b"x")
    (tmp_path / "input" / "localagent" / "edit_1.png").write_bytes(b"x")
    (tmp_path / "output" / "baska.png").write_bytes(b"x")
    (tmp_path / "input" / "example.png").write_bytes(b"x")

    assert agent.comfy_discard({"kind": "output", "name": "localagent/img_00001_.png"})[0] == 200
    assert agent.comfy_discard({"kind": "input", "name": "localagent/edit_1.png"})[0] == 200
    assert not (tmp_path / "output" / "localagent" / "img_00001_.png").exists()
    assert not (tmp_path / "input" / "localagent" / "edit_1.png").exists()

    for bad in ({"kind": "output", "name": "baska.png"},
                {"kind": "input", "name": "localagent/../example.png"},
                {"kind": "output", "name": "localagent/../../input/example.png"},
                {"kind": "models", "name": "localagent/x.png"},
                {"kind": "output", "name": ""},
                {"kind": "output", "name": 5}):
        assert agent.comfy_discard(bad)[0] == 400, bad
    assert (tmp_path / "output" / "baska.png").exists()
    assert (tmp_path / "input" / "example.png").exists()


def test_agent_discard_missing_file_is_ok(tmp_path, monkeypatch):
    agent = _agent()
    monkeypatch.setattr(agent, "COMFY_DIR", tmp_path)
    assert agent.comfy_discard({"kind": "output", "name": "localagent/yok.png"}) == (200, {"ok": True})


# ── Sunucu tarafi ────────────────────────────────────────────────────────────

@pytest.fixture
def agent_calls(tmp_path, monkeypatch):
    token = tmp_path / ".strata_agent_token"
    token.write_text("gizli", encoding="utf-8")
    monkeypatch.setattr(config, "STRATA_TOKEN_FILE", token)
    monkeypatch.setattr(config, "STRATA_AGENT_URL", "http://ajan.test:11436")
    monkeypatch.setattr(config, "COMFY_DISCARD_VIA_AGENT", True)
    monkeypatch.setattr(config, "COMFY_OUTPUT_DIR", "")
    monkeypatch.setattr(config, "COMFY_INPUT_DIR", "")
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((str(req.url), req.headers.get("X-Strata-Token"), req.read()))
        return httpx.Response(200, json={"ok": True})

    real = httpx.AsyncClient
    monkeypatch.setattr(comfy_client.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return calls


async def _drain():
    while comfy_client._discard_tasks:
        await asyncio.gather(*list(comfy_client._discard_tasks))


@pytest.mark.asyncio
async def test_discard_output_and_input_reach_agent(agent_calls):
    c = ComfyClient()
    c.discard_output({"filename": "img_00004_.png", "subfolder": "localagent", "type": "output"})
    c.discard_input("localagent/edit_abc_1.png")
    await _drain()
    assert [u for u, _, _ in agent_calls] == ["http://ajan.test:11436/comfy/discard"] * 2
    assert all(t == "gizli" for _, t, _ in agent_calls)
    assert b'"kind":"output"' in agent_calls[0][2].replace(b" ", b"")
    assert b"localagent/img_00004_.png" in agent_calls[0][2]
    assert b'"kind":"input"' in agent_calls[1][2].replace(b" ", b"")


@pytest.mark.asyncio
async def test_discard_skips_foreign_files_and_disabled(agent_calls, monkeypatch):
    c = ComfyClient()
    c.discard_output({"filename": "baska.png", "subfolder": "", "type": "output"})
    c.discard_output({"filename": "x.png", "subfolder": "localagent", "type": "temp"})
    c.discard_input("example.png")
    monkeypatch.setattr(config, "COMFY_DISCARD_VIA_AGENT", False)
    c.discard_output({"filename": "img.png", "subfolder": "localagent", "type": "output"})
    await _drain()
    assert agent_calls == []


@pytest.mark.asyncio
async def test_discard_without_token_is_noop(agent_calls, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STRATA_TOKEN_FILE", tmp_path / "yok")
    ComfyClient().discard_output({"filename": "img.png", "subfolder": "localagent", "type": "output"})
    await _drain()
    assert agent_calls == []


def test_image_prompt_model_defaults_to_summary_model(monkeypatch):
    import importlib
    monkeypatch.delenv("IMAGE_PROMPT_MODEL", raising=False)
    monkeypatch.setenv("SUMMARY_MODEL", "ozet-model:1b")
    try:
        mod = importlib.reload(config)
        assert mod.IMAGE_PROMPT_MODEL == "ozet-model:1b"
    finally:
        monkeypatch.undo()
        importlib.reload(config)
