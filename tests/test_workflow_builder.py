from dataclasses import replace

from server.services.image_presets import ASPECTS, PRESETS, LoraRef
from server.services.workflow_builder import (
    FACE_DENOISE, REFINE_DENOISE, REFINE_SCALE, build, validate,
)


def nodes(wf, class_type):
    return [(k, v) for k, v in wf.items() if v["class_type"] == class_type]


def links_ok(wf):
    for node in wf.values():
        for v in node["inputs"].values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                assert v[0] in wf, f"kopuk baglanti: {v}"
    return True


def test_every_preset_has_all_aspects():
    for p in PRESETS.values():
        assert set(p.resolutions) == set(ASPECTS)


# Ayri CLIP/VAE dosyali, negatif destekli model (su an preset yok; dal yine de test edilir).
NEG_PRESET = replace(PRESETS["zimage"], key="negtest", supports_negative=True, shift=None,
                     cfg=4.0, steps=26, refine_steps=14)


def test_negative_capable_preset_uses_real_negative_and_cfg():
    p = NEG_PRESET
    wf = build(p, "fast", "a cat", "blurry", 1024, 1024, 42, [])
    assert links_ok(wf)
    (_, clip), = nodes(wf, "CLIPLoader")
    assert clip["inputs"]["type"] == p.clip_type
    texts = [n["inputs"]["text"] for _, n in nodes(wf, "CLIPTextEncode")]
    assert texts == ["a cat", "blurry"]
    (_, ks), = nodes(wf, "KSampler")
    assert ks["inputs"]["cfg"] == p.cfg and ks["inputs"]["steps"] == p.steps
    assert ks["inputs"]["seed"] == 42 and ks["inputs"]["denoise"] == 1.0
    assert not nodes(wf, "FaceDetailer") and not nodes(wf, "ModelSamplingAuraFlow")
    assert len(nodes(wf, "SaveImage")) == 1


def test_zimage_uses_zeroed_negative_and_auraflow_shift():
    wf = build(PRESETS["zimage"], "fast", "a cat", "ignored", 1024, 1024, 1, [])
    assert links_ok(wf)
    assert len(nodes(wf, "CLIPTextEncode")) == 1
    (zid, _), = nodes(wf, "ConditioningZeroOut")
    (msid, ms), = nodes(wf, "ModelSamplingAuraFlow")
    (_, ks), = nodes(wf, "KSampler")
    assert ks["inputs"]["negative"] == [zid, 0]
    assert ks["inputs"]["model"] == [msid, 0]
    assert ms["inputs"]["shift"] == PRESETS["zimage"].shift


def test_juggernaut_uses_checkpoint_model_clip_vae_and_sdxl_latent():
    p = PRESETS["juggernaut"]
    wf = build(p, "max", "a cat", "blurry", 1024, 1024, 1, [LoraRef("sdxl.safetensors", 0.7)])
    assert links_ok(wf)
    (cid, ck), = nodes(wf, "CheckpointLoaderSimple")
    assert ck["inputs"] == {"ckpt_name": p.unet}
    for absent in ("UNETLoader", "CLIPLoader", "VAELoader", "EmptySD3LatentImage", "ModelSamplingAuraFlow"):
        assert not nodes(wf, absent)
    assert len(nodes(wf, "EmptyLatentImage")) == 1
    encodes = [n["inputs"] for _, n in nodes(wf, "CLIPTextEncode")]
    assert [e["text"] for e in encodes] == ["a cat", "blurry"] and all(e["clip"] == [cid, 1] for e in encodes)
    (lid, lora), = nodes(wf, "LoraLoaderModelOnly")
    assert lora["inputs"]["model"] == [cid, 0]
    assert all(n["inputs"]["model"] == [lid, 0] for _, n in nodes(wf, "KSampler"))
    for ct in ("VAEDecode", "VAEEncode", "FaceDetailer"):
        assert nodes(wf, ct) and all(n["inputs"]["vae"] == [cid, 2] for _, n in nodes(wf, ct))


def test_qwen_gguf_default_lightning_then_user_loras_in_order():
    wf = build(PRESETS["qwen"], "fast", "poster", "", 1328, 1328, 7,
               [LoraRef("style.safetensors", 0.8)])
    assert links_ok(wf)
    assert nodes(wf, "UnetLoaderGGUF") and not nodes(wf, "UNETLoader")
    loras = [n["inputs"] for _, n in nodes(wf, "LoraLoaderModelOnly")]
    assert [l["lora_name"] for l in loras] == [
        PRESETS["qwen"].default_loras[0].name, "style.safetensors"]
    assert loras[1]["strength_model"] == 0.8


def test_quality_adds_refine_pass_and_face_detailer():
    p = NEG_PRESET
    wf = build(p, "quality", "a cat", "", 1024, 1024, 5, [])
    assert links_ok(wf)
    samplers = [n["inputs"] for _, n in nodes(wf, "KSampler")]
    assert len(samplers) == 2
    assert samplers[1]["denoise"] == REFINE_DENOISE and samplers[1]["steps"] == p.refine_steps
    scales = [n["inputs"]["scale_by"] for _, n in nodes(wf, "ImageScaleBy")]
    assert scales == [REFINE_SCALE]
    (_, fd), = nodes(wf, "FaceDetailer")
    assert fd["inputs"]["denoise"] == FACE_DENOISE
    assert not nodes(wf, "UpscaleModelLoader")


