from datetime import datetime, timedelta

from timeutils import (
    TZ, filter_recent_articles, is_recent_article, now_local,
    parse_article_date, parse_first_seen,
)
from storage import atomic_write_json, atomic_write_text, read_json


def test_parse_article_date_variants():
    assert parse_article_date("2026-12-25").isoformat() == "2026-12-25"
    assert parse_article_date("2026/12/05").isoformat() == "2026-12-05"
    assert parse_article_date("近日") is None
    assert parse_article_date("") is None
    assert parse_article_date("2026-13-40") is None


def test_recent_window_is_beijing_last_seven_calendar_days():
    now = datetime(2026, 12, 25, 16, 0, tzinfo=TZ)
    keep = ["2026-12-19", "2026-12-25", "2026-12-26"]
    drop = ["2026-12-18", "2026-12-27", "", "bad", None]
    for d in keep:
        assert is_recent_article({"date": d}, now=now), d
    for d in drop:
        assert not is_recent_article({"date": d}, now=now), d


def test_jinri_uses_first_seen_and_expires():
    now = datetime(2026, 12, 25, 16, 0, tzinfo=TZ)
    assert is_recent_article({"date": "近日", "first_seen": "2026-12-19T00:00:01+08:00"}, now=now)
    assert not is_recent_article({"date": "近日", "first_seen": "2026-12-18T23:59:59+08:00"}, now=now)
    assert not is_recent_article({"date": "近日"}, now=now)
    assert is_recent_article({"date": "2026-12-25", "first_seen": "2026-12-18T10:00:00+08:00"}, now=now)


def test_first_seen_naive_is_treated_as_beijing():
    dt = parse_first_seen("2026-12-25T08:30:00")
    assert dt.tzinfo is not None and dt.utcoffset() == timedelta(hours=8)


def test_filter_recent_articles_mixed():
    now = datetime(2026, 12, 25, 16, 0, tzinfo=TZ)
    arts = [
        {"url": "a", "date": "2026-12-24"},
        {"url": "b", "date": "2026-12-01"},
        {"url": "c", "date": "近日", "first_seen": "2026-12-25T10:00:00+08:00"},
        {"url": "d", "date": "近日"},
    ]
    assert [a["url"] for a in filter_recent_articles(arts, now=now)] == ["a", "c"]


def test_atomic_write_json_and_text(tmp_path):
    target = tmp_path / "sub" / "data.json"
    atomic_write_json(target, {"中文": [1, 2, 3]})
    assert read_json(target) == {"中文": [1, 2, 3]}
    assert target.read_text(encoding="utf-8").endswith("\n")
    atomic_write_text(target, "新内容")
    assert target.read_text(encoding="utf-8") == "新内容"
    assert [p.name for p in target.parent.iterdir()] == ["data.json"]


def test_failed_serialization_keeps_original(tmp_path):
    target = tmp_path / "data.json"
    atomic_write_json(target, {"ok": True})
    try:
        atomic_write_json(target, {"bad": object()})
    except TypeError:
        pass
    else:
        raise AssertionError("expected TypeError")
    assert read_json(target) == {"ok": True}
    assert [p.name for p in tmp_path.iterdir()] == ["data.json"]


def test_now_local_has_beijing_offset():
    assert now_local().utcoffset() == timedelta(hours=8)
