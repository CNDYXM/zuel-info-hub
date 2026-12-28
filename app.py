"""ZUEL 信息聚合 - 主程序"""

import os
import threading
import time
from collections import deque
from datetime import datetime

from flask import Flask, jsonify, render_template, request, has_request_context

from config import (
    PORT, SOURCES, CATEGORY_META, FALLBACK_CATEGORY, RECENT_DAYS, STALE_AFTER_HOURS,
    REFRESH_COOLDOWN_SECONDS, REFRESH_RATE_LIMIT, REFRESH_RATE_WINDOW_SECONDS,
    REGULATIONS_CATEGORY, REGULATION_META, SOURCE_GROUPS,
)
from spiders.zuel_spider import classify_by_cid, is_excluded_url, run_spider
from storage import read_json
from timeutils import TZ, filter_recent_articles, now_local, parse_first_seen

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "articles.json")
META_PATH = os.path.join(BASE_DIR, "data", "crawl_meta.json")
REGULATIONS_PATH = os.path.join(BASE_DIR, "data", "regulations.json")
REGULATION_META_PATH = os.path.join(BASE_DIR, "data", "regulation_meta.json")
DAILY_STATS_PATH = os.path.join(BASE_DIR, "data", "daily_stats.json")

app = Flask(__name__)
app.json.ensure_ascii = False

# ── 全局状态 ──
_is_refreshing = False
_refresh_lock = threading.RLock()
_rate_lock = threading.Lock()
_last_summary = {}
_last_refresh_started = 0.0
_refresh_hits = {}

APP_VERSION = "1.6.0"
DECLARATION_UPDATED = "2026-12-27"
APP_AUTHOR = "江渡秋"


# ── 数据层 ──

def load_articles():
    """加载文章并始终按 URL 的 cID 查表重算分类；损坏缓存按空处理。"""
    try:
        data = read_json(DB_PATH, [])
    except (OSError, ValueError) as e:
        print(f"读取文章缓存失败: {e}")
        return []
    if not isinstance(data, list):
        return []
    normalized = []
    for a in data:
        if not isinstance(a, dict) or is_excluded_url(a.get("url")):
            continue
        b = dict(a)
        b["category"] = classify_by_cid(b.get("url")) or FALLBACK_CATEGORY
        if b["category"] == REGULATIONS_CATEGORY:
            continue  # 制度典藏独立成库，永不混入七日资讯与涨退潮统计
        normalized.append(b)
    return normalized


def load_regulations():
    """加载历久常新的规章制度典藏；不受 7 日窗口限制，不参与退潮。"""
    try:
        data = read_json(REGULATIONS_PATH, [])
    except (OSError, ValueError) as e:
        print(f"读取规章制度库失败: {e}")
        return []
    if not isinstance(data, list):
        return []
    result = []
    for a in data:
        if not isinstance(a, dict) or not a.get("title") or not a.get("url"):
            continue
        b = dict(a)
        b["category"] = REGULATIONS_CATEGORY
        result.append(b)
    result.sort(key=lambda a: (a.get("date") or "", a.get("source") or ""), reverse=True)
    return result


def get_regulation_meta():
    try:
        meta = read_json(REGULATION_META_PATH, {})
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def _daily_breakdown(entry, field):
    raw = entry.get(field)
    if not isinstance(raw, dict):
        return {}
    clean = {}
    for key, value in raw.items():
        try:
            count = max(0, int(value))
        except (TypeError, ValueError):
            continue
        if isinstance(key, str) and key and count > 0:
            clean[key] = count
    return clean


def get_daily_stats(now=None):
    """当日涨潮（新入藏）/退潮（满 7 日到期清除）；附分类、单位与交叉维度细分。"""
    now = now or now_local()
    try:
        stats = read_json(DAILY_STATS_PATH, {})
    except (OSError, ValueError):
        stats = {}
    entry = stats.get(now.date().isoformat()) if isinstance(stats, dict) else None
    entry = entry if isinstance(entry, dict) else {}
    surge = max(0, int(entry.get("surge") or 0))
    ebb = max(0, int(entry.get("ebb") or 0))
    result = {"date": now.date().isoformat(), "surge": surge, "ebb": ebb, "net": surge - ebb}
    for field in ("surge_by_category", "ebb_by_category", "surge_by_source", "ebb_by_source",
                  "surge_by_category_source", "ebb_by_category_source"):
        result[field] = _daily_breakdown(entry, field)
    return result


