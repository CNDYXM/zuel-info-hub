"""把首页、更新日志与近期文章导出为纯静态站点，供 GitHub Pages 托管。"""

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flask import render_template  # noqa: E402

import app as web  # noqa: E402
from config import CATEGORY_META, SOURCES, REGULATION_META, SOURCE_GROUPS  # noqa: E402
from storage import atomic_write_json, atomic_write_text  # noqa: E402
from timeutils import now_local  # noqa: E402


def build(output_dir):
    out = Path(output_dir).resolve()
    if out == ROOT or out == ROOT.parent or out == Path(out.anchor):
        raise SystemExit(f"拒绝清空不安全的输出目录: {out}")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "api").mkdir()
    (out / ".nojekyll").write_text("", encoding="utf-8")

    static_src = ROOT / "static"
    if not static_src.is_dir() or not (static_src / "vendor" / "marked.min.js").exists():
        raise SystemExit("缺少 static/vendor/marked.min.js，无法构建离线更新日志页")
    shutil.copytree(static_src, out / "static")

    now = now_local()
    raw = web.load_articles()
    recent = web.get_recent_articles(now=now)
    flags = web.get_data_flags(now)
    regulations = web.load_regulations()
    regulation_meta = web.get_regulation_meta()

    articles_payload = dict(flags)
    articles_payload.update({
        "articles": recent,
        "total": len(recent),
        "recent_total": len(recent),
        "cached_total": len(raw),
        "daily": web.get_daily_stats(now),
        "regulations_total": len(regulations),
    })
    atomic_write_json(out / "api" / "articles", articles_payload)
    atomic_write_json(out / "api" / "regulations", {
        "regulations": regulations,
        "total": len(regulations),
        "sources": sorted({a.get("source") for a in regulations if a.get("source")}),
        "last_update": regulation_meta.get("last_success"),
        "category": REGULATION_META.get("title", "规章制度"),
        "meta": REGULATION_META,
    })

    sources = {}
    for s in SOURCES:
        sources.setdefault(s["category"], []).append(s["name"])
    atomic_write_json(out / "api" / "sources", sources)

    changelog_path = ROOT / "CHANGELOG.md"
    changelog_text = changelog_path.read_text(encoding="utf-8") if changelog_path.exists() else "# 晓观潮\n\n更新日志待书。\n"
    atomic_write_text(out / "api" / "changelog", changelog_text)

    with web.app.app_context():
        index_html = render_template(
            "index.html",
            version=web.APP_VERSION,
            author=web.APP_AUTHOR,
            category_meta=CATEGORY_META,
            static_mode=True,
            api_base="api",
            asset_prefix="static",
            changelog_url="changelog.html",
            disclaimer_url="disclaimer.html",
            regulations_url="regulations.html",
            regulations_meta=REGULATION_META,
            source_groups=SOURCE_GROUPS,
        )
        regulations_html = render_template(
            "regulations.html",
            version=web.APP_VERSION,
            author=web.APP_AUTHOR,
            regulations_meta=REGULATION_META,
            static_mode=True,
            api_base="api",
            asset_prefix="static",
            home_url="index.html",
            changelog_url="changelog.html",
            regulations_url="regulations.html",
            disclaimer_url="disclaimer.html",
        )
        changelog_html = render_template(
            "changelog.html",
            version=web.APP_VERSION,
            author=web.APP_AUTHOR,
            static_mode=True,
            api_base="api",
            asset_prefix="static",
            home_url="index.html",
            changelog_url="changelog.html",
            regulations_url="regulations.html",
            disclaimer_url="disclaimer.html",
        )
        disclaimer_html = render_template(
            "disclaimer.html",
            version=web.APP_VERSION,
            author=web.APP_AUTHOR,
            updated=web.DECLARATION_UPDATED,
            static_mode=True,
            asset_prefix="static",
            home_url="index.html",
            changelog_url="changelog.html",
            regulations_url="regulations.html",
            disclaimer_url="disclaimer.html",
        )
    atomic_write_text(out / "index.html", index_html)
    atomic_write_text(out / "regulations.html", regulations_html)
    atomic_write_text(out / "changelog.html", changelog_html)
    atomic_write_text(out / "disclaimer.html", disclaimer_html)
    return {"output": str(out), "articles": len(recent), "regulations": len(regulations), "is_stale": flags["is_stale"]}


def main():
    parser = argparse.ArgumentParser(description="构建晓观潮静态站点")
    parser.add_argument("--output", default=str(ROOT / "dist"), help="输出目录，默认 dist")
    args = parser.parse_args()
    result = build(args.output)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
