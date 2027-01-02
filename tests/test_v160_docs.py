"""v1.3.2：公开更新日志只讲功能体验，技术细节仅保存在仓库内技术日志。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _versions(text):
    return re.findall(r"^## (v[^\s<]+)", text, re.M)


def test_public_changelog_is_plain_language_without_implementation_terms():
    public = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert public.startswith("# 晓观潮 · 更新日志")
    assert "`" not in public and "```" not in public
    for forbidden in ("GitHub", "workflow", "cron", "cID", "CSS", "JSON", "JavaScript", "DOM", "API", "pytest", "脚本", "函数", "字段", "缓存", "部署", "底层代码", "技术细节", "公开版", "内部版", "开发者"):
        assert forbidden.lower() not in public.lower(), forbidden
    # 原生 HTML 仅用于版本日期徽签，没有其他技术向嵌入标签
    spans = re.findall(r"<span[^>]*>", public)
    assert len(spans) == 17 and all('class="version-date"' in s for s in spans)
    assert public.count("</span>") == 17
    assert "v1.3.2" in public and "清除全部" in public and "自动更新更准时" in public and "版本编号重新梳理" in public
    assert "CHANGELOG.dev" not in public


def test_internal_changelog_retains_detailed_engineering_record_and_versions_match():
    public = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    technical = (ROOT / "CHANGELOG.dev.md").read_text(encoding="utf-8")
    assert _versions(public) == _versions(technical)
    assert _versions(public)[:5] == ["v1.3.3", "v1.3.2", "v1.3.1", "v1.3.0", "v1.2.2"]
    assert len(_versions(public)) == 17
    for required in ("relay.yml", "schedule_relay.py", "_update_daily_stats", "getScopedDailyFlow", "surge_by_category_source", "desk-orb", "自动化测试", "203", "pytest"):
        assert required in technical, required
    # 技术日志不进入静态站点对外 API；公开构建只读取公开版
    build = (ROOT / "scripts/build_static.py").read_text(encoding="utf-8")
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'ROOT / "CHANGELOG.md"' in build and 'os.path.join(BASE_DIR, "CHANGELOG.md")' in app
    assert "CHANGELOG.dev.md" not in build and "CHANGELOG.dev.md" not in app
