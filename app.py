"""ZUEL 信息聚合 - 主程序"""

import json
import os
import threading
import time
from datetime import datetime

from flask import Flask, jsonify, render_template, request, session, redirect

from config import PORT, SOURCES, CATEGORY_NAMES
from spiders.zuel_spider import run_spider

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "xiaoguanchao-admin-2026")
DB_PATH = os.path.join(os.path.dirname(__file__), "data", "articles.json")
FB_PATH = os.path.join(os.path.dirname(__file__), "data", "feedback.json")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "admin123")

# ── 全局状态 ──
_is_refreshing = False
_refresh_lock = threading.Lock()
_last_summary = {}
APP_VERSION = "1.2.0"
APP_AUTHOR = "识舟 × 江渡秋"
APP_NAME = "晓观潮"
APP_TAGLINE = "钟声渡晓南 · 七日一巡来"

# ── 数据层 ──

def load_articles():
    """从 JSON 文件加载文章数据"""
    if not os.path.exists(DB_PATH):
        return []
    with open(DB_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def save_articles(articles):
    """保存文章数据到 JSON 文件"""
    with open(DB_PATH, "w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)

def get_last_update():
    """获取上次更新时间"""
    if not os.path.exists(DB_PATH):
        return None
    return datetime.fromtimestamp(os.path.getmtime(DB_PATH)).strftime("%Y-%m-%d %H:%M")

# ── 爬虫引擎 ──

def run_scrape():
    """全量爬取所有站点"""
    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] 开始抓取...")
    total = len(SOURCES)
    print(f"\n   共 {total} 个站点，启动爬虫...\n")
    before = {a["url"] for a in load_articles()}
    run_spider(SOURCES, DB_PATH)
    after = {a["url"] for a in load_articles()}
    return {"added": len(after - before), "deleted": len(before - after), "total": len(after)}


# ── API 路由 ──

@app.route("/")
def index():
    return render_template("index.html",
                           categories=CATEGORY_NAMES,
                           version=APP_VERSION,
                           author=APP_AUTHOR,
                           now=datetime.now().strftime("%Y-%m-%d %H:%M"))


@app.route("/api/articles")
def api_articles():
    """获取文章列表，支持分类和搜索过滤"""
    articles = load_articles()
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
            if search in a.get("title", "").lower()
            or search in a.get("source", "").lower()
        ]

    return jsonify({
        "articles": articles,
        "total": len(articles),
        "last_update": get_last_update(),
    })


@app.route("/api/sources")
def api_sources():
    """获取信息来源列表"""
    sources = {}
    for s in SOURCES:
        cat = s["category"]
        if cat not in sources:
            sources[cat] = []
        sources[cat].append(s["name"])
    return jsonify(sources)


@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    """手动触发刷新"""
    global _is_refreshing
    with _refresh_lock:
        if _is_refreshing:
            return jsonify({"status": "busy", "message": "正在刷新中，请耐心等待"})
        _is_refreshing = True

    def _run():
        global _is_refreshing, _last_summary
        try:
            s = run_scrape()
            _last_summary = s or {}
        except Exception as e:
            print(f"刷新异常: {e}")
            _last_summary = {}
        finally:
            with _refresh_lock:
                _is_refreshing = False

    threading.Thread(target=_run, daemon=True).start()
    return jsonify({"status": "started"})


@app.route("/api/refresh-status")
def api_refresh_status():
    """获取刷新状态及巡览结果"""
    global _is_refreshing, _last_summary
    return jsonify({
        "is_refreshing": _is_refreshing,
        "summary": _last_summary,
    })

@app.route("/api/stats")
def api_stats():
    """获取统计信息，支持按来源筛选分类数量"""
    articles = load_articles()
    source = request.args.get("source", "")

    # 按来源筛选
    if source:
        articles = [a for a in articles if a.get("source") == source]

    categories = {}
    sources = {}
    for a in articles:
        cat = a.get("category", "未分类")
        src = a.get("source", "未知")
        categories[cat] = categories.get(cat, 0) + 1
        sources[src] = sources.get(src, 0) + 1

    return jsonify({
        "total": len(articles),
        "categories": categories,
        "sources": sources,
        "last_update": get_last_update(),
    })


