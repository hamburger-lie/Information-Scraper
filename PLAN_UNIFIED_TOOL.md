# 抖音达人建联自动化工具 — 整合计划书

## 一、项目背景

当前有两个独立项目协同工作：

| 项目 | 职责 | 技术栈 |
|---|---|---|
| `mediacrawler/` | 搜索抖音关键词，收集达人 sec_uid | Playwright + Edge + 扫码登录 |
| `抖音建联达人/` | Scrapfly 抓主页、提取联系方式、导出 CSV | FastAPI + SQLAlchemy + Scrapfly |

通过 `run_pipeline.py` 桥接，流程已跑通：**84 个达人 → 82 个成功抓取 → 11 个有联系方式**。

**问题：**
- 两个项目分离，配置分散，需要手动切换目录
- MediaCrawler 有大量我们不需要的代码（小红书/B站/快手/微博/知乎/贴吧）
- 联系方式抽取有误抽 bug（邮箱被截取为 wechat）
- 没有 Web UI，全靠命令行 + curl
- 没有定时任务，每次手动跑

## 二、目标

合并成**一个项目**，一个命令启动，具备：

1. Web 界面操作（不用 curl）
2. 关键词管理 + 一键搜索
3. 自动抓取 + 联系方式提取
4. 达人筛选（美妆/粉丝范围/有无联系方式）
5. CSV / Excel 导出
6. 定时自动跑（可选）

## 三、架构设计

```
抖音建联达人/
├── app/
│   ├── core/                    # 配置、数据库
│   │   ├── config.py
│   │   └── database.py          # SQLite + WAL + 写锁
│   ├── models/
│   │   └── entities.py          # 4 张表：creators, contacts, search_tasks, outreach
│   ├── services/
│   │   ├── douyin_searcher.py   # [新] 从 MediaCrawler 提取的搜索核心
│   │   ├── douyin_fetcher.py    # Scrapfly 抓主页（住宅代理 + js_scenario wait）
│   │   ├── contact_extraction.py # 联系方式抽取（修复误抽 bug）
│   │   ├── target_filter.py     # 美妆/带货/粉丝范围筛选
│   │   └── pipeline.py          # [新] 全流程编排：搜索→导入→抓取→提取→评分
│   ├── api/
│   │   └── routes.py            # REST API
│   └── web/
│       ├── routes.py            # Web 页面路由
│       └── templates/           # Jinja2 模板
│           ├── dashboard.html   # 总览：状态分布、联系方式命中率、今日消耗
│           ├── search.html      # [新] 关键词管理 + 一键搜索
│           ├── creators.html    # 达人列表（筛选、排序）
│           ├── creator_detail.html
│           └── export.html      # 导出配置
├── browser_data/                # Playwright 登录态缓存
├── libs/
│   └── stealth.min.js           # 反检测 JS
├── run_pipeline.py              # CLI 一键脚本（保留）
├── .env
└── requirements.txt
```

## 四、数据库设计（4 张表）

