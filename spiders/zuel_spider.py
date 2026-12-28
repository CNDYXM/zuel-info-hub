"""ZUEL 爬虫引擎 — Playwright + BeautifulSoup 浏览器渲染方案

原理：
  1. 用 Playwright 控制 Chromium 无头浏览器，加载 JS 渲染的页面
  2. 用 BeautifulSoup 解析渲染后的完整 HTML
  3. 反爬绕过：stealth 脚本隐藏自动化特征 + 合理 UA
  4. 6 路并发抓取，共享一个浏览器进程，独立 context 隔离
  5. 抓取时拦截图片/媒体/字体/样式表，只保留解密与正文所需资源
  6. 分类只按文章 URL 的 cID 查 cid_table.py，不使用标题关键词
  （适用于 ZUEL 新平台的 JS 加密反爬站点；结果以结构化报告返回并带健康度保护）
"""

import asyncio
import os
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from cid_table import CID_CATEGORY_MAP, CID_EXCLUDED_SET, REGULATION_CIDS
from config import (
    FALLBACK_CATEGORY,
    MIN_HEALTHY_SITE_RATIO,
    CRAWL_DELAY_SECONDS,
    RECENT_DAYS,
    REGULATION_COLUMNS,
    REGULATIONS_CATEGORY,
)
from storage import atomic_write_json, read_json
from timeutils import (
    now_local,
    parse_article_date,
    parse_first_seen,
    is_recent_article,
    recent_min_day,
)

# ── 链接过滤规则 ──

GOOD_PATTERN = re.compile(
    r"(/info/|/content/|/art/|/article/|"
    r"/\d{4}/\d{4}/|/\d{4}/\d{2}\d{2}/|"
    r"info_|content_|art_|page\.htm|/page\.)")
BAD_PATTERN = re.compile(
    r"(/main\b|/index\b|/list\.|/list-\d+\.html|/services|/_redirect|"
    r"#information|#notice|javascript:|"
    r"/map|/rss|/sitemap|/login|/register|/search)")
BAD_TITLES = ["首页", "下一页", "上一页", "更多", "搜索", "登录", "注册",
              "设为首页", "加入收藏", "联系我们", "网站地图", "rss",
              "信息系统", "科研机构", "组织机构", "跳转"]
NON_ARTICLE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg", ".webp",
                    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
                    ".zip", ".rar", ".mp4", ".mp3", ".avi", ".mov", ".wmv",
                    ".css", ".js", ".ico", ".woff", ".ttf")


def is_article(url, title):
    """判断是否为有效文章链接"""
    if not url or not title or len(title) < 5 or len(title) > 200:
        return False
    u = url.lower()
    if u.endswith(NON_ARTICLE_EXTS) or "/_upload/" in u:
        return False
    if BAD_PATTERN.search(u):
        return False
    for kw in BAD_TITLES:
        if kw in title:
            return False
    if "zuel.edu.cn" not in u:
        return False
    return bool(GOOD_PATTERN.search(u)) or u.endswith(('.htm', '.html'))


def is_recent_url(url):
    """检查 URL 中的日期是否为 7 日内"""
    m = re.search(r"/(\d{4})/(\d{2})(\d{2})/", url)
    if m:
        try:
            d = datetime.strptime(f"{m.group(1)}-{m.group(2)}-{m.group(3)}", "%Y-%m-%d")
            # 与站点日期同为朴素日期，统一以北京时间的当天为基准
            return d.date() >= now_local().date() - timedelta(days=RECENT_DAYS - 1)
        except ValueError:
            pass
    return True


def extract_date(text, url=""):
    """从 URL 或文本中提取日期"""
    if url:
        m = re.search(r"/(\d{4})/(\d{2})(\d{2})/", url)
        if m:
            return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    if text:
        m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
        if m:
            return f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"
        m2 = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
        if m2:
            return f"{m2.group(1)}-{m2.group(2).zfill(2)}-{m2.group(3).zfill(2)}"
    return ""


def norm_url(href, base):
    """将相对 URL 转为绝对 URL"""
    if not href or not href.strip():
        return None
    href = href.strip()
    if href.startswith("#") or href.startswith("javascript"):
        return None
    if href.startswith("http"):
        return href
    p = urlparse(base)
    if href.startswith("/"):
        return f"{p.scheme}://{p.netloc}{href}"
    return base.rstrip("/") + "/" + href.lstrip("/")


# 列表模板中真正承载标题的子元素 class（如法学院、文澜新闻网等的 .news_title）
_TITLE_CLASS_RE = re.compile(
    r"^(?:news[_-]?title|newsTitle|arti(?:cle)?[_-]?title|artiTitle|articleTitle|title)$"
)
# 尾部展示性日期/日程：2026.12.24、2026-12-22、2026年12月24日15:30 + 短地点
_TRAILING_SCHEDULE_RE = re.compile(
    r"(?<!\d)(?:19|20)\d{2}"
    r"(?:年\d{1,2}月\d{1,2}日|[-./]\d{1,2}[-./]\d{1,2})"
    r"(?:[（(]周?[一二三四五六日][)）])?"
    r"(?:\s*\d{1,2}[:：]\d{2}(?:[^，。；;！？!?]{0,32})?)?\s*$"
)


