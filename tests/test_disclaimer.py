"""声明与说明页、开源许可与右侧固定栏的回归测试。"""
from pathlib import Path

import app as web

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_disclaimer_route_renders_complete_rigorous_statement():
    client = web.app.test_client()
    response = client.get("/disclaimer")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "<title>声明与说明 · 晓观潮</title>" in html
    for heading in ("项目性质与定位", "服务内容与信息边界", "信息来源与知识产权", "抓取与访问原则", "个人信息与隐私保护", "准确性与免责说明", "用户使用规范", "开源许可、变更与联系"):
        assert heading in html, heading
    for key in ("非官方、非营利的个人开源项目", "不存在隶属、授权、合作或背书关系", "以来源网站原始发布为准", "不提供新闻采编", "不获取或保存任何访问凭据", "sessionStorage", "GitHub Issues", "MIT License", "v1.6.0", "江渡秋", "2026-12-27"):
        assert key in html, key
    assert html.count("class=\"statement-section\"") == 8
    assert 'id="btnTheme"' in html and 'onclick="toggleTheme()"' in html and 'aria-label="切换深色或浅色模式"' in html
    assert 'href="/"' in html and 'href="/changelog"' in html
    # 外部链接仅作为联系渠道，不加载任何外部脚本/样式/字体
    assert '<script src="https://' not in html and '<link rel="stylesheet" href="https://' not in html
    assert "fonts.googleapis" not in html and "cdn.jsdelivr" not in html


def test_footer_statement_entry_on_home_changelog_and_static_assets():
    index_css = _read("static/css/index.css")
    footer_css = _read("static/css/changelog.css")
    disclaimer_css = _read("static/css/disclaimer.css")
    js = _read("static/js/disclaimer.js")
    # 三个页脚的可点击链接统一使用金色、无下划线；浅色用深琥珀金、深色用明亮浅金，日夜各自保证可读性
    index_footer = index_css.split(".footer a {", 1)[1].split("}", 1)[0]
    assert "color: var(--footer-link);" in index_footer and "text-decoration: none;" in index_footer and "border: none;" in index_footer
    assert "--footer-link: #7d5a20;" in index_css and "--footer-link-hover: #6f501b;" in index_css
    assert "--footer-link: #d4b96a;" in index_css and "--footer-link-hover: #ecd28f;" in index_css
    assert ".footer-divider" in index_css
    index_footer_block = index_css.split("/* ── Toast", 1)[0].split(".footer a:hover", 1)[1][:220]
    assert "text-decoration: underline" not in index_footer_block and "opacity:" not in index_footer_block
    assert "color: var(--footer-link-hover);" in index_footer_block
    assert ".footer .footer-statement" not in index_css and "footer-statement:hover" not in index_css
    assert ".footer-statement { color: var(--footer-link); text-decoration: none; border: none; padding: 0;" in footer_css
    assert "--footer-link: #7d5a20;" in footer_css and "--footer-link: #d4b96a;" in footer_css
    assert "border-bottom" not in footer_css.split(".footer {", 1)[1].split("/* ── 加载", 1)[0]
    disclaimer_footer = disclaimer_css.split(".footer-links a {", 1)[1].split("}", 1)[0]
    assert "color: var(--footer-link);" in disclaimer_footer and "text-decoration: none;" in disclaimer_footer and "border: none;" in disclaimer_footer
    assert "--footer-link: #7d5a20;" in disclaimer_css and "--footer-link: #d4b96a;" in disclaimer_css
    assert '.footer-links span[aria-current="page"] { color: var(--ink-faint); font-weight: 400; }' in disclaimer_css
    assert "opacity: 0.76" not in disclaimer_css and "border-bottom" not in disclaimer_css.split(".footer-links {", 1)[1].split(".footer-meta", 1)[0]
    for token in ("rise-in", "theme-pop", "statement-hero", "statement-section", "toc a.active", "@media print"):
        assert token in disclaimer_css, token
    assert "prefers-reduced-motion" not in disclaimer_css
    for token in ("zuel-theme", "toggleTheme", "initTocSpy", "aria-current", "requestAnimationFrame", "document.documentElement.setAttribute('data-theme'"):
        assert token in js, token


def test_project_has_real_mit_license_file_and_github_can_detect_it():
    text = _read("LICENSE")
    assert text.startswith("MIT License")
    assert "Copyright (c) 2026 江渡秋" in text
    assert "Permission is hereby granted, free of charge" in text
    assert 'THE SOFTWARE IS PROVIDED "AS IS"' in text
    assert "MIT · 江渡秋" in _read("README.md")


def test_desktop_right_panel_is_truly_fixed_and_scrolls_internally_only_when_short():
    css = _read("static/css/index.css")
    panel = css.split(".right-panel {", 1)[1].split("}", 1)[0]
    for token in ("position: fixed;", "top: 170px;", "right: max(32px, calc((100% - 1280px) / 2 + 32px));", "width: 260px;", "max-height: calc(100vh - 240px);", "overflow-y: auto;", "overscroll-behavior: contain;", "z-index: 80;"):
        assert token in panel, token
    assert "position: sticky" not in panel
    assert ".right-panel .panel-card:last-child { margin-bottom: 0; }" in css
    mobile = css.split("@media (max-width: 900px) {", 1)[1]
    assert ".right-panel { display: none; }" in mobile
