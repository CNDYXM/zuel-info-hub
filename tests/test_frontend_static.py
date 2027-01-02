import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = [ROOT / "templates" / "index.html", ROOT / "templates" / "changelog.html", ROOT / "templates" / "disclaimer.html", ROOT / "templates" / "regulations.html"]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("path", TEMPLATES)
def test_templates_have_no_remote_runtime_dependencies_or_leaked_keys(path):
    text = path.read_text(encoding="utf-8")
    for forbidden in ("fonts.googleapis", "fonts.gstatic", "gstatic.com", "cdn.jsdelivr.net", "unpkg.com", "cn.apihz.cn", "658c5104889d7b1fd033972b12ec1285", "10017827"):
        assert forbidden not in text, f"{path.name} 仍包含外部依赖或密钥 {forbidden}"


def test_feedback_and_admin_features_are_completely_removed():
    assert not (ROOT / "templates" / "admin.html").exists()
    assert not (ROOT / "data" / "feedback.json").exists()
    for rel in ("templates/index.html", "templates/changelog.html", "templates/disclaimer.html", "templates/regulations.html", "static/js/index.js", "static/js/changelog.js", "static/js/disclaimer.js", "static/js/regulations.js", "static/css/index.css", "static/css/changelog.css", "static/css/disclaimer.css", "static/css/regulations.css"):
        text = _read(rel)
        for removed in ("建言", "入阁", "fbModal", "fb-modal", "toggleFb", "submitFb", "/api/feedback", 'href="/admin"'):
            assert removed not in text, f"{rel} 仍有已取消的反馈/后台残留 {removed}"
    app_text = _read("app.py")
    for removed in ("api_feedback", "load_feedback", "admin_login", "admin_dashboard", "ADMIN_PASS", "FEEDBACK_MAX_LENGTH"):
        assert removed not in app_text
    config_text = _read("config.py")
    assert "FEEDBACK_" not in config_text


def test_dead_code_removed_and_dependencies_pinned():
    app_text = _read("app.py")
    config_text = _read("config.py")
    for dead in ("def save_articles", "def api_stats", "APP_NAME", "APP_TAGLINE", "atomic_write_json"):
        assert dead not in app_text, dead
    for dead in ("SCHEDULE_INTERVALS", "CATEGORY_NAMES"):
        assert dead not in config_text, dead
    assert "def get_data_flags" in app_text and "def _data_flags" not in app_text
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if line.strip():
            assert "==" in line, f"依赖未精确锁定: {line}"
    dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "pytest==" in dev
    assert not (ROOT / "deploy" / "github-pages-workflow.yml").exists()
    assert (ROOT / ".github" / "workflows" / "pages.yml").is_file()


def test_templates_are_thin_and_assets_are_external_and_cacheable():
    index = _read("templates/index.html")
    changelog = _read("templates/changelog.html")
    regulations = _read("templates/regulations.html")
    assert "<style>" not in index and "<style>" not in changelog and "<style>" not in regulations
    assert len(index.splitlines()) < 220 and len(changelog.splitlines()) < 80 and len(regulations.splitlines()) < 100
    assert '{{ asset_prefix }}/css/regulations.css' in regulations and '{{ asset_prefix }}/js/regulations.js' in regulations
    assert '{{ asset_prefix }}/css/desk.css' in regulations and '{{ asset_prefix }}/css/desk.css' in changelog and '{{ asset_prefix }}/css/desk.css' in _read("templates/disclaimer.html")
    assert '{{ asset_prefix }}/css/index.css' in index
    assert '{{ asset_prefix }}/js/index.js' in index
    assert '{{ asset_prefix }}/css/changelog.css' in changelog
    assert '{{ asset_prefix }}/js/changelog.js' in changelog
    assert "{{ asset_prefix }}/vendor/marked.min.js" in changelog
    for rel in ("static/css/index.css", "static/js/index.js", "static/css/changelog.css", "static/js/changelog.js", "static/css/regulations.css", "static/js/regulations.js", "static/css/desk.css"):
        assert (ROOT / rel).is_file() and (ROOT / rel).stat().st_size > 2000


@pytest.mark.parametrize("rel", ["static/js/index.js", "static/js/changelog.js", "static/js/disclaimer.js", "static/js/regulations.js"])
def test_javascript_syntax_with_node(rel):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    subprocess.run([node, "--check", str(ROOT / rel)], check=True, capture_output=True, timeout=20)