def test_max_adds_model_upscale_then_half_scale_into_save():
    wf = build(PRESETS["zimage"], "max", "a cat", "", 1024, 1024, 5, [])
    assert links_ok(wf)
    assert nodes(wf, "UpscaleModelLoader") and nodes(wf, "ImageUpscaleWithModel")
    scale_nodes = nodes(wf, "ImageScaleBy")
    last_id, last = scale_nodes[-1]
    assert last["inputs"]["scale_by"] == 0.5
    (_, save), = nodes(wf, "SaveImage")
    assert save["inputs"]["images"] == [last_id, 0]


FAKE_INFO = {
    "KSampler": {"input": {"required": {"model": ["MODEL"], "seed": ["INT", {}],
                                        "sampler_name": [["euler", "res_multistep"], {}]}}},
    "UNETLoader": {"input": {"required": {"unet_name": ["COMBO", {"options": ["a.safetensors"]}]}}},
}


def test_validate_reports_missing_node_input_and_combo_value():
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "missing.safetensors"}},
        "2": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "sampler_name": "dpm"}},
        "3": {"class_type": "NopeNode", "inputs": {}},
    }
    problems = validate(wf, FAKE_INFO)
    assert "Eksik node: NopeNode" in problems
    assert "KSampler: zorunlu giris eksik: seed" in problems
    assert "KSampler.sampler_name: 'dpm' bulunamadi" in problems
    assert "UNETLoader.unet_name: 'missing.safetensors' bulunamadi" in problems


def test_validate_accepts_valid_workflow():
    wf = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "a.safetensors"}}}
    assert validate(wf, FAKE_INFO) == []


def test_target_size_qwen21_scales_with_quality_and_stays_multiple_of_32():
    from server.services.image_presets import target_size
    p = PRESETS["qwen21"]
    assert target_size(p, "fast", "1:1") == (1024, 1024)
    assert target_size(p, "quality", "1:1") == (1536, 1536)
    assert target_size(p, "max", "1:1") == (2048, 2048)
    for aspect in ASPECTS:
        for q in ("fast", "quality", "max"):
            w, h = target_size(p, q, aspect)
            assert w % 32 == 0 and h % 32 == 0
    # diger presetlerde kalite cozunurlugu degistirmez
    assert target_size(PRESETS["zimage"], "max", "16:9") == PRESETS["zimage"].resolutions["16:9"]


def test_qwen21_graph_has_official_nodes_and_no_refine_stages():
    for key, te in (("qwen21", "qwen3vl_8b_int8_convrot.safetensors"),):
        p = PRESETS[key]
        for q in ("fast", "quality", "max"):
            wf = build(p, q, "a poster", "", 1536, 1536, 7, [])
            assert links_ok(wf)
            (_, clip), = nodes(wf, "CLIPLoader")
            assert clip["inputs"]["clip_name"] == te and clip["inputs"]["type"] == "qwen_image"
            (eid, enc), = nodes(wf, "TextEncodeQwenImage21")
            assert enc["inputs"]["prompt"] == "a poster"
            (cid, _), = nodes(wf, "QwenImage21Cache")
            (_, ks), = nodes(wf, "KSampler")
            assert ks["inputs"]["model"] == [cid, 0]
            assert ks["inputs"]["positive"] == [eid, 0] and ks["inputs"]["negative"] == [eid, 1]
            assert (ks["inputs"]["steps"], ks["inputs"]["cfg"], ks["inputs"]["denoise"]) == (25, 1.0, 1.0)
            (_, lat), = nodes(wf, "EmptyLatentImage")
            assert (lat["inputs"]["width"], lat["inputs"]["height"]) == (1536, 1536)
            assert not nodes(wf, "FaceDetailer") and not nodes(wf, "ImageScaleBy")
            assert not nodes(wf, "EmptySD3LatentImage") and len(nodes(wf, "SaveImage")) == 1


def test_qwen21_user_loras_applied_before_cache():
    wf = build(PRESETS["qwen21"], "fast", "x", "", 1024, 1024, 1, [LoraRef("a.safetensors", 0.6)])
    (lid, lora), = nodes(wf, "LoraLoaderModelOnly")
    (_, cache), = nodes(wf, "QwenImage21Cache")
    assert cache["inputs"]["model"] == [lid, 0] and lora["inputs"]["strength_model"] == 0.6


def test_validate_ignores_optional_autogrow_required_inputs():
    info = {"TextEncodeQwenImage21": {"input": {"required": {
        "prompt": ["STRING", {}],
        "images": ["COMFY_AUTOGROW_V3", {"template": {"min": 0, "names": ["image_1"]}}],
        "strict": ["COMFY_AUTOGROW_V3", {"template": {"min": 1, "names": ["a"]}}],
    }}}}
    wf = {"1": {"class_type": "TextEncodeQwenImage21", "inputs": {"prompt": "x"}}}
    assert validate(wf, info) == ["TextEncodeQwenImage21: zorunlu giris eksik: strict"]


