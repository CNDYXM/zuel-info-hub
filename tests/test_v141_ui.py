"""v1.2.1：全部档位、无滚动条右栏、克制潮汐排版、悬浮快捷坞与案头三卷统一设计。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_time_labels_end_with_all_and_no_near7_visible_label():
    index = _read("templates/index.html")
    js = _read("static/js/index.js")
    for days, label in [(1, "今日"), (3, "近3日"), (5, "近5日"), (7, "全部")]:
        assert f'data-days="{days}"' in index and f'>{label}</button>' in index
        assert f"{days}: '{label}'" in js
    assert ">近7日</button>" not in index and "近七日今存" not in index and "'全部今存'" in js
    assert "当前全部收录" in js and "'内发布'" in js


def test_right_panel_has_no_scrollbar_and_compact_tide_not_boxes():
    css = _read("static/css/index.css")
    index = _read("templates/index.html")
    assert ".right-panel{top:var(--right-panel-top,170px);max-height:none!important;overflow:visible!important;scrollbar-width:none}" in css
    assert ".right-panel::-webkit-scrollbar{display:none;width:0;height:0}" in css
    # 旧的盒式指标与顶部大横幅都已从模板、脚本、样式中移除
    for dead in (".tide-flow-item", ".rb-seal", ".regulations-banner", ".rb-count"):
        assert dead not in css, dead
    for dead in ('class="tide-flow-item', 'class="regulations-banner', 'id="regTotal"'):
        assert dead not in index, dead
    assert "regulations-banner" not in _read("static/js/index.js")
    for token in (".tide-flow{display:flex;align-items:center", ".flow-stat{display:inline-flex", ".flow-sep{width:1px", ".mo-flow{display:flex;align-items:center;gap:8px"):
        assert token in css, token
    # 较矮视口用留白适配而非恢复滚动或裁掉数据
    assert "@media (min-width:901px) and (max-height:749px)" in css and "@media (min-width:901px) and (max-height:699px)" in css


def test_floating_dock_collapsed_orb_expands_three_two_plus_four_labels():
    index = _read("templates/index.html")
    js = _read("static/js/index.js")
    css = _read("static/css/index.css")
    assert 'class="float-group"' not in index and 'id="floatDock"' in index and 'id="floatToggle"' in index
    assert 'aria-expanded="false"' in index and 'aria-controls="floatMenu"' in index
    expected = [("新章", "更新日志", "章"), ("典藏", "规章制度", "典"), ("凡例", "声明须知", "凡")]
    buttons = re.findall(r'<a\b[^>]*class="float-btn[^"]*"[^>]*>.*?</a>', index, re.S)
    assert len(buttons) == 3
    for block, (main, sub, icon) in zip(buttons, expected):
        assert f'<span class="float-main">{main}</span><span class="float-sub">{sub}</span>' in block
        assert block.index('class="float-icon"') < block.index('class="float-copy"')
        assert block.count("<svg ") == 1
    assert index.count('class="float-icon"') == 3 and 'class="orb-count"' not in index
    assert all(len(label) == 2 for label, _, _ in expected) and all(len(sub) == 4 for _, sub, _ in expected)
    # 默认全部链接 tabindex=-1 且 CSS 隐藏；展开才可操作
    assert index.count('class="float-btn') == 3 and index.count('tabindex="-1"') == 3
    for token in ("function initFloatDock()", "setOpen(false)", "aria-expanded", "a.tabIndex = open ? 0 : -1", "e.key === 'Escape'", "!dock.contains(e.target)", "initFloatDock();"):
        assert token in js, token
    assert ".float-menu{" in css and "flex-direction:column-reverse" in css and "visibility:hidden" in css
    assert ".float-dock.open .float-btn{opacity:1;visibility:visible;transform:none;pointer-events:auto}" in css
    assert ".float-orb{" in css and "width:54px;height:54px;border-radius:50%" in css
    icon_wrap = css.split(".float-icon{", 1)[1].split("}", 1)[0]
    assert "width:20px;height:20px" in icon_wrap and "color:#e5bf78" in icon_wrap
    assert ".float-icon svg{" in css and "width:20px;height:20px" in css.split(".float-icon svg{", 1)[1].split("}", 1)[0]
    assert "[data-theme=\"dark\"] .float-icon{" in css and ".orb-count{" not in css
    assert "prefers-reduced-motion" not in css


def test_three_desk_pages_share_one_header_hero_footer_and_design_system():
    desk = _read("static/css/desk.css")
    header = _read("templates/_desk_header.html")
    footer = _read("templates/_desk_footer.html")
    hero = _read("templates/_desk_hero.html")
    assert "晓观潮" in header and "返回首页" in header and "toggleTheme()" in header and 'id="btnTheme"' in header
    assert "钟声渡晓南 · 七日一巡来" in footer and "非官方 · 个人开源 · 非营利" in footer
    for name in ("更新日志", "规章制度", "声明须知", "首页"):
        assert name in footer, name
    for token in ("desk-hero-copy", "desk-hero-stamp", "desk-stats", "desk-hero-rule", "desk-footer"):
        assert token in hero or token in footer or token in desk, token
    for name in ("changelog", "regulations", "disclaimer"):
        template = _read(f"templates/{name}.html")
        for token in ("_desk_header.html", "_desk_hero.html", "_desk_footer.html", 'class="desk-page desk-' + name + '"', "css/desk.css"):
            assert token in template, (name, token)
        assert "reg-local" not in template and "statement-hero" not in template
        assert "desk_" in template
    for token in (".desk-header{", ".desk-header-inner{", ".desk-hero{", ".desk-hero h1{", ".desk-hero-stamp{", ".desk-footer{", ".log-entry{", "--desk-ink:#142b3a", "--desk-paper:#faf6f0", "--desk-paper:#181b1e"):
        assert token in desk, token
    assert "prefers-reduced-motion" not in desk


def test_three_desk_pages_routes_render_shared_chrome_and_specific_content():
    import app as web
    client = web.app.test_client()
    common = ('class="desk-header"', 'class="desk-hero"', 'class="desk-footer"', 'css/desk.css')
    for uri, title, marker in [("/changelog", "更新日志", "changelog.js"), ("/regulations", "规章制度", "regulations.js"), ("/disclaimer", "声明与说明", "disclaimer.js")]:
        r = client.get(uri)
        assert r.status_code == 200
        html = r.get_data(as_text=True)
        for token in common:
            assert token in html, (uri, token)
        assert title in html and marker in html
    assert "v1.3.2" in client.get("/changelog").get_data(as_text=True)
