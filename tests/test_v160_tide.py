"""v1.3.1：今日潮汐按分类、单位与交叉范围累计并由 API 暴露。"""
import json
from pathlib import Path

import app as web
import config
from spiders.zuel_spider import _update_daily_stats
from storage import atomic_write_json, read_json
from timeutils import TZ, now_local

ROOT = Path(__file__).resolve().parents[1]


def _a(title, cid, source, category=None):
    return {
        "title": title,
        "url": f"https://example.zuel.edu.cn/2026/1228/c{cid}a1/page.htm",
        "date": "2026-12-28",
        "source": source,
        "category": category or "通知公告",
    }


def test_daily_stats_accumulate_category_source_and_joint_breakdowns(tmp_path):
    out = tmp_path / "articles.json"
    now = now_local().replace(hour=10, minute=0, second=0, microsecond=0)
    added = [
        _a("教务通知一", "16281", "教务部"),
        _a("教务通知二", "16281", "教务部"),
        _a("法学讲座", "1668", "法学院"),
    ]
    expired = [_a("到期的教务旧闻", "16281", "教务部"), _a("到期的统数旧闻", "16289", "统计与数学学院")]
    first = _update_daily_stats(out, now, 3, 2, added_articles=added, expired_articles=expired)
    assert (first["surge"], first["ebb"], first["net"]) == (3, 2, 1)
    assert first["surge_by_category"] == {"通知公告": 2, "综合新闻": 1}
    assert first["ebb_by_category"] == {"通知公告": 1, "教学科研": 1}
    assert first["surge_by_source"] == {"教务部": 2, "法学院": 1}
    assert first["surge_by_category_source"] == {"通知公告||教务部": 2, "综合新闻||法学院": 1}
    assert first["ebb_by_category_source"] == {"通知公告||教务部": 1, "教学科研||统计与数学学院": 1}

    # 同一自然日再次巡览只累计增量，不覆盖早先分类
    second = _update_daily_stats(
        out, now, 1, 0,
        added_articles=[_a("法学通知", "16281", "法学院")], expired_articles=[],
    )
    assert (second["surge"], second["ebb"], second["net"]) == (4, 2, 2)
    assert second["surge_by_category"]["通知公告"] == 3
    assert second["surge_by_source"]["法学院"] == 2
    assert second["surge_by_category_source"]["通知公告||法学院"] == 1
    stored = read_json(tmp_path / "daily_stats.json")
    assert stored[now.date().isoformat()]["surge_by_category"] == second["surge_by_category"]


def test_daily_stats_without_event_details_keep_legacy_aggregate_and_maps_optional(tmp_path):
    out = tmp_path / "articles.json"
    now = now_local()
    first = _update_daily_stats(out, now, 4, 1)
    assert (first["surge"], first["ebb"], first["net"]) == (4, 1, 3)
    assert first["surge_by_category"] == {} and first["ebb_by_source"] == {}
    second = _update_daily_stats(out, now, 1, 0, added_articles=[_a("后来的一条", "16281", "教务部")], expired_articles=[])
    assert second["surge_by_category"] == {"通知公告": 1}
    assert second["surge"] == 5


def test_api_exposes_sanitized_scoped_tide_breakdowns(tmp_path, monkeypatch):
    path = tmp_path / "daily_stats.json"
    monkeypatch.setattr(web, "DAILY_STATS_PATH", str(path))
    now = now_local()
    atomic_write_json(path, {now.date().isoformat(): {
        "surge": 5, "ebb": 2,
        "surge_by_category": {"综合新闻": 3, "通知公告": 2, "坏值": -1, "非数": "x"},
        "ebb_by_category": {"综合新闻": 1, "通知公告": 1},
        "surge_by_source": {"法学院": 2}, "ebb_by_source": {"法学院": 1},
        "surge_by_category_source": {"综合新闻||法学院": 2}, "ebb_by_category_source": {},
    }})
    d = web.get_daily_stats(now)
    assert (d["surge"], d["ebb"], d["net"]) == (5, 2, 3)
    assert d["surge_by_category"] == {"综合新闻": 3, "通知公告": 2}
    assert d["surge_by_category_source"] == {"综合新闻||法学院": 2}
    assert d["ebb_by_source"] == {"法学院": 1}
    # 前端以这些字段随当前类别/单位切换；旧日期没有细分时返回空对象
    atomic_write_json(path, {"2020-01-01": {"surge": 1, "ebb": 0}})
    empty = web.get_daily_stats(now)
    assert empty["surge"] == 0 and empty["surge_by_category"] == {}


def test_committed_today_breakdowns_cover_all_recorded_expiries_and_current_additions():
    day = "2026-12-28"
    stats = json.loads((ROOT / "data/daily_stats.json").read_text(encoding="utf-8"))[day]
    articles = json.loads((ROOT / "data/articles.json").read_text(encoding="utf-8"))
    assert stats["ebb"] == 34
    for kind, total in (("surge", stats["surge"]), ("ebb", stats["ebb"])):
        for suffix in ("by_category", "by_source", "by_category_source"):
            bucket = stats[f"{kind}_{suffix}"]
            assert all(isinstance(k, str) and k and isinstance(v, int) and v > 0 for k, v in bucket.items())
            assert sum(bucket.values()) <= total
    assert sum(stats["ebb_by_category"].values()) == stats["ebb"]
    assert sum(stats["ebb_by_source"].values()) == stats["ebb"]
    assert sum(stats["ebb_by_category_source"].values()) == stats["ebb"]
    current_added = [a for a in articles if str(a.get("first_seen", "")).startswith(day)]
    assert sum(stats["surge_by_category"].values()) == len(current_added) == 63
    assert set(stats["surge_by_category"]) <= set(config.CATEGORIES)
    assert set(stats["ebb_by_category"]) <= set(config.CATEGORIES)
    assert stats["surge_by_category_source"]["综合新闻||财政税务学院"] == 2
