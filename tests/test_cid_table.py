from collections import Counter
from datetime import datetime

import config
from cid_table import CID_CATEGORY_MAP, CID_EXCLUDED_SET, CID_NAME_MAP, CID_SITE_MAP, CID_TABLE, REGULATION_CIDS
import spiders.zuel_spider as sp
from timeutils import TZ

EXCLUDED = config.EXCLUDED_CATEGORY
REGULATIONS = config.REGULATIONS_CATEGORY


def test_cid_table_covers_all_sites_and_uses_formal_channels_or_excluded():
    allowed = set(config.CATEGORIES)
    source_names = {s["name"] for s in config.SOURCES}
    assert source_names <= set(CID_TABLE)
    assert any(key.startswith("跨站引用专栏") for key in CID_TABLE)
    assert len(CID_CATEGORY_MAP) == sum(len(rows) for rows in CID_TABLE.values()) == 1048
    assert len(CID_CATEGORY_MAP) == len(CID_NAME_MAP) == len(CID_SITE_MAP)
    for cid, (name, category) in ((cid, pair) for rows in CID_TABLE.values() for cid, pair in rows.items()):
        assert cid.isdigit(), cid
        assert name and isinstance(name, str)
        assert category in allowed | {EXCLUDED, REGULATIONS}, (cid, category)
    assert set(CID_CATEGORY_MAP.values()) == allowed | {EXCLUDED, REGULATIONS}
    counts = Counter(CID_CATEGORY_MAP.values())
    assert counts["综合新闻"] >= 40 and counts["教学科研"] >= 50 and counts["讲座预告"] >= 15
    assert counts[EXCLUDED] == len(CID_EXCLUDED_SET) == 517
    assert counts[REGULATIONS] == len(REGULATION_CIDS) == 72
    # 70 个来源站点每个都有至少一个七日资讯正式频道，而不是只剩排除、制度典藏或兜底
    for name in source_names:
        assert any(cat in allowed for _, cat in CID_TABLE[name].values()), name
    # 规章制度是独立常驻典藏，不是七个七日资讯频道之一；其他旧频道名不再出现
    for old in ("教科动态", "党建工作", "就业招聘", "其他资讯"):
        assert old not in allowed
    assert REGULATIONS not in allowed and REGULATIONS not in config.CATEGORY_META
    assert config.REGULATION_META["title"] == REGULATIONS


def test_known_cid_assignments_from_actual_observation():
    expected = {
        "1668": "综合新闻", "1670": "教学科研", "1671": "师生远方", "17699": "综合新闻",
        "17083": "综合新闻", "17084": "通知公告", "17596": "讲座预告",
        "16263": "党建群团", "16280": "综合新闻", "16281": "通知公告", "16289": "教学科研", "16305": "讲座预告",
        "4801": "通知公告", "4802": "综合新闻", "4804": "讲座预告", "4817": "党建群团", "4850": "教学科研", "14046": "师生远方",
        "18800": "通知公告", "18744": "综合新闻", "18776": "讲座预告", "18785": "师生远方",
        "19065": "党建群团", "19077": "讲座预告", "19080": "教学科研", "19082": "综合新闻",
        "10640": "教学科研", "10641": "师生远方", "15285": "通知公告", "8664": "通知公告", "8667": "师生远方",
        "364": "通知公告", "467": "师生远方", "5267": "综合新闻", "5741": "党建群团", "5749": EXCLUDED,
        "4132": "就业实习", "5737": REGULATIONS, "17500": EXCLUDED, "4639": "通知公告",
    }
    for cid, category in expected.items():
        assert CID_CATEGORY_MAP[cid] == category, (cid, CID_NAME_MAP[cid], category)
    assert CID_NAME_MAP["19077"] == "讲座预告"
    assert CID_NAME_MAP["16289"] == "科研动态"
    assert CID_NAME_MAP["14046"] == "统数风华"
    # 栏目名称保留官网原文，只有分类列被重命名
    assert CID_NAME_MAP["1670"] == "教科动态"
    assert CID_NAME_MAP["5737"] == "规章制度"


def test_excluded_cids_include_all_policy_and_static_columns():
    # 5865 等已恢复为典藏，不再是排除项；真正的静态栏目仍全部排除
    expected_excluded = {"17079", "5749", "17500", "4120", "8633"}
    assert expected_excluded <= CID_EXCLUDED_SET
    assert REGULATION_CIDS <= set(CID_CATEGORY_MAP)
    assert REGULATION_CIDS.isdisjoint(CID_EXCLUDED_SET)
    # 就业实习仍保留为正式频道（当前没有近期文章时前端自动隐藏）
    for cid in ("15675", "1125", "4132", "4144", "2780", "2783", "8626", "3786"):
        assert CID_CATEGORY_MAP[cid] == "就业实习" and cid not in CID_EXCLUDED_SET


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
    assert sp.classify_by_cid(url) == "教学科研"
    assert sp.classify_by_cid("https://law.zuel.edu.cn/2026/1225/c99999a1/page.htm") is None
    assert sp.classify_by_cid("https://law.zuel.edu.cn/info/123.htm") is None
    # 原制度类 cID 归独立典藏：可识别为规章制度，但不是普通排除项，也不会进入七日资讯流
    policy = "https://jwc.zuel.edu.cn/2026/1225/c5737a1/page.htm"
    assert sp.classify_by_cid(policy) == REGULATIONS
    assert sp.is_regulation_url(policy) is True and sp.is_excluded_url(policy) is False
    # 已登记但标记不收录的静态栏目不是未知 cID：不返回分类，且被排除判断识别
    static_page = "https://law.zuel.edu.cn/2026/1225/c17500a1/page.htm"
    assert sp.classify_by_cid(static_page) is None and sp.is_excluded_url(static_page) is True
    assert sp.is_excluded_url(url) is False
    assert sp.is_excluded_url("https://law.zuel.edu.cn/2026/1225/c99999a1/page.htm") is False
    assert not hasattr(config, "CLASSIFY_RULES")
    assert not hasattr(config, "SITE_CAT_MAP")
    assert not hasattr(sp, "classify")


