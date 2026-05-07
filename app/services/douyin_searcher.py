import asyncio
import os
import random
import re
import socket
import subprocess
import time
from pathlib import Path

from app.core.config import settings
from app.services.douyin_client import build_profile_url, build_search_url, parse_sec_uid
from app.services.target_filter import detect_beauty_fashion


class DouyinSearcher:
    """Use Playwright + Edge (CDP) to search Douyin creators.

    Default mode: **video search** — searches for beauty content videos,
    then extracts the author sec_uid from each video card.  This finds
    creators who are *actually making* beauty content, not just people
    with "美妆" in their username.

    Launches a separate Edge process with its own user-data-dir,
    so the user's daily-use Edge is never touched.
    """

    # Douyin user search fan-count filter labels → typically shown on the page
    FAN_FILTER_OPTIONS = [
        "1万-5万",
        "5万-10万",
        "10万-50万",
        "50万-100万",
        "100万以上",
    ]
    USER_CARD_SKIP_TEXTS = {
        "关注",
        "认证徽章",
        "发过相关视频",
        "已关注",
        "互相关注",
        "回关",
    }
    USER_CARD_EMPTY_SIGNATURES = {
        "此用户没有填写简介",
        "暂无简介",
        "暂时没有更多介绍",
    }
    AMBIGUOUS_USER_KEYWORDS = {"空瓶记"}
    EMPTY_BOTTLE_SUPPORT_WORDS = {
        "空瓶",
        "护肤",
        "美妆",
        "彩妆",
        "面膜",
        "精华",
        "乳液",
        "面霜",
        "防晒",
        "化妆品",
        "敏感肌",
        "油皮",
        "干皮",
        "肤质",
        "回购",
        "用完",
    }

    def __init__(
        self,
        headless: bool = False,
        browser_data_dir: str | None = None,
        edge_profile: str | None = None,
        search_type: str = "user",
        fan_filter: str | None = None,
        min_delay_seconds: int = 10,
        max_delay_seconds: int = 18,
        stealth_js_path: str = "libs/stealth.min.js",
    ) -> None:
        self.headless = headless
        resolved_browser_data_dir = browser_data_dir or settings.douyin_browser_user_data_dir or "browser_data/dy_auto"
        self.browser_data_dir = Path(resolved_browser_data_dir).resolve()
        self.edge_profile = edge_profile or settings.douyin_edge_profile or "Default"
        self.search_type = search_type  # "video" or "user"
        self.fan_filter = fan_filter  # e.g. "1万-5万", "10万-50万", etc.
        self.min_delay_seconds = min_delay_seconds
        self.max_delay_seconds = max_delay_seconds
        self.stealth_js_path = Path(stealth_js_path)
        self._pw_context_manager = None
        self._pw = None
        self._browser = None
        self._edge_proc = None
        self._context = None
        self._page = None
        self._playwright_timeout_error = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def search(
        self,
        keywords: list[str],
        pages_per_keyword: int = 2,
        on_keyword_done=None,
        enable_profile_api_enrich: bool = True,
    ) -> list[dict]:
        results: list[dict] = []
        seen_sec_uids: set[str] = set()
        clean_keywords = [k.strip() for k in keywords if k and k.strip()]

        mode_label = "视频搜索（从视频内容反推作者）" if self.search_type == "video" else "用户搜索"
        print(f"  📋 搜索模式: {mode_label}")
        if self.fan_filter:
            print(f"  📋 粉丝筛选: {self.fan_filter}")

        search_is_stubbed = getattr(self._search_keyword, "__self__", None) is not self
        session_methods_are_default = (
            getattr(self._open_search_session, "__self__", None) is self
            and getattr(self._close_search_session, "__self__", None) is self
        )
        should_manage_session = not (search_is_stubbed and session_methods_are_default)

        if should_manage_session:
            await self._open_search_session()
        try:
            for keyword in clean_keywords:
                keyword_results = await self._search_keyword(keyword, pages_per_keyword)
                new_results: list[dict] = []
                for row in keyword_results:
                    sec_uid = row.get("sec_uid")
                    if not sec_uid or sec_uid in seen_sec_uids:
                        continue
                    seen_sec_uids.add(sec_uid)
                    result = {
                        "sec_uid": sec_uid,
                        "nickname": row.get("nickname"),
                        "profile_url": build_profile_url(sec_uid),
                        "douyin_id": row.get("douyin_id"),
                        "verify_info": row.get("verify_info"),
                        "signature": row.get("signature"),
                        "follower_count": row.get("follower_count"),
                        "keyword": row.get("keyword") or keyword,
                    }
                    new_results.append(result)
                    results.append(result)
                if new_results and on_keyword_done:
                    callback_result = on_keyword_done(keyword, list(results), list(new_results), "search")
                    if asyncio.iscoroutine(callback_result):
                        await callback_result
                    if enable_profile_api_enrich:
                        await self._enrich_with_profile_api(new_results)
                        callback_result = on_keyword_done(keyword, list(results), list(new_results), "profile")
                        if asyncio.iscoroutine(callback_result):
                            await callback_result
                print(f"  🔍 关键词 \"{keyword}\" 完成，累计去重 {len(results)} 个达人")

            # Enrich results with profile API data (IP location, etc.)
            if should_manage_session and not on_keyword_done and enable_profile_api_enrich:
                await self._enrich_with_profile_api(results)
        finally:
            if should_manage_session:
                await self._close_search_session()
        return results

    # ------------------------------------------------------------------
    # Profile enrichment via Douyin internal API
    # ------------------------------------------------------------------

    async def _enrich_with_profile_api(self, results: list[dict]) -> None:
        """Fetch IP location and full profile via Douyin's internal API.

        Uses the same browser session to call /aweme/v1/web/user/profile/other/
        from within the page context (same-origin fetch, cookies included).
        """
        if not results or not self._page:
            return

        page = self._page
        total = len(results)
        success = 0
        fail = 0

        print(f"\n  🏠 通过抖音 API 补抓主页信息（IP属地/性别/精确粉丝数）...")

        for i, row in enumerate(results):
            sec_uid = row.get("sec_uid")
            if not sec_uid:
                continue

            try:
                profile = await page.evaluate("""async (sec_uid) => {
                    try {
                        const params = new URLSearchParams({
                            sec_user_id: sec_uid,
                            publish_video_strategy_type: "2",
                            personal_center_strategy: "1",
                            device_platform: "webapp",
                            aid: "6383",
                            channel: "channel_pc_web",
                            version_code: "190600",
                            version_name: "19.6.0",
                            cookie_enabled: "true",
                            browser_language: "zh-CN",
                            browser_platform: "Win32",
                            browser_online: "true",
                            engine_name: "Blink",
                            platform: "PC",
                        });
                        const resp = await fetch(
                            "/aweme/v1/web/user/profile/other/?" + params.toString(),
                            {credentials: "include"}
                        );
                        if (!resp.ok) return null;
                        const data = await resp.json();
                        const u = data.user || {};
                        return {
                            nickname: u.nickname || null,
                            ip_location: u.ip_location || null,
                            signature: u.signature || null,
                            follower_count: u.follower_count || null,
                            following_count: u.following_count || null,
                            total_favorited: u.total_favorited || null,
                            gender: u.gender || null,
                            unique_id: u.unique_id || u.short_id || null,
                        };
                    } catch(e) {
                        return null;
                    }
                }""", sec_uid)

                if profile and profile.get("ip_location"):
                    # Clean "IP属地：广东" → "广东"
                    ip_raw = profile["ip_location"] or ""
                    row["ip_location"] = re.sub(r"^IP属地[：:]?\s*", "", ip_raw).strip() or ip_raw
                    row["gender"] = {0: "未知", 1: "男", 2: "女"}.get(profile.get("gender"), "未知")
                    # Use API's precise follower count if available
                    if profile.get("follower_count"):
                        row["follower_count"] = profile["follower_count"]
                    # Use API's full signature if available (search card may truncate)
                    if profile.get("signature"):
                        row["signature"] = profile["signature"]
                    if profile.get("unique_id"):
                        row["douyin_id"] = profile["unique_id"]
                    success += 1
                else:
                    fail += 1
            except Exception:
                fail += 1

            # Rate limit: human-like delay every request
            if i < total - 1:
                delay = random.uniform(1.5, 3.0)
                await asyncio.sleep(delay)

            # Progress every 10
            if (i + 1) % 10 == 0 or i == total - 1:
                print(f"    📍 进度 {i + 1}/{total}，成功 {success}，失败 {fail}")

        print(f"  📍 API 补抓完成：{success}/{total} 成功获取 IP 属地")

    # ------------------------------------------------------------------
    # Per-keyword search
    # ------------------------------------------------------------------

    async def _search_keyword(self, keyword: str, pages: int) -> list[dict]:
        page = self._page
        if page is None:
            raise RuntimeError("search session is not open")

        search_url = build_search_url(keyword, 0, search_type=self.search_type)
        print(f"  🔍 搜索 \"{keyword}\"：{search_url}")
        await self._goto_with_retry(page, search_url)
        await page.wait_for_timeout(3000)

        if self.fan_filter and self.search_type == "user":
            await self._apply_fan_filter(page)

        rows: list[dict] = []
        timeout_error_cls = self._playwright_timeout_error
        PAGE_TIMEOUT = 90  # 单页最多等 90 秒，超时就跳过

        for page_index in range(max(pages, 1)):
            try:
                # 整页操作加超时保护：等选择器 + 提取 + 滚动
                await asyncio.wait_for(
                    self._process_one_page(page, keyword, page_index, pages, rows),
                    timeout=PAGE_TIMEOUT,
                )
            except asyncio.TimeoutError:
                print(f"    ⚠️ 第 {page_index + 1} 页超时（>{PAGE_TIMEOUT}秒），跳过", flush=True)
                break
            except timeout_error_cls:
                print(f"  ⚠️ 关键词 \"{keyword}\" 第 {page_index + 1} 页无搜索结果", flush=True)
                break
            except Exception as exc:
                print(f"    ⚠️ 第 {page_index + 1} 页出错: {exc}，跳过", flush=True)
                break

        return self._dedupe(rows)

    async def _process_one_page(self, page, keyword: str, page_index: int, total_pages: int, rows: list[dict]) -> None:
        """处理单页：等待加载 → 提取卡片 → 滚动翻页。独立出来方便加超时。"""
        timeout_error_cls = self._playwright_timeout_error
        try:
            await page.wait_for_selector(
                "a[href*='/user/']" if self.search_type == "user" else "a[href*='/video/'], a[href*='/user/']",
                timeout=15000,
            )
        except timeout_error_cls:
            print(f"  ⚠️ 关键词 \"{keyword}\" 第 {page_index + 1} 页无搜索结果", flush=True)
            return

        page_rows = await self._extract_cards(page, keyword)
        rows.extend(page_rows)
        print(f"    📄 第 {page_index + 1}/{total_pages} 页，本页提取 {len(page_rows)} 个作者", flush=True)

        if page_index + 1 < max(total_pages, 1):
            await self._scroll_and_wait(page)

    async def _open_search_session(self) -> None:
        if self._page is not None:
            return
        try:
            from playwright.async_api import TimeoutError as PlaywrightTimeoutError
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise RuntimeError(
                "Playwright is required: pip install playwright && python -m playwright install msedge"
            ) from exc

        self.browser_data_dir.mkdir(parents=True, exist_ok=True)
        self._pw_context_manager = async_playwright()
        self._pw = await self._pw_context_manager.__aenter__()
        self._playwright_timeout_error = PlaywrightTimeoutError
        self._browser, self._edge_proc = await self._launch_edge_cdp(self._pw)
        self._context = self._browser.contexts[0]
        if self.stealth_js_path.exists():
            await self._context.add_init_script(path=str(self.stealth_js_path))
        self._page = self._context.pages[0] if self._context.pages else await self._context.new_page()
        await self._ensure_login(self._page)

    async def _close_search_session(self) -> None:
        # Graceful shutdown: let Edge flush cookies to disk before killing it
        if self._browser is not None:
            try:
                # Close all pages first so Edge triggers cookie/state flush
                for ctx in self._browser.contexts:
                    for p in ctx.pages:
                        try:
                            await p.close()
                        except Exception:
                            pass
                await self._browser.close()
            except Exception:
                pass

        if self._edge_proc is not None and self._edge_proc.poll() is None:
            # Give Edge time to flush state to disk (cookies, localStorage, etc.)
            try:
                self._edge_proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self._edge_proc.terminate()
                try:
                    self._edge_proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._edge_proc.kill()

        if self._pw_context_manager is not None:
            try:
                await self._pw_context_manager.__aexit__(None, None, None)
            except Exception:
                pass
        self._pw_context_manager = None
        self._pw = None
        self._browser = None
        self._edge_proc = None
        self._context = None
        self._page = None
        self._playwright_timeout_error = None

    async def _goto_with_retry(self, page, url: str, attempts: int = 3):
        last_error = None
        for attempt in range(1, max(attempts, 1) + 1):
            try:
                return await page.goto(url, wait_until="domcontentloaded")
            except Exception as exc:
                last_error = exc
                if "ERR_ABORTED" not in str(exc) or attempt >= attempts:
                    raise
                print(f"  ⚠️ 页面跳转被中断，准备重试 {attempt}/{attempts}: {url}")
                await page.wait_for_timeout(1500 * attempt)
        raise last_error

    # ------------------------------------------------------------------
    # CDP Edge launcher
    # ------------------------------------------------------------------

    async def _launch_edge_cdp(self, pw):
        port = self._free_port()
        edge_exe = self._find_edge()
        args = [
            edge_exe,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={self.browser_data_dir}",
            f"--profile-directory={self.edge_profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--new-window",
            "about:blank",
        ]
        if self.headless:
            args.append("--headless=new")

        print(f"  🌐 启动 Edge (CDP 端口 {port})...", flush=True)
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                await asyncio.sleep(0.3)
        else:
            proc.terminate()
            raise RuntimeError(f"Edge CDP 端口 {port} 等待超时，请确认 Edge 已安装")

        print(f"  🌐 Edge 已连接", flush=True)
        browser = await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        return browser, proc

    @staticmethod
    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    @staticmethod
    def _find_edge() -> str:
        candidates = [
            Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        return "msedge"

    # ------------------------------------------------------------------
    # Login
    # ------------------------------------------------------------------

    async def _ensure_login(self, page) -> None:
        await page.goto("https://www.douyin.com/", wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)

        if await self._is_logged_in(page):
            print("  ✅ 抖音已登录（cookie 持久化生效）")
            return

        # Double-check: reload once in case cookies loaded late
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        if await self._is_logged_in(page):
            print("  ✅ 抖音已登录（二次检测通过）")
            return

        print("  ⏳ 未检测到登录状态，请在弹出的自动化 Edge 窗口扫码登录…")
        print("     （这个窗口跟你日常用的 Edge 完全独立，不影响你正常浏览）")
        print("     （等待最多 5 分钟，登录成功后自动继续）")

        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            await page.wait_for_timeout(3000)
            try:
                if await self._is_logged_in(page):
                    print("  ✅ 扫码登录成功！")
                    # Reload to solidify session state
                    await page.reload(wait_until="domcontentloaded")
                    await page.wait_for_timeout(2000)
                    return
            except Exception:
                continue

        raise RuntimeError(
            "抖音未登录：5 分钟内没有检测到登录状态。"
            "请重新运行命令，并在弹出的自动化 Edge 窗口扫码登录。"
        )

    async def _is_logged_in(self, page) -> bool:
        """Detect Douyin login status via multiple fallback signals.

        Douyin's real session cookies (sessionid, sid_tt, uid_tt) are HttpOnly
        so JS `document.cookie` cannot read them.  We check several non-HttpOnly
        indicators and DOM cues instead.
        """
        return await page.evaluate("""() => {
            // 1. localStorage flag (may be set by Douyin's own JS)
            try {
                const flag = window.localStorage.getItem("HasUserLogin");
                if (flag === "1") return true;
            } catch(e) {}

            const ck = document.cookie || "";

            // 2. LOGIN_STATUS cookie (sometimes present)
            if (ck.includes("LOGIN_STATUS=1")) return true;

            // 3. login_time cookie — set on login, non-HttpOnly, survives restart
            if (/login_time=\d+/.test(ck)) return true;

            // 4. passport_auth_mix_state cookie — set after auth
            if (ck.includes("passport_auth_mix_state=")) return true;

            // 5. DOM-based: logged-in users have an avatar or profile link in the header
            const avatars = document.querySelectorAll(
                '[class*="avatar"], [class*="Avatar"], [data-e2e="user-info"]'
            );
            for (const el of avatars) {
                if (el.offsetParent !== null && el.querySelector('img')) return true;
            }

            // 6. Check if any element hints at logged-in state
            const loginBtns = document.querySelectorAll('[class*="login"], [class*="Login"]');
            let hasLoginPrompt = false;
            for (const btn of loginBtns) {
                const text = (btn.textContent || "").trim();
                if (text.includes("登录") && btn.offsetParent !== null) {
                    hasLoginPrompt = true;
                    break;
                }
            }
            // If no login prompt is visible, we're likely logged in
            // (only use this as weak signal, combined with having some cookies)
            if (!hasLoginPrompt && ck.includes("sessionid")) return true;

            return false;
        }""")

    # ------------------------------------------------------------------
    # Search-page filters (fan count etc.)
    # ------------------------------------------------------------------

    async def _apply_fan_filter(self, page) -> None:
        """Click the fan-count filter on Douyin's user search page.

        Douyin shows filter tabs like: 不限 | 1万-5万 | 5万-10万 | 10万-50万 | ...
        We find the matching text element and click it.
        """
        target = self.fan_filter
        try:
            # Strategy 1: Playwright's get_by_text (exact match on the label)
            el = page.get_by_text(target, exact=True)
            count = await el.count()
            if count > 0:
                await el.first.click()
                await page.wait_for_timeout(2000)
                print(f"  ✅ 已选择粉丝数筛选: {target}")
                return

            # Strategy 2: broader search — find any element containing the text
            el2 = await page.query_selector(f'text="{target}"')
            if el2:
                await el2.click()
                await page.wait_for_timeout(2000)
                print(f"  ✅ 已选择粉丝数筛选: {target}")
                return

            # Strategy 3: JS click — scan all spans/divs for matching text
            clicked = await page.evaluate("""(target) => {
                const els = [...document.querySelectorAll('span, div, a, li, button')];
                for (const el of els) {
                    if (el.textContent.trim() === target && el.offsetParent !== null) {
                        el.click();
                        return true;
                    }
                }
                return false;
            }""", target)
            if clicked:
                await page.wait_for_timeout(2000)
                print(f"  ✅ 已选择粉丝数筛选: {target}")
                return

            print(f"  ⚠️ 未找到粉丝数筛选「{target}」按钮，将搜索全部粉丝范围")
        except Exception as exc:
            print(f"  ⚠️ 粉丝数筛选点击失败: {exc}，继续搜索")

    # ------------------------------------------------------------------
    # Card extraction — uses DOM structure (separate spans per field)
    # ------------------------------------------------------------------

    async def _extract_cards(self, page, keyword: str) -> list[dict]:
        """Extract creator info from Douyin user search cards via structured text nodes."""
        payload = await page.evaluate("""(keyword) => {
            const anchors = Array.from(document.querySelectorAll("a[href*='/user/']"));
            const results = [];
            const seenHrefs = new Set();

            for (const a of anchors) {
                const href = a.href || "";
                if (href.includes("/user/self")) continue;
                const cleanHref = href.split("?")[0];
                if (seenHrefs.has(cleanHref)) continue;
                seenHrefs.add(cleanHref);

                // Walk up to the card container (stop before we hit a parent with multiple user links)
                let card = a;
                for (let i = 0; i < 8; i++) {
                    if (!card.parentElement) break;
                    const parent = card.parentElement;
                    if (parent.querySelectorAll("a[href*='/user/']").length > 3) break;
                    card = parent;
                }

                const nodes = [...card.querySelectorAll("span, a, div, p")];
                const seen = new Set();
                const texts = [];
                for (const el of nodes) {
                    if (!el || el.offsetParent === null) continue;
                    const text = (el.textContent || "").trim();
                    if (!text) continue;
                    const hasSameChildText = [...el.children].some(child => ((child.textContent || "").trim() === text));
                    if (hasSameChildText) continue;
                    if (!seen.has(text)) {
                        seen.add(text);
                        texts.push(text);
                    }
                }

                results.push({
                    anchor_text: (a.textContent || "").trim(),
                    card_text: (card.innerText || "").trim(),
                    profile_url: href,
                    texts,
                    keyword,
                });
            }
            return results;
        }""", keyword)

        rows: list[dict] = []
        for item in payload:
            row = self._build_user_result(item, keyword)
            if not row:
                continue
            if self.search_type == "user" and not self._should_keep_user_result(row, keyword):
                continue
            rows.append(row)
        return rows

    async def _scroll_and_wait(self, page) -> None:
        try:
            await page.evaluate("""async () => {
                const sleep = (ms) => new Promise(r => setTimeout(r, ms));
                for (let i = 0; i < 4; i++) {
                    window.scrollBy(0, Math.max(document.documentElement.clientHeight, 900));
                    await sleep(1100);
                }
            }""")
        except Exception as exc:
            if "Execution context was destroyed" not in str(exc):
                raise
            print("    ⚠️ 页面滚动时发生重绘/跳转，重新尝试一次滚动")
            await page.wait_for_timeout(1200)
            await page.evaluate("""async () => {
                const sleep = (ms) => new Promise(r => setTimeout(r, ms));
                for (let i = 0; i < 4; i++) {
                    window.scrollBy(0, Math.max(document.documentElement.clientHeight, 900));
                    await sleep(1100);
                }
            }""")
        await page.wait_for_timeout(2200)
        delay = random.randint(self.min_delay_seconds, self.max_delay_seconds)
        print(f"    ⏱️ 拟人等待 {delay} 秒...")
        await asyncio.sleep(delay)

    def _dedupe(self, rows: list[dict]) -> list[dict]:
        seen: set[str] = set()
        result: list[dict] = []
        for row in rows:
            uid = row.get("sec_uid")
            if not uid or uid in seen:
                continue
            seen.add(uid)
            result.append(row)
        return result

    @classmethod
    def _build_user_result(cls, item: dict, keyword: str) -> dict | None:
        profile_url = item.get("profile_url")
        sec_uid = parse_sec_uid(profile_url)
        if not sec_uid or sec_uid == "self":
            return None

        texts = cls._normalize_card_texts(item.get("texts") or [], item.get("card_text") or "")
        nickname = cls._clean_nickname(item.get("anchor_text") or "")
        if not nickname:
            nickname = cls._fallback_nickname(texts)

        verify_parts: list[str] = []
        signature_parts: list[str] = []
        metadata_started = False
        for text in texts:
            if text == nickname or text in cls.USER_CARD_SKIP_TEXTS:
                continue
            if cls._looks_like_metadata(text):
                metadata_started = True
                continue
            if metadata_started:
                signature_parts.append(text)
            else:
                verify_parts.append(text)

        verify_info = cls._unique_join(verify_parts)
        signature = cls._clean_signature(cls._unique_join(signature_parts), nickname)
        follower_count = next((count for count in (cls._parse_follower_count(text) for text in texts) if count is not None), None)
        douyin_id = next((value for value in (cls._extract_douyin_id(text) for text in texts) if value), None)

        return {
            "sec_uid": sec_uid,
            "nickname": nickname,
            "douyin_id": douyin_id,
            "profile_url": profile_url,
            "signature": signature,
            "verify_info": verify_info,
            "follower_count": follower_count,
            "keyword": keyword,
        }

    @classmethod
    def _normalize_card_texts(cls, texts: list[str], card_text: str) -> list[str]:
        ordered: list[str] = []
        seen: set[str] = set()

        def push(value: str) -> None:
            text = cls._normalize_space(value)
            if not text or text in seen:
                return
            seen.add(text)
            ordered.append(text)

        for text in texts:
            push(text)
        for line in re.split(r"[\r\n]+", card_text or ""):
            push(line)
        return ordered

    @staticmethod
    def _normalize_space(text: str) -> str:
        return re.sub(r"\s+", " ", (text or "").strip())

    @classmethod
    def _clean_nickname(cls, text: str) -> str:
        if not text:
            return ""
        text = cls._normalize_space(text)
        text = re.sub(r"\s*发过相关视频$", "", text).strip()
        text = re.sub(r"(关注|已关注|互相关注|回关)$", "", text).strip()
        return text

    @classmethod
    def _fallback_nickname(cls, texts: list[str]) -> str | None:
        for text in texts:
            if text in cls.USER_CARD_SKIP_TEXTS:
                continue
            if cls._looks_like_metadata(text):
                continue
            if len(text) <= 1:
                continue
            return text
        return None

    @classmethod
    def _clean_signature(cls, text: str, nickname: str | None) -> str | None:
        cleaned = cls._normalize_space(text)
        if nickname:
            cleaned = cleaned.replace(nickname, "").strip()
        if cleaned in cls.USER_CARD_EMPTY_SIGNATURES:
            return cleaned
        return cleaned or None

    @staticmethod
    def _looks_like_metadata(text: str) -> bool:
        return any(token in text for token in ("抖音号", "获赞", "粉丝"))

    @staticmethod
    def _extract_douyin_id(text: str) -> str | None:
        if "抖音号" not in text:
            return None
        match = re.search(
            r"抖音号[:：]\s*([A-Za-z0-9._-]+?)(?=(?:\d+(?:\.\d+)?(?:万|亿)?获赞)|(?:\d+(?:\.\d+)?(?:万|亿)?粉丝)|$)",
            text,
        )
        if match:
            return match.group(1)
        fallback = re.search(r"抖音号[:：]\s*([A-Za-z0-9._-]+)", text)
        return fallback.group(1) if fallback else None

    @staticmethod
    def _parse_follower_count(text: str) -> int | None:
        match = re.search(r"(\d+(?:\.\d+)?)(亿|万)?粉丝", (text or "").replace(",", ""))
        if not match:
            return None
        value = float(match.group(1))
        unit = match.group(2)
        if unit == "亿":
            value *= 100_000_000
        elif unit == "万":
            value *= 10_000
        return round(value)

    @classmethod
    def _should_keep_user_result(cls, row: dict, keyword: str) -> bool:
        nickname = row.get("nickname") or ""
        signature = row.get("signature") or ""
        verify_info = row.get("verify_info") or ""

        beauty_match = detect_beauty_fashion(signature, nickname, verify_info)
        if beauty_match.is_match:
            return True

        if keyword not in cls.AMBIGUOUS_USER_KEYWORDS:
            return True

        support_text = f"{signature} {verify_info}".lower()
        return any(word.lower() in support_text for word in cls.EMPTY_BOTTLE_SUPPORT_WORDS)

    @staticmethod
    def _unique_join(parts: list[str]) -> str | None:
        cleaned: list[str] = []
        seen: set[str] = set()
        for part in parts:
            text = re.sub(r"\s+", " ", (part or "").strip())
            if not text or text in seen:
                continue
            seen.add(text)
            cleaned.append(text)
        return " ".join(cleaned) or None
