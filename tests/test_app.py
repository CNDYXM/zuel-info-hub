import os
import time
from datetime import timedelta

import pytest

from storage import atomic_write_json
from timeutils import now_local

import app as web


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path / "articles.json"
    meta = tmp_path / "crawl_meta.json"
    monkeypatch.setattr(web, "DB_PATH", str(db))
    monkeypatch.setattr(web, "META_PATH", str(meta))
    monkeypatch.setattr(web, "REGULATIONS_PATH", str(tmp_path / "regulations.json"))
    monkeypatch.setattr(web, "REGULATION_META_PATH", str(tmp_path / "regulation_meta.json"))
    monkeypatch.setattr(web, "DAILY_STATS_PATH", str(tmp_path / "daily_stats.json"))
    web.app.config.update(TESTING=True)
    web._is_refreshing = False
    web._last_summary = {}
    web._last_refresh_started = 0.0
    web._refresh_hits.clear()
    with web.app.test_client() as c:
        yield c
    web._is_refreshing = False
    web._last_summary = {}
    web._last_refresh_started = 0.0
    web._refresh_hits.clear()


def _write_articles(title="", articles=None):
    atomic_write_json(web.DB_PATH, articles or [])


def _fresh_meta(dt=None):
    atomic_write_json(web.META_PATH, {"last_success": (dt or now_local()).isoformat(timespec="seconds"), "total": 0})


def _sample_articles():
    today = now_local().date()
    # 故意把入库 category 写成错误值：读取时必须只按 URL 的 cID 重新判定
    return [
        {"title": "关于期末教学安排的通知", "url": "https://jwc.zuel.edu.cn/2026/1225/c18411a1001/page.htm",
         "date": (today - timedelta(days=1)).isoformat(), "source": "教务部", "category": "教科动态"},
        {"title": "法学院学术讲座预告", "url": "https://law.zuel.edu.cn/2026/1225/c16305a1002/page.htm",
         "date": today.isoformat(), "source": "法学院", "category": "就业招聘"},
        {"title": "十几天前的旧通知", "url": "https://jwc.zuel.edu.cn/2026/1201/c18411a1003/page.htm",
         "date": (today - timedelta(days=10)).isoformat(), "source": "教务部", "category": "其他资讯"},
        {"title": "无日期但刚抓到的动态", "url": "https://law.zuel.edu.cn/2026/1225/c1668a1004/page.htm", "date": "近日",
         "first_seen": now_local().isoformat(timespec="seconds"), "source": "法学院", "category": "党建工作"},
        {"title": "无日期且来历不明的旧动态", "url": "https://law.zuel.edu.cn/2026/1225/c1668a1005/page.htm", "date": "近日",
         "source": "法学院", "category": "讲座预告"},
    ]


def test_app_version_and_no_session_secret(client):
    assert web.APP_VERSION == "1.3.2"
    assert web.app.secret_key is None
    assert not hasattr(web, "ADMIN_PASS")
    assert not hasattr(web, "FB_PATH")


def test_removed_feedback_and_admin_features_are_gone(client):
    assert client.get("/admin").status_code == 404
    assert client.post("/admin", data={"pass": "anything"}).status_code == 404
    assert client.get("/admin/dashboard").status_code == 404
    assert client.get("/admin/feedback").status_code == 404
    assert client.post("/api/feedback", json={"content": "不应再接收"}).status_code == 404
    assert client.post("/admin/feedback/x/read").status_code == 404
    assert client.delete("/admin/feedback/x").status_code == 404
    assert client.get("/api/stats").status_code == 404
    root = client.get("/").get_data(as_text=True)
    assert "建言" not in root and "入阁" not in root and "fbModal" not in root
    log = client.get("/changelog").get_data(as_text=True)
    assert "建言" not in log and "fbModal" not in log and "submitFb" not in log


