import asyncio
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import spiders.zuel_spider as sp
from storage import atomic_write_json, read_json
from timeutils import TZ, now_local


def _article(title, url, day, **extra):
    a = {"title": title, "url": url, "date": day, "source": "法学院", "category": "其他资讯"}
    a.update(extra)
    return a


def test_blocked_resource_types_only_nonessential():
    assert sp.BLOCKED_RESOURCE_TYPES == frozenset({"image", "media", "font", "stylesheet"})
    for needed in ("document", "script", "xhr", "fetch"):
        assert needed not in sp.BLOCKED_RESOURCE_TYPES


@pytest.mark.parametrize("raw,expected", [
    ("252026/12关于2027年元旦放假期间本科教学安排", "关于2027年元旦放假期间本科教学安排"),
    ("242026/12“财经与法治”系列讲座开讲", "“财经与法治”系列讲座开讲"),
    ("/12关于做好期末教学安排的通知", "关于做好期末教学安排的通知"),
    ("-6关于举办校园招聘会的通知", "关于举办校园招聘会的通知"),
    ("／9关于开展安全教育的通知", "关于开展安全教育的通知"),
    ("六月14日活动安排通知", "活动安排通知"),
])
def test_clean_title_strips_month_prefixes(raw, expected):
    assert sp.clean_title(raw) == expected


@pytest.mark.parametrize("raw", [
    "-12℃的冬日校园美景",
    "-12.5%的年度增长率",
    "-12号楼宿舍停水通知",
    "/13关于调整教学安排的通知",
])
def test_clean_title_keeps_normal_titles(raw):
    assert sp.clean_title(raw) == raw


@pytest.mark.parametrize("raw,expected", [
    ("2026-12-18经济学院2025级本科生年级大会顺利召开", "经济学院2025级本科生年级大会顺利召开"),
    ("2026-12-20【学术讲座】法商史研究名家讲坛第八期成功举办", "【学术讲座】法商史研究名家讲坛第八期成功举办"),
    ("2312月经济学院2026年度本科生班级导师考核结果公示", "经济学院2026年度本科生班级导师考核结果公示"),
    ("2512月【预答辩】经济学院2026—2027学年第一学期研究生学位论文预答辩公告", "【预答辩】经济学院2026—2027学年第一学期研究生学位论文预答辩公告"),
])
def test_clean_title_strips_attached_full_dates_and_compressed_yymm(raw, expected):
    assert sp.clean_title(raw) == expected


@pytest.mark.parametrize("raw", [
    "2026年度“江虹财税法奖学金”获奖情况公示",
    "2027年全国大学生英语竞赛报名通知",
    "2026-2027学年第一学期本科生选课安排",
    "十二月2027-2028年研究生教育教学改革项目材料公示",
])
def test_clean_title_keeps_legitimate_year_openings(raw):
    assert sp.clean_title(raw) == raw


def test_clean_title_is_idempotent_for_stored_titles():
    for raw in ("十二月2027-2028年研究生教育教学改革项目材料公示", "经济学院2025级本科生年级大会顺利召开", "2027年全国大学生英语竞赛报名通知"):
        once = sp.clean_title(raw)
        assert sp.clean_title(once) == once


def test_clean_title_preserves_full_title_and_display_layer_clamps_to_60():
    sixty = "字" * 60
    assert sp.clean_title(sixty) == sixty
    long_title = "题" * 80
    # 数据层保留完整标题，不再破坏性截断；前端 clampTitle 负责 60 字 + …
    assert sp.clean_title(long_title) == long_title
    assert not hasattr(sp, "truncate_title")
    front = (Path(__file__).resolve().parents[1] / "static" / "js" / "index.js").read_text(encoding="utf-8")
    assert "MAX_TITLE_CHARS = 60" in front and "chars.slice(0, MAX_TITLE_CHARS - 1)" in front
    assert "if(titleText !== fullTitle) link.dataset.tooltip = fullTitle" in front