# ── Duzenleme (build_edit) ────────────────────────────────────────────────────
from server.services.image_presets import EDIT_MEGAPIXELS, edit_target_size  # noqa: E402
from server.services.workflow_builder import build_edit  # noqa: E402


def test_edit_target_size_keeps_aspect_and_multiple_of_32():
    for q, mp in EDIT_MEGAPIXELS.items():
        w, h = edit_target_size(896, 1152, q)
        assert w % 32 == 0 and h % 32 == 0
        assert abs(w / h - 896 / 1152) < 0.03
        assert abs(w * h / 1e6 - mp) / mp < 0.05


def test_edit_target_size_rejects_bad_source():
    import pytest
    with pytest.raises(ValueError):
        edit_target_size(0, 100, "fast")


def test_build_edit_wires_sources_into_qwen21_encoder():
    from server.services.image_presets import PRESETS
    wf = build_edit(PRESETS["qwen21"], "make it red", ["localagent/a.png", "localagent/b.png"],
                    896, 1120, 7)
    by_type = {}
    for nid, n in wf.items():
        by_type.setdefault(n["class_type"], []).append((nid, n))
    loads = by_type["LoadImage"]
    assert [n["inputs"]["image"] for _, n in loads] == ["localagent/a.png", "localagent/b.png"]
    (_, enc), = by_type["TextEncodeQwenImage21"]
    assert enc["inputs"]["images.image_1"] == [loads[0][0], 0]
    assert enc["inputs"]["images.image_2"] == [loads[1][0], 0]
    assert enc["inputs"]["vae"][0] == by_type["VAELoader"][0][0]
    assert enc["inputs"]["prompt"] == "make it red"
    (_, lat), = by_type["EmptyLatentImage"]
    assert (lat["inputs"]["width"], lat["inputs"]["height"]) == (896, 1120)
    assert by_type["KSampler"][0][1]["inputs"]["seed"] == 7
    assert "SaveImage" in by_type


def test_build_edit_rejects_non_edit_preset_and_empty_sources():
    import pytest
    from server.services.image_presets import PRESETS
    with pytest.raises(ValueError):
        build_edit(PRESETS["zimage"], "x", ["a.png"], 512, 512, 1)
    with pytest.raises(ValueError):
        build_edit(PRESETS["qwen21"], "x", [], 512, 512, 1)


def test_validate_ignores_runtime_loadimage_names():
    from server.services.image_presets import PRESETS
    wf = build_edit(PRESETS["qwen21"], "x", ["localagent/yok.png"], 512, 512, 1)
    info = {"LoadImage": {"input": {"required": {"image": [["example.png"], {}]}}}}
    problems = validate({k: v for k, v in wf.items() if v["class_type"] == "LoadImage"}, info)
    assert problems == []


# ── Video (build_video) ───────────────────────────────────────────────────────
def _video(source=None, size=(832, 448), frames=121):
    from server.services.video_presets import VIDEO_PRESETS
    from server.services.workflow_builder import build_video
    return build_video(VIDEO_PRESETS["ltx25"], "a cat runs", "", *size, frames, 7, source)


def _types(wf):
    out = {}
    for n in wf.values():
        out.setdefault(n["class_type"], []).append(n["inputs"])
    return out


def test_video_sizes_and_frames():
    import pytest
    from server.services import video_presets as vp
    from server.services.image_presets import ASPECTS
    for q in vp.VIDEO_QUALITIES:
        for a in ASPECTS:
            assert all(x % 64 == 0 for x in vp.video_size(q, a))
        for src in ((896, 1152), (4000, 100), (100, 4000), (64, 64)):
            assert all(x % 64 == 0 and x >= 64 for x in vp.video_size_for_source(*src, q))
    assert all(vp.frame_count(d) % 8 == 1 for d in vp.VIDEO_DURATIONS)
    with pytest.raises(ValueError):
        vp.video_size_for_source(0, 1, "fast")


def test_build_video_from_text_saves_mp4_and_poster():
    import pytest
    t = _types(_video())
    assert "LoadImage" not in t and "LTXVImgToVideoInplace" not in t
    (lat,), (movie,), (poster,) = t["EmptyLTXVLatentVideo"], t["SaveVideo"], t["SaveImage"]
    assert (lat["width"], lat["height"], lat["length"]) == (416, 224, 121)
    assert movie["format"] == "mp4" and movie["filename_prefix"].startswith("localagent/")
    assert poster["filename_prefix"].startswith("localagent/")
    with pytest.raises(ValueError):
        _video(size=(830, 448))


def test_build_video_uses_source_as_first_frame():
    t = _types(_video("localagent/a.png"))
    assert t["LoadImage"] == [{"image": "localagent/a.png"}]
    assert len(t["LTXVImgToVideoInplace"]) == 2
