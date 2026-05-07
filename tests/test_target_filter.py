from app.services.target_filter import detect_beauty_fashion, detect_ecommerce, score_target_match


def test_detects_beauty_fashion_and_negative_words():
    assert detect_beauty_fashion("护肤彩妆试色 OOTD", "美妆小雅", "").is_match is True
    assert detect_beauty_fashion("数码科技装备", "科技老王", "").is_match is False


def test_detects_ecommerce_from_public_flags_and_verify_text():
    assert detect_ecommerce({"with_commerce_entry": True}, "") is True
    assert detect_ecommerce({}, "好物推荐官 主播") is True
    assert detect_ecommerce({}, "护肤达人") is False


def test_scores_target_match_boundaries():
    result = score_target_match(
        is_beauty_fashion=True,
        has_ecommerce=True,
        follower_count=50000,
        female_ratio=0.75,
        has_contact=True,
    )

    assert result.score == 100
    assert result.grade == "A"

    out_of_range = score_target_match(
        is_beauty_fashion=True,
        has_ecommerce=True,
        follower_count=900000,
        female_ratio=0.75,
        has_contact=True,
    )
    assert out_of_range.grade == "D"