def _load_meta():
    try:
        meta = read_json(META_PATH, {})
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def get_last_success():
    """上次成功巡览的北京时间；旧数据没有 meta 时退回文件修改时间。"""
    if not os.path.exists(DB_PATH):
        return None
    dt = parse_first_seen(_load_meta().get("last_success"))
    if dt is not None:
        return dt
    return datetime.fromtimestamp(os.path.getmtime(DB_PATH), TZ)


def get_last_update():
    """获取上次更新时间。"""
    dt = get_last_success()
    return dt.strftime("%Y-%m-%d %H:%M") if dt else None


def get_data_flags(now=None):
    now = now or now_local()
    if not os.path.exists(DB_PATH):
        return {"last_update": None, "age_hours": None, "is_stale": True, "data_status": "empty"}
    meta_dt = parse_first_seen(_load_meta().get("last_success"))
    if meta_dt is None:
        # 旧版缓存或刚检出仓库：文件修改时间不等于成功抓取时间，只用于展示，一律提示需刷新
        mtime = datetime.fromtimestamp(os.path.getmtime(DB_PATH), TZ)
        age_hours = max(0.0, (now - mtime).total_seconds() / 3600)
        return {
            "last_update": mtime.strftime("%Y-%m-%d %H:%M"),
            "age_hours": round(age_hours, 2),
            "is_stale": True,
            "data_status": "stale",
        }
    age_hours = max(0.0, (now - meta_dt).total_seconds() / 3600)
    stale = age_hours > STALE_AFTER_HOURS
    return {
        "last_update": meta_dt.strftime("%Y-%m-%d %H:%M"),
        "age_hours": round(age_hours, 2),
        "is_stale": stale,
        "data_status": "stale" if stale else "fresh",
    }


def get_recent_articles(now=None):
    return filter_recent_articles(load_articles(), now=now or now_local(), days=RECENT_DAYS)


# ── 爬虫引擎 ──

def run_scrape():
    """全量爬取所有站点。失败时爬虫会保留旧缓存，不覆盖完好数据。"""
    print(f"\n[{now_local().strftime('%H:%M:%S')}] 开始抓取...")
    total = len(SOURCES)
    print(f"\n   共 {total} 个站点，启动爬虫...\n")
    before = {a["url"] for a in load_articles() if isinstance(a, dict) and a.get("url")}
    report = run_spider(SOURCES, DB_PATH)
    if not isinstance(report, dict):
        raise RuntimeError("爬虫返回值格式异常")
    after_list = load_articles()
    after = {a["url"] for a in after_list if isinstance(a, dict) and a.get("url")}
    return {
        "ok": bool(report.get("ok")),
        "wrote": bool(report.get("wrote")),
        "added": len(after - before),
        "deleted": len(before - after),
        "total": len(after_list),
        "sites_total": report.get("sites_total", total),
        "sites_with_articles": report.get("sites_with_articles", 0),
        "failed_sites": report.get("sites_failed", []),
        "elapsed_seconds": report.get("elapsed_seconds"),
        "processed_at": report.get("processed_at"),
        "error": report.get("error"),
        "expired": report.get("expired", 0),
        "daily": report.get("daily"),
        "regulations_total": len(load_regulations()),
    }


def _refresh_worker():
    global _is_refreshing, _last_summary
    try:
        s = run_scrape()
        _last_summary = s or {"ok": False, "error": "爬虫未返回结果"}
    except Exception as e:
        print(f"刷新异常（服务端日志）: {type(e).__name__}: {e}")
        _last_summary = {
            "ok": False, "wrote": False, "added": 0, "deleted": 0,
            "total": len(load_articles()), "error": "巡览过程出现异常，已保留上次缓存，请稍后重试",
        }
    finally:
        with _refresh_lock:
            _is_refreshing = False


