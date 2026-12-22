from server.services.background_task import _IMAGE_PLACEHOLDER, _final_text

IMGS = [{"job_id": "j1", "title": "Kedi"}]


def test_placeholder_when_text_empty_and_image_present():
    assert _final_text("", IMGS) == _IMAGE_PLACEHOLDER == "Görsel hazırlanıyor."
    assert _final_text("   \n", IMGS) == _IMAGE_PLACEHOLDER
    assert _final_text(None, IMGS) == _IMAGE_PLACEHOLDER


def test_text_kept_when_present():
    assert _final_text("İşte görsel.", IMGS) == "İşte görsel."


def test_unchanged_without_images():
    assert _final_text("", []) == ""
    assert _final_text(None, []) == ""
    assert _final_text("merhaba", []) == "merhaba"


def test_video_placeholder_only_when_all_cards_are_videos():
    video = {"job_id": "v", "media": "video"}
    assert _final_text("", [video]) == "Video hazırlanıyor."
    assert _final_text("", [video, {"job_id": "i"}]) == _IMAGE_PLACEHOLDER
