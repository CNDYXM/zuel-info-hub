"""v1.2.0：三维筛选、今日涨退潮、常驻规章制度馆。"""
import json
import time
from collections import Counter
from datetime import timedelta
from pathlib import Path

from bs4 import BeautifulSoup

import app as web
import config
import spiders.zuel_spider as sp
from cid_table import REGULATION_CIDS
from storage import atomic_write_json, read_json
from timeutils import TZ, now_local

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_regulations_restore_exact_old_classification_and_columns():
    assert config.REGULATIONS_CATEGORY == "规章制度"
    original = {
        "5737", "5865", "5866", "18011", "17473", "1120", "1157", "4123", "4135", "4152",
        "2768", "4845", "10903", "7025", "17645", "8593", "8630", "8631", "8632", "14584",
    }
    assert original < REGULATION_CIDS and len(REGULATION_CIDS) == 72
    columns = [(site, c["cid"]) for site, cols in config.REGULATION_COLUMNS.items() for c in cols]
    assert len(columns) == 70 and len({cid for _, cid in columns}) == 70
    assert {cid for _, cid in columns} < REGULATION_CIDS
    assert all(cid.isdigit() and path.startswith("/") for cols in config.REGULATION_COLUMNS.values() for c in cols for cid, path in [(c["cid"], c["path"])])
    assert set(config.REGULATION_COLUMNS) == {s["name"] for s in config.SOURCES if s["name"] in {site for site, _ in columns}}


def test_real_archive_data_is_history_wide_and_never_in_seven_day_feed():
    articles = json.loads(_read("data/articles.json"))
    archive = json.loads(_read("data/regulations.json"))
    assert len(articles) >= 120 and all(a.get("first_seen") for a in articles)
    assert all(a["category"] != "规章制度" for a in articles)
    assert all(a["category"] not in ("不收录", "其他资讯") for a in articles)
    assert len(archive) >= 70
    assert all(len(a["title"]) <= 75 and ".pdf" not in a["title"].lower() and "附件1" not in a["title"] for a in archive)
    assert all(a["category"] == "规章制度" and a.get("source") and a.get("title") and a.get("url") for a in archive)
    dated = sorted(a["date"] for a in archive if a.get("date"))
    # 真实历史跨度：既有 2026，也保留早于七日窗口的旧制度（扩容后最早到 2012），还有 PDF 原件与政策外链
    assert dated[0] < "2020-" and dated[-1].startswith("2026-")
    assert sum(not a.get("date") for a in archive) >= 2
    assert sum(a["url"].lower().endswith(".pdf") for a in archive) >= 2
    assert any("gov.cn" in a["url"] or "moe.gov.cn" in a["url"] for a in archive)
    assert {a["source"] for a in archive} >= {"教务部", "研究生院", "金融学院", "刑事司法学院", "知识产权学院"}


