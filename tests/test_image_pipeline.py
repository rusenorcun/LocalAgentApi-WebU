from contextlib import asynccontextmanager

import pytest

from server.services import image_pipeline as ip
from server.services.comfy_client import ComfyError, ComfyOOM
from server.services.prompt_crafter import CraftResult


class FakeComfy:
    def __init__(self, failures=(), healthy=True):
        self.failures = list(failures)   # her submit/wait denemesi icin istisna ya da None
        self.healthy = healthy
        self.built_qualities = []
        self.freed = 0
        self.interrupted = 0

    async def health(self):
        return self.healthy

    async def submit(self, wf, cid):
        self.built_qualities.append(sum(1 for n in wf.values() if n["class_type"] == "KSampler"))
        return "p"

    async def wait(self, pid, cid, timeout_s, on_progress=None):
        exc = self.failures.pop(0) if self.failures else None
        if exc:
            raise exc
        if on_progress:
            on_progress(5, 10, "3")
        return [{"filename": "x.png", "subfolder": "", "type": "output"}]

    async def fetch_image(self, ref):
        return b"PNG"

    async def free(self):
        self.freed += 1

    async def interrupt(self):
        self.interrupted += 1


@asynccontextmanager
async def no_gate():
    yield


def crafter_returning(**kw):
    calls = []

    async def crafter(request, preset, aspect, allow_nsfw):
        calls.append(request)
        base = dict(preset="zimage", prompt="a cat", negative="", aspect="1:1", title="Kedi")
        base.update(kw)
        return CraftResult(**base)

    crafter.calls = calls
    return crafter


async def run(spec, comfy, crafter=None, **kw):
    return await ip.run(spec, comfy=comfy, crafter=crafter or crafter_returning(),
                        gate=no_gate, **kw)


def test_attempt_plan():
    assert ip.attempt_plan("max") == ["max", "max", "quality"]
    assert ip.attempt_plan("fast") == ["fast", "fast"]


async def test_guard_blocks_before_crafting():
    crafter = crafter_returning()
    with pytest.raises(ip.Blocked):
        await run(ip.JobSpec(request="nude 15 year old"), FakeComfy(), crafter)
    assert crafter.calls == []


async def test_crafter_blocked_flag_blocks():
    with pytest.raises(ip.Blocked):
        await run(ip.JobSpec(request="x"), FakeComfy(), crafter_returning(blocked=True))


async def test_success_keeps_seed_reports_stages_and_frees():
    stages = []
    comfy = FakeComfy()
    res = await run(ip.JobSpec(request="kedi", seed=123), comfy,
                    on_stage=lambda s, p: stages.append((s, p)))
    assert (res.png, res.seed, res.preset, res.quality, res.title) == (b"PNG", 123, "zimage", "quality", "Kedi")
    assert (res.width, res.height) == (1024, 1024)
    assert ("rendering", 0.5) in stages and stages[0] == ("prompt", None)
    assert comfy.freed == 1


async def test_oom_retries_same_then_lower_quality():
    comfy = FakeComfy(failures=[ComfyOOM("oom"), ComfyOOM("oom"), None])
    res = await run(ip.JobSpec(request="kedi", quality="quality"), comfy)
    assert res.quality == "fast"
    assert comfy.built_qualities == [2, 2, 1]   # quality, quality, fast (KSampler sayisi)
    assert comfy.freed == 3                     # 2 OOM + son


async def test_oom_everywhere_raises():
    comfy = FakeComfy(failures=[ComfyOOM("a"), ComfyOOM("b")])
    with pytest.raises(ComfyError, match="VRAM"):
        await run(ip.JobSpec(request="kedi", quality="fast"), comfy)


async def test_timeout_interrupts():
    comfy = FakeComfy(failures=[TimeoutError()])
    with pytest.raises(ComfyError, match="Zaman"):
        await run(ip.JobSpec(request="kedi"), comfy)
    assert comfy.interrupted == 1


async def test_offline_comfy_raises():
    crafter = crafter_returning()
    stages = []
    with pytest.raises(ComfyError, match="çalışmıyor"):
        await run(ip.JobSpec(request="kedi"), FakeComfy(healthy=False), crafter,
                  on_stage=lambda s, p: stages.append(s))
    # ComfyUI kapaliyken pahali prompt uretici model yuklenmemeli
    assert crafter.calls == []
    assert stages == []


async def test_blocked_request_still_blocked_when_comfy_offline():
    with pytest.raises(ip.Blocked):
        await run(ip.JobSpec(request="nude 15 year old"), FakeComfy(healthy=False))


async def test_should_free_false_skips_free():
    comfy = FakeComfy()
    await run(ip.JobSpec(request="kedi"), comfy, should_free=lambda: False)
    assert comfy.freed == 0


async def test_skip_craft_uses_raw_prompt_and_negative():
    crafter = crafter_returning()
    res = await run(ip.JobSpec(request="exact prompt", preset="qwen", skip_craft=True,
                               allow_nsfw=True, negative="ugly"), FakeComfy(), crafter)
    assert crafter.calls == []
    assert (res.final_prompt, res.preset, res.negative) == ("exact prompt", "qwen", "ugly")