def _begin_refresh():
    """启动一次后台巡览，返回 (http_status, payload)。"""
    global _is_refreshing, _last_refresh_started
    with _refresh_lock:
        if _is_refreshing:
            return 200, {"status": "busy", "message": "正在刷新中，请耐心等待"}
        now = time.monotonic()
        if _last_refresh_started and now - _last_refresh_started < REFRESH_COOLDOWN_SECONDS:
            wait = int(REFRESH_COOLDOWN_SECONDS - (now - _last_refresh_started)) + 1
            return 429, {"status": "cooldown", "message": f"巡览刚刚完成，请 {wait} 秒后再试", "retry_after": wait}
        ip = _client_ip() if has_request_context() else "startup"
        with _rate_lock:
            retry = _consume_rate(_refresh_hits, ip, REFRESH_RATE_LIMIT, REFRESH_RATE_WINDOW_SECONDS)
        if retry:
            return 429, {"status": "cooldown", "message": "手动巡览过于频繁，请稍后再试", "retry_after": retry}
        _is_refreshing = True
        _last_refresh_started = now
        try:
            threading.Thread(target=_refresh_worker, daemon=True).start()
        except Exception:
            _is_refreshing = False
            raise
    return 200, {"status": "started"}


# ── 安全辅助 ──

def _client_ip():
    return request.remote_addr or "unknown"


def _consume_rate(bucket, key, limit, window):
    """滑动窗口限流；未超限返回 0 并记一次，超限返回建议等待秒数。"""
    now = time.monotonic()
    if len(bucket) > 2048:
        for k in list(bucket):
            dq = bucket[k]
            while dq and now - dq[0] >= window:
                dq.popleft()
            if not dq:
                bucket.pop(k, None)
    dq = bucket.setdefault(key, deque())
    while dq and now - dq[0] >= window:
        dq.popleft()
    if len(dq) >= limit:
        return max(1, int(dq[0] + window - now) + 1)
    dq.append(now)
    return 0


@app.after_request
def _security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return resp


# ── API 路由 ──

@app.route("/")
def index():
    return render_template("index.html",
                           version=APP_VERSION,
                           author=APP_AUTHOR,
                           category_meta=CATEGORY_META,
                           static_mode=False,
                           api_base="/api",
                           asset_prefix="/static",
                           changelog_url="/changelog",
                           disclaimer_url="/disclaimer",
                           regulations_url="/regulations",
                           regulations_meta=REGULATION_META,
                           source_groups=SOURCE_GROUPS)


@app.route("/api/articles")
def api_articles():
    """获取资讯列表；支持类别、单位、时间窗口（1/3/5/7 日）与关键词组合过滤。"""
    now = now_local()
    all_cached = load_articles()
    days_raw = request.args.get("days", str(RECENT_DAYS)).strip().lower()
    days = {"today": 1, "1": 1, "3": 3, "5": 5, "7": 7}.get(days_raw, RECENT_DAYS)
    articles = filter_recent_articles(all_cached, now=now, days=days)
    recent_total = len(filter_recent_articles(all_cached, now=now, days=RECENT_DAYS))
    category = request.args.get("category", "")
    search = request.args.get("search", "").strip().lower()
    source = request.args.get("source", "")

    if category and category != "全部":
        articles = [a for a in articles if a.get("category") == category]
    if source:
        articles = [a for a in articles if a.get("source") == source]
    if search:
        articles = [
            a for a in articles
            if search in str(a.get("title", "")).lower()
            or search in str(a.get("source", "")).lower()
        ]

    payload = get_data_flags(now)
    payload.update({
        "articles": articles,
        "total": len(articles),
        "recent_total": recent_total,
        "cached_total": len(all_cached),
        "days": days,
        "daily": get_daily_stats(now),
        "regulations_total": len(load_regulations()),
    })
    return jsonify(payload)


