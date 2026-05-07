# 抖音达人建联工具

当前版本已经开始从“双项目拼接”切到“单项目统一入口”：

- Web 搜索页：`/admin/search`
- 后台触发 API：`POST /pipeline/run`
- 任务进度查询：`GET /pipeline/status/{task_id}`
- 历史任务列表：`GET /search-tasks`
- CLI 一键跑通：`python run_pipeline.py --keywords "美妆,护肤"`

搜索阶段使用本项目内的 `DouyinSearcher`，不再依赖跨目录执行旧脚本；抓取、联系方式抽取、评分、CSV 导出继续复用当前项目里的主链路。

一个本地工具：批量采集抖音达人**主页简介里公开展示的商务联系方式**（邮箱/微信/QQ/手机），整理成可建联的联系人库，方便人工外联。

> 抖音达人通常会在主页 bio / 签名里主动写明商务合作联系方式（"商务合作 vx: xxx"、"商务邮箱: xxx@xx"），这就是本工具的采集目标。**只采达人本人公开主动展示的字段，不抓评论/粉丝/私信/视频站内交互数据。**

---

## 一、核心目标

输入抖音达人主页 URL（或 sec_uid 列表）→ 抓取主页 → 解析 bio/签名 → 抽取公开商务联系方式 → 入库 → 导出建联清单。

不做：CRM 平台、品牌撮合、授权报名表那些重业务流程。

---

## 二、数据采集范围

### 采集

- 达人主页基础字段：昵称、抖音号、sec_uid、头像、签名（bio / signature）、粉丝数、获赞数、作品数、地区、认证信息
- bio / 签名 / 主页公开文本里的：邮箱、微信号、QQ、手机号、小红书号、其他社交账号
- **近期视频公开元数据**（仅用于推断内容方向 / 受众性别）：视频标题文案（desc）、话题标签（#hashtag）、合集名、发布时间。默认抓最近 20–30 条
- 主页 URL 与抓取时间快照

### 不采集

- 视频本体（不下载 mp4 / 不抓播放数 / 点赞数 / 转发数）
- 评论区
- 粉丝列表
- 私信
- 任何需要登录态才能看到的数据

> 视频元数据只取**标题 + 话题标签 + 合集**这类达人主动发布的纯文本，作为内容方向分析输入；不存储视频媒体、不分析互动数据。

---

## 三、抓取方式

候选三选一或组合：

1. **Scrapfly**（推荐）：`asp=true` + `country=cn` + `render_js=true` 抓 `https://www.douyin.com/user/{sec_uid}` 或 `https://www.iesdouyin.com/share/user/{sec_uid}`
2. **直连 HTTP + 解析 SSR JSON**：抖音主页 HTML 里有 `RENDER_DATA` / `_SSR_HYDRATED_DATA` 这类 SSR 数据块，URL decode + JSON parse 后能拿到 user 对象（含 `signature` 字段）
3. **playwright/无头浏览器**：作为前两条失败时的备用通道

实现层封装一个 `DouyinProfileFetcher`，对外只暴露 `fetch(profile_url) -> ProfileRaw`。

抓取速率必须节流（默认 1 req / 3-5s，可配置），失败重试带指数退避。

---

## 四、联系方式抽取规则

对 `signature` + 主页公开文本（合并成 `clean_text`）跑下面的正则/启发式：

| 类型 | 规则要点 |
|---|---|
| email | 标准邮箱正则；常见混淆 `xxx [at] xx [dot] com` 也要还原 |
| wechat | 关键词：`vx / v: / 微信 / 威信 / wechat / 加我`，后跟 `[A-Za-z0-9_-]{5,30}` |
| qq | 关键词：`qq / Q：/ 企鹅`，后跟 `\d{5,12}` |
| phone | 中国手机号 `1[3-9]\d{9}`；处理 `158-xxxx-xxxx` 等分隔形式 |
| xhs | `小红书 / 小红薯 / xhs` + 用户名 |
| other | 兜底其他社交账号 |

**置信度打分**：

- `high`：上下文出现"商务/合作/business/商单/商务合作"等关键词
- `medium`：有联系方式但无商务关键词
- `low`：弱上下文

代码：`app/services/contact_extraction.py`。

---

## 四点五、目标达人过滤器（核心业务规则）

我们要的达人画像：

