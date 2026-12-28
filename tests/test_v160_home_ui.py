"""v1.3.0 首页 UI 精修：页脚收敛、分维潮汐、筛选条清晰化与双端布局回归。

现有 tests/test_v140_features.py、test_frontend_static.py 锁定了旧潮汐配色与旧页脚/旧筛选胶囊，
本文件只新增 v1.3.0 口径的断言，不改动旧测试。
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


# ── 颜色对比（WCAG 2.x 相对亮度） ──
def _lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _luminance(rgb):
    return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])


def _contrast(fg, bg):
    hi, lo = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _parse_color(value, variables):
    value = value.strip()
    for _ in range(3):
        m = re.fullmatch(r"var\((--[a-z0-9-]+)\)", value)
        if not m:
            break
        value = variables[m.group(1)].strip()
    if value.startswith("#"):
        h = value[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    m = re.fullmatch(r"rgba?\(([^)]+)\)", value)
    assert m, value
    parts = [p.strip() for p in m.group(1).split(",")]
    r, g, b = (int(round(float(x))) for x in parts[:3])
    return (r, g, b, float(parts[3]) if len(parts) > 3 else 1.0)


def _over(fg, bg):
    a = fg[3]
    return (fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a), 1.0)


def _token_block(css, selector):
    props = {}
    for m in re.finditer(re.escape(selector) + r"\s*\{([^}]*)\}", css):
        for decl in m.group(1).split(";"):
            if ":" in decl:
                k, v = decl.split(":", 1)
                props[k.strip()] = v.strip()
    return props


def _rule(css, selector):
    marker = selector + " {"
    assert marker in css, selector
    body = css.split(marker, 1)[1].split("}", 1)[0]
    props = {}
    for decl in body.split(";"):
        if ":" in decl:
            k, v = decl.split(":", 1)
            props[k.strip()] = v.strip()
    return props


# ══════════════════ A. 页脚 ══════════════════
def test_home_footer_only_keeps_motto_version_and_official_link():
    index = _read("templates/index.html")
    footer = index.split("<!-- 页脚 -->", 1)[1].split("<!-- 悬浮快捷坞", 1)[0]
    assert 'class="footer"' in footer and 'class="footer-inner"' in footer
    for gone in ("规章制度馆", "声明与说明", "footer-regulations", "footer-statement", "&nbsp;|&nbsp;"):
        assert gone not in footer, gone
    assert footer.count("<a ") == 1
    assert "钟声渡晓南 · 七日一巡来" in footer and "v{{ version }} · {{ author }}" in footer
    assert 'href="https://www.zuel.edu.cn"' in footer and "中南大官网" in footer
    assert 'target="_blank" rel="noopener noreferrer"' in footer
    assert footer.count('class="footer-divider" aria-hidden="true">|</span>') == 2
    # 首页悬浮快捷坞仍保留三卷入口（子页面页脚另由 _desk_footer 维护，不动）
    dock = index.split('id="floatDock"', 1)[1].split("</body>", 1)[0]
    assert dock.count('class="float-btn') == 3
    for token in ('href="{{ changelog_url }}"', 'href="{{ regulations_url }}"', 'href="{{ disclaimer_url }}"',
                  '<span class="float-main">新章</span><span class="float-sub">更新日志</span>',
                  '<span class="float-main">典藏</span><span class="float-sub">规章制度</span>',
                  '<span class="float-main">凡例</span><span class="float-sub">声明须知</span>'):
        assert token in dock, token
    assert dock.count('class="float-icon" aria-hidden="true"') == 3


def test_footer_css_is_centered_compact_and_keeps_existing_link_tokens():
    css = _read("static/css/index.css")
    footer = _rule(css, ".footer")
    assert footer["text-align"] == "center"
    inner = _rule(css, ".footer-inner")
    assert inner["display"] == "flex" and inner["flex-wrap"] == "wrap" and inner["justify-content"] == "center"
    assert ".footer-regulations" not in css and ".footer-statement" not in css
    # 旧测试 test_disclaimer 依赖的链接与分隔样式仍在
    assert "--footer-link: #7d5a20;" in css and "--footer-link-hover: #6f501b;" in css
    assert "--footer-link: #d4b96a;" in css and "--footer-link-hover: #ecd28f;" in css
    assert ".footer-divider {" in css
    mobile = css.split("@media (max-width: 640px) {", 1)[1].split("}", 1)[0]
    assert ".footer {" in mobile and "padding" in mobile


# ══════════════════ B. 今日潮汐分维口径与配色 ══════════════════
def test_daily_flow_wiring_uses_category_source_maps_and_ignores_time_window():
    template = _read("templates/index.html")
    js = _read("static/js/index.js")
    for key in ("surge_by_category", "ebb_by_category", "surge_by_source", "ebb_by_source",
                "surge_by_category_source", "ebb_by_category_source"):
        assert js.count(key) >= 2, key
    assert "Object.create(null)" in js
    assert "Number.isSafeInteger(value) && value >= 0" in js
    assert "Object.prototype.hasOwnProperty.call(map, key)" in js
    assert "dailyMeta = normalizeDailyMeta(d && typeof d === 'object' ? d.daily : null);" in js
    fn = js.split("function getScopedDailyFlow(){", 1)[1].split("\nfunction renderDailyFlow", 1)[0]
    assert "'||'" in fn
    # 分支顺序：交叉 → 仅分类 → 仅单位 → 聚合（缺项由 dailyMapValue 返回 0）
    positions = [fn.index("surge_by_category_source"), fn.index("surge_by_category,"), fn.index("surge_by_source"), fn.index("toNonNegativeInt(dailyMeta.surge)")]
    assert positions == sorted(positions), positions
    assert "currentCategory" in fn and "currentSource" in fn
    assert "currentTimeRange" not in fn
    render = js.split("function renderDailyFlow(){", 1)[1].split("\nfunction renderStats", 1)[0]
    assert "currentTimeRange" not in render and "getScopedDailyFlow()" in render
    assert "set('distSurge'" in render and "set('moSurge'" in render and "'distNet', 'moNet'" in render
    assert "'tideFlow', 'moFlow'" in render and "setAttribute('aria-label', scopeLabel)" in render and "el.title" not in render
    stats = js.split("function renderStats(){", 1)[1]
    assert "renderDailyFlow();" in stats
    for token in ('id="tideFlow"', 'id="moFlow"'):
        assert token in template and 'role="group"' in template
    tide = template.split('id="tideFlow"', 1)[1].split("</div>", 1)[0]
    assert "aria-label=" in tide and "title=" not in tide and 'data-tooltip="今日新收录"' in tide and 'data-tooltip="满七日到期"' in tide
    mobile = template.split('id="moFlow"', 1)[1].split("</div>", 1)[0]
    assert "涨潮" in mobile and "退潮" in mobile and "净变化" in mobile


def test_flow_colors_are_muted_teal_terracotta_and_meet_wcag_contrast():
    css = _read("static/css/index.css")
    for old in ("#1f7568", "#a44c3d", "#74c9b6", "#e89b87"):
        assert old not in css, old
    light = _token_block(css, ":root")
    dark = _token_block(css, '[data-theme="dark"]')
    assert light["--flow-surge"] == "#446b62" and light["--flow-ebb"] == "#96594c"
    assert dark["--flow-surge"] == "#83a99e" and dark["--flow-ebb"] == "#c99584"
    light_bgs = [_parse_color(v, light) for v in ("#fffef9", "#faf6f0")]
    dark_bgs = [_parse_color(v, dark) for v in ("#24211d", "#1c1a18")]
    for name, fg_hex, bgs in (("--flow-surge", light["--flow-surge"], light_bgs), ("--flow-ebb", light["--flow-ebb"], light_bgs),
                              ("--flow-surge", dark["--flow-surge"], dark_bgs), ("--flow-ebb", dark["--flow-ebb"], dark_bgs)):
        fg = _parse_color(fg_hex, light)
        for bg in bgs:
            ratio = _contrast(fg, bg)
            assert ratio >= 4.5, (name, fg_hex, ratio)
    # 净变化正负与涨退沿用同一组变量；色弱提示不靠颜色单独承担，正负号同时显示
    for token in (".flow-net b.positive,.mo-flow-net b.positive{color:var(--flow-surge)}",
                  ".flow-net b.negative,.mo-flow-net b.negative{color:var(--flow-ebb)}",
                  ".surge .flow-name,.surge strong{color:var(--flow-surge)}",
                  ".ebb .flow-name,.ebb strong{color:var(--flow-ebb)}",
                  ".mo-flow-item.surge,.mo-flow-item.surge strong{color:var(--flow-surge)}",
                  ".mo-flow-item.ebb,.mo-flow-item.ebb strong{color:var(--flow-ebb)}"):
        assert token in css, token
    for token in ("--flow-surge-bg", "--flow-surge-border", "--flow-ebb-bg", "--flow-ebb-border"):
        assert token in light and token in dark, token


def test_flow_tokens_keep_17px_numbers_and_12px_bold_labels():
    css = _read("static/css/index.css")
    assert ".flow-stat{display:inline-flex" in css and ".flow-stat strong{font:700 17px/1" in css
    assert ".flow-net b{" in css and ".mo-flow-item strong{font:700 17px/1" in css
    assert ".mo-flow{display:flex;align-items:center;gap:8px" in css


def test_active_filter_clear_tokens_remain_readable_in_light_and_dark():
    css = _read("static/css/index.css")
    light = _token_block(css, ":root")
    dark = _token_block(css, '[data-theme="dark"]')
    paper_l = _parse_color(light["--paper"], light)
    paper_d = _parse_color(dark["--paper"], dark)
    chip = _rule(css, ".filter-chip")
    chip_src = _rule(css, ".filter-chip#chipSource")
    chip_d = _rule(css, '[data-theme="dark"] .filter-chip')
    chip_src_d = _rule(css, '[data-theme="dark"] .filter-chip#chipSource')
    # 13px/宋体/足够内边距与对比
    assert chip["font-size"] == "13px" and "var(--font-display)" in chip["font-family"]
    assert "min-height: 28px" in css.split(".filter-chip {", 1)[1].split("}", 1)[0]
    assert "padding" in chip and "border" in chip and "border-radius" in chip
    for rule in (chip_src, chip_d, chip_src_d):
        assert rule.get("border") or rule.get("border-color"), rule
        assert rule.get("background") or rule.get("background-color"), rule
    pairs = [
        ("浅色分类胶囊", chip, light, paper_l), ("浅色单位胶囊", chip_src, light, paper_l),
        ("深色分类胶囊", chip_d, dark, paper_d), ("深色单位胶囊", chip_src_d, dark, paper_d),
    ]
    for name, rule, tokens, paper in pairs:
        fg = _parse_color(rule["color"], tokens)
        bg = _over(_parse_color(rule["background"], tokens), paper)
        ratio = _contrast(fg, bg)
        assert ratio >= 4.5, (name, ratio)
    # 清除按钮：默认 / hover 两套主题均 ≥ 4.5
    clear = _rule(css, ".active-filters .filter-clear")
    clear_h = _rule(css, ".active-filters .filter-clear:hover")
    clear_d = _rule(css, '[data-theme="dark"] .active-filters .filter-clear')
    clear_dh = _rule(css, '[data-theme="dark"] .active-filters .filter-clear:hover')
    for name, rule, tokens, paper in (("浅色清除", clear, light, paper_l), ("浅色清除hover", clear_h, light, paper_l),
                                      ("深色清除", clear_d, dark, paper_d), ("深色清除hover", clear_dh, dark, paper_d)):
        fg = _parse_color(rule["color"], tokens)
        bg = _over(_parse_color(rule["background"], tokens), paper)
        ratio = _contrast(fg, bg)
        assert ratio >= 4.5, (name, ratio)


# ══════════════════ C. 当前筛选条 ══════════════════
def test_active_filters_template_has_clear_label_button_and_accessibility_hooks():
    index = _read("templates/index.html")
    wrap = index.split('id="activeFilters"', 1)[1].split("</div>", 1)[0]
    wrap_tag = index.split('id="activeFilters"', 1)[0].rsplit("<div", 1)[1] + 'id="activeFilters"' + index.split('id="activeFilters"', 1)[1].split(">", 1)[0]
    assert 'role="group"' in wrap_tag and 'aria-labelledby="activeFiltersLabel"' in wrap_tag
    assert "当前筛选" in wrap and "清除全部" in wrap and "当前：" not in wrap and "✕ 清" not in wrap
    assert 'id="chipCategory"' in wrap and 'id="chipSource"' in wrap and 'id="chipTime"' in wrap
    button_tag = index.split('id="filterClear"', 1)[0].rsplit("<button", 1)[1] + 'id="filterClear"' + index.split('id="filterClear"', 1)[1].split(">", 1)[0]
    button = index.split('id="filterClear"', 1)[1].split("</button>", 1)[0]
    assert 'type="button"' in button_tag and 'onclick="clearFilters()"' in button_tag
    assert 'class="filter-clear-icon"' in button and 'aria-hidden="true"' in button and 'focusable="false"' in button
    assert "<svg" in button and "<span>清除全部</span>" in button
    for emoji in ("🏷️", "⏳", "✕"):
        assert emoji not in wrap, emoji


def test_active_filters_css_chips_and_clear_button_are_distinct_and_focus_visible():
    css = _read("static/css/index.css")
    label = _rule(css, ".active-filters-label")
    assert label["font-size"] == "12.5px" and label["font-weight"] == "600"
    chip = _rule(css, ".filter-chip")
    assert chip["font-family"] == "var(--font-display)" and chip["font-size"] == "13px"
    assert chip["min-height"] == "28px" and chip["border-radius"] == "999px"
    assert chip["text-overflow"] == "ellipsis" and chip["overflow"] == "hidden"
    clear = _rule(css, ".active-filters .filter-clear")
    assert clear["min-height"] == "30px" and clear["border-radius"] == "999px"
    assert clear["display"] == "inline-flex" and clear["font-weight"] == "600" and clear["cursor"] == "pointer"
    assert clear["border"] == "1px solid #d2a595" and clear["background"] == "#fbeee7" and clear["color"] == "#7f260d"
    hover = _rule(css, ".active-filters .filter-clear:hover")
    assert hover["background"] == "#8b2500" and hover["color"] == "#fffaf3"
    focus = _rule(css, ".active-filters .filter-clear:focus-visible")
    assert focus["outline"] == "2px solid var(--deep-blue)" and focus["outline-offset"] == "2px"
    dark = _rule(css, '[data-theme="dark"] .active-filters .filter-clear')
    dark_hover = _rule(css, '[data-theme="dark"] .active-filters .filter-clear:hover')
    dark_focus = _rule(css, '[data-theme="dark"] .active-filters .filter-clear:focus-visible')
    assert dark["background"].startswith("rgba(212,88,58") and dark_hover["background"].startswith("rgba(212,88,58")
    assert dark["color"] == "#ffd9cc" and dark_hover["color"] == "#fff1ea"
    assert dark_focus["outline"] == "2px solid var(--gold-bright)" and dark_focus["outline-offset"] == "2px"
    # 旧的小号“✕ 清”样式不复存在，通用焦点组不再覆盖清除按钮的专属轮廓
    assert "\n.filter-clear:focus-visible {" not in css
    assert ".active-filters > span:first-child" not in css
    assert "font-size: 11px;\n  background: var(--gold-ghost)" not in css


def test_active_filters_js_shows_names_only_and_keeps_synced_scroll_layout():
    js = _read("static/js/index.js")
    fn = js.split("function updateActiveFilters(){", 1)[1].split("\nfunction filterByCategory", 1)[0]
    assert "ca.textContent = currentCategory;" in fn and "cs.textContent = currentSource;" in fn
    assert "ct.textContent = timeLabel;" in fn
    assert "if(hint) ca.dataset.tooltip = hint; else ca.removeAttribute('data-tooltip');" in fn
    assert "ca.title" not in fn and "cs.title" not in fn and "ct.title" not in fn
    assert "cs.removeAttribute('data-tooltip');" in fn and "ct.removeAttribute('data-tooltip');" in fn
    for removed in ("getCategoryIcon", "🏷️", "⏳", "✕"):
        assert removed not in fn, removed
    # rAF 对齐、隐藏复位与清除逻辑保持原样（现有 test_v142 精确匹配这一行）
    assert "wrap.style.display = show ? 'flex' : 'none';\n  requestAnimationFrame(syncRightPanelOffset);" in fn
    for token in ("ca.style.display = 'none';", "cs.style.display = 'none';", "ct.style.display = 'none';",
                  "ca.removeAttribute('data-tooltip');", "cs.removeAttribute('data-tooltip');", "ct.removeAttribute('data-tooltip');"):
        assert token in fn, token
    clear = js.split("function clearFilters(){", 1)[1].split("\ndocument.addEventListener", 1)[0]
    for token in ("currentCategory = '';", "currentSource = '';", "currentTimeRange = 7;",
                  "srcBtn.classList.remove('active')", "updateActiveFilters();", "renderStats();", "renderArticles();"):
        assert token in clear, token
    assert "new ResizeObserver(syncRightPanelOffset).observe(toolbar)" in js
    assert "function syncRightPanelOffset()" in js
    css = _read("static/css/index.css")
    assert "top:var(--right-panel-top,170px);max-height:none!important;overflow:visible!important" in css
    assert ".active-filters .filter-clear{min-height:30px;margin-left:auto;" in css


# ══════════════════ 行为测试：在 Node 中加载真实 index.js（最小 DOM 桩） ══════════════════
HARNESS = r"""'use strict';
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const ROOT = process.argv[2];
const src = fs.readFileSync(path.join(ROOT, 'static/js/index.js'), 'utf8');