@pytest.mark.parametrize("raw,expected", [
    ("我校举行数智时代城市治理专题研讨会2026.12.24", "我校举行数智时代城市治理专题研讨会"),
    ("我校本科生院院长钱学锋教授在教育部“习近平经济思想概论”虚拟教研室集体备课会上作深度解读2026-12-22", "我校本科生院院长钱学锋教授在教育部“习近平经济思想概论”虚拟教研室集体备课会上作深度解读"),
    ("第二十一届基地硕博论坛成功召开2026-12-22", "第二十一届基地硕博论坛成功召开"),
    ("叶强：《未成年人网络保护条例》司法适用解读叶强2026年12月24日15:30文湛楼309会议室", "叶强：《未成年人网络保护条例》司法适用解读"),
])
def test_clean_title_strips_trailing_display_dates_and_repeated_speaker_metadata(raw, expected):
    assert sp.clean_title(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("十二月232026年度“江虹财税法奖学金”获奖情况公示", "2026年度“江虹财税法奖学金”获奖情况公示"),
    ("十二月金融学院2027年大学生创新创业计划项目拟预立项结果的公示", "金融学院2027年大学生创新创业计划项目拟预立项结果的公示"),
])
def test_clean_title_strips_legacy_chinese_month_prefixes(raw, expected):
    assert sp.clean_title(raw) == expected


@pytest.mark.parametrize("raw", [
    "关于2026年12月24日召开本科生教学工作会议的通知",
    "学校召开2027年工作研讨会",
    "十二月2027-2028年研究生教育教学改革项目材料公示",
])
def test_clean_title_does_not_remove_dates_that_are_part_of_title(raw):
    assert sp.clean_title(raw) == raw


def test_bs_extract_links_prefers_semantic_title_over_noisy_anchor_and_uses_full_title_attr(monkeypatch):
    from bs4 import BeautifulSoup
    # 固定巡览日，避免测试在自然日推进后受 7 日窗口滚动影响
    monkeypatch.setattr(sp, "now_local", lambda: datetime(2026, 12, 28, 12, 0, tzinfo=TZ))

    html = """
    <ul class="list">
      <li><a href="https://law.zuel.edu.cn/2026/1223/c16305a451045/page.htm">
        <div class="news_meta"><span class="month">十二月</span><span class="days">23</span></div>
        <div class="news_wz"><div class="news_title line2">法律人“四层三化”能力体系构建及其在跨境争议解决中的应用</div>
        <div class="news_info"><p data-name="何栋民">何栋民</p><p>2026年12月28日10:00</p><p>文湛楼309会议室</p></div></div></a></li>
      <li><a href="https://law.zuel.edu.cn/2026/1222/c16305a450977/page.htm">
        <div class="news_meta">十二月22</div><div class="news_wz"><div class="news_title line2">叶强：《未成年人网络保护条例》司法适用解读</div>
        <div class="news_info"><p>叶强</p><p>2026年12月24日15:30</p><p>文湛楼309会议室</p></div></div></a></li>
      <li><a href="https://gsxy.zuel.edu.cn/2026/1225/c4108a451301/page.htm" title="“数智赋能全球商业实践”交叉微学程邀请校外专家入课堂，开展“AI商业创业实践”专题系列讲座">“数智赋能全球商业实践”交叉微学程邀请校外专家入课堂，开展“...…</a></li>
    </ul>
    """
    links = sp.bs_extract_links(BeautifulSoup(html, "html.parser"), "https://law.zuel.edu.cn/", "法学院", "讲座预告")
    titles = {a["url"].rsplit("/", 2)[-2]: a["title"] for a in links}
    assert titles["c16305a451045"] == "法律人“四层三化”能力体系构建及其在跨境争议解决中的应用"
    assert titles["c16305a450977"] == "叶强：《未成年人网络保护条例》司法适用解读"
    assert titles["c4108a451301"] == "“数智赋能全球商业实践”交叉微学程邀请校外专家入课堂，开展“AI商业创业实践”专题系列讲座"
    assert all("会议室" not in t and "2026年12月24日" not in t for t in titles.values())