def extract_anchor_title(a):
    """从列表链接提取标题：优先语义化标题子元素，其次完整 title 属性，最后才用整段可见文字。

    部分学院把发布日期、主讲人、讲座时间和地点全部拼进 <a>，整段取文字会混入元数据；
    也有站点用 CSS 省略号截短可见文字，但 title 属性或子元素里保留完整标题。
    """
    semantic = []
    for node in a.find_all(True):
        classes = node.get("class") or []
        if any(_TITLE_CLASS_RE.match(c) for c in classes):
            text = node.get_text(strip=True)
            if len(text) >= 5:
                semantic.append(text)
    attr = (a.get("title") or "").strip()
    if semantic:
        best = max(semantic, key=len)
        # 语义节点本身若被显式省略而 title 属性更完整，采用完整属性
        if attr and len(attr) > len(best) and (best.endswith("…") or best.endswith("...") or attr.startswith(best.rstrip("…."))):
            return attr
        return best
    if attr:
        return attr
    return a.get_text(strip=True)


def clean_title(title):
    """清洗标题：去前部日期前缀、去尾部展示性日期/地点元数据；保留完整标题，不在数据层截断。"""
    if not title or len(title) < 8:
        return title

    # ── 去头部日期前缀 ──
    head_patterns = [
        r'^\d{6}\d{0,2}\s*',                # 202605 / 20260512
        r'^\d{4}年\d{1,2}月\d{1,2}日\s*',   # 2026年06月12日
        r'^\d{4}\.\d{2}\.\d{2}\s*',          # 2026.06.12
        # 2026-12-18经济… / 2026-12-20【…】：完整年月日紧贴正文才剥；保留“2026-2027学年”
        r'^\d{4}[-/](?:0?[1-9]|1[0-2])[-/](?:0?[1-9]|[12]\d|3[01])(?=[一-鿿【《〈「『（(〔“"])',
        # 2312月经济… / 2512月【…】：站点把年月压成 YYMM月 的写法
        r'^\d{2}(?:0[1-9]|1[0-2])月\s*(?=[一-鿿【《〈「『（(〔“"])',
        r'^\d{1,2}月\d{1,2}日\s*',           # 6月12日
        r'^\d{1,2}月\s*',                     # 6月
        # 六月14 / 六月14活动；日数须为合法日期且后面不再跟数字，避免把“十二月2027-2028年…”误当日期前缀
        r'^[零一二三四五六七八九十]{1,2}月\s*(?:0?[1-9]|[12]\d|3[01])日?(?!\d)\s*(?=[一-鿿【《〈「『（(〔“"])',
        # 中文月+日紧贴四位年份：十二月232026年度… → 2026年度…（区别于“十二月2027-2028年”）
        r'^[零一二三四五六七八九十]{1,2}月\s*(?:0?[1-9]|[12]\d|3[01])(?=(?:19|20)\d{2}(?:年|年度|[-—/]))',
        # 部分旧列表只显示中文月份：十二月金融学院… → 金融学院…；不碰“十二月2027-2028年…”这类年份开头
        r'^[零一二三四五六七八九十]{1,2}月(?=[一-鿿【《〈「『（(〔“"])',
        r'^\d{2}(?=[一-鿿])',                 # 26会计学院 → 2位数字紧跟中文
    ]

    for p in head_patterns:
        m = re.match(p, title)
        if m:
            stripped = title[m.end():].strip()
            if len(stripped) >= 5:
                title = stripped
                break

    # 部分站点原始标题是“252026/12关于…”：上面剥掉数字日期后仍残留 /12、/6、-12、／12 等月份前缀。
    # 仅接受 1-12 月且后接中文或中文引号/括号，避开 -12℃、-12.5%、-12号楼 等正常标题。
    slash_month = (
        r'^[/／\-－–—]\s*(?:0?[1-9]|1[0-2])(?!\d)\s*'
        r'(?![号月日年届项个次元万栋楼室时点分秒%％℃])(?=[一-鿿“《〈【「『（(〔])'
    )
    m = re.match(slash_month, title)
    if m:
        stripped = title[m.end():].strip()
        if len(stripped) >= 5:
            title = stripped

    # ── 去尾部展示性日期/日程元数据（仅作无语义标题节点时的兜底） ──
    # 例：教务部“...深度解读2026-12-22”、法学院“标题+主讲人+2026年12月24日15:30+地点”。
    # 不再用“末尾任意 2–4 个汉字都当姓名”的贪婪规则，避免把标题最后的“应用”切成“应”。
    m = _TRAILING_SCHEDULE_RE.search(title)
    if m and m.start() >= 5:
        prefix = title[:m.start()].rstrip()
        # 讲座标题本身以“叶强：”开头、尾部又重复一次主讲人时，连同重复姓名一起去掉
        speaker = re.match(r'^([一-鿿·•]{2,8})[：:]', prefix)
        if speaker and prefix.endswith(speaker.group(1)):
            candidate = prefix[:-len(speaker.group(1))].rstrip()
            if len(candidate) >= 5:
                prefix = candidate
        title = prefix

    return title.strip()


CID_PATTERN = re.compile(r"/c(\d+)a\d+/", re.I)


def extract_cid(url):
    """从官网文章 URL 的 /c{cID}a{aID}/ 中提取全局栏目编号。"""
    m = CID_PATTERN.search(url or "")
    return m.group(1) if m else None


def is_excluded_url(url):
    """cID 已登记但明确标记为“不收录”（静态介绍、下载、联系方式等）时返回 True。"""
    cid = extract_cid(url)
    return bool(cid and cid in CID_EXCLUDED_SET)


def is_regulation_url(url):
    """是否属于独立常驻的“规章制度”典藏（不进七日资讯流，不随七日退潮）。"""
    return extract_cid(url) in REGULATION_CIDS