function El(id){
  this.id = id; this.textContent = ''; this.style = {}; this.attributes = {}; this._classes = new Set();
  const dataOwner = this;
  this.dataset = new Proxy({}, { set: function(_, k, v){ dataOwner.attributes['data-' + String(k)] = String(v); return true; }, get: function(_, k){ var value = dataOwner.attributes['data-' + String(k)]; return value === undefined ? undefined : value; } });
  const self = this;
  this.classList = {
    toggle: function(c, on){ if(on === undefined) on = !self._classes.has(c); if(on) self._classes.add(c); else self._classes.delete(c); return on; },
    add: function(c){ self._classes.add(c); }, remove: function(c){ self._classes.delete(c); }, contains: function(c){ return self._classes.has(c); }
  };
}
Object.defineProperty(El.prototype, 'title', {
  get: function(){ return this.attributes.title || ''; },
  set: function(v){ this.attributes.title = String(v); }
});
Object.defineProperty(El.prototype, 'className', {
  get: function(){ return Array.from(this._classes).join(' '); },
  set: function(v){ this._classes = new Set(String(v).split(/\s+/).filter(Boolean)); }
});
El.prototype.setAttribute = function(k, v){ this.attributes[k] = String(v); };
El.prototype.getAttribute = function(k){ return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null; };
El.prototype.removeAttribute = function(k){ delete this.attributes[k]; };

