from app.services.douyin_card_normalizer import normalize_search_row


def test_normalize_search_row_splits_compound_card_text():
    row = {
        "昵称": "谢大發的口红关注抖音号: ssmcnA001142.9万获赞20.7万粉丝口红试色 滤镜原相机拍摄，苹果Xs max禁盗视频谢大發的口红",
        "抖音号": "ssmcnA",
        "粉丝数": "207000",
        "简介": "ssmcnA001 口红试色 滤镜原相机拍摄，苹果Xs max禁盗视频",
        "搜索词": "口红试色",
        "email": "",
        "wechat": "",
        "qq": "",
        "phone": "",
        "xhs": "",
        "主页URL": "https://www.douyin.com/user/sec_1",
    }

    normalized = normalize_search_row(row)

    assert normalized["昵称"] == "谢大發的口红"
    assert normalized["抖音号"] == "ssmcnA001"
    assert normalized["获赞数"] == "142.9万"
    assert normalized["粉丝数"] == "20.7万"
    assert normalized["简介"] == "口红试色 滤镜原相机拍摄，苹果Xs max禁盗视频"


def test_normalize_search_row_handles_numeric_douyin_id():
    row = {
        "昵称": "尤念关注抖音号: 56762323141.8万获赞5.5万粉丝喜欢试色一大堆口红，就爱玩转各种唇妆原相机拍摄千人千色要做好功课哦！搬运我作品！若发现必深究到底！hdx521114尤念",
        "抖音号": "5",
        "粉丝数": "55000",
        "简介": "56762323 喜欢试色一大堆口红，就爱玩转各种唇妆原相机拍摄千人千色要做好功课哦！搬运我作品！若发现必深究到底！hdx521114",
        "搜索词": "口红试色",
        "email": "",
        "wechat": "",
        "qq": "",
        "phone": "",
        "xhs": "",
        "主页URL": "https://www.douyin.com/user/sec_2",
    }

    normalized = normalize_search_row(row)

    assert normalized["昵称"] == "尤念"
    assert normalized["抖音号"] == "56762323"
    assert normalized["获赞数"] == "141.8万"
    assert normalized["粉丝数"] == "5.5万"
    assert normalized["简介"].startswith("喜欢试色一大堆口红")


def test_normalize_search_row_merges_contacts_into_single_column():
    row = {
        "昵称": "是糖啊关注抖音号: 145486190110.2万获赞5.2万粉丝无滤镜口红试色：shi_tanga@qq.com是糖啊",
        "抖音号": "",
        "粉丝数": "52000",
        "简介": "1454861901 无滤镜口红试色：shi_tanga@qq.com",
        "搜索词": "口红试色",
        "email": "",
        "wechat": "",
        "qq": "",
        "phone": "",
        "xhs": "",
        "主页URL": "https://www.douyin.com/user/sec_3",
    }

    normalized = normalize_search_row(row)

    assert normalized["抖音号"] == "1454861901"
    assert normalized["联系方式"] == "邮箱: shi_tanga@qq.com"
