from sync_db_to_feishu import build_bitable_rows, clean_nickname, format_count, normalize_region


def test_format_count_formats_wan_and_yi():
    assert format_count(9500) == "9500"
    assert format_count(123000) == "12.3万"
    assert format_count(230000000) == "2.3亿"


def test_build_bitable_rows_filters_and_maps_creator_records():
    records = [
        {
            "nickname": "测试达人",
            "douyin_id": "abc123",
            "profile_url": "https://www.douyin.com/user/demo",
            "signature": "商务合作 vx_test_001",
            "follower_count": 230000,
            "total_favorited": 560000,
            "region": "IP属地：广东",
            "gender": "",
            "niche_tags": '["护肤"]',
            "search_keyword": "护肤推荐",
            "verify_info": "",
            "scraped_at": "2026-04-30 17:00:00",
            "updated_at": "2026-04-30 17:00:00",
        },
        {
            "nickname": "某某旗舰店",
            "douyin_id": "shop001",
            "profile_url": "https://www.douyin.com/user/shop",
            "signature": "官方旗舰店账号",
            "follower_count": 50000,
            "total_favorited": 10000,
            "region": "",
            "gender": "",
            "niche_tags": "[]",
            "search_keyword": "护肤推荐",
            "verify_info": "",
            "scraped_at": "",
            "updated_at": "",
        },
    ]

    rows = build_bitable_rows(records, min_fans=10000, max_fans=800000)

    assert len(rows) == 1
    assert rows[0]["昵称"] == "测试达人"
    assert rows[0]["粉丝数"] == "23万"
    assert rows[0]["获赞数"] == "56万"
    assert rows[0]["IP属地"] == "广东"
    assert rows[0]["类目"] == "护肤推荐"
    assert "vx_test_001" in rows[0]["联系方式"]
    assert normalize_region("IP属地：广东") == "广东"
    assert clean_nickname("井零发过相关视频") == "井零"