| 维度 | 目标值 |
|---|---|
| 内容方向 | 美妆 / 彩妆 / 护肤 / 香水 / 美甲 / 时尚 / 穿搭 / 配饰 |
| 带货能力 | 有商品橱窗 或 有直播带货记录 |
| 粉丝量 | 10,000 ≤ follower_count ≤ 800,000 |
| 粉丝性别 | 女性占比 ≥ 65%（理想 ≥ 70%） |

### 1) 美妆时尚识别（`is_beauty_fashion`）

对 `signature + nickname + verify_info` 做关键词命中：

- 中文：`美妆 / 彩妆 / 护肤 / 化妆 / 口红 / 香水 / 美甲 / 时尚 / 穿搭 / 搭配 / 种草 / 试色 / OOTD / 好物 / 女装 / 配饰`
- 英文：`beauty / makeup / skincare / fashion / cosmetic / lipstick / fragrance`
- 反向词（命中即降权）：`军事 / 数码 / 科技 / 财经 / 三农 / 游戏 / 体育 / 汽车`

命中任一正向词且未命中反向词 → `is_beauty_fashion=true`。

### 2) 带货能力（`has_ecommerce`）

抖音主页 SSR JSON / DOM 里这些字段任一为真即视为有带货：

- `with_commerce_entry / with_fusion_shop_entry`（橱窗入口）
- `with_new_goods` / 商品 tab 数量 > 0
- `room_id` / 直播状态字段（曾开播）
- 认证文案含 `带货 / 好物推荐官 / 主播`

### 3) 粉丝量区间

`10000 <= follower_count <= 800000`，超出区间直接降到 C/D 评级。

### 4) 粉丝女性占比（最难拿到的字段）

抖音个人主页**不公开粉丝画像**，按可得性优先级取：

1. **巨量星图 / 巨量算数 公开页**（如该达人入驻）：解析公开页"粉丝画像"模块 → `female_ratio_source=xingtu / arithmetic`，置信 `high`
2. **第三方榜单页**（飞瓜、新抖、蝉妈妈等公开页）→ `female_ratio_source=third_party`，置信 `medium`
3. **手动录入**：运营拿到内部数据后填表 → `female_ratio_source=manual`，置信 `high`
4. **基于视频内容方向推断**（核心兜底，详见下条）→ `female_ratio_source=content_inferred`，置信 `medium`
5. **基于 bio/认证关键词的轻量启发式** → `female_ratio_source=bio_inferred`，置信 `low`
6. 全部拿不到 → `female_ratio=null, source=unknown`，**不直接淘汰**，留给运营复核

#### 4.x 基于视频内容推断女性占比

这是第一版的主力通路，比 bio 启发式准得多。输入：近期 20–30 条视频的 `desc + hashtags + 合集名` 拼成一段文本，记为 `content_corpus`。

打分逻辑（`audience_enricher.infer_female_ratio_from_content`）：

- **女性强信号词**（命中一次 +1）：`姐妹 / 姐妹们 / 闺蜜 / 女生 / 小姐姐 / 妈妈 / 宝妈 / 准妈妈 / 孕妈 / 精致女孩 / OOTD / 穿搭 / 试色 / 口红 / 眼影 / 粉底 / 腮红 / 香水 / 美甲 / 护肤 / 抗老 / 敏感肌 / 卸妆 / 防晒 / 内衣 / 减脂 / 闺房 / 女团`
- **女性弱信号词**（+0.5）：`种草 / 好物 / 平价 / 性价比 / 时尚 / 穿搭分享 / 一周穿搭`
- **男性强信号词**（-1）：`兄弟们 / 哥几个 / 老铁 / 球鞋 / 数码 / 装备 / 钓鱼 / 改装 / 健身房硬拉 / 军事 / 战术`
- **中性词**：忽略

```
raw_score = (女强 * 1 + 女弱 * 0.5) - (男强 * 1)
female_ratio ≈ sigmoid(raw_score / N) 映射到 [0.50, 0.92]
```

具体映射：

| `raw_score / 视频数` | 推断女粉占比 | 备注 |
|---|---|---|
| ≥ 0.6 | 0.85 | 强女性向（美妆/穿搭垂类） |
| 0.3 – 0.6 | 0.75 | 中等女性向 |
| 0.0 – 0.3 | 0.65 | 偏女性向 |
| -0.3 – 0.0 | 0.50 | 中性 |
| < -0.3 | 0.35 | 偏男性向（建议淘汰） |

