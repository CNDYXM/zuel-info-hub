"""v1.3.1：规章制度馆供稿单位折叠选择器，以及案头三卷归印的对比度修复。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _rule(css, selector):
    marker = selector + "{"
    assert marker in css, marker
    return css.split(marker, 1)[1].split("}", 1)[0]


def _background(rule):
    match = re.search(r"background:([^;]+)", rule)
    assert match, rule
    return match.group(1)


def _luminance(hex_color):
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(foreground, background):
    lighter = max(_luminance(foreground), _luminance(background))
    darker = min(_luminance(foreground), _luminance(background))
    return (lighter + 0.05) / (darker + 0.05)


def test_source_filter_template_is_single_collapsed_combobox():
    html = _read("templates/regulations.html")
    for token in (
        '<label class="reg-source-label" id="regSourceLabel" for="regSourceTrigger">供稿单位</label>',
        'id="regSourceTrigger" role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-controls="regSourceListbox"',
        'id="regSourceTriggerValue">正在整理馆藏…</span>',
        'id="regSourceTriggerCount" aria-hidden="true"',
        'id="regSourceClear" hidden>不限单位</button>',
        'class="reg-source-panel" id="regSourcePanel" hidden',
        'class="reg-source-list" id="regSourceListbox" role="listbox" aria-labelledby="regSourceLabel"',
    ):
        assert token in html, token
    assert "reg-source-chip" not in html and 'role="group"' not in html
    assert html.count('id="regSourceTrigger"') == 1
    for stat_id in ("regStatTotal", "regStatSources", "regStatYears"):
        assert stat_id in html, stat_id
    assert len(html.splitlines()) < 100


def test_source_filter_js_is_sorted_keyboard_accessible_and_dom_safe():
    js = _read("static/js/regulations.js")
    assert "innerHTML" not in js
    for token in (
        "document.createElement('button')",
        "item.setAttribute('role', 'option')",
        "item.setAttribute('aria-selected', opt.value === regSource ? 'true' : 'false')",
        "name.textContent = opt.label;",
        "count.textContent = String(opt.count);",
        "els.trigger.setAttribute('aria-label', '供稿单位：' + current.label + '，' + current.count + ' 篇');",
        "els.trigger.setAttribute('aria-expanded', 'true');",
        "els.trigger.setAttribute('aria-expanded', 'false');",
        "trigger.setAttribute('aria-activedescendant', options[i].id);",
        "els.trigger.removeAttribute('aria-activedescendant');",
        "if(e.key === 'Escape')",
        "if(e.key === 'Tab')",
        "if(e.key === 'ArrowDown')",
        "else if(e.key === 'ArrowUp')",
        "else if(e.key === 'Home')",
        "else if(e.key === 'End')",
        "else if(e.key === 'Enter' || e.key === ' ')",
        "els.box.contains(e.target)",
        "function positionRegSourcePanel()",
        "els.panel.classList.toggle('opens-up', openUp)",
    ):
        assert token in js, token
    assert "if(counts[a] !== counts[b]) return counts[b] - counts[a];" in js
    assert "return a.localeCompare(b, 'zh-Hans-CN') || (a < b ? -1 : a > b ? 1 : 0);" in js
    assert "regSourceOptions = [{value:'', label:'全部单位', count:regItems.length}];" in js
    assert "els.clear.hidden = !regSource;" in js
    assert "els.clear.addEventListener('click', function(){ if(regSource) selectRegSource(''); });" in js
    assert "setupRegSourceFilter();" in js
    render = js.split("function renderRegList(){", 1)[1].split("function renderRegStats(){", 1)[0]
    assert "if(regSource && a.source !== regSource) return false;" in render
    assert "const q = regQuery.trim().toLowerCase();" in render
    assert "return q.split(/\\s+/).every(function(word){ return hay.indexOf(word) !== -1; });" in render
    assert "info.append('当前陈列 ', strong, ' 篇', regSource ? ' · 来自 ' + regSource : '', q ? ' · 检索“' + regQuery.trim() + '”' : '');" in render


def test_source_filter_css_is_compact_scrollable_responsive_and_serif():
    css = _read("static/css/regulations.css")
    assert ".reg-source-chip" not in css and ".reg-source-filter::before" not in css
    panel = _rule(css, ".reg-source-panel")
    for token in ("position:absolute", "z-index:60", "width:min(420px,100%)", "background:var(--card)"):
        assert token in panel, token
    opens_up = _rule(css, ".reg-source-panel.opens-up")
    assert "top:auto" in opens_up and "bottom:calc(100% + 8px)" in opens_up
    listbox = _rule(css, ".reg-source-list")
    assert "max-height:min(356px,52vh)" in listbox and "overflow-y:auto" in listbox
    assert ".reg-source-filter .reg-source-clear[hidden],.reg-source-panel[hidden]{display:none}" in css
    trigger = _rule(css, ".reg-source-filter .reg-source-trigger")
    for token in ("flex:0 1 390px", "max-width:100%", "min-width:0", "font-family:var(--serif)"):
        assert token in trigger, token
    selected = _rule(css, '.reg-source-filter .reg-source-option[aria-selected="true"]')
    assert "background:#f4e8cf" in selected and "color:#142b3a" in selected
    dark_selected = _rule(css, '[data-theme="dark"] .reg-source-filter .reg-source-option[aria-selected="true"]')
    assert "background:#e2c98f" in dark_selected and "color:#15242c" in dark_selected
    filter_block = css.split("/* 供稿单位：", 1)[1].split(".reg-result-line{", 1)[0]
    families = re.findall(r"font-family:([^;}]+)", filter_block)
    assert len(families) >= 8
    assert set(families) <= {"var(--serif)", "inherit"}
    assert "var(--sans)" not in filter_block
    mobile = css.split("@media(max-width:640px){", 1)[1]
    assert ".reg-source-filter .reg-source-option{min-height:44px;padding:8px 8px 8px 10px;gap:8px;font-size:13px;letter-spacing:0}" in mobile
    assert ".reg-source-filter .reg-source-trigger{min-height:44px;padding:7px 10px 7px 12px;gap:7px;font-size:13.5px}" in mobile


def test_desk_orb_colors_are_theme_paired_high_specificity_and_high_contrast():
    desk = _read("static/css/desk.css")
    light = _rule(desk, "body.desk-page a.desk-orb")
    dark = _rule(desk, '[data-theme="dark"] body.desk-page a.desk-orb')
    assert "color:#ffe3a3" in light
    assert "background:radial-gradient(circle at 36% 28%,#254c61 0%,#163646 48%,#0d2331 100%)" in light
    assert "color:#0f1a20" in dark
    assert "background:radial-gradient(circle at 36% 28%,#f6dc9d 0%,#dfb974 52%,#c7a05c 100%)" in dark
    assert "color:inherit" in _rule(desk, ".desk-orb-seal")
    transition = _rule(desk, "body.desk-page a.desk-orb").split("transition:", 1)[1]
    assert "transform" in transition and "box-shadow" in transition
    assert "background" not in transition and "color" not in transition
    assert "color:#fff1c2" in _rule(desk, "body.desk-page a.desk-orb:hover")
    assert "color:#ffe3a3" in _rule(desk, "body.desk-page a.desk-orb:active")
    assert "color:#ffe3a3" in _rule(desk, "body.desk-page a.desk-orb:focus-visible")
    assert "color:#0f1a20" in _rule(desk, '[data-theme="dark"] body.desk-page a.desk-orb:hover')
    assert "color:#0f1a20" in _rule(
        desk,
        '[data-theme="dark"] body.desk-page a.desk-orb:active,[data-theme="dark"] body.desk-page a.desk-orb:focus-visible',
    )
    light_stops = re.findall(r"#[0-9a-fA-F]{6}", _background(light))
    dark_stops = re.findall(r"#[0-9a-fA-F]{6}", _background(dark))
    assert light_stops == ["#254c61", "#163646", "#0d2331"]
    assert dark_stops == ["#f6dc9d", "#dfb974", "#c7a05c"]
    for color in ("#ffe3a3", "#fff1c2"):
        assert all(_contrast(color, bg) >= 7 for bg in light_stops), color
    assert all(_contrast("#0f1a20", bg) >= 7 for bg in dark_stops)