const ids = ['distSurge','distEbb','distNet','moSurge','moEbb','moNet','tideFlow','moFlow','activeFilters','chipCategory','chipSource','chipTime'];
const els = {};
ids.forEach(function(id){ els[id] = new El(id); });
els.activeFilters.style.display = 'none';
['chipCategory','chipSource','chipTime'].forEach(function(id){ els[id].style.display = 'none'; });
const srcBtn = new El('srcBtn');
let rafCalls = 0;
const documentStub = {
  documentElement: { style: { setProperty: function(){} }, getAttribute: function(){ return 'light'; }, setAttribute: function(){} },
  hidden: false,
  getElementById: function(id){ return els[id] || null; },
  querySelector: function(sel){ return sel === '.src-btn' ? srcBtn : null; },
  querySelectorAll: function(){ return []; },
  createElement: function(){ return new El('tmp'); },
  addEventListener: function(){},
  body: { appendChild: function(){} }
};
const context = {
  console: console,
  window: { innerWidth: 1440, innerHeight: 900, addEventListener: function(){},
    ZUEL_CONFIG: { categoryMeta: {
      '综合新闻': { icon: '🏛️' }, '通知公告': { icon: '📋' }, '教学科研': { icon: '📖' },
      '师生远方': { icon: '👤', hint: '学工团学与师生风采' }
    }, sourceGroups: [], apiBase: '/api', staticMode: false } },
  document: documentStub,
  localStorage: { getItem: function(){ return null; }, setItem: function(){} },
  sessionStorage: { getItem: function(){ return null; }, setItem: function(){} },
  fetch: function(){ return Promise.resolve({ ok: false, json: function(){ return Promise.resolve({}); } }); },
  requestAnimationFrame: function(){ rafCalls += 1; return 0; },
  setTimeout: setTimeout, clearTimeout: clearTimeout, AbortController: AbortController, URL: URL
};
vm.createContext(context);
vm.runInContext(src, context, { filename: 'index.js' });

