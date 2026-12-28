"""v1.3.0：官网来源扩容、旧模板制度抓取、标题去重与可达性健康判据。"""
import json
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup

import config
import spiders.zuel_spider as sp
from cid_table import CID_CATEGORY_MAP, CID_TABLE, REGULATION_CIDS
from storage import read_json

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_seventy_sources_are_grouped_once_and_every_site_has_formal_channels():
    names = [s["name"] for s in config.SOURCES]
    assert len(names) == len(set(names)) == 70
    assert all(s["url"].startswith("https://") and s["name"] in CID_TABLE for s in config.SOURCES)
    grouped = [name for _, members in config.SOURCE_GROUPS for name in members]
    assert len(grouped) == len(set(grouped)) == 70 and set(grouped) == set(names)
    assert [(label, len(members)) for label, members in config.SOURCE_GROUPS] == [("校级部门", 35), ("教学学院", 23), ("直属单位", 12)]
    for name in names:
        assert any(cat in config.CATEGORIES for _, cat in CID_TABLE[name].values()), name
    assert "24 个官网" not in _read("static/js/index.js")


def test_regulation_columns_expand_to_seventy_unique_cids_across_thirty_five_units():
    columns = [(site, c["cid"], c["path"], c["label"]) for site, cols in config.REGULATION_COLUMNS.items() for c in cols]
    assert len(columns) == len({cid for _, cid, _, _ in columns}) == 70
    assert len(config.REGULATION_COLUMNS) == 35
    assert len(REGULATION_CIDS) == 72
    assert set(config.REGULATION_COLUMNS) <= {s["name"] for s in config.SOURCES}
    assert all(cid in CID_CATEGORY_MAP and CID_CATEGORY_MAP[cid] == "规章制度" for _, cid, _, _ in columns)
    # 新释放的旧模板源与学生资助中心原“不收录”的 354 已归入典藏
    assert CID_CATEGORY_MAP["354"] == "规章制度"
    assert {config.REGULATION_COLUMNS["财务部"][0]["cid"], config.REGULATION_COLUMNS["人事部"][0]["cid"]} == {"4504", "1278"}


def test_real_expanded_data_has_no_unknown_categories_or_duplicate_regulations():
    articles = json.loads(_read("data/articles.json"))
    archive = json.loads(_read("data/regulations.json"))
    assert len(articles) >= 180 and all(a.get("first_seen") for a in articles)
    assert set(a["category"] for a in articles) <= set(config.CATEGORIES)
    assert not [a for a in articles if a["category"] in ("其他资讯", "不收录", "规章制度")]
    assert len(archive) >= 455 and len({a["source"] for a in archive}) >= 30
    assert all(a["category"] == "规章制度" and len(a["title"]) <= 75 and ".pdf" not in a["title"].lower() for a in archive)
    canonical = ["".join(a["title"].split()) for a in archive]
    assert len(canonical) == len(set(canonical))
    # 新增财务、人事、审计、纪检监察政策与各学院制度均真实入藏
    sources = {a["source"] for a in archive}
    assert {"财务部", "人事部", "审计部", "纪委办公室、监察工作部、党委巡察办公室", "科学研究部、期刊管理中心", "信息管理部", "法学院", "经济学院", "外国语学院"} <= sources


def test_column_news_item_template_extracts_title_and_date_not_anchor_concatenation():
    html = """<div class="column-news-list">
      <a class="column-news-item item-1 clearfix" href="/2025/1029/c4504a408967/page.htm"><span class="column-news-title">中央高校基本科研业务费管理办法</span><span class="column-news-date">2026-06-14</span></a>
      <a class="column-news-item item-2 clearfix" href="/2025/1029/c4504a408982/page.htm"><span class="column-news-title">国务院办公厅关于改革完善中央财政科研经费管理的若干意见</span><span class="column-news-date">2025-09-23</span></a>
    </div>"""
    rows = sp.bs_extract_regulation_links(BeautifulSoup(html, "html.parser"), "https://cwc.zuel.edu.cn/4504/list.htm", "财务部", {"cid": "4504", "label": "国家规定"})
    assert [r["title"] for r in rows][0] == "中央高校基本科研业务费管理办法"
    assert [r["date"] for r in rows] == ["2026-06-14", "2025-09-23"]
    assert all(r["category"] == "规章制度" and r["column"] == "国家规定" for r in rows)


