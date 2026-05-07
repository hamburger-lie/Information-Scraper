from app.services.search_result_classifier import build_classified_rows


def test_build_classified_rows_outputs_expected_columns_and_cleans_fields():
    raw_rows = [
        {
            "昵称": "谢大發的口红关注抖音号: ssmcnA001142.9万获赞20.7万粉丝口红试色 滤镜原相机拍摄谢大發的口红",
            "抖音号": "ssmcnA",
            "粉丝数": "207000",
            "简介": "ssmcnA001 口红试色 滤镜原相机拍摄 商务合作vx:abc12345",
            "搜索词": "口红试色",
            "email": "",
            "wechat": "",
            "qq": "",
            "phone": "",
            "xhs": "",
            "主页URL": "https://www.douyin.com/user/sec_1",
        }
    ]

    def fake_classifier(items):
        return [{"index": items[0]["index"], "category": "唇妆/口红"}]

    rows = build_classified_rows(raw_rows, classify_batch=fake_classifier)

    assert rows == [
        {
            "昵称": "谢大發的口红",
            "抖音号": "ssmcnA",
            "粉丝数": "207000",
            "简介": "口红试色 滤镜原相机拍摄 商务合作vx:abc12345",
            "类目": "唇妆/口红",
            "联系方式": "微信: abc12345",
            "主页URL": "https://www.douyin.com/user/sec_1",
        }
    ]


def test_build_classified_rows_keeps_existing_contacts_and_handles_missing_model_result():
    raw_rows = [
        {
            "昵称": "达人A",
            "抖音号": "abc001",
            "粉丝数": "50000",
            "简介": "护肤分享",
            "搜索词": "护肤推荐",
            "email": "a@example.com",
            "wechat": "",
            "qq": "123456",
            "phone": "",
            "xhs": "",
            "主页URL": "https://www.douyin.com/user/sec_2",
        }
    ]

    rows = build_classified_rows(raw_rows, classify_batch=lambda items: [])

    assert rows[0]["类目"] == "未分类"
    assert rows[0]["联系方式"] == "邮箱: a@example.com / QQ: 123456"
