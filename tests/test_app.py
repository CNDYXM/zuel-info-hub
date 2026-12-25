import os
import time
from datetime import timedelta

import pytest
from bs4 import BeautifulSoup

from storage import atomic_write_json
from timeutils import now_local

import app as web


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path / "articles.json"
    fb = tmp_path / "feedback.json"
    meta = tmp_path / "crawl_meta.json"
    monkeypatch.setattr(web, "DB_PATH", str(db))
    monkeypatch.setattr(web, "FB_PATH", str(fb))
    monkeypatch.setattr(web, "META_PATH", str(meta))
    monkeypatch.setattr(web, "ADMIN_PASS", "correct-horse-battery")
    web.app.config.update(TESTING=True)
    web._is_refreshing = False
    web._last_summary = {}
    web._last_refresh_started = 0.0
    web._feedback_hits.clear()
    web._refresh_hits.clear()
    with web.app.test_client() as c:
        yield c
    web._is_refreshing = False
    web._last_summary = {}
    web._last_refresh_started = 0.0
    web._feedback_hits.clear()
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

    d = client.get("/api/articles?category=讲座预告").get_json()
    assert [a["title"] for a in d["articles"]] == ["法学院学术讲座预告"]
    d = client.get("/api/articles?source=教务部").get_json()
    assert [a["title"] for a in d["articles"]] == ["关于期末教学安排的通知"]
    d = client.get("/api/articles?search=教学").get_json()
    assert len(d["articles"]) == 1
    d = client.get("/api/articles?search=LAW.ZUEL").get_json()
    assert len(d["articles"]) == 0


def test_api_stats_uses_only_recent_articles(client):
    _write_articles(articles=_sample_articles())
    _fresh_meta()
    d = client.get("/api/stats").get_json()
    assert d["total"] == 3
    assert d["categories"] == {"通知公告": 1, "讲座预告": 1, "综合新闻": 1}
    assert d["is_stale"] is False
    d = client.get("/api/stats?source=教务部").get_json()
    assert d["total"] == 1 and d["categories"] == {"通知公告": 1}


def test_stale_meta_marks_payload(client):
    _write_articles(articles=_sample_articles())
    _fresh_meta(now_local() - timedelta(hours=30))
    d = client.get("/api/articles").get_json()
    assert d["is_stale"] is True
    assert d["data_status"] == "stale"
    assert d["age_hours"] >= 29
    assert d["total"] == 3
    d = client.get("/api/stats").get_json()
    assert d["is_stale"] is True and d["total"] == 3


def test_legacy_cache_without_meta_is_marked_stale(client):
    _write_articles(articles=_sample_articles())
    assert not os.path.exists(web.META_PATH)
    d = client.get("/api/articles").get_json()
    assert d["total"] == 3
    assert d["is_stale"] is True and d["data_status"] == "stale"
    assert d["last_update"]


def test_corrupt_cache_returns_empty_instead_of_500(client):
    with open(web.DB_PATH, "w", encoding="utf-8") as f:
        f.write("{broken")
    _fresh_meta()
    r = client.get("/api/articles")
    assert r.status_code == 200
    assert r.get_json()["total"] == 0


def test_missing_cache_ignores_orphan_meta(client):
    _fresh_meta()
    d = client.get("/api/articles").get_json()
    assert d["total"] == 0 and d["is_stale"] is True and d["data_status"] == "empty"
    assert d["last_update"] is None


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


def test_feedback_validation_and_storage(client):
    assert client.post("/api/feedback", data="hi", content_type="text/plain").status_code == 415
    assert client.post("/api/feedback", json={"content": "   "}).status_code == 400
    assert client.post("/api/feedback", json={"content": ["x"]}).status_code == 400
    assert client.post("/api/feedback", json={"content": "a" * 1001}).status_code == 400
    assert client.post("/api/feedback", json={"content": "正常", "contact": 123}).status_code == 400
    assert not web.load_feedback()

    r = client.post("/api/feedback", json={"content": "  建议增加夜间模式记忆  ", "contact": " a@b.c ", "page": "/"})
    assert r.status_code == 200 and r.get_json()["status"] == "ok"
    fb = web.load_feedback()
    assert len(fb) == 1
    assert fb[0]["content"] == "建议增加夜间模式记忆"
    assert fb[0]["contact"] == "a@b.c"
    assert fb[0]["read"] is False
    assert len(fb[0]["id"]) == 32


def test_feedback_rate_limit(client):
    for i in range(5):
        assert client.post("/api/feedback", json={"content": f"第{i}条建议"}).status_code == 200
    r = client.post("/api/feedback", json={"content": "第六条"})
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    assert r.get_json()["status"] == "error"
    assert len(web.load_feedback()) == 5


def test_admin_disabled_without_password(client, monkeypatch):
    monkeypatch.setattr(web, "ADMIN_PASS", "")
    assert client.get("/admin").status_code == 503
    assert client.get("/admin/dashboard").status_code == 302
    assert client.post("/admin/feedback/x/read").status_code == 403
    assert client.delete("/admin/feedback/x").status_code == 403


def test_admin_login_csrf_and_feedback_actions(client):
    atomic_write_json(web.FB_PATH, [{"id": "f1", "content": "待处理", "contact": "", "page": "/", "time": "2026.12.25 12:00", "read": False}])
    r = client.get("/admin")
    assert r.status_code == 200
    soup = BeautifulSoup(r.data, "html.parser")
    token = soup.find("input", {"name": "_csrf"})["value"]
    assert token

    assert client.post("/admin", data={"pass": "correct-horse-battery"}).status_code == 400
    assert client.post("/admin", data={"pass": "wrong", "_csrf": token}).status_code == 401
    r = client.post("/admin", data={"pass": "correct-horse-battery", "_csrf": token})
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/dashboard")

    r = client.get("/admin/dashboard")
    assert r.status_code == 200
    csrf = BeautifulSoup(r.data, "html.parser").find("meta", {"name": "csrf-token"})["content"]
    assert csrf and csrf != token

    assert client.post("/admin/feedback/f1/read").status_code == 403
    assert web.load_feedback()[0]["read"] is False
    assert client.post("/admin/feedback/f1/read", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert web.load_feedback()[0]["read"] is True

    assert client.delete("/admin/feedback/f1").status_code == 403
    assert client.delete("/admin/feedback/f1", headers={"X-CSRF-Token": "bad"}).status_code == 403
    assert len(web.load_feedback()) == 1
    assert client.delete("/admin/feedback/f1", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert web.load_feedback() == []
    assert client.get("/admin/logout").status_code == 302
    assert client.get("/admin/dashboard").status_code == 302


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


def test_refresh_busy_and_worker_exception_summary(client, monkeypatch):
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
    assert "模拟网络中断" in web._last_summary["error"]
    assert web._is_refreshing is False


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
    assert web._data_flags()["is_stale"] is False


def test_security_headers_and_sources(client):
    r = client.get("/api/sources")
    assert r.status_code == 200
    assert "教务部" in r.get_json()["通知公告"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert r.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