def test_list_item_allows_real_external_policy_links_and_follows_pagination():
    html = """<div class="col_news_list"><ul>
      <li class="list_item i1"><div class="fields pr_fields"><span class="Article_Title"><a href="https://www.12371.cn/special/zggcdzc/" title="中国共产党章程">中国共产党章程</a></span></div><div class="fields ex_fields"><span class="Article_PublishDate">2023-02-22</span></div></li>
      <li class="list_item i2"><div class="fields pr_fields"><span class="Article_Title"><a href="https://www.ccdi.gov.cn/fgk/law_display/71032" title="中国共产党廉洁自律准则">中国共产党廉洁自律准则</a></span></div><div class="fields ex_fields"><span class="Article_PublishDate">2023-02-22</span></div></li>
    </ul><ul><li class="page_nav"><a class="next" href="/5396/list2.htm">下一页&gt;&gt;</a></li></ul></div>"""
    soup = BeautifulSoup(html, "html.parser")
    rows = sp.bs_extract_regulation_links(soup, "https://jw.zuel.edu.cn/5396/list.htm", "纪委", {"cid": "5396", "label": "党纪党规"})
    assert [r["title"] for r in rows] == ["中国共产党章程", "中国共产党廉洁自律准则"]
    assert all(r["date"] == "2023-02-22" and r["category"] == "规章制度" for r in rows)
    assert sp._next_regulation_page(soup, "https://jw.zuel.edu.cn/5396/list.htm") == "https://jw.zuel.edu.cn/5396/list2.htm"


def test_legacy_audit_table_uses_innermost_row_date():
    html = """<table><tr><td><table>
      <tr><td>icon</td><td><a href="/2024/1111/c1919a377481/page.htm">中南财经政法大学建设工程管理审计办法</a></td><td>2024-11-11</td></tr>
      <tr><td>icon</td><td><a href="/2024/1111/c1919a377463/page.htm">中南财经政法大学建设工程竣工结算审计办法</a></td><td>2024-11-11</td></tr>
    </table><div class="footer">更新于 2021-03-30</div></td></tr></table>"""
    rows = sp.bs_extract_regulation_links(BeautifulSoup(html, "html.parser"), "https://sjc.zuel.edu.cn/1919/list.htm", "审计部", {"cid": "1919", "label": "校内规章制度"})
    assert len(rows) == 2 and {r["date"] for r in rows} == {"2024-11-11"}


def test_archive_merge_deduplicates_mirrored_titles_and_prefers_newer_list_date():
    old = [{"title": "某项管理办法", "url": "https://a.zuel.edu.cn/2024/0101/c1a1/page.htm", "date": "2024-01-01", "source": "教务部", "column": "旧栏"}]
    new = [{"title": "某项管理办法", "url": "https://a.zuel.edu.cn/2026/0901/c2a2/page.htm", "date": "2026-09-01", "source": "教务部", "column": "新栏"}]
    merged, added, _, _ = sp._merge_regulations([{"regulations": new}], old)
    assert len(merged) == 1 and merged[0]["url"].endswith("c2a2/page.htm") and merged[0]["date"] == "2026-09-01"
    assert added == 1
    # 同标题带不同数量空白也视为同一制度；历史旧 URL 已被新版本替代，不重复陈列
    new2 = [{"title": "某项  管理办法", "url": new[0]["url"], "date": "2026-09-01", "source": "教务部", "column": "新栏"}]
    merged2, added2, _, _ = sp._merge_regulations([{"regulations": new2}], old)
    assert len(merged2) == 1 and added2 == 1


def test_health_counts_reachable_empty_sites_as_healthy_not_as_failures(tmp_path):
    out = tmp_path / "articles.json"
    now = sp.now_local()
    results = []
    for i in range(24):
        arts = [{"title": f"新文章{i}", "url": f"https://law.zuel.edu.cn/2026/1228/c1a{i}/page.htm", "date": now.date().isoformat(), "source": "法学院", "category": "通知公告"}] if i < 5 else []
        results.append({"name": f"s{i}", "ok": True, "error": None, "articles": arts})
    report = sp._finalize_crawl([{"name": f"s{i}"} for i in range(24)], results, str(out), now, sp.time.monotonic())
    assert report["ok"] and report["wrote"] and report["sites_ok"] == 24 and report["sites_with_articles"] == 5
    assert read_json(out) and read_json(tmp_path / "crawl_meta.json")["sites_ok"] == 24