def classify_by_cid(url):
    """只按 URL 中的 cID 查表分类；七个资讯频道或独立的“规章制度”；忽略/未知返回 None。"""
    cid = extract_cid(url)
    if not cid or cid in CID_EXCLUDED_SET:
        return None
    return CID_CATEGORY_MAP.get(cid)


def bs_extract_links(soup, base_url, src_name, src_cat):
    """从 BeautifulSoup 中提取文章链接列表"""
    links = []
    seen = set()

    for sel in ["ul.list li a", ".list li a", ".news-list li a",
                "ul li a[href*='info']", "ul li a[href*=content]",
                "li a[href$='.htm']", "li a[href$='.html']", "li a"]:
        for a in soup.select(sel):
            href = norm_url(a.get("href", ""), base_url)
            title = extract_anchor_title(a)
            if not href or not title or len(title) < 5 or href in seen or is_excluded_url(href) or is_regulation_url(href):
                continue
            if not is_article(href, title) or not is_recent_url(href):
                continue
            seen.add(href)
            title = clean_title(title)
            dt = extract_date(a.parent.get_text() if a.parent else "", href)
            links.append({
                "title": title,
                "url": href,
                "date": dt,
                "source": src_name,
                "category": classify_by_cid(href) or FALLBACK_CATEGORY,
            })
            if len(links) >= 30:
                break
        if len(links) >= 3:
            break

    # 兜底：扫描全部 <a> 标签
    if len(links) < 3:
        for a in soup.find_all("a", href=True):
            href = norm_url(a.get("href", ""), base_url)
            title = extract_anchor_title(a)
            if not href or not title or len(title) < 5 or href in seen or is_excluded_url(href) or is_regulation_url(href):
                continue
            if not is_article(href, title) or not is_recent_url(href):
                continue
            seen.add(href)
            title = clean_title(title)
            dt = extract_date(title, href)
            links.append({
                "title": title.strip(),
                "url": href,
                "date": dt,
                "source": src_name,
                "category": classify_by_cid(href) or FALLBACK_CATEGORY,
            })
            if len(links) >= 30:
                break

    return links


# ── 规章制度典藏：历史全量、不设时效、永不退潮 ──
_DATE_IN_TEXT = re.compile(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})")


def _display_date(text):
    """取列表项中最后一个合法展示日期；它比 URL 路径日期更贴近来源当前标注的发布日期。"""
    for m in reversed(list(_DATE_IN_TEXT.finditer(text or ""))):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            continue
    return ""


def bs_extract_regulation_links(soup, base_url, src_name, column):
    """从制度栏目主列表抽取全部历史条目：校内文章、政策外链、栏目中的 PDF 附件均可入藏。

    column 为 REGULATION_COLUMNS 中的一项：cid 是目标栏目；allow_child 用于学校教学管理文件
    （5866）这类父栏目下再分“语言文字”等子栏目的情况；仅扫描主内容容器，避免导航/友链噪声。
    """
    main = soup.select_one(".col_news_list") or soup.select_one(".news_list")
    target = str(column.get("cid") or "")
    allow_child = bool(column.get("allow_child"))
    label = str(column.get("label") or "")
    items, seen = [], set()

    def consume(anchor, container, external=False):
        href = urljoin(base_url, (anchor.get("href") or "").strip())
        if not href.startswith(("http://", "https://")):
            return
        path_lower = urlparse(href).path.lower()
        is_pdf = path_lower.endswith(".pdf") and "/_upload/" in path_lower
        cid = extract_cid(href)
        if not (external or (cid == target) or (allow_child and cid) or is_pdf):
            return
        # 与资讯流共用语义标题抽取：金融学院等列表把正文摘要、全部附件名塞在 .news_text，
        # 真正的标题只在 .news_title 里；直接取整段 <a> 文字会得到几百字的附件拼接。
        title_node = anchor.select_one(".column-news-title") if hasattr(anchor, "select_one") else None
        if title_node is not None:
            title = " ".join(title_node.get_text(" ", strip=True).split())
        else:
            title = " ".join(extract_anchor_title(anchor).split())
        if is_pdf and title.lower().endswith(".pdf"):
            title = title[:-4].rstrip()
        if len(title) < 4 or href in seen:
            return
        display = container.get_text(" ", strip=True) if container else ""
        dt = _display_date(display) or extract_date("", href)
        title = re.sub(r"^(?:20\d{2})[-/.]\d{1,2}[-/.]\d{1,2}\s*", "", title)
        title = clean_title(title).strip()
        if len(title) < 4:
            return
        seen.add(href)
        items.append({
            "title": title,
            "url": href,
            "date": dt,
            "source": src_name,
            "category": REGULATIONS_CATEGORY,
            "column": label,
            "column_cid": target,
        })

    if main is not None:
        policy_blocks = main.select(".jzlb")
        if policy_blocks:
            for block in policy_blocks:
                a = block.find("a", href=True)
                if a is not None:
                    consume(a, block, external=True)
        else:
            list_items = main.select(".list_item")
            if list_items:
                # 纪委等页面仍给主容器加了 .col_news_list，但条目是旧式 .list_item，且可能是政策外链。
                for node in list_items:
                    for a in node.select("a[href]"):
                        consume(a, node, external=True)
            else:
                for a in main.select("a[href]"):
                    consume(a, a.find_parent("li") or a.parent)
        return items

    # 非常规模板一：人事部、纪委、财务部等旧版 WebPlus 的 .list_item，
    # 既有校内文章也有党内法规/政策原文外链；只在这类明确条目容器内允许外链。
    list_items = soup.select(".list_item")
    if list_items:
        for node in list_items:
            for a in node.select("a[href]"):
                consume(a, node, external=True)
        return items

    # 非常规模板二：财务部 .column-news-list > a.column-news-item（标题、日期各在子 span）。
    column_items = soup.select("a.column-news-item[href]")
    if column_items:
        for a in column_items:
            consume(a, a)
        return items

    # 非常规模板三：审计部旧式无类表格，只接收目标 cid 的文章；取最近的 tr，
    # 避免外层布局表格把页脚日期混入条目。
    for a in soup.find_all("a", href=True):
        if extract_cid(urljoin(base_url, a.get("href", ""))) == target:
            consume(a, a.find_parent("tr") or a.parent)
    return items