def test_sticky_header_and_toolbar_share_one_height_variable():
    css = _read("static/css/index.css")
    assert "--header-h: 52px;" in css
    assert "height: var(--header-h);" in css
    toolbar = css.split(".sticky-toolbar {", 1)[1].split("}", 1)[0]
    assert "top: var(--header-h);" in toolbar


def test_index_renders_untrusted_fields_with_dom_api_only():
    js = _read("static/js/index.js")
    template = _read("templates/index.html")
    assert "window.open('" not in js
    assert "openArticle" not in js and "tabIndex = 0" not in js
    assert "textContent" in js and "createElement" in js and "replaceChildren" in js
    assert "getSafeUrl" in js and "endsWith('.zuel.edu.cn')" in js
    assert "CATEGORY_META" in js and '"综合新闻":"🏛️"' not in js
    assert "function clampTitle" in js and "MAX_TITLE_CHARS = 60" in js
    render_articles = js.split("function renderArticles", 1)[1].split("function updateActiveFilters", 1)[0]
    assert "innerHTML" not in render_articles
    assert "link.textContent = titleText" in render_articles and "link.rel = 'noopener noreferrer'" in render_articles
    assert "const fullTitle = a.title == null ? '' : String(a.title);" in render_articles
    assert "const titleText = clampTitle(fullTitle);" in render_articles and "if(titleText !== fullTitle) link.dataset.tooltip = fullTitle;" in render_articles
    changelog_js = _read("static/js/changelog.js")
    assert "/changelog?ts=" in changelog_js and "cache: 'no-store'" in changelog_js
    assert "categoryMeta: {{ category_meta|tojson }}" in template


def test_mobile_overview_rail_and_a11y_are_wired():
    template = _read("templates/index.html")
    css = _read("static/css/index.css")
    js = _read("static/js/index.js")
    for token in ('id="mobileOverview"', 'id="moDate"', 'id="moLunar"', 'id="moTide"', 'id="moTotal"', 'id="moCats"', 'id="moBar"', 'id="moLegend"', 'id="catRail"', 'id="catPrev"', 'id="catNext"'):
        assert token in template, token
    assert template.count("<h2") >= 3 and "<h3" not in template
    assert 'role="status" aria-live="polite"' in template
    assert 'aria-label="搜索文章标题或来源"' in template
    assert 'aria-pressed="false"' in template and 'aria-expanded="false"' in template
    assert 'id="floatToggle"' in template and 'aria-label="展开常用入口"' in template and 'aria-expanded="false"' in template
    for label in ('<span class="float-main">新章</span><span class="float-sub">更新日志</span>', '<span class="float-main">典藏</span><span class="float-sub">规章制度</span>', '<span class="float-main">凡例</span><span class="float-sub">声明须知</span>'):
        assert label in template, label
    for token in ("renderMobileOverview", "updateCatRail", "scrollCatRail", "mo-seg", "mo-chip", "aria-pressed", "aria-expanded", "theme-pop", "calibrateOfficialLunar", "official-table", "official-api", "getCategoryHint", "chip.dataset.tooltip = hint", "btn.dataset.tooltip = hint", "if(hint) ca.dataset.tooltip = hint"):
        assert token in js or token in css, token
    assert ".mobile-overview { display: none; }" in css and "display: block; position: relative; overflow: hidden;" in css
    assert ".cat-rail.show-next::after" in css and "scroll-behavior: smooth" in css and "scroll-snap-type: x proximity" in css
    # 用户要求保留并强化动效：不得用 prefers-reduced-motion 关掉动画
    assert "prefers-reduced-motion" not in css
    # 旧制度色调变量不混入七日分布；独立制度馆使用自己的 CSS 配色
    assert "--chart-rule" not in css and ".mo-tone-rule" not in css


def test_contrast_tokens_and_motion_polish():
    css = _read("static/css/index.css")
    assert "--ink-faint: #746b60;" in css and "--ink-faint: #9a9186;" in css
    assert "--gold: #8a672a;" in css
    for token in ("--ease-out:", "--ease-spring:", "@keyframes card-enter", "@keyframes icon-pop", "@keyframes overview-in", "@keyframes seg-in", "@keyframes chip-in", "@keyframes menu-in"):
        assert token in css, token
    changelog_css = _read("static/css/changelog.css")
    assert "--ink-faint: #746b60;" in changelog_css and "--ink-faint: #9a9186;" in changelog_css
    assert "@keyframes theme-pop" in changelog_css