def test_api_articles_filters_stale_cache_by_date(client):
    _write_articles(articles=_sample_articles())
    _fresh_meta()
    d = client.get("/api/articles").get_json()
    assert d["total"] == 3
    assert d["recent_total"] == 3
    assert d["cached_total"] == 5
    assert d["is_stale"] is False
    assert d["data_status"] == "fresh"
    assert d["last_update"]
    assert {a["title"] for a in d["articles"]} == {"关于期末教学安排的通知", "法学院学术讲座预告", "无日期但刚抓到的动态"}
    # 入库时的错误 category 被忽略，结果只由 cID 决定（含来源为法学院但 cID=1668 的跨站文章）
    cats = {a["title"]: a["category"] for a in d["articles"]}
    assert cats["关于期末教学安排的通知"] == "通知公告"
    assert cats["法学院学术讲座预告"] == "讲座预告"
    assert cats["无日期但刚抓到的动态"] == "综合新闻"

    d = client.get("/api/articles?category=讲座预告").get_json()
    assert [a["title"] for a in d["articles"]] == ["法学院学术讲座预告"]
    d = client.get("/api/articles?source=教务部").get_json()
    assert [a["title"] for a in d["articles"]] == ["关于期末教学安排的通知"]
    d = client.get("/api/articles?search=教学").get_json()
    assert len(d["articles"]) == 1
    d = client.get("/api/articles?search=LAW.ZUEL").get_json()
    assert len(d["articles"]) == 0


def test_excluded_columns_never_enter_api_while_unknown_cid_keeps_fallback(client):
    today = now_local().date().isoformat()
    articles = [
        {"title": "关于本科生课堂教学改革研讨会的通知", "url": "https://xwcb.zuel.edu.cn/2026/1225/c19080a1001/page.htm",
         "date": today, "source": "新闻与文化传播学院", "category": "教科动态"},
        {"title": "关于发布全新规章制度文件的公告", "url": "https://jwc.zuel.edu.cn/2026/1225/c5737a1002/page.htm",
         "date": today, "source": "教务部", "category": "规章制度"},
        {"title": "来自一个尚未登记的新栏目动态", "url": "https://law.zuel.edu.cn/2026/1225/c99999a1003/page.htm",
         "date": today, "source": "法学院", "category": "旧分类"},
    ]
    _write_articles(articles=articles)
    _fresh_meta()
    d = client.get("/api/articles").get_json()
    cats = {a["title"]: a["category"] for a in d["articles"]}
    assert d["total"] == d["cached_total"] == 2
    assert cats == {"关于本科生课堂教学改革研讨会的通知": "教学科研", "来自一个尚未登记的新栏目动态": "其他资讯"}
    assert "规章制度" not in cats.values()
    assert [a["title"] for a in client.get("/api/articles?category=教学科研").get_json()["articles"]] == ["关于本科生课堂教学改革研讨会的通知"]
    assert [a["title"] for a in client.get("/api/articles?category=其他资讯").get_json()["articles"]] == ["来自一个尚未登记的新栏目动态"]
    assert client.get("/api/articles?category=规章制度").get_json()["total"] == 0
    assert client.get("/api/articles?category=教科动态").get_json()["total"] == 0


def test_api_combines_three_filter_dimensions_and_reports_daily_tide_and_archive(client):
    today = now_local().date()
    rows = [
        ("今天的教务通知", "https://jwc.zuel.edu.cn/2026/1227/c18411a1/page.htm", today.isoformat(), "教务部"),
        ("两天前的教务通知", "https://jwc.zuel.edu.cn/2026/1227/c18411a2/page.htm", (today - timedelta(days=2)).isoformat(), "教务部"),
        ("四天前的法学讲座", "https://law.zuel.edu.cn/2026/1227/c16305a3/page.htm", (today - timedelta(days=4)).isoformat(), "法学院"),
        ("六天前的法学通知", "https://law.zuel.edu.cn/2026/1227/c16281a4/page.htm", (today - timedelta(days=6)).isoformat(), "法学院"),
    ]
    _write_articles(articles=[{"title": t, "url": u, "date": d, "source": s} for t, u, d, s in rows])
    _fresh_meta()
    atomic_write_json(web.DAILY_STATS_PATH, {today.isoformat(): {"surge": 16, "ebb": 1, "net": 15}})
    atomic_write_json(web.REGULATIONS_PATH, [
        {"title": "二〇二〇年的老制度", "url": "https://law.zuel.edu.cn/2020/0101/c17645a1/page.htm", "date": "2020-01-01", "source": "刑事司法学院", "column": "规章制度"},
        {"title": "一句旧政策", "url": "https://www.gov.cn/zhengce/a.htm", "date": "2021-03-03", "source": "教务部", "column": "国家法规政策", "category": "错误分类"},
    ])
    for days, expected in [(1, 1), (3, 2), (5, 3), (7, 4)]:
        d = client.get(f"/api/articles?days={days}").get_json()
        assert d["total"] == expected and d["days"] == days
    d = client.get("/api/articles?days=3&category=通知公告&source=教务部").get_json()
    assert [a["title"] for a in d["articles"]] == ["今天的教务通知", "两天前的教务通知"]
    assert d["daily"] == {
        "date": today.isoformat(), "surge": 16, "ebb": 1, "net": 15,
        "surge_by_category": {}, "ebb_by_category": {}, "surge_by_source": {}, "ebb_by_source": {},
        "surge_by_category_source": {}, "ebb_by_category_source": {},
    }
    assert d["regulations_total"] == 2 and all(a["category"] != "规章制度" for a in d["articles"])
    regs = client.get("/api/regulations").get_json()
    assert regs["total"] == 2 and regs["sources"] == ["刑事司法学院", "教务部"]
    assert all(a["category"] == "规章制度" for a in regs["regulations"])
    page = client.get("/regulations").get_data(as_text=True)
    assert "规章制度馆" in page and "不逐七日潮汐" in page and 'id="regList"' in page