def test_archive_parser_handles_external_policies_articles_pdfs_and_child_cids():
    external_html = """
    <div class="col_news_list"><div class="jzlb"><div class="btt3"><a href="https://www.gov.cn/zhengce/content_5480977.htm">关于加强教育督导的政策意见</a></div><div class="fbsj4">2021-03-03</div></div>
    <div class="jzlb"><div class="btt3"><a href="https://www.moe.gov.cn/srcsite/abc.html">教育强国建设规划纲要（2024—2035年）</a></div><div class="fbsj4">2025-07-02</div></div>
    <div class="page_nav"><a class="next" href="javascript:void(0);">下一页</a></div></div>"""
    col = config.REGULATION_COLUMNS["教务部"][0]
    rows = sp.bs_extract_regulation_links(BeautifulSoup(external_html, "html.parser"), "https://jwc.zuel.edu.cn/5865/list.htm", "教务部", col)
    assert len(rows) == 2 and all(a["category"] == "规章制度" and a["column"] == "国家法规政策" for a in rows)
    assert rows[1]["date"] == "2025-07-02" and rows[1]["url"].startswith("https://www.moe.gov.cn/")

    article_html = """
    <div class="col_news_list"><ul class="news_list">
      <li><a href="/2026/0121/c1120a422608/page.htm">2026-01-21 金融学院本科生调整修读专业（类）实施细则</a></li>
      <li><a href="/2026/0121/c99999a1/page.htm">无关的其他频道链接</a></li>
      <li><a href="/2024/1114/c1120a377877/page.htm">金融学院推免实施细则</a><span>2024-11-14</span></li>
    </ul><div class="page_nav"><a class="next" href="/1120/list2.htm">下一页</a></div></div>"""
    col = config.REGULATION_COLUMNS["金融学院"][0]
    rows = sp.bs_extract_regulation_links(BeautifulSoup(article_html, "html.parser"), "https://finance.zuel.edu.cn/1120/list.htm", "金融学院", col)
    assert [a["title"] for a in rows] == ["金融学院本科生调整修读专业（类）实施细则", "金融学院推免实施细则"]
    assert [a["date"] for a in rows] == ["2026-01-21", "2024-11-14"]
    assert all(a["url"].startswith("https://finance.zuel.edu.cn/2026/") or a["url"].startswith("https://finance.zuel.edu.cn/2024/") for a in rows)
    assert sp._next_regulation_page(BeautifulSoup(article_html, "html.parser"), "https://finance.zuel.edu.cn/1120/list.htm") == "https://finance.zuel.edu.cn/1120/list2.htm"
    assert sp._next_regulation_page(BeautifulSoup(external_html, "html.parser"), "https://jwc.zuel.edu.cn/5865/list.htm") is None

    pdf_html = """<div class="col_news_list"><div class="wp_single"><a href="/_upload/article/files/aa/bb/rule.pdf">工商管理学院推荐优秀应届本科毕业生免试攻读硕士学位研究生实施细则.pdf</a></div></div>"""
    col = config.REGULATION_COLUMNS["工商管理学院"][0]
    rows = sp.bs_extract_regulation_links(BeautifulSoup(pdf_html, "html.parser"), "https://gsxy.zuel.edu.cn/4123/list.htm", "工商管理学院", col)
    assert len(rows) == 1 and rows[0]["title"].endswith("实施细则") and not rows[0]["title"].lower().endswith(".pdf")
    assert rows[0]["date"] == "" and rows[0]["url"].startswith("https://gsxy.zuel.edu.cn/_upload/")

    child_html = """<div class="col_news_list"><ul class="news_list"><li><a href="/2026/0629/c18406a434520/page.htm">中南财经政法大学普通话水平测试管理办法</a><span>2026-06-29</span></li></ul></div>"""
    col = config.REGULATION_COLUMNS["教务部"][1]
    rows = sp.bs_extract_regulation_links(BeautifulSoup(child_html, "html.parser"), "https://jwc.zuel.edu.cn/5866/list.htm", "教务部", col)
    assert len(rows) == 1 and rows[0]["category"] == "规章制度" and rows[0]["column"] == "学校教学管理文件"


def test_archive_title_prefers_semantic_news_title_not_attachment_summary():
    html = """<div class="col_news_list"><ul class="news_list"><li class="news">
      <a href="/2024/1114/c1120a377877/page.htm">
        <div class="news_date">2024-11-14</div>
        <div class="news_title line2">金融学院推荐优秀应届本科毕业生免试攻读硕士研究生实施细则</div>
        <div class="news_text line2">中南财经政法大学推荐优秀应届本科毕业生免试攻读硕士学位研究生工作管理办法（中南大教字【2024】16号）.pdf附件1：某资格认定标准.pdf附件2：某加分实施细则.pdf</div>
      </a></li></ul></div>"""
    col = config.REGULATION_COLUMNS["金融学院"][0]
    rows = sp.bs_extract_regulation_links(BeautifulSoup(html, "html.parser"), "https://finance.zuel.edu.cn/1120/list.htm", "金融学院", col)
    assert len(rows) == 1
    assert rows[0]["title"] == "金融学院推荐优秀应届本科毕业生免试攻读硕士研究生实施细则"
    assert rows[0]["date"] == "2024-11-14" and len(rows[0]["title"]) == 28


