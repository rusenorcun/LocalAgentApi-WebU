from server.database import User
from server.services.image_perms import allowed_presets, can_use_preset, serialize_presets
from server.services.image_presets import PRESETS, SENSITIVE_PRESETS


def U(role="user", raw=None):
    return User(username="x", pass_hash="x", role=role, allowed_image_presets=raw)


def test_uncensored_presets_removed():
    assert SENSITIVE_PRESETS == ()
    assert set(PRESETS) == {"zimage", "qwen", "qwen21"}


def test_default_is_all_presets_when_nothing_sensitive():
    assert set(allowed_presets(U())) == {"zimage", "qwen", "qwen21"}


def test_default_excludes_sensitive(sensitive_qwen21):
    assert set(allowed_presets(U())) == {"zimage", "qwen"}


def test_admin_gets_everything_even_with_empty_string():
    assert set(allowed_presets(U("admin", ""))) == set(PRESETS)


def test_empty_string_means_no_model():
    assert allowed_presets(U(raw="")) == ()


def test_explicit_list_is_exact():
    assert set(allowed_presets(U(raw="zimage,qwen"))) == {"zimage", "qwen"}


def test_unknown_keys_and_spaces_ignored():
    assert set(allowed_presets(U(raw=" zimage , bogus ,,qwen "))) == {"zimage", "qwen"}


def test_order_follows_presets():
    assert allowed_presets(U(raw="qwen21,qwen,zimage")) == ("zimage", "qwen", "qwen21")


def test_can_use_preset():
    u = U(raw="zimage")
    assert can_use_preset(u, "zimage") is True
    assert can_use_preset(u, "qwen") is False
    assert can_use_preset(u, "auto") is True
    assert can_use_preset(U(raw=""), "auto") is False


def test_serialize_presets_dedupes_and_keeps_order():
    assert serialize_presets(["zimage", "qwen", "zimage", " "]) == "zimage,qwen"
    assert serialize_presets([]) == ""
