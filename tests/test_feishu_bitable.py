from app.services.feishu_bitable import (
    build_dedup_key,
    build_batch_delete_payload,
    build_bitable_fields,
    format_url_field_value,
    get_missing_field_names,
    parse_bitable_target,
    sync_rows_to_bitable,
)


class DummyBitableClient:
    def __init__(self):
        self.listed = False
        self.schema_calls = []
        self.deleted = []
        self.created_batches = []
        self.existing_keys = set()

    def ensure_schema(self, field_names):
        self.schema_calls.append(field_names)

    def list_record_ids(self):
        self.listed = True
        return ["rec1", "rec2"]

    def list_existing_dedup_keys(self):
        return set(self.existing_keys)

    def batch_delete_records(self, record_ids):
        self.deleted.append(record_ids)

    def batch_create_records(self, records):
        self.created_batches.append(records)


def test_parse_bitable_target_from_wiki_url():
    target = parse_bitable_target(
        "https://jcn1chm1oscu.feishu.cn/wiki/IcK1wa6x9iKPYykVLZRcjb9nnFe?table=tblqMQJQbifp1BQk&view=vewCKd37SE"
    )

    assert target.domain == "jcn1chm1oscu.feishu.cn"
    assert target.wiki_token == "IcK1wa6x9iKPYykVLZRcjb9nnFe"
    assert target.app_token is None
    assert target.table_id == "tblqMQJQbifp1BQk"
    assert target.view_id == "vewCKd37SE"


def test_build_bitable_fields_keeps_expected_export_columns():
    row = {
        "昵称": "谢大發的口红",
        "抖音号": "ssmcnA001",
        "获赞数": "142.9万",
        "粉丝数": "20.7万",
        "IP属地": "广东",
        "性别": "女",
        "直播判断": "有直播痕迹",
        "简介": "口红试色",
        "类目": "口红试色",
        "联系方式": "微信: abc123",
        "主页URL": "https://www.douyin.com/user/demo",
        "抓取时间": "2026-04-30 11:30:00",
    }

    assert build_bitable_fields(row) == {
        "昵称": "谢大發的口红",
        "抖音号": "ssmcnA001",
        "获赞数": "142.9万",
        "粉丝数": "20.7万",
        "IP属地": "广东",
        "性别": "女",
        "直播判断": "有直播痕迹",
        "简介": "口红试色",
        "类目": "口红试色",
        "联系方式": "微信: abc123",
        "主页URL": {"link": "https://www.douyin.com/user/demo", "text": "https://www.douyin.com/user/demo"},
        "抓取时间": "2026-04-30 11:30:00",
    }


def test_sync_rows_to_bitable_replaces_existing_records_before_create():
    client = DummyBitableClient()
    rows = [
        {"昵称": "A", "抖音号": "a1"},
        {"昵称": "B", "抖音号": "b1"},
    ]

    sync_rows_to_bitable(rows, client, replace=True)

    assert client.schema_calls == [["昵称", "抖音号"]]
    assert client.listed is True
    assert client.deleted == [["rec1", "rec2"]]
    assert client.created_batches == [[
        {"fields": {"昵称": "A", "抖音号": "a1"}},
        {"fields": {"昵称": "B", "抖音号": "b1"}},
    ]]


def test_build_batch_delete_payload_uses_record_id_strings():
    assert build_batch_delete_payload(["rec1", "rec2"]) == {"records": ["rec1", "rec2"]}


def test_get_missing_field_names_returns_only_missing_columns():
    assert get_missing_field_names(["文本", "昵称"], ["昵称", "抖音号", "IP属地"]) == ["抖音号", "IP属地"]


def test_format_url_field_value_returns_clickable_link_object():
    assert format_url_field_value("https://www.douyin.com/user/demo") == {
        "link": "https://www.douyin.com/user/demo",
        "text": "https://www.douyin.com/user/demo",
    }
    assert format_url_field_value("") == ""


def test_build_dedup_key_prefers_profile_url_then_douyin_id():
    assert build_dedup_key({"主页URL": "https://www.douyin.com/user/demo", "抖音号": "abc123"}) == "url:https://www.douyin.com/user/demo"
    assert build_dedup_key({"主页URL": "", "抖音号": "abc123", "昵称": "测试"}) == "douyin_id:abc123"
    assert build_dedup_key({"主页URL": "", "抖音号": "", "昵称": "测试"}) == ""


def test_sync_rows_to_bitable_skips_duplicates_when_not_replacing():
    client = DummyBitableClient()
    client.existing_keys = {"url:https://www.douyin.com/user/existing"}
    rows = [
        {"昵称": "已存在", "抖音号": "old1", "主页URL": "https://www.douyin.com/user/existing"},
        {"昵称": "新达人", "抖音号": "new1", "主页URL": "https://www.douyin.com/user/new"},
        {"昵称": "新达人重复", "抖音号": "new1", "主页URL": "https://www.douyin.com/user/new"},
    ]

    sync_rows_to_bitable(rows, client, replace=False)

    assert client.deleted == []
    assert client.created_batches == [[
        {"fields": {"昵称": "新达人", "抖音号": "new1", "主页URL": {"link": "https://www.douyin.com/user/new", "text": "https://www.douyin.com/user/new"}}},
    ]]
