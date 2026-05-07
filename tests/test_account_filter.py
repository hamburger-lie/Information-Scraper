from app.services.account_filter import is_corporate_or_store_account


def test_filters_store_and_official_accounts():
    assert is_corporate_or_store_account(
        raw_nickname="云钻美妆旗舰店认证徽章店铺账号关注抖音号: xxx",
        nickname="云钻美妆旗舰店",
        bio="云钻美甲直播间，分享美甲好物",
    ) is True

    assert is_corporate_or_store_account(
        raw_nickname="戈戈舞官方旗舰店直播间认证徽章店铺授权号关注抖音号: xxx",
        nickname="戈戈舞官方旗舰店直播间",
        bio="戈戈舞平价国货彩妆新品双能小圆瓶",
    ) is True


def test_filters_company_certified_accounts():
    assert is_corporate_or_store_account(
        raw_nickname="依姐美妆认证徽章广州素说美丽传媒有限公司关注抖音号: xxx",
        nickname="依姐美妆",
        bio="每天分享口红试色，找到属于您的专属唇色",
    ) is True

    assert is_corporate_or_store_account(
        raw_nickname="安老师敏感肌认证徽章杭州临瓤颜生物科技有限公司关注抖音号: xxx",
        nickname="安老师敏感肌",
        bio="皮肤屏障薄弱≠无药可救!我们专注敏感肌临床研究18年",
    ) is True


def test_keeps_personal_accounts_even_if_they_mention_company_words():
    assert is_corporate_or_store_account(
        raw_nickname="丹丹聊护肤关注抖音号: xxx",
        nickname="丹丹聊护肤",
        bio="真用真测评！敢说真话！不签公司不演脚本",
    ) is False

    assert is_corporate_or_store_account(
        raw_nickname="白米·只做功效护肤关注抖音号: xxx",
        nickname="白米·只做功效护肤",
        bio="❤️面玑时光、艺颜博士董事长 👑相信白米，就是变美的第一步",
    ) is False

    assert is_corporate_or_store_account(
        raw_nickname="是红字呀关注抖音号: xxx",
        nickname="是红字呀",
        bio="韩国梨花女大传媒系口红试色民工｜iphoneX原相机欢迎来种草",
    ) is False