@app.route("/changelog")
def changelog():
    """更新日志页面"""
    return render_template("changelog.html")


@app.route("/api/changelog")
def api_changelog():
    """返回 CHANGELOG.md 原始内容"""
    md_path = os.path.join(os.path.dirname(__file__), "CHANGELOG.md")
    if os.path.exists(md_path):
        with open(md_path, "r", encoding="utf-8") as f:
            return f.read()
    return "# 晓观潮\n\n更新日志待书。", 200, {"Content-Type": "text/plain; charset=utf-8"}


# ── 反馈功能 ──

def load_feedback():
    if not os.path.exists(FB_PATH):
        return []
    with open(FB_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def save_feedback(data):
    os.makedirs(os.path.dirname(FB_PATH), exist_ok=True)
    with open(FB_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

@app.route("/api/feedback", methods=["POST"])
def api_feedback():
    data = request.json or {}
    fb = load_feedback()
    fb.append({
        "id": str(int(time.time())),
        "content": data.get("content", "").strip(),
        "contact": data.get("contact", "").strip(),
        "page": data.get("page", ""),
        "time": datetime.now().strftime("%Y.%m.%d %H:%M"),
        "read": False,
    })
    save_feedback(fb)
    return jsonify({"status": "ok"})


# ── 管理后台 ──

@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if request.form.get("pass") == ADMIN_PASS:
            session["admin"] = True
            return redirect("/admin/dashboard")
        return render_template("admin.html", page="login", error=True)
    if session.get("admin"):
        return redirect("/admin/dashboard")
    return render_template("admin.html", page="login")

@app.route("/admin/dashboard")
def admin_dashboard():
    if not session.get("admin"):
        return redirect("/admin")
    articles = load_articles()
    feedback = load_feedback()
    unread = sum(1 for f in feedback if not f.get("read"))
    stats = {"total": len(articles), "sources": len(set(a.get("source") for a in articles)),
             "feedback": len(feedback), "unread": unread}
    return render_template("admin.html", page="dashboard", stats=stats,
                           recent_fb=feedback[-6:][::-1] if feedback else [])

@app.route("/admin/feedback")
def admin_feedback_list():
    if not session.get("admin"):
        return redirect("/admin")
    feedback = load_feedback()
    return render_template("admin.html", page="feedback", feedback=feedback[::-1])

@app.route("/admin/feedback/<fid>", methods=["DELETE"])
def admin_delete_feedback(fid):
    if not session.get("admin"):
        return jsonify({"status": "error"}), 403
    fb = load_feedback()
    fb = [f for f in fb if f.get("id") != fid]
    save_feedback(fb)
    return jsonify({"status": "ok"})

@app.route("/admin/feedback/<fid>/read", methods=["POST"])
def admin_mark_read(fid):
    if not session.get("admin"):
        return jsonify({"status": "error"}), 403
    fb = load_feedback()
    for f in fb:
        if f.get("id") == fid:
            f["read"] = True
            break
    save_feedback(fb)
    return jsonify({"status": "ok"})

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect("/admin")


# ── 启动 ──

if __name__ == "__main__":
    print(f"🏯 晓观潮 · 中南大信息聚合")
    print(f"   钟声渡晓南 · 七日一巡来")
    print(f"{'='*40}")
    print(f"📡 信息来源: {len(SOURCES)} 个站点")
    print(f"🌐 访问地址: http://localhost:{PORT}")
    print(f"{'='*40}\n")

    # 首次启动时抓取一次
    articles = load_articles()
    if not articles:
        print("\n🔄 首次启动，正在抓取数据...")
        try:
            run_scrape()
        except Exception as e:
            print(f"  ⚠️ 首次抓取失败: {e}")
            print(f"  服务器仍将启动，稍后可手动刷新")
    else:
        print(f"\n📚 已有 {len(articles)} 条缓存数据\n")

    app.run(host="0.0.0.0", port=PORT, debug=False)

# v1.2.0 build 20260617