def test_category_metadata_is_single_source_with_seven_formal_channels():
    assert config.CATEGORIES == ("综合新闻", "通知公告", "教学科研", "讲座预告", "师生远方", "党建群团", "就业实习")
    assert tuple(config.CATEGORY_META) == config.CATEGORIES
    assert "师生远方" in config.CATEGORY_META
    assert config.CATEGORY_META["师生远方"]["hint"] == "学工团学与师生风采"
    assert config.FALLBACK_CATEGORY == "其他资讯" and config.FALLBACK_CATEGORY not in config.CATEGORIES
    assert config.EXCLUDED_CATEGORY == "不收录" and config.EXCLUDED_CATEGORY not in config.CATEGORIES
    assert "学子风采" not in config.CATEGORY_META
    assert not hasattr(config, "CATEGORY_NAMES")
    for cat, meta in config.CATEGORY_META.items():
        assert meta["icon"] and meta["tag_class"] and meta["tone"], cat


def test_bs_extract_links_uses_cid_only_and_skips_excluded_known_columns(monkeypatch):
    # 固定巡览日，链接样例不会随真实日期滑出“近7日”窗口。
    monkeypatch.setattr(sp, "now_local", lambda: datetime(2026, 12, 28, 12, 0, tzinfo=TZ))
    html = """
    <ul class="list">
      <li><span>2026-12-25</span><a href="https://law.zuel.edu.cn/2026/1225/c16281a451001/page.htm"
         title="关于举办招聘宣讲会与学术讲座的通知">招聘讲座通知</a></li>
      <li><span>2026-12-25</span><a href="https://law.zuel.edu.cn/2026/1225/c99999a451002/page.htm"
         title="关于开展党建工作培训的通知">未收录栏目</a></li>
      <li><span>2026-12-25</span><a href="https://jwc.zuel.edu.cn/2026/1225/c5737a451003/page.htm"
         title="关于发布全新规章制度文件的公告">规章制度文件</a></li>
      <li><span>2026-12-25</span><a href="https://law.zuel.edu.cn/2026/1225/c17500a451004/page.htm"
         title="书记院长信箱使用说明与联系方式">静态介绍</a></li>
    </ul>
    """
    from bs4 import BeautifulSoup

    links = sp.bs_extract_links(BeautifulSoup(html, "html.parser"), "https://law.zuel.edu.cn/", "法学院", "通知公告")
    by_url = {a["url"]: a for a in links}
    mapped = by_url["https://law.zuel.edu.cn/2026/1225/c16281a451001/page.htm"]
    unknown = by_url["https://law.zuel.edu.cn/2026/1225/c99999a451002/page.htm"]
    assert mapped["category"] == "通知公告"
    assert unknown["category"] == "其他资讯"
    assert len(by_url) == 2
    assert not any("c5737a" in u or "c17500a" in u for u in by_url)


def test_merge_recomputes_categories_and_drops_excluded_from_new_and_old_cache():
    now = datetime(2026, 12, 25, 16, 0, tzinfo=TZ)
    today = "2026-12-25"
    new_raw = {"title": "关于举办招聘讲座的通知", "url": "https://law.zuel.edu.cn/2026/1225/c16281a1/page.htm",
               "date": today, "source": "法学院", "category": "讲座预告"}
    new_excluded = {"title": "关于发布全新规章制度文件的公告", "url": "https://jwc.zuel.edu.cn/2026/1225/c5737a9/page.htm",
                    "date": today, "source": "教务部", "category": "规章制度"}
    old_mapped = {"title": "标题含讲座招聘的通知", "url": "https://law.zuel.edu.cn/2026/1224/c1668a2/page.htm",
                  "date": "2026-12-24", "source": "文澜新闻网", "category": "就业招聘"}
    old_unmapped = {"title": "关于举办学术讲座的通知", "url": "https://law.zuel.edu.cn/2026/1224/c99999a3/page.htm",
                    "date": "2026-12-24", "source": "法学院", "category": "讲座预告"}
    old_excluded = {"title": "关于发布全新规章制度文件的公告", "url": "https://jwc.zuel.edu.cn/2026/1224/c5737a4/page.htm",
                    "date": "2026-12-24", "source": "教务部", "category": "规章制度"}
    old_static = {"title": "书记院长信箱使用说明与联系方式", "url": "https://jwc.zuel.edu.cn/2026/1224/c17500a5/page.htm",
                  "date": "2026-12-24", "source": "教务部", "category": "其他资讯"}
    result = sp._merge_articles([{"name": "法学院", "articles": [new_raw, new_excluded]}], [old_mapped, old_unmapped, old_excluded, old_static], now)
    by_url = {a["url"]: a for a in result}
    assert by_url[new_raw["url"]]["category"] == "通知公告"
    assert by_url[old_mapped["url"]]["category"] == "综合新闻"
    assert by_url[old_unmapped["url"]]["category"] == "其他资讯"
    assert new_excluded["url"] not in by_url and old_excluded["url"] not in by_url and old_static["url"] not in by_url
    assert len(result) == 3