def _next_regulation_page(soup, page_url):
    """只跟随主列表分页条的“下一页”；javascript:void(0) 的末页返回 None。"""
    main = soup.select_one(".col_news_list") or soup.select_one(".news_list")
    scope = main if main is not None else soup
    for cls in ("next", "last"):
        for a in scope.select(f".page_nav a.{cls}[href]"):
            href = (a.get("href") or "").strip()
            if not href or href.startswith("#") or href.lower().startswith("javascript:"):
                continue
            nxt = urljoin(page_url, href)
            if urlparse(nxt).hostname == urlparse(page_url).hostname and extract_cid(nxt) is None:
                return nxt
    return None


# ── Stealth 脚本：隐藏 Playwright 自动化特征，绕过反爬检测 ──

STEALTH_JS = """
// 隐藏 webdriver 标志
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
// 模拟正常浏览器语言
Object.defineProperty(navigator, 'languages', { get: () => ['zh-CN', 'zh'] });
Object.defineProperty(navigator, 'plugins', {
    get: () => [1, 2, 3, 4, 5],
});
// 覆盖 chrome 对象
window.chrome = {
    runtime: {},
    loadTimes: function() {},
    csi: function() {},
    app: {},
};
// 覆盖权限查询
const originalQuery = window.navigator.permissions.query;
window.navigator.permissions.query = (parameters) => (
    parameters.name === 'notifications'
        ? Promise.resolve({ state: 'denied' })
        : originalQuery(parameters)
);
// 覆盖 WebGL renderer 信息（防 Canvas 指纹检测）
try {
    const gp = WebGLRenderingContext.prototype.getParameter;
    WebGLRenderingContext.prototype.getParameter = function(p) {
        if (p === 37445) return 'ANGLE (Intel, Intel(R) UHD Graphics (0x00009BC4) Direct3D11 vs_5_0 ps_5_0)';
        if (p === 37446) return 'Intel Open Source Technology Center';
        return gp.apply(this, arguments);
    };
} catch(e) {}
"""

# 部分站点首页可能没有文章列表，这些子栏目路径可作为备选
FALLBACK_LIST_PATHS = {
    "会计学院": ["/16198/list.htm", "/16199/list.htm", "/15650/list.htm",
                 "/15672/list.htm", "/15673/list.htm"],
    "外国语学院": ["/tzgg/list.htm", "/xyxw/list.htm"],
    "刑事司法学院": ["/tzgg/list.htm", "/xyxw/list.htm"],
}

# 并发控制
MAX_CONCURRENT = 6
MAX_REGULATION_PAGES = 30   # 单个制度栏目最多翻阅页数，防止异常分页死循环

# 图片/媒体/字体/样式表不参与正文抽取；document/script/xhr/fetch 必须放行，盾页才能解密
BLOCKED_RESOURCE_TYPES = frozenset({"image", "media", "font", "stylesheet"})

# goto(load) 返回时部分站点的盾页尚未解密：轮询真实链接出现，再等一个很短的稳定期
LINK_WAIT_TIMEOUT_MS = 7000
LINK_WAIT_POLL_SECONDS = 0.08
LINK_SETTLE_SECONDS = 0.18


async def _route_handler(route):
    try:
        if route.request.resource_type in BLOCKED_RESOURCE_TYPES:
            await route.abort()
        else:
            await route.continue_()
    except Exception:
        pass


def _format_error(exc, limit=200):
    text = str(exc).strip()
    first = text.splitlines()[0].strip() if text else ""
    msg = f"{type(exc).__name__}: {first}" if first else type(exc).__name__
    return msg[:limit]


async def _respect_crawl_delay(request_times, url):
    """同一 host 的下一次导航请求距上次开始不足 CRAWL_DELAY_SECONDS 时先等待。"""
    host = (urlparse(url).hostname or "").lower()
    if not host or not CRAWL_DELAY_SECONDS or CRAWL_DELAY_SECONDS <= 0:
        return
    now = time.monotonic()
    last = request_times.get(host)
    if last is not None:
        wait = CRAWL_DELAY_SECONDS - (now - last)
        if wait > 0:
            await asyncio.sleep(wait)
    request_times[host] = time.monotonic()


async def _wait_for_links(page, timeout_ms=LINK_WAIT_TIMEOUT_MS):
    """轮询解密后的 a[href] 数量；超时后仍继续后续抽取。"""
    deadline = time.monotonic() + timeout_ms / 1000.0
    while True:
        try:
            count = await page.evaluate("document.querySelectorAll('a[href]').length")
        except Exception:
            return
        if isinstance(count, (int, float)) and count >= 3:
            await asyncio.sleep(LINK_SETTLE_SECONDS)
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        await asyncio.sleep(min(LINK_WAIT_POLL_SECONDS, remaining))