def test_recent_url_check_uses_beijing_today():
    today = now_local().date()
    old = today - timedelta(days=30)
    assert sp.is_recent_url(f"https://law.zuel.edu.cn/{today:%Y}/{today:%m%d}/c1a1/page.htm")
    assert not sp.is_recent_url(f"https://law.zuel.edu.cn/{old:%Y}/{old:%m%d}/c1a1/page.htm")
    assert sp.is_recent_url("https://law.zuel.edu.cn/xx/page.htm")


def test_merge_recent_rules_and_first_seen():
    now = datetime(2026, 12, 25, 16, 0, tzinfo=TZ)
    base = "https://law.zuel.edu.cn/2026/1225/c1a{n}/page.htm"
    site_results = [{"name": "法学院", "articles": [
        _article("新抓无日期动态", base.format(n=1), ""),
        _article("新抓非法日期动态", base.format(n=2), "近日"),
        _article("新抓过期文章", "https://law.zuel.edu.cn/2026/1210/c1a3/page.htm", "2026-12-10"),
        _article("新抓今天文章", base.format(n=4), "2026-12-25"),
    ]}]
    old = [
        _article("旧有效文章", "https://law.zuel.edu.cn/2026/1224/c1a5/page.htm", "2026-12-24"),
        _article("旧过期文章", "https://law.zuel.edu.cn/2026/1218/c1a6/page.htm", "2026-12-18"),
        _article("旧近日仍在窗口", "https://law.zuel.edu.cn/2026/1220/c1a7/page.htm", "近日", first_seen="2026-12-20T09:00:00+08:00"),
        _article("旧近日过期", "https://law.zuel.edu.cn/2026/1219/c1a8/page.htm", "近日", first_seen="2026-12-18T23:59:59+08:00"),
        _article("旧近日缺首次发现时间", "https://law.zuel.edu.cn/2026/1220/c1a9/page.htm", "近日"),
    ]
    legacy = "2026-12-24T23:00:00+08:00"
    result = sp._merge_articles(site_results, old, now, legacy_first_seen=legacy)
    titles = [a["title"] for a in result]
    assert set(titles) == {"新抓无日期动态", "新抓非法日期动态", "新抓今天文章", "旧有效文章", "旧近日仍在窗口"}
    assert titles[:2] == ["新抓今天文章", "旧有效文章"]
    assert set(titles[2:]) == {"新抓无日期动态", "新抓非法日期动态", "旧近日仍在窗口"}
    by_title = {a["title"]: a for a in result}
    # 每条七日资讯都记录首次发现时间：新 URL 记 now；旧缓存缺字段时回填上次成功巡览时间，不把旧文误算成今日新增
    assert by_title["新抓无日期动态"]["first_seen"] == now.isoformat(timespec="seconds")
    assert by_title["新抓非法日期动态"]["first_seen"] == now.isoformat(timespec="seconds")
    assert by_title["新抓今天文章"]["first_seen"] == now.isoformat(timespec="seconds")
    assert by_title["旧有效文章"]["first_seen"] == legacy
    assert by_title["旧近日仍在窗口"]["first_seen"] == "2026-12-20T09:00:00+08:00"


def test_finalize_below_threshold_keeps_old_cache(tmp_path):
    out = tmp_path / "articles.json"
    old = [_article("旧的近期文章", "https://law.zuel.edu.cn/2026/1225/c1a1/page.htm", now_local().date().isoformat())]
    atomic_write_json(out, old)
    before = out.read_bytes()
    now = now_local()
    results = []
    for i in range(24):
        if i < 11:
            results.append({"name": f"s{i}", "ok": True, "error": None, "articles": [
                _article(f"新文章{i}", f"https://law.zuel.edu.cn/2026/1225/c9a{i}/page.htm", now.date().isoformat())]})
        else:
            results.append({"name": f"s{i}", "ok": False, "error": "TimeoutError", "articles": []})
    report = sp._finalize_crawl([{"name": f"s{i}"} for i in range(24)], results, str(out), now, time.monotonic())
    assert report["ok"] is False and report["wrote"] is False
    assert report["sites_with_articles"] == 11 and report["sites_ok"] == 11
    assert report["total"] == 1
    assert "保留上次缓存" in report["error"]
    assert out.read_bytes() == before
    assert not (tmp_path / "crawl_meta.json").exists()