def test_archive_merge_only_grows_and_updates_by_url():
    old = [
        {"title": "旧制度一直保留", "url": "https://law.zuel.edu.cn/2020/0101/c17645a1/page.htm", "date": "2020-01-01", "source": "刑事司法学院", "column": "规章制度"},
    ]
    new = [
        {"title": "旧制度一直保留（修订标题）", "url": old[0]["url"], "date": "2020-01-01", "source": "刑事司法学院", "column": "规章制度"},
        {"title": "今年新入藏", "url": "https://law.zuel.edu.cn/2026/0708/c17645a2/page.htm", "date": "2026-07-08", "source": "刑事司法学院", "column": "规章制度"},
    ]
    merged, added, attempted, errors = sp._merge_regulations([{"regulations": new}, {"regulations": []}], old)
    assert added == 1 and attempted == 2 and errors == []
    assert len(merged) == 2 and all(a["category"] == "规章制度" for a in merged)
    assert next(a for a in merged if a["url"] == old[0]["url"])["title"] == "旧制度一直保留（修订标题）"
    # 后续抓取即使暂时返回空，也绝不删除历史典藏
    merged2, added2, _, _ = sp._merge_regulations([{"regulations": []}], merged)
    assert len(merged2) == 2 and added2 == 0


def test_daily_tide_counts_only_new_urls_and_natural_seven_day_expiry(tmp_path):
    out = str(tmp_path / "articles.json")
    now = now_local().replace(hour=10, minute=0, second=0, microsecond=0)
    expired_day = (now.date() - timedelta(days=7)).isoformat()  # 今天已超过近7个自然日窗口
    edge_day = (now.date() - timedelta(days=6)).isoformat()     # 当前窗口最早一天，今天仍不退潮
    today = now.date().isoformat()
    old = [
        {"title": "到期的旧闻已经满七日", "url": "https://law.zuel.edu.cn/2026/1220/c16281a1/page.htm", "date": expired_day, "source": "法学院", "category": "通知公告", "first_seen": now.isoformat(timespec="seconds")},
        {"title": "窗口边缘暂时不退", "url": "https://law.zuel.edu.cn/2026/1221/c16281a2/page.htm", "date": edge_day, "source": "法学院", "category": "通知公告", "first_seen": now.isoformat(timespec="seconds")},
    ]
    atomic_write_json(out, old)
    atomic_write_json(tmp_path / "crawl_meta.json", {"last_success": (now - timedelta(days=1)).isoformat(timespec="seconds")})

    holder = {}
    def run(extra=0):
        results = []
        holder["results"] = results
        for i in range(24):
            arts = []
            if i < 12:
                arts = [{"title": f"今天新发现{i}", "url": f"https://law.zuel.edu.cn/2026/1227/c16281a{100+i}/page.htm", "date": today, "source": "法学院", "category": "通知公告"}]
            if extra and i == 0:
                arts.append({"title": "后一次巡览又新发现", "url": "https://law.zuel.edu.cn/2026/1227/c16281a999/page.htm", "date": today, "source": "法学院", "category": "通知公告"})
            results.append({"name": f"s{i}", "ok": True, "error": None, "articles": arts, "regulations": []})
        return sp._finalize_crawl([{"name": f"s{i}"} for i in range(24)], results, out, now, time.monotonic())

    first = run()
    assert first["ok"] and first["added"] == 12 and first["deleted"] == first["expired"] == 1
    assert first["daily"]["surge"] == 12 and first["daily"]["ebb"] == 1 and first["daily"]["net"] == 11
    saved = read_json(out)
    assert len(saved) == 13 and any(a["title"] == "窗口边缘暂时不退" for a in saved)
    # 同一自然日再次巡览不会重复累计已计入的涨潮
    second = run()
    assert second["added"] == 0 and second["expired"] == 0
    stats = read_json(tmp_path / "daily_stats.json")
    assert stats[today]["surge"] == 12 and stats[today]["ebb"] == 1 and stats[today]["net"] == 11
    third = run(extra=1)
    assert third["added"] == 1 and third["daily"]["surge"] == 13 and third["daily"]["ebb"] == 1 and third["daily"]["net"] == 12
    # 次日后，原先处在窗口边缘的那篇因超过7日自然到期，计入次日退潮；新文章仍保留
    next_day = now + timedelta(days=1)
    fourth = sp._finalize_crawl([{"name": f"s{i}"} for i in range(24)], holder["results"], out, next_day, time.monotonic())
    assert fourth["expired"] == 1 and fourth["daily"]["ebb"] == 1 and fourth["daily"]["surge"] == 0
    assert read_json(tmp_path / "daily_stats.json")[next_day.date().isoformat()]["ebb"] == 1