### 4.1 creators（主表）
```sql
CREATE TABLE creators (
    id              INTEGER PRIMARY KEY,
    sec_uid         TEXT UNIQUE,
    nickname        TEXT,
    douyin_id       TEXT,
    profile_url     TEXT NOT NULL,
    signature       TEXT,
    follower_count  INTEGER,
    following_count INTEGER,
    total_favorited INTEGER,
    aweme_count     INTEGER,
    region          TEXT,
    verify_info     TEXT,
    gender          TEXT,           -- [新] Male/Female/Unknown
    avatar_url      TEXT,
    is_beauty_fashion BOOLEAN DEFAULT FALSE,
    has_ecommerce   BOOLEAN DEFAULT FALSE,
    female_ratio    REAL,
    target_match_score INTEGER DEFAULT 0,
    search_keyword  TEXT,           -- [新] 首次发现时的搜索词
    source          TEXT,           -- [新] search / manual / import
    status          TEXT DEFAULT 'pending',  -- pending/fetching/fetched/partial/fetch_failed
    scraped_at      DATETIME,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### 4.2 contacts（联系方式）
```sql
CREATE TABLE contacts (
    id              INTEGER PRIMARY KEY,
    creator_id      INTEGER REFERENCES creators(id),
    contact_type    TEXT NOT NULL,   -- email/wechat/qq/phone
    contact_value   TEXT NOT NULL,
    confidence      TEXT DEFAULT 'medium', -- high/medium/low
    context_snippet TEXT,
    source_field    TEXT,           -- signature/bio
    is_valid        BOOLEAN DEFAULT TRUE,
    dedup_key       TEXT UNIQUE,    -- creator_id:type:value
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### 4.3 search_tasks（搜索任务记录）[新]
```sql
CREATE TABLE search_tasks (
    id              INTEGER PRIMARY KEY,
    keywords        TEXT NOT NULL,
    status          TEXT DEFAULT 'pending', -- pending/searching/scraping/completed/failed
    total_found     INTEGER DEFAULT 0,
    total_scraped   INTEGER DEFAULT 0,
    total_contacts  INTEGER DEFAULT 0,
    started_at      DATETIME,
    finished_at     DATETIME,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### 4.4 outreach（外联记录）
```sql
CREATE TABLE outreach (
    id              INTEGER PRIMARY KEY,
    creator_id      INTEGER REFERENCES creators(id),
    contacted_via   TEXT,           -- email/wechat/phone
    contacted_at    DATETIME,
    response        TEXT,           -- no_reply/interested/declined
    notes           TEXT,
    do_not_contact  BOOLEAN DEFAULT FALSE,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

## 五、核心模块实现

### 5.1 douyin_searcher.py（从 MediaCrawler 提取）

只提取抖音搜索相关代码，删除其他 6 个平台：

```python
class DouyinSearcher:
    """用 Playwright + Edge 搜索抖音关键词，返回达人列表"""

    def __init__(self, headless=False):
        self.browser_data_dir = "browser_data/dy_user_data_dir"

    async def search(self, keywords: list[str], pages_per_keyword: int = 2) -> list[dict]:
        """
        搜索 → 返回 [{sec_uid, nickname, profile_url, signature, follower_count, keyword}]
        内部按 sec_uid 去重
        """

    async def _ensure_login(self):
        """检查 cookie 缓存，无效则弹二维码"""

    async def _search_keyword(self, keyword: str, pages: int) -> list[dict]:
        """单个关键词搜索，翻 N 页，随机间隔 7-11 秒"""
```

**从 MediaCrawler 提取的文件：**
- `media_platform/douyin/client.py` → `services/douyin_client.py`（搜索 API 调用、签名获取）
- `media_platform/douyin/login.py` → `services/douyin_login.py`（QR 码登录）
- `media_platform/douyin/help.py` → 合并到 searcher
- `libs/stealth.min.js` → 直接复制
- `tools/cdp_browser.py` → 不要（不用 CDP 模式）

**删除不要的：**
- 小红书/B站/快手/微博/知乎/贴吧所有代码
- store/ 目录（我们用自己的 SQLAlchemy）
- 评论抓取、视频下载、词云功能
- MySQL/Redis/MongoDB 存储方案

### 5.2 douyin_fetcher.py（优化现有）

```python
class DouyinProfileFetcher:
    """Scrapfly 住宅代理抓主页"""

    def fetch(self, profile_url: str) -> ProfileRaw:
        # 第一次就用完整配置：
        # - asp=true
        # - render_js=true
        # - country=cn
        # - proxy_pool=public_residential_pool
        # - js_scenario=[{wait: 3000}]
        # - max_retries=0（失败不重试）
```

**与当前版本的差异：**
- 删除多次重试逻辑（`max_retries=0`）
- 第一次请求就带 `proxy_pool=public_residential_pool` + `js_scenario`
- 删除 `_candidate_urls` 多 URL 尝试（只用 douyin.com/user/）
- 超时从 60s 改为 90s

### 5.3 contact_extraction.py（修复 bug）

**当前 bug：**
邮箱 `YvonneZhang@whmedia.com.cn` 中的 `onneZhang` 被误抽为 wechat。

**修复方案：**
1. 先抽 email（优先级高）
2. 抽 wechat 时排除已被 email 命中的子串
3. wechat 锚词必须紧邻值（不能隔了一个 email）

```python
def extract_contacts(signature: str) -> list[Contact]:
    results = []
    # 1. 先抽 email
    emails = _extract_emails(signature)
    results.extend(emails)
    # 2. 抽 wechat，排除 email 中出现的子串
    email_values = {e.value for e in emails}
    wechats = _extract_wechats(signature, exclude_substrings=email_values)
    results.extend(wechats)
    # 3. qq / phone
    ...
```

### 5.4 pipeline.py（全流程编排）[新]

```python
class Pipeline:
    """全流程编排"""

    async def run(self, keywords: list[str], concurrency: int = 3):
        task = create_search_task(keywords)

        # Step 1: 搜索
        searcher = DouyinSearcher()
        candidates = await searcher.search(keywords)
        save_candidates(candidates)

        # Step 2: 抓取（并发，写锁串行）
        fetcher = DouyinProfileFetcher(scrapfly_api_key=...)
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            pool.map(self._fetch_and_extract, pending_creator_ids)

        # Step 3: 评分
        for creator in creators:
            score_target_match(creator)

        # Step 4: 更新任务状态
        update_task_status(task)

    def _fetch_and_extract(self, creator_id):
        """抓主页 + 提取联系方式 + 评分（带 DB 写锁）"""
```

## 六、Web UI 设计

### 6.1 Dashboard（/admin/dashboard）
- 达人总数、今日新增
- 状态分布饼图（fetched/partial/pending/failed）
- 联系方式命中率
- Scrapfly 今日消耗
- 最近搜索任务列表

### 6.2 搜索页（/admin/search）[新]
- 关键词输入框（多个用逗号分隔）
- 每关键词页数（默认 2）
- 并发数（默认 3）
- "开始搜索" 按钮 → 后台跑全流程
- 实时进度条（WebSocket 或轮询）

### 6.3 达人列表（/admin/creators）
- 表格：昵称、粉丝、签名、联系方式、评分、状态
- 筛选：美妆/非美妆、有/无联系方式、粉丝范围
- 排序：粉丝数、评分、创建时间
- 批量操作：导出选中、重新抓取、标记勿扰

### 6.4 导出页（/admin/export）
- 全量导出 / 按筛选条件导出
- 格式：CSV / Excel
- 可选列

## 七、实现步骤（给 Codex 的任务清单）

### Phase 1: 整合搜索引擎（Day 1-2）

**Task 1.1: 提取 MediaCrawler 搜索核心**
- 从 `mediacrawler/media_platform/douyin/` 提取 `client.py`、`login.py`、`help.py`
- 合并成 `app/services/douyin_searcher.py` + `app/services/douyin_client.py`
- 复制 `libs/stealth.min.js`
- 删除所有其他平台代码引用
- 保持 Edge 浏览器 + 扫码登录 + cookie 缓存
- 保持随机间隔（7-11 秒/页）

**Task 1.2: 测试搜索模块**
- `tests/test_douyin_searcher.py`
- mock Playwright，验证搜索结果格式
- 验证 sec_uid 去重逻辑

### Phase 2: 优化抓取和抽取（Day 2-3）

**Task 2.1: 优化 douyin_fetcher.py**
- 删除多次重试（`max_retries=0`）
- 首次请求即用住宅代理 + js_scenario wait=3000
- 删除 `_candidate_urls` 多 URL 尝试
- 加 `_DB_WRITE_LOCK` 写锁（已实现）

**Task 2.2: 修复联系方式误抽 bug**
- `contact_extraction.py`：email 优先抽取，wechat 排除 email 子串
- 补回归测试：`YvonneZhang@whmedia.com.cn` 不应被抽出 wechat
- 补更多真实签名测试用例（从已抓取的 82 条里选 20 条）

**Task 2.3: DB 并发写锁**
- 确认 `_DB_WRITE_LOCK` 在 `_process_creator_sync` 中正确使用
- SQLite WAL 模式 + `busy_timeout=30000`
- 测试 5 并发写入无冲突

### Phase 3: 全流程编排（Day 3-4）

**Task 3.1: pipeline.py**
- 实现 `Pipeline.run()` 全流程
- 支持 CLI（`run_pipeline.py`）和 API（`POST /pipeline/run`）两种入口
- search_tasks 表记录每次运行的统计

**Task 3.2: 新增 API 端点**
- `POST /pipeline/run` — 触发全流程（关键词 + 并发数）
- `GET /pipeline/status/{task_id}` — 查进度
- `GET /search-tasks` — 历史搜索任务列表

### Phase 4: Web UI（Day 4-5）

**Task 4.1: 搜索页**
- `/admin/search` — 关键词输入 + 开始按钮
- 后台 asyncio.create_task 跑 pipeline
- 前端 5 秒轮询进度

**Task 4.2: 达人列表页改进**
- 加筛选控件（美妆/联系方式/粉丝范围）
- 加批量导出按钮
- 联系方式直接显示在表格里

**Task 4.3: Dashboard 改进**
- 联系方式命中率统计
- 搜索任务历史

### Phase 5: 清理和文档（Day 5）

**Task 5.1: 删除不需要的文件**
- 删 `mediacrawler/` 目录（代码已提取）
- 删 `app/services/bing_discovery.py`（被 searcher 替代）
- 删 `app/services/feigua_importer.py`（不再需要）
- 删 `app/services/discovery_search.py`（旧 PoC）
- 清理未使用的表和迁移

**Task 5.2: 更新 README.md**
- 反映新架构
- 一键启动说明
- 环境变量说明

**Task 5.3: requirements.txt 合并**
- 合并两个项目的依赖
- 锁定版本

## 八、技术约束

1. **Playwright 版本锁定 1.45.0** — MediaCrawler 的签名获取依赖此版本
2. **Edge 浏览器** — 不用 Playwright 内置 Chromium（抖音会拦截）
3. **Scrapfly 住宅代理** — 必须用 `public_residential_pool`，数据中心代理拿不到 RENDER_DATA
4. **SQLite + WAL + 写锁** — 并发抓取时串行写库，避免 database locked
5. **随机间隔** — 搜索翻页 7-11 秒，Scrapfly 请求间隔 2-5 秒
6. **cookie 缓存** — `browser_data/dy_user_data_dir/` 目录保留登录态，避免每次扫码
7. **js_scenario wait=3000** — Scrapfly 渲染后等 3 秒再取 HTML，确保 RENDER_DATA 加载

## 九、风险和缓解

| 风险 | 缓解 |
|---|---|
| 抖音扫码登录态过期（通常 7-30 天）| cookie 缓存 + 启动时检测，过期才弹二维码 |
| Scrapfly 额度耗尽 | 每日预算限制（SCRAPFLY_DAILY_BUDGET），dashboard 显示消耗 |
| 搜索结果重复率高（不同关键词命中同一达人）| 按 sec_uid 内存去重 + DB 唯一约束 |
| 联系方式命中率低（~13%）| 后续可加：评论区商务联系方式抓取、星图页抓取 |
| SQLite 并发写锁 | threading.Lock 串行写、WAL 模式、busy_timeout |
| MediaCrawler License（Non-Commercial）| 只提取搜索核心代码重写，不 fork 整个项目 |

## 十、验收标准

- [ ] `python run_pipeline.py --keywords "美妆,护肤"` 一条命令跑完全流程
- [ ] Web UI `/admin/search` 可以输入关键词触发搜索
- [ ] 达人列表可按"有联系方式"筛选
- [ ] CSV 导出包含所有字段
- [ ] 5 并发抓取无 DB 锁错误
- [ ] 联系方式误抽 bug 修复（email 子串不再被抽为 wechat）
- [ ] 全量测试通过（`pytest -q` 绿色）
- [ ] README 更新到位
