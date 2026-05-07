import json
from pathlib import Path

from app.services.video_meta_fetcher import parse_aweme_post_response


def test_video_meta_fetcher_parses_aweme_list_response():
    payload = json.loads(Path("tests/fixtures/sample_aweme_post_response.json").read_text(encoding="utf-8"))

    videos = parse_aweme_post_response(payload, limit=20)

    assert len(videos) == 5
    assert videos[0].aweme_id == "7489000000000000001"
    assert videos[0].hashtags == ["护肤", "敏感肌", "防晒"]
    assert videos[0].mix_name == "春夏护肤清单"