def test_api_preserves_full_title_and_leaves_display_clamp_to_frontend(client):
    today = now_local().date().isoformat()
    full_title = "题" * 90
    _write_articles(articles=[{"title": full_title, "url": "https://wellan.zuel.edu.cn/2026/1225/c1668a1/page.htm",
                              "date": today, "source": "文澜新闻网", "category": "综合新闻"}])
    _fresh_meta()
    d = client.get("/api/articles").get_json()
    # 数据层不再破坏性截断；页面显示层才按 60 字加 …，并可悬停查看完整标题
    assert d["articles"][0]["title"] == full_title


def test_stale_meta_marks_payload(client):
    _write_articles(articles=_sample_articles())
    _fresh_meta(now_local() - timedelta(hours=30))
    d = client.get("/api/articles").get_json()
    assert d["is_stale"] is True
    assert d["data_status"] == "stale"
    assert d["age_hours"] >= 29
    assert d["total"] == 3


def test_legacy_cache_without_meta_is_marked_stale(client):
    _write_articles(articles=_sample_articles())
    assert not os.path.exists(web.META_PATH)
    d = client.get("/api/articles").get_json()
    assert d["total"] == 3
    assert d["is_stale"] is True and d["data_status"] == "stale"
    assert d["last_update"]


def test_missing_cache_ignores_orphan_meta(client):
    _fresh_meta()
    d = client.get("/api/articles").get_json()
    assert d["total"] == 0 and d["is_stale"] is True and d["data_status"] == "empty"
    assert d["last_update"] is None


def test_corrupt_cache_returns_empty_instead_of_500(client):
    with open(web.DB_PATH, "w", encoding="utf-8") as f:
        f.write("{broken")
    _fresh_meta()
    r = client.get("/api/articles")
    assert r.status_code == 200
    assert r.get_json()["total"] == 0


def test_run_scrape_success_summary(client, monkeypatch):
    today = now_local().date().isoformat()
    old = [{"title": "旧", "url": "https://a.zuel.edu.cn/old", "date": today, "source": "教务部", "category": "通知公告"}]
    _write_articles(articles=old)

    def fake_spider(sources, output_path):
        arts = old + [{"title": "新", "url": "https://b.zuel.edu.cn/new", "date": today, "source": "法学院", "category": "综合新闻"}]
        atomic_write_json(output_path, arts)
        return {"ok": True, "wrote": True, "sites_total": 24, "sites_with_articles": 22, "sites_failed": [],
                "elapsed_seconds": 1.25, "processed_at": now_local().isoformat(timespec="seconds"), "error": None}

    monkeypatch.setattr(web, "run_spider", fake_spider)
    s = web.run_scrape()
    assert s["ok"] is True and s["wrote"] is True
    assert s["added"] == 1 and s["deleted"] == 0 and s["total"] == 2
    assert s["sites_with_articles"] == 22 and s["error"] is None


def test_run_scrape_failure_keeps_cache(client, monkeypatch):
    today = now_local().date().isoformat()
    old = [{"title": "旧", "url": "https://a.zuel.edu.cn/old", "date": today, "source": "教务部", "category": "通知公告"}]
    _write_articles(articles=old)

    def fake_spider(sources, output_path):
        return {"ok": False, "wrote": False, "sites_total": 24, "sites_with_articles": 0, "sites_failed": [],
                "elapsed_seconds": 1.0, "processed_at": now_local().isoformat(timespec="seconds"),
                "error": "低于健康阈值，已保留上次缓存", "total": 1}

    monkeypatch.setattr(web, "run_spider", fake_spider)
    s = web.run_scrape()
    assert s["ok"] is False and s["wrote"] is False
    assert s["total"] == 1 and s["added"] == 0 and s["deleted"] == 0
    assert "保留" in s["error"]
    assert len(web.load_articles()) == 1