@app.route("/api/regulations")
def api_regulations():
    """独立制度典藏：全部历史条目，不受 7 日时效限制。"""
    items = load_regulations()
    meta = get_regulation_meta()
    return jsonify({
        "regulations": items,
        "total": len(items),
        "sources": sorted({a.get("source") for a in items if a.get("source")}),
        "last_update": meta.get("last_success"),
        "category": REGULATIONS_CATEGORY,
        "meta": REGULATION_META,
    })


@app.route("/regulations")
def regulations_page():
    """案头规章：独立于七日潮讯的常驻制度库。"""
    return render_template("regulations.html", version=APP_VERSION, author=APP_AUTHOR,
                           regulations_meta=REGULATION_META, static_mode=False,
                           api_base="/api", asset_prefix="/static", home_url="/",
                           changelog_url="/changelog", regulations_url="/regulations",
                           disclaimer_url="/disclaimer")


@app.route("/api/sources")
def api_sources():
    """获取信息来源列表"""
    sources = {}
    for s in SOURCES:
        cat = s["category"]
        sources.setdefault(cat, []).append(s["name"])
    return jsonify(sources)


@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    """手动触发刷新（带全局冷却与按 IP 限流）。"""
    try:
        status, payload = _begin_refresh()
    except Exception as e:
        print(f"启动巡览失败（服务端日志）: {type(e).__name__}: {e}")
        return jsonify({"status": "error", "message": "无法启动巡览，请稍后重试"}), 500
    return jsonify(payload), status


@app.route("/api/refresh-status")
def api_refresh_status():
    """获取刷新状态及巡览结果"""
    with _refresh_lock:
        return jsonify({
            "is_refreshing": _is_refreshing,
            "summary": dict(_last_summary),
        })


@app.route("/changelog")
def changelog():
    """更新日志页面"""
    return render_template("changelog.html", version=APP_VERSION, author=APP_AUTHOR,
                           static_mode=False, api_base="/api", asset_prefix="/static", home_url="/",
                           changelog_url="/changelog", regulations_url="/regulations", disclaimer_url="/disclaimer")


@app.route("/disclaimer")
def disclaimer():
    """声明与说明：项目性质、内容来源、隐私、使用边界与权利通知。"""
    return render_template("disclaimer.html", version=APP_VERSION, author=APP_AUTHOR,
                           updated=DECLARATION_UPDATED, static_mode=False, asset_prefix="/static",
                           home_url="/", changelog_url="/changelog", regulations_url="/regulations",
                           disclaimer_url="/disclaimer")


@app.route("/api/changelog")
def api_changelog():
    """返回 CHANGELOG.md 原始内容"""
    path = os.path.join(BASE_DIR, "CHANGELOG.md")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    return "# 晓观潮\n\n更新日志待书。", 200, {"Content-Type": "text/plain; charset=utf-8"}


# ── 启动 ──

def bootstrap_data():
    """首次启动同步抓取；缓存陈旧时在后台重新巡览。由本地入口或 wsgi 调用。"""
    raw_articles = load_articles()
    recent_articles = get_recent_articles()
    if not raw_articles:
        print("\n🔄 首次启动，正在抓取数据...")
        try:
            run_scrape()
        except Exception as e:
            print(f"  ⚠️ 首次抓取失败: {e}")
            print("  服务器仍将启动，稍后可手动刷新")
    elif get_data_flags()["is_stale"]:
        print(f"\n⏳ 缓存已超过 {STALE_AFTER_HOURS} 小时未成功更新，后台正在重新巡览...\n")
        try:
            _begin_refresh()
        except Exception as e:
            print(f"  ⚠️ 后台刷新启动失败: {e}")
    else:
        print(f"\n📚 已有 {len(recent_articles)} 条近 {RECENT_DAYS} 日缓存数据\n")


if __name__ == "__main__":
    print(f"🏯 晓观潮 · 中南大信息聚合")
    print(f"   钟声渡晓南 · 七日一巡来")
    print(f"{'='*40}")
    print(f"📡 信息来源: {len(SOURCES)} 个站点")
    print(f"🌐 访问地址: http://localhost:{PORT}")
    print(f"{'='*40}\n")

    bootstrap_data()
    app.run(host="0.0.0.0", port=PORT, debug=False)