async def _goto_and_wait(page, url, request_times, timeout_ms):
    await _respect_crawl_delay(request_times, url)
    await page.goto(url, wait_until="load", timeout=timeout_ms)
    await _wait_for_links(page)


def _site_failure(name, url, error):
    return {
        "name": name,
        "url": url,
        "ok": False,
        "error": error,
        "articles": [],
        "fallback_errors": [],
    }


async def _crawl_one_async(name, url, cat, i, total, context, request_times=None):
    """抓取单个站点；ok=True 且 articles=[] 表示加载成功但 0 条，ok=False 表示加载/解析异常。"""
    if request_times is None:
        request_times = {}
    result = {
        "name": name,
        "url": url,
        "ok": False,
        "error": None,
        "articles": [],
        "fallback_errors": [],
        "regulations": [],
        "regulation_errors": [],
    }
    page = None
    try:
        page = await context.new_page()
        await _goto_and_wait(page, url, request_times, 30000)

        html = await page.content()
        soup = BeautifulSoup(html, "html.parser")
        articles = bs_extract_links(soup, url, name, cat)

        if len(articles) < 3 and name in FALLBACK_LIST_PATHS:
            for sub_path in FALLBACK_LIST_PATHS[name]:
                sub_url = url.rstrip("/") + sub_path
                try:
                    await _goto_and_wait(page, sub_url, request_times, 20000)
                    sub_html = await page.content()
                    sub_soup = BeautifulSoup(sub_html, "html.parser")
                    sub_arts = bs_extract_links(sub_soup, sub_url, name, cat)
                    articles.extend(sub_arts)
                except Exception as e:
                    result["fallback_errors"].append({"url": sub_url, "error": _format_error(e)})
                if len(articles) >= 10:
                    break

        seen = set()
        deduped = []
        for a in articles:
            if a["url"] not in seen:
                seen.add(a["url"])
                deduped.append(a)

        result["articles"] = deduped
        result["ok"] = True

        # 独立常驻典藏：只针对制度栏目翻阅历史全部分页；失败仅记录在制度错误中，不回滚七日讯息。
        regulations = []
        for column in REGULATION_COLUMNS.get(name, []):
            page_url = url.rstrip("/") + "/" + column["path"].lstrip("/")
            visited = set()
            for _ in range(MAX_REGULATION_PAGES):
                if page_url in visited:
                    break
                visited.add(page_url)
                try:
                    await _goto_and_wait(page, page_url, request_times, 25000)
                    page_html = await page.content()
                    page_soup = BeautifulSoup(page_html, "html.parser")
                    regulations.extend(bs_extract_regulation_links(page_soup, page_url, name, column))
                    next_url = _next_regulation_page(page_soup, page_url)
                except Exception as e:
                    result["regulation_errors"].append({"url": page_url, "error": _format_error(e)})
                    break
                if not next_url or next_url in visited:
                    break
                page_url = next_url
        result["regulations"] = regulations
        print(f"  [{i}/{total}] {name} + {len(deduped)} 条资讯 · {len(regulations)} 条制度")
    except Exception as e:
        msg = _format_error(e)
        result["error"] = msg
        result["articles"] = []
        print(f"  [{i}/{total}] {name} X {msg}")
    finally:
        if page is not None:
            try:
                await page.close()
            except Exception:
                pass
    return result


def _load_cached_articles(output_path):
    try:
        cached = read_json(output_path, default=[])
    except Exception as e:
        return [], f"旧缓存读取失败，已按无缓存处理：{_format_error(e)}"
    if cached is None:
        return [], None
    if not isinstance(cached, list):
        return [], f"旧缓存格式异常（期望列表，实际为 {type(cached).__name__}），已按无缓存处理"
    if not all(isinstance(a, dict) for a in cached):
        return [], "旧缓存包含非对象条目，已按无缓存处理"
    return cached, None


def _is_recent(article, now, days=RECENT_DAYS):
    """有效日期交给共享函数；旧“近日”条目额外以 now 为基准校验 first_seen 窗口。"""
    if article.get("date") == "近日":
        first_seen = parse_first_seen(article.get("first_seen"))
        if first_seen is None:
            return False
        return recent_min_day(now, days) <= first_seen.date() <= now.date() + timedelta(days=1)
    return is_recent_article(article, now=now, days=days)


def _article_day(article):
    return parse_article_date(article.get("date")) or date.min


