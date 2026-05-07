from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx


DEFAULT_FIELDS = ["昵称", "抖音号", "获赞数", "粉丝数", "IP属地", "性别", "直播判断", "简介", "类目", "联系方式", "主页URL", "抓取时间"]
PRIMARY_FIELD_NAME = "昵称"
TEXT_FIELD_TYPE = 1
URL_FIELD_TYPE = 15
FIELD_TYPE_BY_NAME = {field_name: TEXT_FIELD_TYPE for field_name in DEFAULT_FIELDS}
FIELD_TYPE_BY_NAME["主页URL"] = URL_FIELD_TYPE


@dataclass(frozen=True)
class BitableTarget:
    domain: str
    app_token: str | None
    wiki_token: str | None
    table_id: str
    view_id: str | None


def parse_bitable_target(url: str) -> BitableTarget:
    parsed = urlparse((url or "").strip())
    query = parse_qs(parsed.query)
    path_parts = [part for part in parsed.path.split("/") if part]
    app_token = path_parts[1] if len(path_parts) >= 2 and path_parts[0] == "base" else None
    wiki_token = path_parts[1] if len(path_parts) >= 2 and path_parts[0] == "wiki" else None
    table_id = (query.get("table") or [""])[0]
    view_id = (query.get("view") or [None])[0]
    if not parsed.netloc or not table_id:
        raise ValueError("invalid bitable target url")
    return BitableTarget(
        domain=parsed.netloc,
        app_token=app_token,
        wiki_token=wiki_token,
        table_id=table_id,
        view_id=view_id,
    )


def build_bitable_fields(row: dict) -> dict:
    fields = {}
    for field_name in DEFAULT_FIELDS:
        if field_name not in row:
            continue
        value = row.get(field_name, "")
        if field_name == "主页URL":
            value = format_url_field_value(value)
        fields[field_name] = value
    return fields


def format_url_field_value(value: str) -> dict | str:
    text = (value or "").strip()
    if not text:
        return ""
    return {"link": text, "text": text}


def sync_rows_to_bitable(rows: list[dict], client, replace: bool = True, batch_size: int = 500) -> None:
    field_names = list(build_bitable_fields(rows[0]).keys()) if rows else []
    if field_names:
        client.ensure_schema(field_names)
    if replace:
        existing_ids = client.list_record_ids()
        if existing_ids:
            for chunk in _chunked(existing_ids, 500):
                client.batch_delete_records(chunk)
    payload = [{"fields": build_bitable_fields(row)} for row in _filter_new_rows(rows, client, replace=replace)]
    for chunk in _chunked(payload, batch_size):
        client.batch_create_records(chunk)
    return len(payload)


