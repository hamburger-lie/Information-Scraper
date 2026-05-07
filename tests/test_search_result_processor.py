from app.services.search_result_processor import process_search_rows


def test_process_search_rows_filters_ambiguous_keyword_noise_and_store_accounts():
    rows = [
        {
            "昵称": "空瓶记",
            "粉丝数": "90",
            "简介": "此用户没有填写简介",
            "搜索词": "空瓶记",
            "主页URL": "https://www.douyin.com/user/sec_noise",
        },
        {
            "昵称": "空瓶记（护肤）",
            "粉丝数": "56000",
            "简介": "坚持空瓶普通人晚间护肤记录",
            "搜索词": "空瓶记",
            "主页URL": "https://www.douyin.com/user/sec_good",
        },
        {
            "昵称": "理肤泉官方旗舰店",
            "粉丝数": "2557000",
            "简介": "法国皮肤学级科学护肤品牌",
            "搜索词": "护肤推荐",
            "主页URL": "https://www.douyin.com/user/sec_store",
        },
        {
            "昵称": "罐头瓶子旅行日记",
            "粉丝数": "37000",
            "简介": "官方授权帐号分享全球品质好物，产品售后有保障",
            "搜索词": "空瓶记",
            "主页URL": "https://www.douyin.com/user/sec_auth",
        },
    ]

    processed = process_search_rows(rows, min_fans=10_000, max_fans=800_000)
    by_name = {row["昵称"]: row for row in processed}

    assert len(processed) == 4
    assert by_name["空瓶记"]["is_candidate"] == "否"
    assert by_name["空瓶记"]["drop_reason"] == "ambiguous_keyword_noise"
    assert by_name["空瓶记（护肤）"]["is_candidate"] == "是"
    assert by_name["空瓶记（护肤）"]["drop_reason"] == ""
    assert by_name["理肤泉官方旗舰店"]["is_candidate"] == "否"
    assert by_name["理肤泉官方旗舰店"]["drop_reason"] == "brand_or_store_account"
    assert by_name["罐头瓶子旅行日记"]["is_candidate"] == "否"
    assert by_name["罐头瓶子旅行日记"]["drop_reason"] == "brand_or_store_account"


def test_process_search_rows_extracts_contacts_and_scores_relevance():
    rows = [
        {
            "昵称": "钟惠玲Kiko",
            "粉丝数": "1151000",
            "简介": "美妆｜护肤｜好物分享 商务合作：kikostudio@163.com（备注品牌）",
            "搜索词": "好物分享美妆",
            "主页URL": "https://www.douyin.com/user/sec_kiko",
        }
    ]

    processed = process_search_rows(rows, min_fans=10_000, max_fans=2_000_000)

    row = processed[0]
    assert row["email"] == "kikostudio@163.com"
    assert row["is_beauty_relevant"] == "是"
    assert row["is_candidate"] == "是"
    assert int(row["relevance_score"]) >= 60


def test_process_search_rows_deduplicates_by_profile_url():
    rows = [
        {
            "昵称": "达人A",
            "粉丝数": "120000",
            "简介": "护肤分享",
            "搜索词": "护肤推荐",
            "主页URL": "https://www.douyin.com/user/sec_dup",
        },
        {
            "昵称": "达人A重复",
            "粉丝数": "120000",
            "简介": "护肤分享",
            "搜索词": "敏感肌护肤",
            "主页URL": "https://www.douyin.com/user/sec_dup",
        },
    ]

    processed = process_search_rows(rows, min_fans=10_000, max_fans=800_000)

    assert len(processed) == 1
    assert processed[0]["命中搜索词"] == "护肤推荐 / 敏感肌护肤"


def test_process_search_rows_cleans_polluted_nickname_text():
    rows = [
        {
            "昵称": "妮妮美妆分享关注抖音号: yszx1201267.1万获赞57.1万粉丝每天分享化妆小技巧商务：yszx1201妮妮美妆分享",
            "粉丝数": "571000",
            "简介": "每天分享化妆小技巧 商务：yszx1201",
            "搜索词": "好物分享美妆",
            "主页URL": "https://www.douyin.com/user/sec_dirty_name",
        }
    ]

    processed = process_search_rows(rows, min_fans=10_000, max_fans=800_000)

    assert processed[0]["昵称"] == "妮妮美妆分享"
