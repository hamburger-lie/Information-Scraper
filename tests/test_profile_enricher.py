from app.services.profile_enricher import infer_live_status, normalize_region


def test_infer_live_status_detects_explicit_live_fields():
    profile = {
        "signature": "正常简介",
        "raw_snapshot_json": {
            "user": {
                "user": {
                    "room_id": "123",
                }
            }
        },
    }

    assert infer_live_status(profile) == "正在直播"


def test_infer_live_status_detects_live_traces_from_signature():
    profile = {
        "signature": "⏰直播时间：7:00-次日2:00 更多福利！进直播间！",
        "raw_snapshot_json": {},
    }

    assert infer_live_status(profile) == "有直播痕迹"


def test_infer_live_status_detects_live_traces_from_card_entries():
    profile = {
        "signature": "普通简介",
        "raw_snapshot_json": {
            "user": {
                "user": {
                    "cardEntries": [
                        {
                            "card_data": "{\"is_store\":true,\"product_count\":122}"
                        }
                    ]
                }
            }
        },
    }

    assert infer_live_status(profile) == "有直播痕迹"


def test_infer_live_status_returns_unknown_when_no_signal():
    profile = {
        "signature": "护肤分享",
        "raw_snapshot_json": {},
    }

    assert infer_live_status(profile) == "无明显直播痕迹"


def test_normalize_region():
    assert normalize_region("IP属地：北京") == "北京"
    assert normalize_region("$undefined") == ""