def _merge_articles(site_results, old_articles, now, legacy_first_seen=None):
    now_iso = now.isoformat(timespec="seconds")
    legacy_first_seen = legacy_first_seen or now_iso
    old_by_url = {a.get("url"): a for a in old_articles if isinstance(a, dict) and a.get("url")}
    merged = {}

    # 新抓条目：有效日期保留原字段；每条都记录首次发现时间（已有缓存保留原值）；过旧日期丢弃
    for result in site_results:
        for raw in result.get("articles", []):
            url = raw.get("url")
            if not url or is_excluded_url(url):
                continue
            category = classify_by_cid(url) or FALLBACK_CATEGORY
            if category == REGULATIONS_CATEGORY:
                continue  # 制度典藏由独立档案维护，不混入七日潮讯
            a = dict(raw)
            prior = old_by_url.get(url)
            if prior:
                # 旧版缓存尚无 first_seen 时回填上次成功巡览时间；首次见到的 URL 才记为今天
                a["first_seen"] = prior.get("first_seen") or legacy_first_seen
            else:
                a["first_seen"] = now_iso
            if parse_article_date(a.get("date")) is None:
                a["date"] = "近日"
            elif not _is_recent(a, now):
                continue
            a["category"] = category
            merged[url] = a

    # 旧缓存：新抓同 URL 优先；有效日期按近 N 个自然日过滤，旧“近日”必须有窗口内 first_seen
    for raw in old_articles:
        url = raw.get("url")
        if not url or url in merged or is_excluded_url(url):
            continue
        category = classify_by_cid(url) or FALLBACK_CATEGORY
        if category == REGULATIONS_CATEGORY:
            continue
        a = dict(raw)
        if not _is_recent(a, now):
            continue
        if not a.get("first_seen"):
            a["first_seen"] = legacy_first_seen
        # 旧缓存标题也重新做无损清洗（去遗留日期前缀/尾部日程），已截短的旧标题由新抓结果覆盖
        a["title"] = clean_title(a.get("title", ""))
        title = a.get("title", "")
        if not title or not is_article(url, title):
            continue
        # 旧缓存也一律按 cID 重算：修改表格后无需清缓存，旧的标题关键词分类会被覆盖
        a["category"] = category
        merged[url] = a

    # 同标题只留日期最新的一条；同日保留先出现的（新抓优先于旧缓存）
    deduped = {}
    for a in merged.values():
        norm_title = " ".join(a.get("title", "").strip().split())
        if not norm_title:
            continue
        if norm_title not in deduped:
            deduped[norm_title] = a
            continue
        if _article_day(a) > _article_day(deduped[norm_title]):
            deduped[norm_title] = a

    # 写盘前最后一次时效过滤；日期倒序，“近日”排最后
    final = [a for a in deduped.values() if _is_recent(a, now)]
    final.sort(key=_article_day, reverse=True)
    return final


def _merge_regulations(site_results, old_regulations):
    """制度典藏只增不减：保留历次入藏记录，新抓结果按 URL 更新；不受 7 日窗口限制。"""
    by_url = {}
    for raw in old_regulations or []:
        if not isinstance(raw, dict) or not raw.get("url") or not raw.get("title"):
            continue
        a = dict(raw)
        a["category"] = REGULATIONS_CATEGORY
        by_url[a["url"]] = a
    old_urls = set(by_url)
    columns_ok, errors = 0, []
    for result in site_results:
        if not isinstance(result, dict):
            continue
        if "regulations" in result:
            columns_ok += 1
        errors.extend(result.get("regulation_errors") or [])
        for raw in result.get("regulations") or []:
            if not isinstance(raw, dict) or not raw.get("url") or not raw.get("title"):
                continue
            a = dict(raw)
            a["category"] = REGULATIONS_CATEGORY
            by_url[a["url"]] = a
    # 同一制度可能出现在主栏和镜像子栏（URL 不同、标题相同）；按去空白标题归一，
    # 保留列表日期较新的版本，避免典藏馆并排出现重复文本。
    best_by_title = {}
    for a in by_url.values():
        key = "".join(str(a.get("title") or "").split())
        if not key:
            continue
        current = best_by_title.get(key)
        if current is None or (a.get("date") or "") > (current.get("date") or ""):
            best_by_title[key] = a
    merged = sorted(best_by_title.values(), key=lambda a: (a.get("date") or "", a.get("source") or ""), reverse=True)
    added = len({a.get("url") for a in merged} - old_urls)
    return merged, added, columns_ok, errors


DAILY_BREAKDOWN_FIELDS = (
    "surge_by_category", "ebb_by_category",
    "surge_by_source", "ebb_by_source",
    "surge_by_category_source", "ebb_by_category_source",
)


def _clean_breakdown(value):
    if not isinstance(value, dict):
        return {}
    clean = {}
    for key, count in value.items():
        try:
            number = int(count)
        except (TypeError, ValueError):
            continue
        if isinstance(key, str) and key and number > 0:
            clean[key] = number
    return clean


def _update_daily_stats(output_path, now, added_count, expired_count, added_articles=None, expired_articles=None):
    """按北京时间自然日累计涨潮（新入藏）与退潮（满 7 日自然到期清除），多次巡览不重复计数。

    同时按七个频道、供稿单位及二者交叉维度累计事件，供首页潮汐随当前分类/单位联动。
    旧统计没有细分数据时保留原聚合值，只从本次真实事件开始累计细分。
    """
    path = os.path.join(os.path.dirname(os.path.abspath(output_path)), "daily_stats.json")
    try:
        stats = read_json(path, {})
    except Exception:
        stats = {}
    if not isinstance(stats, dict):
        stats = {}
    key = now.date().isoformat()
    entry = stats.get(key) if isinstance(stats.get(key), dict) else {}
    surge = int(entry.get("surge") or 0) + max(0, int(added_count))
    ebb = int(entry.get("ebb") or 0) + max(0, int(expired_count))
    breakdowns = {field: _clean_breakdown(entry.get(field)) for field in DAILY_BREAKDOWN_FIELDS}

    def record(articles, kind):
        for raw in articles or []:
            if not isinstance(raw, dict):
                continue
            category = classify_by_cid(raw.get("url")) or str(raw.get("category") or "").strip()
            source = str(raw.get("source") or "").strip()
            if category:
                bucket = breakdowns[kind + "_by_category"]
                bucket[category] = bucket.get(category, 0) + 1
            if source:
                bucket = breakdowns[kind + "_by_source"]
                bucket[source] = bucket.get(source, 0) + 1
            if category and source:
                bucket = breakdowns[kind + "_by_category_source"]
                joint = category + "||" + source
                bucket[joint] = bucket.get(joint, 0) + 1

    record(added_articles, "surge")
    record(expired_articles, "ebb")
    entry = {"surge": surge, "ebb": ebb, "net": surge - ebb, "updated_at": now.isoformat(timespec="seconds")}
    entry.update(breakdowns)
    stats[key] = entry
    for old_key in sorted(stats)[:-180]:
        stats.pop(old_key, None)
    atomic_write_json(path, stats, indent=2)
    return stats[key]