function run(code){ return vm.runInContext(code, context); }
function setState(cat, src, days){
  run('currentCategory = ' + JSON.stringify(cat) + '; currentSource = ' + JSON.stringify(src) + '; currentTimeRange = ' + Number(days) + ';');
}
function loadDaily(obj){ run('dailyMeta = normalizeDailyMeta(' + JSON.stringify(obj) + ');'); }
function readFlow(){
  const d = function(id){ return els[id].textContent; };
  return {
    dist: [d('distSurge'), d('distEbb'), d('distNet')], mo: [d('moSurge'), d('moEbb'), d('moNet')],
    distNetClass: els.distNet.className, moNetClass: els.moNet.className,
    tideAria: els.tideFlow.getAttribute('aria-label'), moAria: els.moFlow.getAttribute('aria-label'),
    tideTitle: els.tideFlow.title, moTitle: els.moFlow.title
  };
}
const cases = [];
function probe(label, cat, src, days){
  setState(cat, src, days);
  run('renderStats();');
  cases.push(Object.assign({label: label, cat: cat, src: src, days: days}, readFlow()));
}

const valid = {
  date: '2026-12-28', surge: 21, ebb: 8, net: 13,
  surge_by_category: {'综合新闻': 11, '通知公告': 4, '教学科研': 2},
  ebb_by_category: {'综合新闻': 3, '通知公告': 1},
  surge_by_source: {'资产管理部': 7, '教务部': 5},
  ebb_by_source: {'资产管理部': 2, '教务部': 4, '统计与数学学院': 6},
  surge_by_category_source: {'综合新闻||资产管理部': 4, '通知公告||资产管理部': 2, '教学科研||资产管理部': 9},
  ebb_by_category_source: {'综合新闻||资产管理部': 1, '通知公告||资产管理部': 2, '教学科研||资产管理部': 10}
};
run('rawArticles = [];');
loadDaily(valid);
probe('all', '', '', 7);
probe('all-today', '', '', 1);
probe('cat-only', '综合新闻', '', 7);
probe('cat-only-today', '综合新闻', '', 1);
probe('src-only', '', '资产管理部', 7);
probe('src-only-teacher', '', '教务部', 5);
probe('src-only-negative', '', '统计与数学学院', 7);
probe('joint-positive', '综合新闻', '资产管理部', 7);
probe('joint-zero', '通知公告', '资产管理部', 5);
probe('joint-negative', '教学科研', '资产管理部', 7);
probe('joint-missing-src', '教学科研', '教务部', 7);
probe('joint-missing-cat', '综合新闻', '统计与数学学院', 7);
probe('cat-missing', '不存在分类', '', 7);

