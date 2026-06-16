"""ZUEL 爬虫引擎 — Playwright + BeautifulSoup 浏览器渲染方案

原理：
  1. 用 Playwright 控制 Chromium 无头浏览器，加载 JS 渲染的页面
  2. 用 BeautifulSoup 解析渲染后的完整 HTML
  3. 反爬绕过：stealth 脚本隐藏自动化特征 + 合理 UA
  4. 6 路并发抓取，共享一个浏览器进程，独立 context 隔离
  （适用于 ZUEL 新平台的 JS 加密反爬站点）
"""

import asyncio
import json
import os
import re
from datetime import datetime, timedelta
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from config import CLASSIFY_RULES, SITE_CAT_MAP

# ── 链接过滤规则 ──

GOOD_PATTERN = re.compile(
    r"(/info/|/content/|/art/|/article/|"
    r"/\d{4}/\d{4}/|/\d{4}/\d{2}\d{2}/|"
    r"info_|content_|art_|page\.htm|/page\.)")
BAD_PATTERN = re.compile(
    r"(/main\b|/index\b|/list\.|/services|/_redirect|"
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
            return d >= datetime.now() - timedelta(days=7)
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


def clean_title(title):
    """清洗标题：去前部日期前缀 + 去尾部活动元数据"""
    if not title or len(title) < 8:
        return title

    # ── 去头部日期前缀 ──
    head_patterns = [
        r'^\d{6}\d{0,2}\s*',                # 202605 / 20260512
        r'^\d{4}年\d{1,2}月\d{1,2}日\s*',   # 2026年06月12日
        r'^\d{4}\.\d{2}\.\d{2}\s*',          # 2026.06.12
        r'^\d{1,2}月\d{1,2}日\s*',           # 6月12日
        r'^\d{1,2}月\s*',                     # 6月
        r'^[零一二三四五六七八九十]{1,2}月\d{1,2}\s*',  # 六月14
        r'^\d{2}(?=[一-鿿])',                 # 26会计学院 → 2位数字紧跟中文
    ]

    for p in head_patterns:
        m = re.match(p, title)
        if m:
            stripped = title[m.end():].strip()
            if len(stripped) >= 5:
                title = stripped
                break

    # ── 去尾部活动/正文元数据 ──
    # 某些站点在链接文本中拼接了时间地点或内容预览，如：
    # "...方法论侯猛2026年6月14日..." 或 "...斩获佳绩近日，第十六届..."
    if len(title) > 50:
        min_pos = len(title) * 2 // 5   # 只查找后 3/5 区域
        cut_pos = None

        # A：姓名(2-4字)+YYYY年M月D日
        m = re.search(r'[一-鿿]{2,4}\d{4}年\d{1,2}月\d{1,2}日', title[min_pos:])
        if m:
            cut_pos = min_pos + m.start()
        # B：YYYY年M月D日(周X)+时间
        if cut_pos is None:
            m = re.search(r'\d{4}年\d{1,2}月\d{1,2}日[（(]周[一二三四五六日][)）]\s*\d{1,2}:\d{2}', title[min_pos:])
            if m:
                cut_pos = min_pos + m.start()
        # C：YYYY年M月D日+时间
        if cut_pos is None:
            m = re.search(r'\d{4}年\d{1,2}月\d{1,2}日\s*\d{1,2}:\d{2}', title[min_pos:])
            if m:
                cut_pos = min_pos + m.start()
        # D：正文开头标志（"近日，"、"据悉，"、"本网讯" 等）
        if cut_pos is None:
            m = re.search(r'(?:近日[，,、]|据悉[，,、]|本网[讯电]|通讯员|来源[:：]|记者[:：])', title[min_pos:])
            if m:
                cut_pos = min_pos + m.start()

        if cut_pos is not None and cut_pos >= min_pos:
            title = title[:cut_pos].strip()
            title = re.sub(r'(?:主持人|主讲人|报告人|通讯员|作者)[：:]?$', '', title).strip()

    return title


def classify(title, url="", source=""):
    """自动分类：site_cat_map 优先 → 关键词匹配"""
    if url and source:
        m = re.search(r"/c(\d+)a?\d*/", url)
        if m:
            cid = m.group(1)
            sm = SITE_CAT_MAP.get(source, {})
            if cid in sm:
                return sm[cid]
    for cat, keywords in CLASSIFY_RULES:
        for kw in keywords:
            if kw in title:
                return cat
    return None


def bs_extract_links(soup, base_url, src_name, src_cat):
    """从 BeautifulSoup 中提取文章链接列表"""
    links = []
    seen = set()

    for sel in ["ul.list li a", ".list li a", ".news-list li a",
                "ul li a[href*='info']", "ul li a[href*=content]",
                "li a[href$='.htm']", "li a[href$='.html']", "li a"]:
        for a in soup.select(sel):
            href = norm_url(a.get("href", ""), base_url)
            # 优先取 title 属性（含完整标题），兜底用可见文本
            title = a.get("title") or a.get_text(strip=True)
            if not href or not title or len(title) < 5 or href in seen:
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
                "category": classify(title, href, src_name) or "其他资讯",
            })
            if len(links) >= 30:
                break
        if len(links) >= 3:
            break

    # 兜底：扫描全部 <a> 标签
    if len(links) < 3:
        for a in soup.find_all("a", href=True):
            href = norm_url(a.get("href", ""), base_url)
            title = a.get("title") or a.get_text(strip=True)
            if not href or not title or len(title) < 5 or href in seen:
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
                "category": classify(title, href, src_name) or "其他资讯",
            })
            if len(links) >= 30:
                break

    return links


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