def _finalize_crawl(sources, site_results, output_path, now, started_at):
    """统计、合并、健康判定并写盘。

    raw_count=各站原始去重条数之和；merged_count=新旧合并去重过滤后的候选数；
    total=成功写入时为最终条数，否则为旧缓存原始条数（无缓存/损坏为 0）。
    added/deleted 仅在成功写入时按新旧 URL 集合计算，否则为 0。
    """
    sites_total = len(sources)
    old_articles, cache_error = _load_cached_articles(output_path)
    old_count = len(old_articles)
    meta_path = os.path.join(os.path.dirname(os.path.abspath(output_path)), "crawl_meta.json")
    try:
        old_meta = read_json(meta_path, {})
    except Exception:
        old_meta = {}
    legacy_first_seen = old_meta.get("last_success") if isinstance(old_meta, dict) else None

    sites_failed = [
        {"name": r["name"], "error": r.get("error") or "未知错误"}
        for r in site_results
        if not r.get("ok")
    ]
    sites_ok = sites_total - len(sites_failed)
    sites_empty = [r["name"] for r in site_results if r.get("ok") and not r.get("articles")]
    sites_with_articles = sum(1 for r in site_results if r.get("ok") and r.get("articles"))
    raw_count = sum(len(r.get("articles") or []) for r in site_results)
    final_articles = _merge_articles(site_results, old_articles, now, legacy_first_seen=legacy_first_seen)
    merged_count = len(final_articles)

    report = {
        "ok": False,
        "wrote": False,
        "processed_at": now_local().isoformat(timespec="seconds"),
        "elapsed_seconds": round(time.monotonic() - started_at, 2),
        "sites_total": sites_total,
        "sites_ok": sites_ok,
        "sites_with_articles": sites_with_articles,
        "sites_failed": sites_failed,
        "sites_empty": sites_empty,
        "raw_count": raw_count,
        "merged_count": merged_count,
        "total": old_count,
        "error": None,
        "added": 0,
        "deleted": 0,
        "expired": 0,
        "daily": None,
        "cache_error": cache_error,
        "site_results": [
            {
                "name": r["name"],
                "ok": bool(r.get("ok")),
                "count": len(r.get("articles") or []),
                "error": r.get("error"),
                "fallback_errors": r.get("fallback_errors") or [],
            }
            for r in site_results
        ],
    }

    # 健康度衡量“站点是否可达”。部分官网当前七日确实没有新发文属于正常空窗，
    # 不应与超时/盾页失败混为一谈；若可达站点仍不足一半，则保留上一份完整缓存。
    ratio = sites_ok / sites_total if sites_total else 0.0
    healthy = sites_total > 0 and ratio >= MIN_HEALTHY_SITE_RATIO and merged_count > 0
    if not healthy:
        reasons = []
        if sites_total == 0:
            reasons.append("站点列表为空")
        else:
            if ratio < MIN_HEALTHY_SITE_RATIO:
                reasons.append(
                    f"可达站点 {sites_ok}/{sites_total}（{ratio:.0%}）"
                    f"低于健康阈值 {MIN_HEALTHY_SITE_RATIO:.0%}"
                )
            if merged_count == 0:
                reasons.append(f"近 {RECENT_DAYS} 个自然日合并结果为空")
        if cache_error:
            reasons.append(cache_error)
        report["error"] = "；".join(reasons) + "。已保留上次缓存，未覆盖输出文件。"
        report["elapsed_seconds"] = round(time.monotonic() - started_at, 2)
        print(f"\n! 抓取结果未写入：{report['error']}")
        return report

    try:
        atomic_write_json(output_path, final_articles, indent=2)
    except Exception as e:
        report["error"] = f"写入输出文件失败：{_format_error(e)}。已保留上次缓存，未覆盖输出文件。"
        report["elapsed_seconds"] = round(time.monotonic() - started_at, 2)
        print(f"\n! 写入失败：{report['error']}")
        return report

    old_urls = {a.get("url") for a in old_articles if a.get("url")}
    new_urls = {a["url"] for a in final_articles}
    report["wrote"] = True
    report["ok"] = True
    report["total"] = len(final_articles)
    report["added"] = len(new_urls - old_urls)
    report["deleted"] = len(old_urls - new_urls)
    # 退潮只统计“今日因超过 7 日窗口而自然到期”的旧条目；来源临时撤稿/同题去重不算退潮
    old_by_url = {a.get("url"): a for a in old_articles if isinstance(a, dict) and a.get("url")}
    expired_items = [dict(a) for url, a in old_by_url.items() if url not in new_urls and not _is_recent(a, now)]
    added_items = [a for a in final_articles if a.get("url") not in old_urls]
    expired_today = len(expired_items)
    report["expired"] = expired_today
    try:
        report["daily"] = _update_daily_stats(
            output_path, now, report["added"], expired_today,
            added_articles=added_items, expired_articles=expired_items,
        )
    except Exception as e:
        report["daily_error"] = f"文章已写入，但当日涨退潮统计更新失败：{_format_error(e)}"
        print(f"! {report['daily_error']}")
    report["elapsed_seconds"] = round(time.monotonic() - started_at, 2)
    report["error"] = None

    archive_path = os.path.join(os.path.dirname(os.path.abspath(output_path)), "regulations.json")
    try:
        old_regulations = read_json(archive_path, []) or []
    except Exception:
        old_regulations = []
    if not isinstance(old_regulations, list):
        old_regulations = []
    archive_attempted = any(isinstance(r, dict) and "regulations" in r for r in site_results)
    if archive_attempted or old_regulations:
        merged_regs, regs_added, archive_sites, archive_errors = _merge_regulations(site_results, old_regulations)
        report["regulations_total"] = len(merged_regs)
        report["regulations_added"] = regs_added
        report["regulation_errors"] = archive_errors
        if archive_attempted:
            try:
                atomic_write_json(archive_path, merged_regs, indent=2)
                archive_meta = {
                    "last_success": report["processed_at"],
                    "total": len(merged_regs),
                    "sources": len({a.get("source") for a in merged_regs if a.get("source")}),
                    "added": regs_added,
                    "sites_attempted": archive_sites,
                    "errors": archive_errors,
                }
                atomic_write_json(os.path.join(os.path.dirname(os.path.abspath(output_path)), "regulation_meta.json"), archive_meta, indent=2)
            except Exception as e:
                report["archive_error"] = f"资讯已写入，但制度典藏写入失败：{_format_error(e)}"
                print(f"! {report['archive_error']}")
    else:
        report.setdefault("regulations_total", len(old_regulations))

    meta = {
        "last_success": report["processed_at"],
        "sites_total": sites_total,
        "sites_ok": sites_ok,
        "sites_with_articles": sites_with_articles,
        "sites_failed": sites_failed,
        "total": len(final_articles),
        "elapsed_seconds": report["elapsed_seconds"],
        "sites_empty": sites_empty,
        "raw_count": raw_count,
        "merged_count": merged_count,
        "added": report["added"],
        "deleted": report["deleted"],
        "expired": expired_today,
        "daily": report.get("daily"),
        "regulations_total": report.get("regulations_total", len(old_regulations)),
    }
    try:
        atomic_write_json(meta_path, meta, indent=2)
    except Exception as e:
        report["ok"] = False
        report["error"] = (
            f"文章已写入，但写入抓取元数据失败：{_format_error(e)}；crawl_meta.json 未更新。"
        )
        print(f"\n! 元数据写入失败：{report['error']}")
        return report

    print(f"\n= {sites_with_articles}/{sites_total} 个站点成功")
    print(f"   共 {len(final_articles)} 条文章（近 {RECENT_DAYS} 个自然日）")
    return report


