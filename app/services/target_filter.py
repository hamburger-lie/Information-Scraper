from dataclasses import dataclass


POSITIVE_KEYWORDS = (
    "美妆",
    "彩妆",
    "护肤",
    "化妆",
    "口红",
    "香水",
    "美甲",
    "时尚",
    "穿搭",
    "搭配",
    "种草",
    "试色",
    "OOTD",
    "好物",
    "女装",
    "配饰",
    "beauty",
    "makeup",
    "skincare",
    "fashion",
    "cosmetic",
    "lipstick",
    "fragrance",
)
NEGATIVE_KEYWORDS = ("军事", "数码", "科技", "财经", "三农", "游戏", "体育", "汽车")
ECOMMERCE_FLAGS = ("with_commerce_entry", "with_fusion_shop_entry", "with_new_goods", "room_id")
ECOMMERCE_WORDS = ("带货", "好物推荐官", "主播")


@dataclass(frozen=True)
class BeautyFashionResult:
    is_match: bool
    niche_tags: list[str]
    matched_keywords: list[str]
    negative_keywords: list[str]


@dataclass(frozen=True)
class TargetScore:
    score: int
    grade: str
    reason: dict


def detect_beauty_fashion(signature: str, nickname: str, verify_info: str) -> BeautyFashionResult:
    text = f"{signature} {nickname} {verify_info}"
    positives = [keyword for keyword in POSITIVE_KEYWORDS if keyword.lower() in text.lower()]
    negatives = [keyword for keyword in NEGATIVE_KEYWORDS if keyword.lower() in text.lower()]
    tags = [keyword for keyword in positives if len(keyword) <= 4]
    return BeautyFashionResult(bool(positives) and not negatives, tags, positives, negatives)


def detect_ecommerce(raw_profile: dict, verify_info: str) -> bool:
    if any(bool(raw_profile.get(flag)) for flag in ECOMMERCE_FLAGS):
        return True
    if int(raw_profile.get("goods_count") or 0) > 0:
        return True
    return any(word in verify_info for word in ECOMMERCE_WORDS)


def grade_for_score(score: int, follower_count: int | None) -> str:
    if follower_count is not None and not (10000 <= follower_count <= 800000):
        return "D"
    if score >= 80:
        return "A"
    if score >= 60:
        return "B"
    if score >= 40:
        return "C"
    return "D"


def score_target_match(
    *,
    is_beauty_fashion: bool,
    has_ecommerce: bool,
    follower_count: int | None,
    female_ratio: float | None,
    has_contact: bool,
) -> TargetScore:
    reason = {
        "is_beauty_fashion": is_beauty_fashion,
        "has_ecommerce": has_ecommerce,
        "follower_in_range": follower_count is not None and 10000 <= follower_count <= 800000,
        "female_ratio": female_ratio,
        "has_contact": has_contact,
    }
    score = 0
    if is_beauty_fashion:
        score += 30
    if has_ecommerce:
        score += 25
    if reason["follower_in_range"]:
        score += 20
    if female_ratio is not None:
        if female_ratio >= 0.70:
            score += 15
        elif female_ratio >= 0.65:
            score += 8
    if has_contact:
        score += 10
    return TargetScore(score, grade_for_score(score, follower_count), reason)