async def _crawl_one_async(name, url, cat, i, total, context):
    """异步抓取单个站点"""
    page = await context.new_page()
    try:
        await page.goto(url, wait_until="load", timeout=30000)
        await page.wait_for_timeout(3000)

        html = await page.content()
        soup = BeautifulSoup(html, "html.parser")
        articles = bs_extract_links(soup, url, name, cat)

        if len(articles) < 3 and name in FALLBACK_LIST_PATHS:
            for sub_path in FALLBACK_LIST_PATHS[name]:
                try:
                    sub_url = url.rstrip("/") + sub_path
                    await page.goto(sub_url, wait_until="load", timeout=20000)
                    await page.wait_for_timeout(2000)
                    sub_html = await page.content()
                    sub_soup = BeautifulSoup(sub_html, "html.parser")
                    sub_arts = bs_extract_links(sub_soup, sub_url, name, cat)
                    articles.extend(sub_arts)
                except Exception:
                    pass
                if len(articles) >= 10:
                    break

        seen = set()
        deduped = []
        for a in articles:
            if a["url"] not in seen:
                seen.add(a["url"])
                deduped.append(a)

        print(f"  [{i}/{total}] {name} + {len(deduped)} 条")
        return name, deduped
    except Exception as e:
        msg = str(e).split("\n")[0][:120] if str(e) else type(e).__name__
        print(f"  [{i}/{total}] {name} X {msg}")
        return name, []
    finally:
        try:
            await page.close()
        except Exception:
            pass


async def crawl_all(sources, output_path):
    """Playwright 并行抓取（6 路并发），合并去重后保存"""
    now = datetime.now()
    cutoff = now - timedelta(days=7)
    total = len(sources)

    print(f"\n[{now.strftime('%H:%M:%S')}] Playwright {MAX_CONCURRENT}路并发抓取"
          f" {total} 个站点...\n")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
                "--use-gl=angle",
                "--use-angle=swiftshader",
            ],
        )
        try:
            sem = asyncio.Semaphore(MAX_CONCURRENT)

            async def _crawl_with_sem(src, i):
                async with sem:
                    ctx = await browser.new_context(
                        user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                    "AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36"),
                        viewport={"width": 1920, "height": 1080},
                        locale="zh-CN",
                        timezone_id="Asia/Shanghai",
                    )
                    await ctx.add_init_script(STEALTH_JS)
                    try:
                        return await _crawl_one_async(
                            src["name"], src["url"], src["category"],
                            i, total, ctx,
                        )
                    finally:
                        try:
                            await ctx.close()
                        except Exception:
                            pass

            tasks = [_crawl_with_sem(src, i)
                     for i, src in enumerate(sources, 1)]
            all_results = await asyncio.gather(*tasks)
        finally:
            try:
                await browser.close()
            except Exception:
                pass

    # ── 合并 + 7 日过滤 + 重分类 ──
    merged = {}
    for name, articles in all_results:
        for a in articles:
            if not a.get("date") or a["date"] == "近日":
                a["date"] = "近日"
            else:
                try:
                    ad = datetime.strptime(a["date"].replace("/", "-"), "%Y-%m-%d")
                    if ad < cutoff or ad > now + timedelta(days=1):
                        continue
                except ValueError:
                    a["date"] = "近日"
            a["category"] = classify(a["title"], a.get("url",""), a.get("source","")) or "其他资讯"
            merged[a["url"]] = a

    if os.path.exists(output_path):
        with open(output_path, "r", encoding="utf-8") as f:
            for a in json.load(f):
                url = a.get("url")
                if not url or url in merged:
                    continue
                if not a.get("date"):
                    continue
                try:
                    ad = datetime.strptime(a["date"].replace("/", "-"), "%Y-%m-%d")
                    if ad < cutoff:
                        continue
                except ValueError:
                    continue
                if not is_article(url, a.get("title", "")):
                    continue
                c = classify(a["title"], url, a.get("source",""))
                if c:
                    a["category"] = c
                merged[url] = a

    # ── 强去重：同标题只留一条，选日期最新的 ──
    deduped = {}
    for a in merged.values():
        t = a.get("title", "").strip()
        if not t:
            continue
        # 规范化标题（去空格重复、转半角）
        t = " ".join(t.split())
        a["_sort_title"] = t

        if t not in deduped:
            deduped[t] = a
            continue

        exist = deduped[t]
        # 比较日期，留最新的
        def _date_val(d):
            if not d or d == "近日":
                return datetime.min
            try:
                return datetime.strptime(d.replace("/", "-"), "%Y-%m-%d")
            except ValueError:
                return datetime.min

        if _date_val(a.get("date", "")) > _date_val(exist.get("date", "")):
            deduped[t] = a
        elif _date_val(a.get("date", "")) == _date_val(exist.get("date", "")):
            # 同日期选标题更长的（更完整）
            if len(t) > len(exist.get("_sort_title", "")):
                deduped[t] = a

    # 合并旧数据时也有同URL/同标题判断，这里最后再清一次临时字段
    for a in deduped.values():
        a.pop("_sort_title", None)

    merged_list = sorted(
        deduped.values(),
        key=lambda a: (
            datetime.strptime(a["date"].replace("/", "-"), "%Y-%m-%d")
            if a.get("date") and a["date"] != "近日"
            else datetime.min
        ),
        reverse=True,
    )

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(merged_list, f, ensure_ascii=False, indent=2)

    success = sum(1 for _, articles in all_results if len(articles) > 0)
    print(f"\n= {success}/{len(sources)} 个站点成功")
    print(f"   共 {len(merged_list)} 条文章（7 日内）")
    return merged_list


def run_spider(sources, output_path):
    """对外接口（保持签名一致）"""
    return asyncio.run(crawl_all(sources, output_path))

# v1.2.0 build 20260617