def test_refresh_api_success_and_cooldown(client, monkeypatch):
    today = now_local().date().isoformat()
    _write_articles(articles=[{"title": "旧", "url": "https://a.zuel.edu.cn/1", "date": today, "source": "教务部", "category": "通知公告"}])
    calls = []

    def fake_spider(sources, output_path):
        calls.append(output_path)
        return {"ok": True, "wrote": True, "sites_total": 24, "sites_with_articles": 22, "sites_failed": [],
                "elapsed_seconds": 0.2, "processed_at": now_local().isoformat(timespec="seconds"), "error": None}

    monkeypatch.setattr(web, "run_spider", fake_spider)
    r = client.post("/api/refresh")
    assert r.status_code == 200 and r.get_json()["status"] == "started"
    deadline = time.time() + 3
    while time.time() < deadline and web._is_refreshing:
        time.sleep(0.02)
    status = client.get("/api/refresh-status").get_json()
    assert status["is_refreshing"] is False
    assert status["summary"]["ok"] is True and status["summary"]["total"] == 1
    assert len(calls) == 1

    r = client.post("/api/refresh")
    assert r.status_code == 429
    d = r.get_json()
    assert d["status"] == "cooldown" and d["retry_after"] >= 1
    assert len(calls) == 1


def test_refresh_busy_and_worker_exception_summary(client, monkeypatch, capsys):
    web._is_refreshing = True
    r = client.post("/api/refresh")
    assert r.status_code == 200 and r.get_json()["status"] == "busy"
    web._is_refreshing = False
    web._last_refresh_started = 0.0

    def boom(sources, output_path):
        raise RuntimeError("模拟网络中断")

    monkeypatch.setattr(web, "run_spider", boom)
    web._refresh_worker()
    assert web._last_summary["ok"] is False
    # 前端只看到友好的短提示，具体技术异常留在服务端日志
    assert web._last_summary["error"] == "巡览过程出现异常，已保留上次缓存，请稍后重试"
    assert "模拟网络中断" not in web._last_summary["error"]
    assert "模拟网络中断" in capsys.readouterr().out
    assert web._is_refreshing is False


def test_refresh_start_failure_is_friendly(client, monkeypatch, capsys):
    def broken():
        raise RuntimeError("内部启动细节")
    monkeypatch.setattr(web, "_begin_refresh", broken)
    r = client.post("/api/refresh")
    assert r.status_code == 500
    assert r.get_json() == {"status": "error", "message": "无法启动巡览，请稍后重试"}
    out = capsys.readouterr().out
    assert "内部启动细节" in out


def test_bootstrap_fresh_cache_does_not_crawl(client, monkeypatch):
    _write_articles(articles=_sample_articles())
    _fresh_meta()
    calls = []
    monkeypatch.setattr(web, "run_scrape", lambda: calls.append("crawl"))
    web.bootstrap_data()
    assert calls == [] and web._is_refreshing is False


def test_bootstrap_empty_cache_crawls_synchronously(client, monkeypatch):
    calls = []

    def fake_run_scrape():
        calls.append("sync")
        _write_articles(articles=_sample_articles())
        _fresh_meta()
        return {"ok": True}

    monkeypatch.setattr(web, "run_scrape", fake_run_scrape)
    web.bootstrap_data()
    assert calls == ["sync"]
    assert web.get_recent_articles()


def test_bootstrap_stale_cache_refreshes_in_background(client, monkeypatch):
    _write_articles(articles=_sample_articles())
    _fresh_meta(now_local() - timedelta(hours=30))
    calls = []

    def fake_run_scrape():
        calls.append("background")
        _fresh_meta()
        return {"ok": True, "wrote": True, "total": 3}

    monkeypatch.setattr(web, "run_scrape", fake_run_scrape)
    web.bootstrap_data()
    assert web._is_refreshing is True or calls == ["background"]
    deadline = time.time() + 3
    while time.time() < deadline and (web._is_refreshing or not calls):
        time.sleep(0.02)
    assert calls == ["background"]
    assert web._is_refreshing is False
    assert web._last_summary["ok"] is True
    assert web.get_data_flags()["is_stale"] is False


def test_security_headers_and_sources(client):
    r = client.get("/api/sources")
    assert r.status_code == 200
    assert "教务部" in r.get_json()["通知公告"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert r.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
