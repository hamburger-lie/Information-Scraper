from detect_scraped_data import analyze_rows


def test_analyze_rows_reports_duplicates_missing_contacts_and_store_accounts():
    rows = [
        {
            "昵称": "正常达人",
            "抖音号": "abc1",
            "粉丝数": "12.3万",
            "简介": "护肤测评 商务合作 vx123",
            "类目": "护肤推荐",
            "联系方式": "微信: vx123",
            "主页URL": "https://www.douyin.com/user/1",
        },
        {
            "昵称": "正常达人重复",
            "抖音号": "abc1",
            "粉丝数": "12.3万",
            "简介": "重复数据",
            "类目": "护肤推荐",
            "联系方式": "",
            "主页URL": "https://www.douyin.com/user/1",
        },
        {
            "昵称": "某某旗舰店",
            "抖音号": "shop001",
            "粉丝数": "8.8万",
            "简介": "官方旗舰店账号",
            "类目": "美妆测评",
            "联系方式": "",
            "主页URL": "https://www.douyin.com/user/2",
        },
    ]

    report = analyze_rows(rows)

    assert report["total_rows"] == 3
    assert report["duplicate_rows"] == 1
    assert report["rows_with_contact"] == 1
    assert report["suspected_store_or_corporate"] == 1
