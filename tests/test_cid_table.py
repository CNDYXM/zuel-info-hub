from collections import Counter
from datetime import datetime

import config
from cid_table import CID_CATEGORY_MAP, CID_NAME_MAP, CID_SITE_MAP, CID_TABLE
import spiders.zuel_spider as sp
from timeutils import TZ


def test_cid_table_covers_all_sites_and_uses_only_existing_categories():
    allowed = set(config.CATEGORIES)
    source_names = {s["name"] for s in config.SOURCES}
    assert source_names <= set(CID_TABLE)
    assert any(key.startswith("跨站引用专栏") for key in CID_TABLE)
    assert len(CID_CATEGORY_MAP) == sum(len(rows) for rows in CID_TABLE.values())
    assert len(CID_CATEGORY_MAP) >= 840
    assert len(CID_CATEGORY_MAP) == len(CID_NAME_MAP) == len(CID_SITE_MAP)
    for cid, (name, category) in ((cid, pair) for rows in CID_TABLE.values() for cid, pair in rows.items()):
        assert cid.isdigit(), cid
        assert name and isinstance(name, str)
        assert category in allowed, (cid, category)
    assert set(CID_CATEGORY_MAP.values()) == allowed
    counts = Counter(CID_CATEGORY_MAP.values())
    assert counts["综合新闻"] >= 40 and counts["其他资讯"] > 400
    # 24 个来源站点每个都有至少一个具体内容分类，而不是只剩兜底
    for name in source_names:
        assert any(cat != "其他资讯" for _, cat in CID_TABLE[name].values()), name


def test_known_cid_assignments_from_actual_observation():
    expected = {
        "1668": "综合新闻", "1670": "教科动态", "1671": "师生远方", "17699": "综合新闻",
        "17083": "综合新闻", "17084": "通知公告", "17596": "讲座预告",
        "16263": "党建工作", "16280": "综合新闻", "16281": "通知公告", "16289": "教科动态", "16305": "讲座预告",
        "4801": "通知公告", "4802": "综合新闻", "4804": "讲座预告", "4817": "党建工作", "4850": "教科动态", "14046": "师生远方",
        "18800": "通知公告", "18744": "综合新闻", "18776": "讲座预告", "18785": "师生远方",
        "19065": "党建工作", "19077": "讲座预告", "19080": "教科动态", "19082": "综合新闻",
        "10640": "教科动态", "10641": "师生远方", "15285": "通知公告", "8664": "通知公告", "8667": "师生远方",
        "364": "通知公告", "467": "师生远方", "5267": "综合新闻", "5741": "党建工作", "5749": "其他资讯",
        "4132": "就业招聘", "5737": "规章制度", "17500": "其他资讯", "4639": "通知公告",
    }
    for cid, category in expected.items():
        assert CID_CATEGORY_MAP[cid] == category, (cid, CID_NAME_MAP[cid], category)
    assert CID_NAME_MAP["19077"] == "讲座预告"
    assert CID_NAME_MAP["16289"] == "科研动态"
    assert CID_NAME_MAP["14046"] == "统数风华"


def test_extract_cid_formats():
    assert sp.extract_cid("https://law.zuel.edu.cn/2026/1225/c16263a450123/page.htm") == "16263"
    assert sp.extract_cid("https://x.zuel.edu.cn/2026/1225/C19080A451285/page.htm") == "19080"
    assert sp.extract_cid("https://xszz.zuel.edu.cn/364/list.htm") is None
    assert sp.extract_cid("https://law.zuel.edu.cn/info/1234.htm") is None
    assert sp.extract_cid("") is None and sp.extract_cid(None) is None


def test_classification_depends_only_on_cid_not_title_or_source():
    url = "https://q.example.zuel.edu.cn/2026/1225/c19080a123456/page.htm"
    # 标题里全是其他分类的高权重关键词，来源站点也故意写错，仍只由 cID=19080 决定
    title = "关于举办招聘宣讲会、考试培训讲座及党建表彰的通知"
    assert sp.classify_by_cid(url) == "教科动态"
    assert sp.classify_by_cid("https://law.zuel.edu.cn/2026/1225/c99999a1/page.htm") is None
    assert sp.classify_by_cid("https://law.zuel.edu.cn/info/123.htm") is None
    assert not hasattr(config, "CLASSIFY_RULES")
    assert not hasattr(config, "SITE_CAT_MAP")
    assert not hasattr(sp, "classify")


def test_category_metadata_is_single_source_and_named_shisheng_yuanfang():
    assert config.CATEGORIES == ("综合新闻", "通知公告", "教科动态", "讲座预告", "师生远方", "党建工作", "规章制度", "就业招聘", "其他资讯")
    assert tuple(config.CATEGORY_META) == config.CATEGORIES
    assert "师生远方" in config.CATEGORY_META
    assert "学子风采" not in config.CATEGORY_META
    assert not hasattr(config, "CATEGORY_NAMES")
    for cat, meta in config.CATEGORY_META.items():
        assert meta["icon"] and meta["tag_class"] and meta["tone"], cat


def test_bs_extract_links_uses_cid_only():
    html = """
    <ul class="list">
      <li><span>2026-12-25</span><a href="https://law.zuel.edu.cn/2026/1225/c16281a451001/page.htm"
         title="关于举办招聘宣讲会与学术讲座的通知">招聘讲座通知</a></li>
      <li><span>2026-12-25</span><a href="https://law.zuel.edu.cn/2026/1225/c99999a451002/page.htm"
         title="关于开展党建工作培训的通知">未收录栏目</a></li>
    </ul>
    """
    from bs4 import BeautifulSoup

    links = sp.bs_extract_links(BeautifulSoup(html, "html.parser"), "https://law.zuel.edu.cn/", "法学院", "通知公告")
    by_url = {a["url"]: a for a in links}
    mapped = by_url["https://law.zuel.edu.cn/2026/1225/c16281a451001/page.htm"]
    unknown = by_url["https://law.zuel.edu.cn/2026/1225/c99999a451002/page.htm"]
    assert mapped["category"] == "通知公告"
    assert unknown["category"] == "其他资讯"


def test_merge_recomputes_old_keyword_categories_by_cid():
    now = datetime(2026, 12, 25, 16, 0, tzinfo=TZ)
    today = "2026-12-25"
    new_raw = {"title": "关于举办招聘讲座的通知", "url": "https://law.zuel.edu.cn/2026/1225/c16281a1/page.htm",
               "date": today, "source": "法学院", "category": "讲座预告"}
    old_mapped = {"title": "标题含讲座招聘的通知", "url": "https://law.zuel.edu.cn/2026/1224/c1668a2/page.htm",
                  "date": "2026-12-24", "source": "文澜新闻网", "category": "就业招聘"}
    old_unmapped = {"title": "关于举办学术讲座的通知", "url": "https://law.zuel.edu.cn/2026/1224/c99999a3/page.htm",
                    "date": "2026-12-24", "source": "法学院", "category": "讲座预告"}
    result = sp._merge_articles([{"name": "法学院", "articles": [new_raw]}], [old_mapped, old_unmapped], now)
    by_url = {a["url"]: a for a in result}
    assert by_url[new_raw["url"]]["category"] == "通知公告"
    assert by_url[old_mapped["url"]]["category"] == "综合新闻"
    assert by_url[old_unmapped["url"]]["category"] == "其他资讯"