边界规则：

- 视频样本 < 5 条 → 不推断，返回 null
- 同时命中"美妆/护肤/穿搭"主题 ≥ 5 条 → 直接锁定 ≥ 0.75，不再被中性词稀释
- 推断结果一律打 `medium` 置信，并在 `target_match_reason` 里记录命中的关键词，供人工复核

> 这个模块只读视频的**标题文案 + 话题标签**这类公开发布元数据，不读评论、不读视频本体、不读播放数据。

### 5) 综合 `target_match_score`（0–100）

| 项 | 分值 | 命中条件 |
|---|---|---|
| 美妆时尚 | 30 | `is_beauty_fashion=true` |
| 带货能力 | 25 | `has_ecommerce=true` |
| 粉丝量在区间 | 20 | 1w ≤ follower ≤ 80w |
| 女性占比 ≥ 70% | 15 | `female_ratio >= 0.70` |
| 女性占比 65%–70% | 8 | `0.65 <= female_ratio < 0.70`（与上一项二选一） |
| 公开商务联系方式 | 10 | `contacts` 中存在 `confidence ∈ {high, medium}` 的记录 |

评级：

- A：≥ 80（重点建联）
- B：60–79（可建联）
- C：40–59（观察）
- D：< 40 或粉丝量出区间（默认不联系）

### 6) API / 后台过滤参数

```
GET /creators?
  is_beauty_fashion=1
  &has_ecommerce=1
  &min_followers=10000
  &max_followers=800000
  &min_female_ratio=0.65
  &min_score=60
  &has_contact=1
```

后台列表页提供同名筛选器；CSV 导出默认按 `target_match_score DESC` 排序。

---

## 五、数据表（精简到 3 张）

### `creators` — 达人主档

```
id, nickname, douyin_id, sec_uid, profile_url,
avatar_url, signature, follower_count, following_count,
total_favorited, aweme_count, region, verify_info,
-- 过滤用字段 --
niche_tags, is_beauty_fashion, has_ecommerce,
female_ratio, female_ratio_source,
target_match_score, target_match_reason,
raw_snapshot_json, scraped_at, created_at, updated_at
```

- 唯一键：`sec_uid`（兜底 `douyin_id`）
- `niche_tags`：JSON 数组，如 `["美妆","彩妆","护肤","穿搭","时尚"]`，由 bio + 认证信息关键词匹配自动打标
- `is_beauty_fashion`：布尔，命中美妆时尚白名单关键词为 true
- `has_ecommerce`：布尔，主页是否带商品橱窗 / 直播带货标识（抖音主页公开可见）
- `female_ratio`：0–1 浮点，粉丝女性占比；**抖音公开主页不直接暴露**，来源见下文
- `female_ratio_source`：`xingtu / arithmetic / manual / inferred / unknown`
- `target_match_score`：0–100，按下面"过滤器"规则计算
- `target_match_reason`：JSON，记录命中/未命中的项

### `contacts` — 抽取出的联系方式

```
id, creator_id, contact_type, contact_value,
context_snippet, confidence, source_field,
is_valid, dedup_key, created_at
```

- `contact_type`：`email / wechat / qq / phone / xhs / other`
- `dedup_key = (creator_id, contact_type, contact_value)` 唯一
- `confidence`：`high / medium / low`

### `outreach` — 外联记录（轻量）

```
id, creator_id, contact_id, channel, operator,
contacted_at, status, note, created_at
```

- `status`：`pending / contacted / replied / interested / rejected / do_not_contact`

> 不做品牌库、撮合记录、consent 这些重业务表。

---

## 六、工作流

1. **输入关键词**：CLI `run_pipeline.py` 或后台 `/admin/search`
2. **抖音搜索**：`DouyinSearcher` 用 Edge + 登录态搜索达人并按 `sec_uid` 去重
3. **入库建档**：候选达人写入 `creators`，保留 `search_keyword/source`
4. **主页抓取**：`DouyinProfileFetcher` 跑 Scrapfly 抓主页
5. **联系方式抽取**：`contact_extraction` 先抽 email，再抽 wechat/qq/phone，避免邮箱子串误抽
6. **打标 + 评分**：`target_filter` 计算方向、带货、受众和 `target_match_score`
7. **导出 / 浏览**：后台筛选或导出 CSV
8. **人工外联**：运营按结果触达，回写 `outreach`

---

## 七、技术栈