def test_official_hko_calendar_data_is_generated_and_embedded():
    js = _read("static/js/index.js")
    data = _read("static/js/calendar-data.js")
    assert "Hong Kong Observatory" in data and "请勿手工修改" in data
    starts = re.search(r'"lunarStarts": \[([^\]]+)\]', data)
    codes = re.search(r'"lunarMonthCodes": "([0-9a-n]+)"', data)
    terms = re.search(r'"solarTerms": "([0-9a-v]+)"', data)
    assert starts and codes and terms
    assert len(starts.group(1).split(",")) == len(codes.group(1)) == 2475
    assert len(terms.group(1)) == 200 * 24
    assert terms.group(1)[125 * 24:126 * 24] == "5k4i5k5k5l5l7n7n7n8n7m7m"  # 2026 与官方年表一致
    assert "lunarInfo" not in js and "JIEQI_TABLE" not in js and "jieqiDates" not in js
    assert "window.ZUEL_CALENDAR_DATA" in js and "getLunar(y, m, d)" in js and "getJieqi(y, m, d)" in js


def test_official_lunar_api_calibration_has_validation_timeout_cache_and_fallback():
    js = _read("static/js/index.js")
    for token in (
        "https://data.weather.gov.hk/weatherAPI/opendata/lunardate.php?date=",
        "OFFICIAL_LUNAR_TIMEOUT_MS = 3000", "new AbortController()", "controller.abort()",
        "credentials: 'omit'", "cache: 'no-store'", "referrerPolicy: 'no-referrer'",
        "JSON.parse(body)", "normalizeOfficialLunar(payload)", "sessionStorage.setItem(OFFICIAL_LUNAR_CACHE_KEY",
        "renderLunarDate(cached, 'official-api')", "renderLunarDate(getLunar(y, m, d) || '农历待考', 'official-table')",
        "normalizeOfficialLunar({ LunarDate: cached.label })", "lunarDays.indexOf(day) !== -1",
    ):
        assert token in js, token
    # 本地先同步渲染 -> 再异步校准；超时/异常分支不覆盖本地结果
    init = js.split("function initLocalCalendar(){", 1)[1].split("function initCatRailControls", 1)[0]
    assert init.index("renderLunarDate(getLunar") < init.index("calibrateOfficialLunar(dateKey)")
    assert "fetch(OFFICIAL_LUNAR_API" in js and "api_key" not in js.lower()
    template = _read("templates/index.html")
    assert template.index("js/calendar-data.js") < template.index("js/index.js")


def test_author_signature_is_jiang_duqiu_only():
    import app as web
    assert web.APP_AUTHOR == "江渡秋"
    for rel in ("app.py", "README.md", "CHANGELOG.md", "templates/index.html", "templates/changelog.html", "templates/disclaimer.html", "static/js/index.js", "static/js/disclaimer.js", "LICENSE"):
        assert "识舟" not in _read(rel), rel
    rendered = web.app.test_client().get("/").get_data(as_text=True)
    assert "v1.3.3 · 江渡秋" in rendered
    assert 'href="/disclaimer"' in rendered and "声明须知" in rendered and 'id="floatDock"' in rendered


def test_marked_vendor_is_local_and_licensed():
    js = ROOT / "static" / "vendor" / "marked.min.js"
    lic = ROOT / "static" / "vendor" / "marked.LICENSE.md"
    assert js.is_file() and js.stat().st_size > 10000
    assert lic.is_file() and "MIT" in lic.read_text(encoding="utf-8")
    content = js.read_text(encoding="utf-8")
    assert "marked" in content.lower()
    assert "Copyright" in content or "copyright" in content