def test_finalize_healthy_writes_atomically_and_meta(tmp_path):
    out = tmp_path / "articles.json"
    today = now_local().date().isoformat()
    old = [_article("旧但仍近期", "https://law.zuel.edu.cn/2026/1225/c1a999/page.htm", today)]
    atomic_write_json(out, old)
    now = now_local()
    results = []
    for i in range(24):
        arts = []
        if i < 12:
            arts = [_article(f"新文章{i}", f"https://law.zuel.edu.cn/2026/1225/c9a{i}/page.htm", today)]
        results.append({"name": f"s{i}", "ok": True, "error": None, "articles": arts})
    report = sp._finalize_crawl([{"name": f"s{i}"} for i in range(24)], results, str(out), now, time.monotonic())
    assert report["ok"] is True and report["wrote"] is True
    assert report["sites_with_articles"] == 12
    assert report["total"] == 13
    assert report["added"] == 12 and report["deleted"] == 0
    saved = read_json(out)
    assert len(saved) == 13 and {a["title"] for a in saved} >= {"旧但仍近期", "新文章0"}
    assert all(set(a) == {"title", "url", "date", "source", "category", "first_seen"} for a in saved)
    meta = read_json(tmp_path / "crawl_meta.json")
    assert meta["last_success"] == now.isoformat(timespec="seconds")
    assert meta["total"] == 13 and meta["sites_with_articles"] == 12
    assert meta["expired"] == 0 and meta["daily"]["surge"] == 12 and meta["daily"]["ebb"] == 0
    assert read_json(tmp_path / "daily_stats.json")[today]["surge"] == 12
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".tmp-")] == []


def test_finalize_all_failed_keeps_output_even_if_old_cache_exists(tmp_path):
    out = tmp_path / "articles.json"
    old = [_article("旧的近期文章", "https://law.zuel.edu.cn/2026/1225/c1a1/page.htm", now_local().date().isoformat())]
    atomic_write_json(out, old)
    before = out.read_bytes()
    results = [{"name": f"s{i}", "ok": False, "error": "TimeoutError", "articles": []} for i in range(24)]
    report = sp._finalize_crawl([{"name": f"s{i}"} for i in range(24)], results, str(out), now_local(), time.monotonic())
    assert report["ok"] is False and report["wrote"] is False
    assert len(report["sites_failed"]) == 24
    assert out.read_bytes() == before


def test_finalize_corrupt_old_cache_treated_as_empty(tmp_path):
    out = tmp_path / "articles.json"
    out.write_text("{bad json", encoding="utf-8")
    now = now_local()
    arts = [_article("新文章", "https://law.zuel.edu.cn/2026/1225/c9a1/page.htm", now.date().isoformat())]
    results = [{"name": "s1", "ok": True, "error": None, "articles": arts}]
    report = sp._finalize_crawl([{"name": "s1"}], results, str(out), now, time.monotonic())
    assert report["ok"] is True and report["wrote"] is True
    assert report["cache_error"] and "旧缓存" in report["cache_error"]
    assert len(read_json(out)) == 1


def test_crawl_delay_only_for_same_host(monkeypatch):
    monkeypatch.setattr(sp, "CRAWL_DELAY_SECONDS", 0.15)
    times = {}

    async def scenario():
        await sp._respect_crawl_delay(times, "https://a.zuel.edu.cn/1")
        t0 = time.monotonic()
        await sp._respect_crawl_delay(times, "https://b.zuel.edu.cn/1")
        diff_host = time.monotonic() - t0
        t1 = time.monotonic()
        await sp._respect_crawl_delay(times, "https://a.zuel.edu.cn/2")
        same_host = time.monotonic() - t1
        return diff_host, same_host

    diff_host, same_host = asyncio.run(scenario())
    assert diff_host < 0.1
    assert same_host >= 0.1
