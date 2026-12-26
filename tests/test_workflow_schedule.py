"""验证 GitHub Actions 的 UTC cron 精确对应指定的北京时间表。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _cron_fields():
    text = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    crons = re.findall(r"^\s*-\s*cron:\s*['\"]([^'\"]+)['\"]", text, re.M)
    assert len(crons) == 1
    minute, hour, dom, month, dow = crons[0].split()
    return minute, hour, dom, month, dow


def _expand_hours(spec):
    values = set()
    for part in spec.split(","):
        if "-" in part:
            start, end = map(int, part.split("-"))
            values.update(range(start, end + 1))
        else:
            values.add(int(part))
    return values


def test_schedule_is_beijing_odd_nights_business_hours_and_evening_slots():
    minute, hour_spec, dom, month, dow = _cron_fields()
    assert minute == "0" and dom == month == dow == "*"
    utc_hours = _expand_hours(hour_spec)
    assert utc_hours == {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 13, 15, 17, 19, 21, 23}
    # GitHub cron 按 UTC；北京时间 = UTC+8，跨日的 UTC 17/19/21/23 对应次日凌晨 01/03/05/07
    beijing_hours = {(h + 8) % 24 for h in utc_hours}
    expected = {1, 3, 5, 7} | set(range(8, 18)) | {19, 21, 23}
    assert beijing_hours == expected
    assert len(utc_hours) == 17


def test_schedule_documentation_matches_workflow():
    workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "'0 0-9,11,13,15,17,19,21,23 * * *'" in workflow
    assert "UTC `0 0-9,11,13,15,17,19,21,23 * * *`" in readme
    for hm in ("01:00", "03:00", "05:00", "07:00", "08:00", "17:00", "19:00", "21:00", "23:00"):
        assert hm in readme
    assert "每天 17 次" in readme


def test_workflow_self_heals_browser_dependencies_and_crawl_without_apt_by_default():
    workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    spider = (ROOT / "spiders" / "zuel_spider.py").read_text(encoding="utf-8")
    probe = (ROOT / "scripts" / "check_browser.py").read_text(encoding="utf-8")
    # 主路径：先自检运行器预装 Chrome，通过后写入 PLAYWRIGHT_CHANNEL=chrome；不为定时任务无条件跑 apt
    assert "python scripts/check_browser.py chrome" in workflow
    assert 'echo "PLAYWRIGHT_CHANNEL=chrome" >> "$GITHUB_ENV"' in workflow
    assert "timeout-minutes: 25" in workflow
    # 回退一：仅下载自带 Chromium，不调用 apt；回退二：有单次超时上限的依赖安装重试
    assert "timeout --kill-after=15s 180s python -m playwright install chromium" in workflow
    assert "timeout --kill-after=15s 240s python -m playwright install --with-deps chromium" in workflow
    assert "for attempt in 1 2 3; do" in workflow
    assert "python scripts/check_browser.py bundled" in workflow
    assert workflow.count("python scripts/check_browser.py bundled") == 2
    assert "timeout-minutes: 17" in workflow
    # 巡览自身健康失败/临时网络错误自动再试一次，仍失败才让 job 失败并保留线上旧版本
    assert "for attempt in 1 2; do" in workflow and "10 秒后自动重试巡览" in workflow
    assert "if python scripts/crawl.py; then" in workflow
    assert workflow.index("运行自动化测试") < workflow.index("准备抓取浏览器") < workflow.index("定时巡览并写入近期文章") < workflow.index("导出静态站点")
    # 爬虫按环境变量选择预装 Chrome；本地默认仍使用自带 Chromium；自检会真实启动并渲染页面
    assert 'os.environ.get("PLAYWRIGHT_CHANNEL", "")' in spider
    assert 'launch_options["channel"] = browser_channel' in spider
    assert "await pw.chromium.launch(**launch_options)" in spider
    assert "async_playwright()" in probe and "page.set_content" in probe and "await page.title()" in probe and "await browser.close()" in probe
    assert "预装" in readme and "只下载浏览器二进制" in workflow and "自动回退" in readme
