"""全站悬浮提示：宣纸金边宋体、短句释义、禁止原生 title 黑框。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_shared_tooltip_assets_are_loaded_on_home_and_all_desk_pages():
    for rel in ("templates/index.html", "templates/regulations.html", "templates/changelog.html", "templates/disclaimer.html"):
        html = _read(rel)
        assert 'css/tooltip.css' in html and 'js/tooltip.js' in html, rel
        # 统一样式位于页面样式之后，确保覆盖页面基础样式
        assert html.index('css/tooltip.css') > html.index('css/desk.css') if 'css/desk.css' in html else True
        assert html.index('css/tooltip.css') > html.index('css/index.css') if 'css/desk.css' not in html else True
    script = _read("static/js/tooltip.js")
    for token in ("[data-tooltip]", "getBoundingClientRect", "Math.min(left, viewportW - EDGE - width)", "rect.bottom + GAP", "classList.add('show')", "mouseover", "mouseout", "Escape"):
        assert token in script, token
    assert "innerHTML" not in script


def test_custom_tooltip_uses_paper_gold_border_and_serif_in_both_themes():
    css = _read("static/css/tooltip.css")
    for token in (
        ".zuel-tooltip{", "--tip-paper:#fffdf8;", "--tip-ink:#1f2c33;", "--tip-border:#9d783d;",
        "border:1px solid var(--tip-border)", "border-radius:8px", "'Noto Serif SC'", "font-size:13px",
        "[data-theme=\"dark\"] .zuel-tooltip{", "--tip-paper:#25221e;", "--tip-ink:#f5e8cc;", "--tip-border:#c7a15b;",
        "max-width:min(420px,calc(100vw - 24px))", "pointer-events:none;",
    ):
        assert token in css, token
    # 旧首页私有 tooltip 规则已收归全站共享样式，避免两套外观
    index_css = _read("static/css/index.css")
    assert ".zuel-tooltip" not in index_css
    assert "自定义悬浮框" not in _read("static/js/index.js")


def test_static_hover_hints_are_short_and_no_native_title_black_boxes_remain():
    expected = {"朝夕切换", "更多分类", "近7日信息量", "今日潮汐", "今日新收录", "满七日到期", "涨潮减退潮", "返回首页", "展开入口"}
    found = []
    for rel in ("templates/index.html", "templates/_desk_header.html", "templates/_desk_footer.html"):
        html = _read(rel)
        assert not re.search(r'\btitle="', html), rel
        values = re.findall(r'data-tooltip="([^"]+)"', html)
        found.extend(values)
        assert all(len(v) <= 8 for v in values), values
    assert set(expected) <= set(found)
    # 旧的冗长解释不再作为悬停文案
    home = _read("templates/index.html")
    for verbose in ("巡潮代表7日内信息量", "今日巡览新收录的资讯", "今日因超过 7 日窗口而自然清除的资讯", "清除全部分类、单位与时间筛选，恢复全部资讯"):
        assert verbose not in home, verbose
    # 动态脚本不再写浏览器原生 title（文章完整标题改用自定义 data-tooltip）
    for rel in ("static/js/index.js", "static/js/regulations.js", "static/js/changelog.js", "static/js/disclaimer.js"):
        js = _read(rel)
        assert not re.search(r'\.title\s*=\s*(?!=)', js), rel
        assert re.search(r"\.title\s*=\s*theme", js) is None, rel
    js = _read("static/js/index.js")
    for token in (
        "btn.setAttribute('data-tooltip', '朝夕切换')", "btn.dataset.tooltip = name;", "last.dataset.tooltip = '上次巡览 '",
        "chip.dataset.tooltip = hint;", "btn.dataset.tooltip = days === 7 ? '当前全部收录'", "row.dataset.tooltip = '按「'",
        "link.dataset.tooltip = fullTitle;", "title.dataset.tooltip = fullTitle;", "toggle.dataset.tooltip = open ? '收拢入口' : '展开入口'",
        "el.dataset.tooltip = source === 'official-api' ? '天文台已校准' : '天文台官方年表';",
    ):
        assert token in js, token
    regs = _read("static/js/regulations.js")
    assert "card.dataset.tooltip = '查看原文';" in regs and "els.trigger.dataset.tooltip = current.label;" in regs
    assert "学工团学与师生风采" in _read("config.py")
