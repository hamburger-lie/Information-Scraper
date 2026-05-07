STORE_KEYWORDS = (
    "旗舰店",
    "专营店",
    "专卖店",
    "店铺账号",
    "旗舰店账号",
    "店铺授权号",
    "官方旗舰店",
    "官方账号",
    "授权号",
    "直播间",
)

COMPANY_ENTITY_KEYWORDS = (
    "有限公司",
    "有限责任公司",
    "个体工商户",
    "生物科技",
    "网络科技",
    "文化传媒",
    "贸易有限公司",
    "集团",
)


def is_corporate_or_store_account(*, raw_nickname: str, nickname: str, bio: str) -> bool:
    raw_text = f"{raw_nickname or ''} {bio or ''}"
    clean_text = f"{nickname or ''} {bio or ''}"

    if any(keyword in clean_text for keyword in STORE_KEYWORDS):
        return True

    if "认证徽章" in (raw_nickname or "") and any(keyword in raw_text for keyword in COMPANY_ENTITY_KEYWORDS):
        return True

    if "店铺" in raw_text and any(keyword in raw_text for keyword in ("账号", "授权号", "认证徽章")):
        return True

    if "官方" in raw_text and any(keyword in raw_text for keyword in ("旗舰店", "账号", "认证徽章")):
        return True

    return False