def test_static_build_outputs_pages_and_api(tmp_path):
    from scripts.build_static import build

    out = tmp_path / "dist"
    result = build(str(out))
    index = (out / "index.html").read_text(encoding="utf-8")
    changelog = (out / "changelog.html").read_text(encoding="utf-8")
    assert "staticMode: true" in index and 'apiBase: "api"' in index
    for channel in ("综合新闻", "通知公告", "教学科研", "讲座预告", "师生远方", "党建群团", "就业实习"):
        assert f'"{channel}": {{' in index, channel
    for retired in ("教科动态", "党建工作", "就业招聘", '"其他资讯": {'):
        assert retired not in index, retired
    # 规章制度不再混入七个资讯频道，而是以独立 settings 注入的典藏入口出现
    assert '"规章制度": {' not in index
    assert "规章制度" in index and 'href="regulations.html"' in index and "sourceGroups" in index
    assert 'class="regulations-banner"' not in index and 'id="floatDock"' in index and 'id="floatToggle"' in index
    assert "学工团学与师生风采" in index and "学子风采" not in index
    assert "v1.3.3 · 江渡秋" in index
    assert 'href="changelog.html"' in index
    assert 'href="disclaimer.html"' in index and "float-disclaimer" in index and "footer-statement" not in index
    assert 'href="static/css/index.css"' in index and 'src="static/js/index.js"' in index
    assert index.index('src="static/js/calendar-data.js"') < index.index('src="static/js/index.js"')
    assert 'class="btn-refresh"' not in index
    assert 'id="fbModal"' not in index and 'href="/admin"' not in index
    assert "staticMode: true" in changelog
    assert 'src="static/vendor/marked.min.js"' in changelog
    assert 'href="static/css/changelog.css"' in changelog and 'src="static/js/changelog.js"' in changelog
    assert 'href="index.html"' in changelog
    assert 'href="disclaimer.html"' in changelog and 'href="regulations.html"' in changelog and 'class="desk-footer"' in changelog and 'href="static/css/desk.css"' in changelog
    disclaimer = (out / "disclaimer.html").read_text(encoding="utf-8")
    assert "声明与说明" in disclaimer and 'href="static/css/disclaimer.css"' in disclaimer and 'src="static/js/disclaimer.js"' in disclaimer
    assert 'href="index.html"' in disclaimer and 'href="changelog.html"' in disclaimer
    assert (out / ".nojekyll").is_file()
    for rel in ("static/vendor/marked.min.js", "static/css/index.css", "static/js/index.js", "static/js/calendar-data.js", "static/css/changelog.css", "static/js/changelog.js", "static/css/disclaimer.css", "static/js/disclaimer.js", "static/css/regulations.css", "static/js/regulations.js"):
        assert (out / rel).is_file(), rel
    assert not (out / "api" / "stats").exists()
    assert {p.name for p in (out / "api").iterdir()} == {"articles", "sources", "changelog", "regulations"}
    archive_html = (out / "regulations.html").read_text(encoding="utf-8")
    assert "规章制度馆" in archive_html and 'href="static/css/regulations.css"' in archive_html and 'src="static/js/regulations.js"' in archive_html
    archive_payload = json.loads((out / "api" / "regulations").read_text(encoding="utf-8"))
    assert archive_payload["total"] == len(archive_payload["regulations"]) == result["regulations"]
    for a in archive_payload["regulations"]:
        assert a["category"] == "规章制度" and a["title"] and a["url"].startswith(("https://", "http://"))
    payload = json.loads((out / "api" / "articles").read_text(encoding="utf-8"))
    assert isinstance(payload["articles"], list)
    assert payload["total"] == len(payload["articles"]) == payload["recent_total"]
    for key in ("last_update", "is_stale", "age_hours", "data_status", "cached_total", "daily", "regulations_total"):
        assert key in payload
    assert all(a["category"] != "规章制度" for a in payload["articles"])
    assert payload["regulations_total"] == archive_payload["total"]
    for key in ("date", "surge", "ebb", "net"):
        assert key in payload["daily"]
    for a in payload["articles"]:
        assert set(a) >= {"title", "url", "date", "source", "category"}
        assert a["url"].startswith("https://") and "zuel.edu.cn" in a["url"]
    # 数据与接口保留完整抓取标题（>60 字的也未被破坏性截断），显示层负责 60 字 + …
    assert any(len(a["title"]) > 60 for a in payload["articles"])
    assert all(not a["title"].endswith("…") for a in payload["articles"])

    sources = json.loads((out / "api" / "sources").read_text(encoding="utf-8"))
    assert "通知公告" in sources and "教务部" in sources["通知公告"]
    assert (out / "api" / "changelog").read_text(encoding="utf-8").startswith("# 晓观潮")
    assert result["articles"] == payload["total"]
