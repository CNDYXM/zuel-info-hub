"""统一使用北京时间解析与判定文章时效。"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")


def now_local():
    return datetime.now(TZ)


def parse_article_date(value):
    """把 YYYY-MM-DD / YYYY/MM/DD 解析为日期；'近日' 或非法值返回 None。"""
    if not value or value == "近日":
        return None
    text = str(value).strip().replace("/", "-")
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_first_seen(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def recent_min_day(now=None, days=7):
    now = now or now_local()
    return now.date() - timedelta(days=days - 1)


def is_recent_article(article, now=None, days=7):
    """按文章日期判断是否仍在近 N 个自然日内；'近日' 以 first_seen 为准。"""
    now = now or now_local()
    min_day = recent_min_day(now, days)
    d = parse_article_date(article.get("date"))
    if d is not None:
        return min_day <= d <= now.date() + timedelta(days=1)
    if article.get("date") == "近日":
        first_seen = parse_first_seen(article.get("first_seen"))
        if first_seen is None:
            return False
        return min_day <= first_seen.date() <= now.date() + timedelta(days=1)
    return False


def filter_recent_articles(articles, now=None, days=7):
    now = now or now_local()
    return [a for a in articles if is_recent_article(a, now, days)]
