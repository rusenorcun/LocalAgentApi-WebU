import json

import httpx
import pytest

from server import config
from server.services import prompt_crafter as pc


@pytest.fixture(autouse=True)
def _no_gate(monkeypatch):
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)


def transport(contents, sink=None):
    it = iter(contents)

    def h(req):
        if sink is not None:
            sink.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"role": "assistant", "content": next(it)}})

    return httpx.MockTransport(h)


GOOD = json.dumps({"preset": "qwen", "prompt": "A neon sign that says \"İSTANBUL\"",
                   "negative": "", "aspect": "16:9", "title": "Neon tabela", "blocked": False})


async def test_auto_uses_model_choice_and_sends_json_format():
    sink = []
    r = await pc.craft("neon tabela", transport=transport([GOOD], sink), allow_nsfw=True)
    assert (r.preset, r.aspect, r.title, r.blocked) == ("qwen", "16:9", "Neon tabela", False)
    assert sink[0]["model"] == config.IMAGE_PROMPT_MODEL
    assert sink[0]["format"] == "json" and sink[0]["think"] is False
    assert sink[0]["messages"][1]["content"] == "neon tabela"


async def test_forced_preset_and_aspect_override_model():
    r = await pc.craft("x", preset="qwen", aspect="9:16", allow_nsfw=True,
                       transport=transport([GOOD]))
    assert (r.preset, r.aspect) == ("qwen", "9:16")


def test_parse_invalid_aspect_and_preset_fall_back():
    raw = json.dumps({"preset": "dalle", "prompt": "p", "aspect": "2:1"})
    r = pc.parse(raw, request="istek", requested_preset="auto", requested_aspect=None,
                 allow_nsfw=True)
    assert (r.preset, r.aspect, r.title) == (pc.DEFAULT_PRESET, "1:1", "istek")


def test_parse_empty_prompt_raises():
    with pytest.raises(ValueError):
        pc.parse(json.dumps({"prompt": ""}), request="x", requested_preset="auto",
                 requested_aspect=None, allow_nsfw=True)


def test_sfw_mode_appends_negative_and_changes_system_prompt():
    r = pc.parse(json.dumps({"prompt": "p", "negative": "blurry"}), request="x",
                 requested_preset="qwen", requested_aspect=None, allow_nsfw=False)
    assert r.negative == "blurry"   # politika negatifi otomatik eklenmez
    assert "safe-for-work" in pc.system_prompt("auto", allow_nsfw=False)
    assert "Adult content" in pc.system_prompt("auto", allow_nsfw=True)


def test_system_prompt_has_no_content_policy_beyond_minors():
    sp = pc.system_prompt("auto", allow_nsfw=True)
    assert "full nudity" not in sp and "partial nudity" not in sp and "Content policy" not in sp
    assert "involving minors" in sp


def test_system_prompt_contains_forced_preset_style_only():
    sp = pc.system_prompt("qwen", allow_nsfw=True)
    assert "Qwen-Image" in sp and "Z-Image Turbo" not in sp


async def test_blocked_flag_is_passed_through():
    raw = json.dumps({"prompt": "p", "blocked": True})
    r = await pc.craft("x", transport=transport([raw]))
    assert r.blocked is True


async def test_invalid_json_twice_falls_back_to_raw_request():
    sink = []
    r = await pc.craft("ham istek", aspect="4:3", transport=transport(["nope", "{bad"], sink))
    assert len(sink) == 2
    assert (r.prompt, r.preset, r.aspect, r.blocked) == ("ham istek", pc.DEFAULT_PRESET, "4:3", False)
    assert r.negative == ""


def test_fallback_keeps_given_negative():
    r = pc.fallback("p", "qwen", None, allow_nsfw=True, negative="ugly")
    assert (r.preset, r.negative, r.aspect) == ("qwen", "ugly", "1:1")


@pytest.mark.parametrize("value, expected", [
    ("true", True), ("True", True), (1, True), ("evet", True), ("yes", True),
    (True, True),
    (False, False), (None, False), ("false", False), (0, False), ("", False),
])
def test_parse_blocked_is_fail_closed(value, expected):
    raw = json.dumps({"prompt": "p", "blocked": value})
    r = pc.parse(raw, request="x", requested_preset="auto", requested_aspect=None,
                 allow_nsfw=True)
    assert r.blocked is expected


def test_parse_missing_blocked_is_not_blocked():
    r = pc.parse(json.dumps({"prompt": "p"}), request="x", requested_preset="auto",
                 requested_aspect=None, allow_nsfw=True)
    assert r.blocked is False


def test_negative_is_only_user_text():
    for allow in (True, False):
        assert pc._negative(" blurry ", allow) == "blurry"
        assert pc._negative("", allow) == ""
        assert pc._negative(None, allow) == ""
        # eski islerin saklanan negatifinden politika kaliplari temizlenir
        assert pc._negative("ugly, nudity, naked, nipples, genitals, explicit sexual content, "
                            "nsfw, lingerie, underwear, revealing clothing", allow) == "ugly"
        assert pc._negative("blurry, nsfw, nudity, explicit, sexual content", allow) == "blurry"