const badText = '{"surge":"7","ebb":-2,"date":123,"surge_by_category":[5],"ebb_by_category":{"__proto__":5,"constructor":4,"综合新闻":3,"通知公告":-1,"教学科研":2.5,"讲座预告":"4","师生远方":null,"党建群团":0,"就业实习":10000000000000000,"其他资讯":6},"surge_by_source":"x","ebb_by_source":null,"surge_by_category_source":{"综合新闻||资产管理部":2,"通知公告||资产管理部":-3},"ebb_by_category_source":7}';
run('dailyMeta = normalizeDailyMeta(JSON.parse(' + JSON.stringify(badText) + '));');
const defensive = JSON.parse(run('JSON.stringify({meta: {date: dailyMeta.date, surge: dailyMeta.surge, ebb: dailyMeta.ebb, net: dailyMeta.net}, protos: [dailyMeta.surge_by_category, dailyMeta.ebb_by_category, dailyMeta.surge_by_source, dailyMeta.ebb_by_source, dailyMeta.surge_by_category_source, dailyMeta.ebb_by_category_source].map(function(m){ return Object.getPrototypeOf(m) === null; }), keysEbbCat: Object.keys(dailyMeta.ebb_by_category).sort(), ebbCat: {proto: dailyMeta.ebb_by_category["__proto__"], ctor: dailyMeta.ebb_by_category["constructor"], toString: dailyMeta.ebb_by_category["toString"], spring: dailyMeta.ebb_by_category["综合新闻"], zero: dailyMeta.ebb_by_category["党建群团"], big: dailyMeta.ebb_by_category["就业实习"]}, surgeCatKeys: Object.keys(dailyMeta.surge_by_category), sourceKeys: Object.keys(dailyMeta.surge_by_source)})'));
probe('bad-agg', '', '', 7);
probe('bad-own-ctor', 'constructor', '', 7);
probe('bad-other', '其他资讯', '', 7);
probe('bad-negative', '通知公告', '', 7);
probe('bad-source', '', '资产管理部', 7);
probe('bad-joint-notice', '通知公告', '资产管理部', 7);
probe('bad-joint-cat', '综合新闻', '资产管理部', 7);
run('dailyMeta = normalizeDailyMeta(null);');
probe('null-daily', '', '', 7);

