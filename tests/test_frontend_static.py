import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = [ROOT / "templates" / "index.html", ROOT / "templates" / "changelog.html"]


@pytest.mark.parametrize("path", TEMPLATES)
def test_templates_have_no_remote_runtime_dependencies_or_leaked_keys(path):
    text = path.read_text(encoding="utf-8")
    for forbidden in ("fonts.googleapis", "fonts.gstatic", "gstatic.com", "cdn.jsdelivr.net", "unpkg.com", "cn.apihz.cn", "658c5104889d7b1fd033972b12ec1285", "10017827"):
        assert forbidden not in text, f"{path.name} 仍包含外部依赖或密钥 {forbidden}"


def test_feedback_and_admin_features_are_completely_removed():
    assert not (ROOT / "templates" / "admin.html").exists()
    assert not (ROOT / "data" / "feedback.json").exists()
    for path in TEMPLATES:
        text = path.read_text(encoding="utf-8")
        for removed in ("建言", "入阁", "fbModal", "fb-modal", "toggleFb", "submitFb", "/api/feedback", 'href="/admin"'):
            assert removed not in text, f"{path.name} 仍有已取消的反馈/后台残留 {removed}"
    app_text = (ROOT / "app.py").read_text(encoding="utf-8")
    for removed in ("api_feedback", "load_feedback", "admin_login", "admin_dashboard", "ADMIN_PASS", "FEEDBACK_MAX_LENGTH"):
        assert removed not in app_text
    config_text = (ROOT / "config.py").read_text(encoding="utf-8")
    assert "FEEDBACK_" not in config_text


def test_sticky_header_and_toolbar_share_one_height_variable():
    text = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert "--header-h: 52px;" in text
    assert "height: var(--header-h);" in text
    assert "top: var(--header-h);" in text
    toolbar = text.split(".sticky-toolbar {", 1)[1].split("}", 1)[0]
    assert "top: var(--header-h);" in toolbar


def test_marked_vendor_is_local_and_licensed():
    js = ROOT / "static" / "vendor" / "marked.min.js"
    lic = ROOT / "static" / "vendor" / "marked.LICENSE.md"
    assert js.is_file() and js.stat().st_size > 10000
    assert lic.is_file() and "MIT" in lic.read_text(encoding="utf-8")
    content = js.read_text(encoding="utf-8")
    assert "marked" in content.lower()
    assert "Copyright" in content or "copyright" in content


def test_index_renders_untrusted_fields_with_dom_api_only():
    text = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert "window.open('\\''" not in text
    assert "onclick=\"window.open" not in text
    assert "textContent" in text and "createElement" in text and "replaceChildren" in text
    assert "getSafeUrl" in text and "endsWith('.zuel.edu.cn')" in text
    changelog_text = (ROOT / "templates" / "changelog.html").read_text(encoding="utf-8")
    assert "/changelog?ts=" in changelog_text and "cache: 'no-store'" in changelog_text
    assert ".cat-scroll" in text and "overflow-x: auto" in text and "min-width: 0" in text
    assert "innerHTML" not in text.split("function renderArticles", 1)[1].split("function updateActiveFilters", 1)[0]


def test_static_build_outputs_pages_and_api(tmp_path):
    from scripts.build_static import build

    out = tmp_path / "dist"
    result = build(str(out))
    index = (out / "index.html").read_text(encoding="utf-8")
    changelog = (out / "changelog.html").read_text(encoding="utf-8")
    assert "const STATIC_MODE = true;" in index
    assert 'const API_BASE = "api";' in index
    assert 'href="changelog.html"' in index
    assert 'class="btn-refresh"' not in index
    assert 'id="fbModal"' not in index
    assert 'href="/admin"' not in index
    assert "const STATIC_MODE = true;" in changelog
    assert 'src="static/vendor/marked.min.js"' in changelog
    assert 'href="index.html"' in changelog
    assert 'id="fbModal"' not in changelog
    assert (out / ".nojekyll").is_file()
    assert (out / "static" / "vendor" / "marked.min.js").is_file()

    payload = json.loads((out / "api" / "articles").read_text(encoding="utf-8"))
    assert isinstance(payload["articles"], list)
    assert payload["total"] == len(payload["articles"]) == payload["recent_total"]
    for key in ("last_update", "is_stale", "age_hours", "data_status", "cached_total"):
        assert key in payload
    for a in payload["articles"]:
        assert set(a) >= {"title", "url", "date", "source", "category"}
        assert a["url"].startswith("https://") and "zuel.edu.cn" in a["url"]

    sources = json.loads((out / "api" / "sources").read_text(encoding="utf-8"))
    assert "通知公告" in sources and "教务部" in sources["通知公告"]
    assert (out / "api" / "changelog").read_text(encoding="utf-8").startswith("# 晓观潮")
    assert result["articles"] == payload["total"]