- Python 3.11+ / FastAPI
- SQLAlchemy + Alembic + SQLite（默认）/ PostgreSQL（可选）
- Pydantic v2
- httpx + Scrapfly SDK
- Jinja2 后台模板
- pytest

> SQLite 起步，免去 docker / pg 启动成本；上量后切 PG。

---

## 八、目录结构

```
app/
  main.py                 # FastAPI app + admin 路由
  models.py               # 3 张表
  schemas.py
  db.py
  routers/
    creators.py
    scrape.py
    contacts.py
    outreach.py
    admin.py              # Jinja 页面
  services/
    douyin_fetcher.py     # 主页抓取（Scrapfly / 直连 / SSR JSON 解析）
    video_meta_fetcher.py # 近期视频标题+话题元数据抓取（不抓视频本体/评论/播放）
    contact_extraction.py
    target_filter.py      # 美妆时尚识别 + 带货识别 + 评分
    audience_enricher.py  # 粉丝女性占比（星图/算数/手动/视频内容推断/bio启发式）
    rate_limiter.py
  templates/
scripts/
  seed.py
  import_csv.py
  export_contacts.py
tests/
  test_extraction.py
  test_fetcher_parser.py
  test_target_filter.py
  test_audience_inference.py
examples/
  api.http
  sample_profile.html     # 离线样本，供解析测试使用
.env.example
requirements.txt
README.md
```

---

## 九、API 速览

```
POST  /creators/bulk          # 批量录入主页 URL / sec_uid
POST  /scrape/run             # body: {creator_ids:[...]} 或 {all_pending:true}
GET   /creators?is_beauty_fashion=1&has_ecommerce=1&min_followers=10000&max_followers=800000&min_female_ratio=0.65&min_score=60&has_contact=1
GET   /contacts?type=wechat&confidence=high
GET   /export/contacts.csv
POST  /outreach
PATCH /outreach/{id}
```

后台页面：统一搜索 / 达人列表 / 联系方式表 / 外联记录 / CSV 导出。

---

## 十、合规与自我约束（最低线）

定位是建联工具，但保留几条底线：

1. **只解析达人主页主动公开展示的字段**（signature 等），不抓评论/粉丝/私信/视频内交互
2. **节流抓取**，默认 1 req / 3-5s，不并发轰炸
3. **不模拟登录、不使用用户 Cookie**；登录态后才能拿到的数据直接跳过
4. **勿扰名单**：达人明确拒绝后写入 `outreach.status=do_not_contact`，后续抓取/外联自动跳过
5. **联系方式不对外售卖**，仅本团队内部建联使用

---

## 十一、第一版交付清单

1. `DouyinProfileFetcher`（Scrapfly + 直连 SSR JSON 解析两条通路，带节流与重试）
2. `contact_extraction` + 完整单测（覆盖 email / wechat / qq / phone 各种混淆形式）
3. `target_filter` + 单测（美妆时尚关键词、带货识别、评分边界）
4. `audience_enricher` 接通"手动录入 + 视频内容推断 + bio 启发式"三条通路，星图/算数/第三方榜单留 adapter 接口
5. `creators / contacts / outreach` 三张表 + Alembic 迁移
6. 批量录入 / 抓取触发 / 列表筛选（含目标过滤器）/ CSV 导出 API
5. Jinja 后台页面（列表 + 详情 + 导出）
6. `examples/sample_profile.html` 离线样本，pytest 跑过
7. `.env.example`、`requirements.txt`
8. 种子脚本灌入 5 个示例达人

---

## 十二、第一版不做

- 自动私信 / 自动加微信 / 自动拨号
- 抖音站内视频 / 评论 / 粉丝抓取
- 品牌撮合、报名表、consent 授权流
- 多租户 / 权限系统
- 数据大屏

---

## 十三、本地启动

```bash
python -m pip install -r requirements.txt
cp .env.example .env       # 填 SCRAPFLY_API_KEY（如使用 Scrapfly）
playwright install msedge
uvicorn app.main:app --reload --port 8000
```

- 后台：http://127.0.0.1:8000/admin
- API 文档：http://127.0.0.1:8000/docs

统一搜索入口：

```bash
python run_pipeline.py --keywords "美妆,护肤" --pages-per-keyword 2 --concurrency 3
```

或打开：

- `http://127.0.0.1:8000/admin/search`

测试：

```bash
python -m pytest -v
```