async def crawl_all(sources, output_path):
    """Playwright 并行抓取（6 路并发），返回结构化报告；健康度不足时不覆盖旧缓存。"""
    started_at = time.monotonic()
    now = now_local()
    total = len(sources)

    browser_channel = os.environ.get("PLAYWRIGHT_CHANNEL", "").strip()
    print(f"\n[{now.strftime('%H:%M:%S')}] Playwright {MAX_CONCURRENT}路并发抓取"
          f" {total} 个站点（浏览器：{browser_channel or '自带 Chromium'}）...\n")

    if total == 0:
        return _finalize_crawl(sources, [], output_path, now, started_at)

    request_times = {}
    site_results = []
    try:
        async with async_playwright() as pw:
            launch_options = {
                "headless": True,
                "args": [
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-blink-features=AutomationControlled",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                ],
            }
            # CI 优先驱动运行器预装的 Chrome（不触发 apt）；本地未设置时继续用 Playwright 自带 Chromium
            if browser_channel:
                launch_options["channel"] = browser_channel
            browser = await pw.chromium.launch(**launch_options)
            try:
                sem = asyncio.Semaphore(MAX_CONCURRENT)

                async def _crawl_with_sem(src, i):
                    async with sem:
                        ctx = None
                        try:
                            ctx = await browser.new_context(
                                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                            "AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36"),
                                viewport={"width": 1920, "height": 1080},
                                locale="zh-CN",
                                timezone_id="Asia/Shanghai",
                            )
                            await ctx.route("**/*", _route_handler)
                            await ctx.add_init_script(STEALTH_JS)
                            return await _crawl_one_async(
                                src["name"], src["url"], src["category"],
                                i, total, ctx, request_times,
                            )
                        except Exception as e:
                            msg = _format_error(e)
                            print(f"  [{i}/{total}] {src['name']} X {msg}")
                            return _site_failure(src["name"], src["url"], msg)
                        finally:
                            if ctx is not None:
                                try:
                                    await ctx.close()
                                except Exception:
                                    pass

                tasks = [_crawl_with_sem(src, i) for i, src in enumerate(sources, 1)]
                site_results = await asyncio.gather(*tasks)
            finally:
                try:
                    await browser.close()
                except Exception:
                    pass
    except Exception as e:
        fatal_error = _format_error(e)
        print(f"\n! 浏览器抓取异常：{fatal_error}")
        site_results = [_site_failure(src["name"], src["url"], fatal_error) for src in sources]

    return _finalize_crawl(sources, site_results, output_path, now, started_at)


def run_spider(sources, output_path):
    """对外接口：抓取并返回结构化报告（不再返回文章列表）。"""
    return asyncio.run(crawl_all(sources, output_path))