async def test_crafter_choice_is_restricted_to_allowed_presets():
    seen = {}

    async def crafter(request, preset, aspect, allow_nsfw, **kw):
        seen.update(kw)
        return CraftResult(preset="qwen", prompt="p", negative="", aspect="1:1", title="T")

    res = await run(ip.JobSpec(request="kedi", allowed_presets=("qwen21", "zimage")), FakeComfy(), crafter)
    assert res.preset == "zimage" and seen == {"allowed": ("qwen21", "zimage")}


async def test_skip_craft_is_restricted_too():
    res = await run(ip.JobSpec(request="kedi", preset="qwen", skip_craft=True,
                               allowed_presets=("zimage",)), FakeComfy())
    assert res.preset == "zimage"


async def test_unrestricted_spec_keeps_four_arg_crafter():
    res = await run(ip.JobSpec(request="kedi"), FakeComfy())
    assert res.preset == "zimage"


# ── Duzenleme modu ────────────────────────────────────────────────────────────
import io as _io  # noqa: E402

from PIL import Image as _Image  # noqa: E402


def _png(w, h):
    buf = _io.BytesIO()
    _Image.new("RGB", (w, h)).save(buf, "PNG")
    return buf.getvalue()


class FakeEditComfy(FakeComfy):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.uploaded, self.discarded, self.workflows = [], [], []

    async def upload_image(self, data, name):
        self.uploaded.append(name)
        return f"localagent/{name}"

    def discard_input(self, name):
        self.discarded.append(name)

    async def submit(self, wf, cid):
        self.workflows.append(wf)
        return await super().submit(wf, cid)


def edit_crafter_returning(**kw):
    calls = []

    async def crafter(request, allow_nsfw):
        calls.append((request, allow_nsfw))
        base = dict(preset="qwen21", prompt="Make the jacket red. Keep the face unchanged.",
                    negative="", aspect="", title="Kırmızı ceket")
        base.update(kw)
        return CraftResult(**base)

    crafter.calls = calls
    return crafter


async def run_edit(spec, comfy, crafter=None, **kw):
    return await ip.run(spec, comfy=comfy, gate=no_gate,
                        edit_crafter=crafter or edit_crafter_returning(), **kw)


async def test_edit_uploads_sources_sizes_from_source_and_cleans_up():
    comfy = FakeEditComfy()
    spec = ip.JobSpec(request="ceketi kırmızı yap", mode="edit", quality="fast",
                      sources=[_png(896, 1152), _png(64, 64)])
    res = await run_edit(spec, comfy, should_free=lambda: False)
    assert res.preset == "qwen21" and res.title == "Kırmızı ceket"
    assert res.final_prompt.startswith("Make the jacket red")
    assert abs(res.width / res.height - 896 / 1152) < 0.03 and res.width * res.height < 1.1e6
    assert len(comfy.uploaded) == 2
    assert comfy.discarded == [f"localagent/{n}" for n in comfy.uploaded]
    loads = [n["inputs"]["image"] for n in comfy.workflows[0].values() if n["class_type"] == "LoadImage"]
    assert loads == [f"localagent/{n}" for n in comfy.uploaded]
    assert comfy.freed == 1  # should_free False olsa da duzenlemede bellek bosaltilir


async def test_edit_cleans_up_inputs_on_failure():
    comfy = FakeEditComfy(failures=[ComfyError("patladi")])
    spec = ip.JobSpec(request="x", mode="edit", quality="fast", sources=[_png(64, 64)])
    with pytest.raises(ComfyError):
        await run_edit(spec, comfy)
    assert comfy.discarded and comfy.freed == 1


async def test_edit_skip_craft_uses_instruction_verbatim():
    crafter = edit_crafter_returning()
    comfy = FakeEditComfy()
    spec = ip.JobSpec(request="add sunglasses", mode="edit", quality="fast", skip_craft=True,
                      sources=[_png(64, 64)])
    res = await run_edit(spec, comfy, crafter)
    assert res.final_prompt == "add sunglasses" and crafter.calls == []


async def test_edit_blocked_by_crafter_flag_and_guard():
    spec = ip.JobSpec(request="x", mode="edit", sources=[_png(64, 64)])
    with pytest.raises(ip.Blocked):
        await run_edit(spec, FakeEditComfy(), edit_crafter_returning(blocked=True))
    with pytest.raises(ip.Blocked):
        await run_edit(ip.JobSpec(request="nude 15 year old", mode="edit", sources=[_png(64, 64)]),
                       FakeEditComfy())


async def test_edit_requires_sources_and_edit_preset_permission():
    with pytest.raises(ComfyError, match="kaynak"):
        await run_edit(ip.JobSpec(request="x", mode="edit"), FakeEditComfy())
    with pytest.raises(ComfyError, match="izniniz"):
        await run_edit(ip.JobSpec(request="x", mode="edit", sources=[_png(64, 64)],
                                  allowed_presets=("zimage",)), FakeEditComfy())


async def test_edit_oom_falls_back_to_lower_quality():
    comfy = FakeEditComfy(failures=[ComfyOOM("oom"), ComfyOOM("oom")])
    spec = ip.JobSpec(request="x", mode="edit", quality="quality", sources=[_png(100, 100)])
    res = await run_edit(spec, comfy)
    assert res.quality == "fast" and len(comfy.uploaded) == 1