def test_daily_stats_file_accumulates_same_day_and_rolls_over(tmp_path):
    out = str(tmp_path / "articles.json")
    now = now_local()
    first = sp._update_daily_stats(out, now, 3, 1)
    second = sp._update_daily_stats(out, now, 2, 0)
    assert (first["surge"], first["ebb"], first["net"]) == (3, 1, 2)
    assert (second["surge"], second["ebb"], second["net"]) == (5, 1, 4)
    later = sp._update_daily_stats(out, now + timedelta(days=1), 1, 4)
    assert (later["surge"], later["ebb"], later["net"]) == (1, 4, -3)
    stored = read_json(tmp_path / "daily_stats.json")
    assert stored[now.date().isoformat()]["net"] == 4 and stored[(now + timedelta(days=1)).date().isoformat()]["net"] == -3


def test_v140_frontend_wiring_for_three_filters_and_archive():
    index = _read("templates/index.html")
    js = _read("static/js/index.js")
    css = _read("static/css/index.css")
    for days, label in [(1, "今日"), (3, "近3日"), (5, "近5日"), (7, "全部")]:
        assert f'data-days="{days}"' in index and f'>{label}</button>' in index
        assert f"{days}: '{label}'" in js
    assert ">近7日<" not in index and 'id="chipTime"' in index
    for token in ("currentTimeRange", "articleWithinDays", "getArticleDay", "filterByTime", "renderDailyFlow", "knownSourceGroups", "sourceGroups", "净变化", "全部今存"):
        assert token in js or token in index or token in css, token
    assert "!articleWithinDays(a, currentTimeRange)" in js
    assert "a.source !== currentSource" in js and "getArticleCategory(a) !== currentCategory" in js
    for token in (".search-row", ".time-filter", ".time-pill.active", ".tide-flow", ".flow-stat{", ".flow-name", ".src-group-list", ".flow-net", ".float-dock", ".float-orb"):
        assert token in css, token
    assert ".regulations-banner" not in css and ".regulations-banner" not in index and "regulations-banner" not in js
    assert "--flow-surge: #446b62;" in css and "--flow-ebb: #96594c;" in css
    assert "--flow-surge: #83a99e;" in css and "--flow-ebb: #c99584;" in css
    # 制度馆资产独立、纯 DOM 渲染、无远程依赖
    archive = _read("templates/regulations.html")
    regjs = _read("static/js/regulations.js")
    regcss = _read("static/css/regulations.css")
    for token in ("规章制度馆", "不逐七日潮汐", "历久常新", "regSearch", "regSourceFilter", "regList"):
        assert token in archive or token in regjs, token
    for token in ("createElement", "textContent", "kind-policy", "kind-pdf", "safeExternal", "toggleRegTheme"):
        assert token in regjs, token
    assert "innerHTML" not in regjs and "<script src=\"https://" not in archive
    assert "prefers-reduced-motion" not in regcss