loadDaily(valid);
setState('师生远方', '教务部', 3);
const beforeRaf = rafCalls;
run('updateActiveFilters();');
const rafDelta = rafCalls - beforeRaf;
const chips = {
  wrapDisplay: els.activeFilters.style.display, rafDelta: rafDelta,
  cat: { text: els.chipCategory.textContent, title: els.chipCategory.title, tooltip: els.chipCategory.getAttribute('data-tooltip'), aria: els.chipCategory.getAttribute('aria-label'), display: els.chipCategory.style.display },
  src: { text: els.chipSource.textContent, title: els.chipSource.title, tooltip: els.chipSource.getAttribute('data-tooltip'), aria: els.chipSource.getAttribute('aria-label'), display: els.chipSource.style.display },
  time: { text: els.chipTime.textContent, title: els.chipTime.title, tooltip: els.chipTime.getAttribute('data-tooltip'), aria: els.chipTime.getAttribute('aria-label'), display: els.chipTime.style.display }
};
setState('', '', 7);
run('updateActiveFilters();');
chips.cleared = {
  wrap: els.activeFilters.style.display, cat: els.chipCategory.style.display,
  catTitle: els.chipCategory.title, catAria: els.chipCategory.getAttribute('aria-label'),
  srcTitle: els.chipSource.title, timeTitle: els.chipTime.title, catTooltip: els.chipCategory.getAttribute('data-tooltip')
};
setState('综合新闻', '资产管理部', 1);
run('updateActiveFilters(); clearFilters();');
chips.afterClear = JSON.parse(run('JSON.stringify({c: currentCategory, s: currentSource, t: currentTimeRange, wrap: document.getElementById("activeFilters").style.display, srcActive: document.querySelector(".src-btn").classList.contains("active")})'));
chips.clearState = readFlow();
process.stdout.write(JSON.stringify({cases: cases, defensive: defensive, chips: chips}));
"""


@pytest.fixture(scope="module")
def harness_result(tmp_path_factory):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    harness = tmp_path_factory.mktemp("home_ui") / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    proc = subprocess.run([node, str(harness), str(ROOT)], capture_output=True, text=True, encoding="utf-8", timeout=40)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _sign(net):
    return ("+" if net > 0 else "−" if net < 0 else "") + str(abs(net))


def test_runtime_daily_flow_maps_every_filter_scope_to_expected_values(harness_result):
    by_label = {c["label"]: c for c in harness_result["cases"]}
    expected = {
        "all": (21, 8, "全部"), "all-today": (21, 8, "全部"),
        "cat-only": (11, 3, "分类：综合新闻"), "cat-only-today": (11, 3, "分类：综合新闻"),
        "src-only": (7, 2, "单位：资产管理部"), "src-only-teacher": (5, 4, "单位：教务部"),
        "src-only-negative": (0, 6, "单位：统计与数学学院"),
        "joint-positive": (4, 1, "分类：综合新闻，单位：资产管理部"),
        "joint-zero": (2, 2, "分类：通知公告，单位：资产管理部"),
        "joint-negative": (9, 10, "分类：教学科研，单位：资产管理部"),
        "joint-missing-src": (0, 0, "分类：教学科研，单位：教务部"),
        "joint-missing-cat": (0, 0, "分类：综合新闻，单位：统计与数学学院"),
        "cat-missing": (0, 0, "分类：不存在分类"),
    }
    for label, (surge, ebb, scope) in expected.items():
        c = by_label[label]
        net = surge - ebb
        want = ["+" + str(surge), "−" + str(ebb), _sign(net)]
        assert c["dist"] == want, (label, c["dist"], want)
        assert c["mo"] == want, (label, c["mo"], want)
        assert ("positive" in c["distNetClass"]) == (net > 0), (label, c["distNetClass"])
        assert ("negative" in c["distNetClass"]) == (net < 0), (label, c["distNetClass"])
        assert ("positive" in c["moNetClass"]) == (net > 0) and ("negative" in c["moNetClass"]) == (net < 0)
        assert c["tideAria"] == c["moAria"]
        assert "今日潮汐，当前范围：" + scope + "（仅统计今日事件，不受发布时间筛选影响）" in c["tideAria"], (label, c["tideAria"])
        # 不再写浏览器原生 title，简短潮汐释义固定在模板 data-tooltip
        assert c["tideTitle"] == "" and c["moTitle"] == ""
    # 时间窗口变化不影响潮汐：同分类/单位的 7 日与 1 日结果一致
    assert by_label["cat-only"]["dist"] == by_label["cat-only-today"]["dist"]
    assert by_label["all"]["dist"] == by_label["all-today"]["dist"]
    # 交叉缺项必须为 0，不能退回分类或单位单表
    assert by_label["joint-missing-src"]["dist"] == ["+0", "−0", "0"]
    assert by_label["joint-missing-cat"]["dist"] == ["+0", "−0", "0"]


def test_runtime_daily_maps_reject_malformed_input_and_do_not_leak_prototypes(harness_result):
    d = harness_result["defensive"]
    assert d["meta"] == {"date": "123", "surge": 7, "ebb": 0, "net": 7}
    assert all(d["protos"]), d["protos"]
    assert d["surgeCatKeys"] == [] and d["sourceKeys"] == []
    assert set(d["keysEbbCat"]) == {"__proto__", "constructor", "综合新闻", "其他资讯", "党建群团"}, d["keysEbbCat"]
    assert d["ebbCat"]["proto"] == 5 and d["ebbCat"]["ctor"] == 4 and d["ebbCat"]["spring"] == 3 and d["ebbCat"]["zero"] == 0
    assert d["ebbCat"].get("toString") is None and d["ebbCat"].get("big") is None
    by_label = {c["label"]: c for c in harness_result["cases"]}
    assert by_label["bad-agg"]["dist"] == ["+7", "−0", "+7"]
    assert by_label["bad-own-ctor"]["dist"] == ["+0", "−4", "−4"]   # ebb["constructor"]=4，不退化成原型链上的 Object
    assert by_label["bad-other"]["dist"] == ["+0", "−6", "−6"]
    assert by_label["bad-negative"]["dist"] == ["+0", "−0", "0"]
    assert by_label["bad-source"]["dist"] == ["+0", "−0", "0"]
    assert by_label["bad-joint-notice"]["dist"] == ["+0", "−0", "0"]
    assert by_label["bad-joint-cat"]["dist"] == ["+2", "−0", "+2"]
    assert by_label["null-daily"]["dist"] == ["+0", "−0", "0"]
    assert by_label["null-daily"]["tideAria"] == by_label["null-daily"]["moAria"]
    for label in ("bad-own-ctor", "bad-other", "bad-agg"):
        c = by_label[label]
        assert c["dist"] == c["mo"]


def test_runtime_active_filter_chips_show_names_only_and_clear_resets_state(harness_result):
    ch = harness_result["chips"]
    assert ch["wrapDisplay"] == "flex" and ch["rafDelta"] >= 1
    assert ch["cat"] == {"text": "师生远方", "title": "", "tooltip": "学工团学与师生风采", "aria": "分类：师生远方，学工团学与师生风采", "display": "inline-block"}
    assert ch["src"] == {"text": "教务部", "title": "", "tooltip": None, "aria": "单位：教务部", "display": "inline-block"}
    assert ch["time"] == {"text": "近3日", "title": "", "tooltip": None, "aria": "发布时间：近3日", "display": "inline-block"}
    emoji_re = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")
    for key in ("cat", "src", "time"):
        assert not emoji_re.search(ch[key]["text"]), ch[key]
    assert ch["cleared"]["wrap"] == "none" and ch["cleared"]["cat"] == "none"
    assert ch["cleared"]["catTitle"] == "" and ch["cleared"]["catAria"] is None and ch["cleared"]["srcTitle"] == "" and ch["cleared"]["timeTitle"] == "" and ch["cleared"]["catTooltip"] is None
    assert ch["afterClear"] == {"c": "", "s": "", "t": 7, "wrap": "none", "srcActive": False}
    assert ch["clearState"]["dist"] == ["+21", "−8", "+13"] and ch["clearState"]["mo"] == ["+21", "−8", "+13"]
    assert "全部" in ch["clearState"]["tideAria"]