class FeishuBitableClient:
    def __init__(
        self,
        *,
        app_id: str,
        app_secret: str,
        target_url: str | None = None,
        app_token: str | None = None,
        table_id: str | None = None,
        view_id: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.app_id = app_id
        self.app_secret = app_secret
        self.timeout = timeout
        self.target = _build_target(target_url=target_url, app_token=app_token, table_id=table_id, view_id=view_id)
        self._tenant_access_token: str | None = None

    def sync_rows(self, rows: list[dict], replace: bool = True) -> None:
        return sync_rows_to_bitable(rows, self, replace=replace)

    def ensure_schema(self, field_names: list[str]) -> None:
        fields = self.list_fields()
        primary_field = next((field for field in fields if field.get("is_primary")), None)
        duplicate_nickname = next(
            (field for field in fields if field.get("field_name") == PRIMARY_FIELD_NAME and not field.get("is_primary")),
            None,
        )
        if primary_field and primary_field.get("field_name") != PRIMARY_FIELD_NAME:
            if duplicate_nickname:
                self.delete_field(duplicate_nickname["field_id"])
                fields = [field for field in fields if field.get("field_id") != duplicate_nickname["field_id"]]
            self.update_field(primary_field["field_id"], PRIMARY_FIELD_NAME, int(primary_field.get("type") or TEXT_FIELD_TYPE))
            primary_field["field_name"] = PRIMARY_FIELD_NAME
            fields = [primary_field if field.get("field_id") == primary_field["field_id"] else field for field in fields]
        elif duplicate_nickname and primary_field and primary_field.get("field_id") != duplicate_nickname.get("field_id"):
            self.delete_field(duplicate_nickname["field_id"])
            fields = [field for field in fields if field.get("field_id") != duplicate_nickname["field_id"]]

        field_map = {field.get("field_name"): field for field in fields if field.get("field_name")}
        for field_name in field_names:
            if field_name == PRIMARY_FIELD_NAME:
                continue
            desired_type = FIELD_TYPE_BY_NAME.get(field_name, TEXT_FIELD_TYPE)
            existing = field_map.get(field_name)
            if not existing:
                created = self.create_field(field_name, desired_type)
                field_map[field_name] = created
                continue
            if int(existing.get("type") or TEXT_FIELD_TYPE) != desired_type:
                updated = self.update_field(existing["field_id"], field_name, desired_type)
                field_map[field_name] = updated

    def list_fields(self) -> list[dict]:
        app_token = self._ensure_app_token()
        data = self._request(
            "GET",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{self.target.table_id}/fields",
        )
        items = (((data or {}).get("data") or {}).get("items") or [])
        return items

    def create_field(self, field_name: str, field_type: int) -> dict:
        app_token = self._ensure_app_token()
        data = self._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{self.target.table_id}/fields",
            json={"field_name": field_name, "type": field_type},
        )
        return (data.get("data") or {}).get("field") or {"field_name": field_name, "type": field_type}

    def update_field(self, field_id: str, field_name: str, field_type: int) -> dict:
        app_token = self._ensure_app_token()
        data = self._request(
            "PUT",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{self.target.table_id}/fields/{field_id}",
            json={"field_name": field_name, "type": field_type},
        )
        return (data.get("data") or {}).get("field") or {"field_id": field_id, "field_name": field_name, "type": field_type}

    def delete_field(self, field_id: str) -> None:
        app_token = self._ensure_app_token()
        self._request(
            "DELETE",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{self.target.table_id}/fields/{field_id}",
        )

    def list_record_ids(self) -> list[str]:
        app_token = self._ensure_app_token()
        record_ids: list[str] = []
        page_token: str | None = None
        while True:
            params = {"page_size": 500}
            if page_token:
                params["page_token"] = page_token
            if self.target.view_id:
                params["view_id"] = self.target.view_id
            data = self._request(
                "GET",
                f"/open-apis/bitable/v1/apps/{app_token}/tables/{self.target.table_id}/records",
                params=params,
            )
            items = (((data or {}).get("data") or {}).get("items") or [])
            record_ids.extend(item["record_id"] for item in items if item.get("record_id"))
            if not ((data.get("data") or {}).get("has_more")):
                break
            page_token = (data.get("data") or {}).get("page_token")
            if not page_token:
                break
        return record_ids

    def batch_delete_records(self, record_ids: list[str]) -> None:
        if not record_ids:
            return
        app_token = self._ensure_app_token()
        self._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{self.target.table_id}/records/batch_delete",
            json=build_batch_delete_payload(record_ids),
        )

    def batch_create_records(self, records: list[dict]) -> None:
        if not records:
            return
        app_token = self._ensure_app_token()
        self._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{self.target.table_id}/records/batch_create",
            json={"records": records},
        )

    def list_existing_dedup_keys(self) -> set[str]:
        app_token = self._ensure_app_token()
        dedup_keys: set[str] = set()
        page_token: str | None = None
        while True:
            params = {"page_size": 500}
            if page_token:
                params["page_token"] = page_token
            if self.target.view_id:
                params["view_id"] = self.target.view_id
            data = self._request(
                "GET",
                f"/open-apis/bitable/v1/apps/{app_token}/tables/{self.target.table_id}/records",
                params=params,
            )
            items = (((data or {}).get("data") or {}).get("items") or [])
            for item in items:
                key = build_dedup_key(item.get("fields") or {})
                if key:
                    dedup_keys.add(key)
            if not ((data.get("data") or {}).get("has_more")):
                break
            page_token = (data.get("data") or {}).get("page_token")
            if not page_token:
                break
        return dedup_keys

    def _ensure_app_token(self) -> str:
        if self.target.app_token:
            return self.target.app_token
        if not self.target.wiki_token:
            raise RuntimeError("feishu bitable app_token is missing")
        data = self._request(
            "GET",
            "/open-apis/wiki/v2/spaces/get_node",
            params={"token": self.target.wiki_token},
        )
        node = (data.get("data") or {}).get("node") or {}
        app_token = node.get("obj_token")
        if not app_token:
            raise RuntimeError("failed to resolve bitable app_token from wiki link")
        self.target = BitableTarget(
            domain=self.target.domain,
            app_token=app_token,
            wiki_token=self.target.wiki_token,
            table_id=self.target.table_id,
            view_id=self.target.view_id,
        )
        return app_token

    def _request(self, method: str, path: str, **kwargs) -> dict:
        response = httpx.request(
            method,
            f"https://open.feishu.cn{path}",
            headers={
                "Authorization": f"Bearer {self._get_tenant_access_token()}",
                "Content-Type": "application/json",
            },
            timeout=self.timeout,
            **kwargs,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") not in (0, None):
            raise RuntimeError(f"feishu api error {payload.get('code')}: {payload.get('msg')}")
        return payload

    def _get_tenant_access_token(self) -> str:
        if self._tenant_access_token:
            return self._tenant_access_token
        response = httpx.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": self.app_id, "app_secret": self.app_secret},
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        token = payload.get("tenant_access_token")
        if not token:
            raise RuntimeError(f"failed to get feishu tenant_access_token: {payload.get('msg', 'unknown error')}")
        self._tenant_access_token = token
        return token


def _build_target(*, target_url: str | None, app_token: str | None, table_id: str | None, view_id: str | None) -> BitableTarget:
    if target_url:
        target = parse_bitable_target(target_url)
        app_token = app_token or target.app_token
        table_id = table_id or target.table_id
        view_id = view_id or target.view_id
        domain = target.domain
        wiki_token = target.wiki_token
    else:
        domain = "open.feishu.cn"
        wiki_token = None
    if not table_id:
        raise ValueError("feishu bitable table_id is required")
    return BitableTarget(
        domain=domain,
        app_token=app_token,
        wiki_token=wiki_token,
        table_id=table_id,
        view_id=view_id,
    )


def build_batch_delete_payload(record_ids: list[str]) -> dict:
    return {"records": record_ids}


def build_dedup_key(row: dict) -> str:
    profile_url = str(row.get("主页URL") or "").strip()
    if profile_url:
        return f"url:{profile_url}"
    douyin_id = str(row.get("抖音号") or "").strip()
    if douyin_id:
        return f"douyin_id:{douyin_id}"
    return ""


def get_missing_field_names(existing_fields: list[str], desired_fields: list[str]) -> list[str]:
    existing = set(existing_fields)
    return [field_name for field_name in desired_fields if field_name not in existing]


def _filter_new_rows(rows: list[dict], client, replace: bool) -> list[dict]:
    if replace:
        return rows
    existing_keys = client.list_existing_dedup_keys()
    seen_keys = set(existing_keys)
    filtered: list[dict] = []
    for row in rows:
        key = build_dedup_key(row)
        if key and key in seen_keys:
            continue
        if key:
            seen_keys.add(key)
        filtered.append(row)
    return filtered


def _chunked(items: list, size: int):
    for index in range(0, len(items), size):
        yield items[index:index + size]