def test_system_prompt_lists_only_allowed_presets():
    sp = pc.system_prompt("auto", allow_nsfw=True, allowed=("zimage", "qwen21"))
    assert '"zimage"' in sp and '"qwen21"' in sp
    assert '"qwen"' not in sp and "Chroma" not in sp
    assert "Z-Image Turbo" in sp


def test_system_prompt_unrestricted_is_unchanged():
    sp = pc.system_prompt("auto", allow_nsfw=True)
    assert 'one of "zimage", "qwen", "qwen21"' in sp
    assert "chroma" not in sp.lower() and "qwen21u" not in sp


def test_juggernaut_is_routed_only_by_name():
    for allowed in (None, ("zimage", "juggernaut")):
        line, = [x for x in pc.system_prompt("auto", False, allowed).splitlines() if "photo model" in x]
        assert '"juggernaut"' in line and "only use it when the user names it" in line


def test_parse_drops_disallowed_choice():
    import json
    raw = json.dumps({"preset": "qwen", "prompt": "p", "negative": "", "aspect": "1:1", "title": "t"})
    kw = dict(request="x", requested_preset="auto", requested_aspect=None, allow_nsfw=True)
    assert pc.parse(raw, allowed=("qwen21", "zimage"), **kw).preset == "zimage"
    assert pc.parse(raw, allowed=("qwen21",), **kw).preset == "qwen21"
    assert pc.parse(raw, allowed=("qwen",), **kw).preset == "qwen"


def test_fallback_respects_allowed():
    assert pc.fallback("x", "qwen", None, True, None, allowed=("zimage",)).preset == "zimage"
    assert pc.fallback("x", "qwen", None, True, None).preset == "qwen"


# ── Duzenleme talimati ────────────────────────────────────────────────────────
import json as _json  # noqa: E402

import httpx as _httpx  # noqa: E402

from server.services import prompt_crafter as _pc  # noqa: E402


def test_parse_edit_reads_instruction_and_blocked():
    r = _pc.parse_edit(_json.dumps({"prompt": "Make it red.", "title": "Kırmızı", "blocked": "evet"}),
                       request="kırmızı yap")
    assert (r.preset, r.prompt, r.title, r.blocked) == ("qwen21", "Make it red.", "Kırmızı", True)


def test_edit_system_prompt_mentions_keep_and_nsfw_policy():
    assert "Keep" in _pc.edit_system_prompt(False) and "safe-for-work" in _pc.edit_system_prompt(False)
    assert "Adult content" in _pc.edit_system_prompt(True)


async def test_craft_edit_falls_back_to_request_on_bad_json():
    t = _httpx.MockTransport(lambda r: _httpx.Response(200, json={"message": {"content": "not json"}}))
    r = await _pc.craft_edit("gözlük ekle", transport=t)
    assert r.prompt == "gözlük ekle" and r.preset == "qwen21" and not r.blocked


# ── Video istemi ──────────────────────────────────────────────────────────────
def test_video_system_prompt_has_length_style_source_and_policy():
    text = _pc.video_system_prompt(5, False, False)
    assert "5 seconds" in text and "LTX-2.5" in text and "FIRST FRAME" not in text
    assert "Keep the video safe-for-work" in text
    src = _pc.video_system_prompt(10, True, True)
    assert "10 seconds" in src and "FIRST FRAME" in src and "Adult content" in src


def test_parse_video_aspect_and_blocked():
    def p(aspect=None, **data):
        return _pc.parse_video(_json.dumps({"prompt": "A cat runs.", "title": "Kedi", **data}),
                               request="kedi", requested_aspect=aspect)

    r = p()
    assert (r.preset, r.prompt, r.aspect, r.title, r.blocked) == ("ltx25", "A cat runs.", "16:9", "Kedi", False)
    assert p(aspect="9:16", **{}).aspect == "9:16"
    assert _pc.parse_video(_json.dumps({"prompt": "x", "aspect": "1:1"}), request="k",
                           requested_aspect="9:16").aspect == "9:16"
    assert _pc.parse_video(_json.dumps({"prompt": "x", "aspect": "2:1"}), request="k",
                           requested_aspect=None).aspect == "16:9"
    assert all(p(blocked=b).blocked for b in (True, "true", 1, "evet"))


async def test_craft_video_sends_context_and_falls_back(monkeypatch):
    monkeypatch.setattr(_pc.config, "OLLAMA_HOST", "http://ollama.test")
    seen = []

    def ok(req):
        seen.append(_json.loads(req.content))
        return _httpx.Response(200, json={"message": {"content": _json.dumps(
            {"prompt": "Waves roll.", "aspect": "4:3", "title": "Dalga", "blocked": False})}})

    r = await _pc.craft_video("dalgalar", None, 10, True, True, transport=_httpx.MockTransport(ok))
    assert (r.prompt, r.aspect, r.title) == ("Waves roll.", "4:3", "Dalga")
    system, user = seen[0]["messages"]
    assert "10 seconds" in system["content"] and "FIRST FRAME" in system["content"]
    assert user["content"] == "dalgalar"

    calls = []

    def bad(req):
        calls.append(1)
        return _httpx.Response(200, json={"message": {"content": "not json"}})

    r = await _pc.craft_video("dalgalar", "1:1", 3, transport=_httpx.MockTransport(bad))
    assert (r.preset, r.prompt, r.aspect, r.blocked) == ("ltx25", "dalgalar", "1:1", False)
    assert len(calls) == 2
