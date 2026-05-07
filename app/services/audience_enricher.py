from dataclasses import dataclass


FEMALE_STRONG = (
    "姐妹",
    "姐妹们",
    "闺蜜",
    "女生",
    "小姐姐",
    "妈妈",
    "宝妈",
    "准妈妈",
    "孕妈",
    "精致女孩",
    "OOTD",
    "穿搭",
    "试色",
    "口红",
    "眼影",
    "粉底",
    "腮红",
    "香水",
    "美甲",
    "护肤",
    "抗老",
    "敏感肌",
    "卸妆",
    "防晒",
    "内衣",
    "减脂",
    "闺房",
    "女团",
)
FEMALE_WEAK = ("种草", "好物", "平价", "性价比", "时尚", "穿搭分享", "一周穿搭")
MALE_STRONG = ("兄弟们", "哥几个", "老铁", "球鞋", "数码", "装备", "钓鱼", "改装", "健身房硬拉", "军事", "战术")
BEAUTY_TOPICS = ("美妆", "护肤", "穿搭", "彩妆", "口红", "试色", "香水", "美甲")


@dataclass(frozen=True)
class FemaleRatioResult:
    female_ratio: float | None
    source: str
    confidence: str
    reason: dict


def _count_keywords(text: str, keywords: tuple[str, ...]) -> tuple[float, list[str]]:
    matched = []
    score = 0
    for keyword in keywords:
        count = text.count(keyword)
        if count:
            matched.append(keyword)
            score += count
    return score, matched


def infer_female_ratio_from_content(video_texts: list[str]) -> FemaleRatioResult:
    if len(video_texts) < 5:
        return FemaleRatioResult(None, "unknown", "low", {"message": "video sample < 5"})

    corpus = " ".join(video_texts)
    strong_score, strong_keywords = _count_keywords(corpus, FEMALE_STRONG)
    weak_count, weak_keywords = _count_keywords(corpus, FEMALE_WEAK)
    male_score, male_keywords = _count_keywords(corpus, MALE_STRONG)
    topic_hits = [keyword for keyword in BEAUTY_TOPICS if corpus.count(keyword)]

    raw = strong_score + weak_count * 0.5 - male_score
    ratio_per_video = raw / len(video_texts)

    if len(topic_hits) >= 5:
        female_ratio = 0.75
    elif ratio_per_video >= 0.6:
        female_ratio = 0.85
    elif ratio_per_video >= 0.3:
        female_ratio = 0.75
    elif ratio_per_video >= 0:
        female_ratio = 0.65
    elif ratio_per_video >= -0.3:
        female_ratio = 0.50
    else:
        female_ratio = 0.35

    return FemaleRatioResult(
        female_ratio,
        "content_inferred",
        "medium",
        {
            "raw_score": raw,
            "matched_keywords": strong_keywords + weak_keywords,
            "male_keywords": male_keywords,
            "topic_hits": topic_hits,
        },
    )
