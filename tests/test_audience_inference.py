from app.services.audience_enricher import infer_female_ratio_from_content


def test_infers_female_ratio_from_video_content():
    videos = [
        "姐妹们 今日护肤 防晒 试色",
        "口红 眼影 彩妆教程",
        "OOTD 穿搭 女装 配饰",
        "敏感肌 抗老 卸妆",
        "美甲 香水 精致女孩",
    ]

    result = infer_female_ratio_from_content(videos)

    assert result.female_ratio >= 0.75
    assert result.source == "content_inferred"
    assert result.confidence == "medium"
    assert "护肤" in result.reason["matched_keywords"]


def test_does_not_infer_when_video_sample_too_small():
    result = infer_female_ratio_from_content(["护肤", "彩妆"])

    assert result.female_ratio is None
    assert result.source == "unknown"
