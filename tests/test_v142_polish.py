"""v1.4.2：遮挡修复、严格两栏对齐、纯文字潮汐、无图标快捷坞、归印与无缝背景。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_right_panel_offset_tracks_sticky_toolbar_when_active_filters_appear():
    js = _read("static/js/index.js")
    css = _read("static/css/index.css")
    assert "function syncRightPanelOffset()" in js
    for token in ("toolbar.getBoundingClientRect().bottom", "window.innerHeight <= 710 ? 0.5 : 5.2", "Math.max(170", "setProperty('--right-panel-top'", "new ResizeObserver(syncRightPanelOffset).observe(toolbar)", "syncRightPanelOffset();"):
        assert token in js, token
    assert "top:var(--right-panel-top,170px);max-height:none!important;overflow:visible!important" in css
    assert ".right-panel::-webkit-scrollbar{display:none;width:0;height:0}" in css
    # 固定筛选条显隐后在下一帧对齐，不依赖用户滚动
    assert "wrap.style.display = show ? 'flex' : 'none';\n  requestAnimationFrame(syncRightPanelOffset);" in js


def test_search_and_time_filter_use_exact_grid_columns_matching_content_and_sidebar():
    css = _read("static/css/index.css")
    row = css.split("/* 搜索与时限：", 1)[1].split(".search-row .search-bar", 1)[0]
    assert "display:grid" in row and "grid-template-columns:minmax(0,1fr) 260px" in row and "column-gap:28px" in row
    assert "max-width:1280px" in row and "padding:0 32px" in row
    assert ".time-pill { position:relative; flex:1 1 0;" in css
    assert "@media (max-width:640px){\n  .search-row{display:flex;" in css


def test_tide_is_pure_text_without_icons_arrows_or_small_captions():
    index = _read("templates/index.html")
    css = _read("static/css/index.css")
    tide = index.split('id="tideFlow"', 1)[1].split("</div>\n      <div class=\"dist-divider\"", 1)[0]
    assert tide.count("flow-name") == 2 and tide.count("flow-sep") == 2
    for name in ("涨潮", "退潮", "净变化"):
        assert name in tide, name
    for unwanted in ("↗", "↘", "今日新进", "满七日退场", ">今日潮汐<", "<small", "flow-arrow"):
        assert unwanted not in tide, unwanted
    mobile = index.split('id="moFlow"', 1)[1].split("</div>", 1)[0]
    assert "涨潮" in mobile and "退潮" in mobile and "净变化" in mobile
    for unwanted in ("↗", "↘", "<i", "<small"):
        assert unwanted not in mobile, unwanted
    for dead in (".flow-arrow", ".flow-pair", ".flow-line", ".flow-stat small", ".mo-flow-item i"):
        assert dead not in css, dead
    # 圆印与展开项都不再含图标或数字徽标
    assert 'class="orb-count"' not in index and 'class="float-icon"' not in index and ">3</span>" not in index
    orb = index.split('id="floatToggle"', 1)[1].split("</button>", 1)[0]
    assert ">潮</span>" in orb and "aria-hidden=\"true\"" in orb
    assert "grid-template-columns:repeat(2" not in index


def test_three_desk_pages_have_single_home_orb_and_seamless_body_background():
    footer = _read("templates/_desk_footer.html")
    desk = _read("static/css/desk.css")
    assert footer.count('class="desk-orb"') == 1 and 'href="{{ home_url }}"' in footer
    orb = footer.split('class="desk-orb"', 1)[1].split("</a>", 1)[0]
    assert ">归</span>" in orb and "orb-count" not in orb and "float-icon" not in orb
    assert "aria-label=\"归，返回首页\"" in footer
    for token in (".desk-orb{position:fixed;right:24px;bottom:24px", ".desk-orb-seal{", ".desk-orb-ring{", "[data-theme=\"dark\"] .desk-orb{"):
        assert token in desk, token
    body = desk.split("body.desk-page{", 1)[1].split("}", 1)[0]
    assert "background-image:radial-gradient" in body and "background-attachment:fixed" in body
    assert "[data-theme=\"dark\"] body.desk-page{background-color" in desk
    assert ".desk-hero::before{" not in desk
    for name in ("changelog", "regulations", "disclaimer"):
        template = _read(f"templates/{name}.html")
        assert "_desk_footer.html" in template


def test_regulation_filter_controls_use_clean_readable_sans_typography():
    css = _read("static/css/regulations.css")
    chip = css.split(".reg-source-chip{", 1)[1].split("}", 1)[0]
    assert "font-family:var(--sans)" in chip and "font-size:13px" in chip and "font-weight:500" in chip
    label = css.split(".reg-source-filter::before{", 1)[1].split("}", 1)[0]
    assert "font-family:var(--sans)" in label and "font-weight:500" in label
    placeholder = css.split(".reg-search input::placeholder{", 1)[1].split("}", 1)[0]
    assert "font-family:var(--sans)" in placeholder and "font-style:normal" in placeholder
    # 小号控件用现代无衬线，卷首/卡片标题仍保留典雅宋体层次
    assert "font-family:var(--serif);font-size:16.5px;font-weight:600" in css
    assert "font-family:var(--desk-serif);font-size:82px" in _read("static/css/desk.css")
