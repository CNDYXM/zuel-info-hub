"""验证 UTC cron、错峰备用触发与轻量门控在 workflow 中的接线。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "pages.yml"


def _workflow_text():
    return WORKFLOW_PATH.read_text(encoding="utf-8")


def _cron_fields():
    text = _workflow_text()
    crons = re.findall(r"^\s*-\s*cron:\s*['\"]([^'\"]+)['\"]", text, re.M)
    fields = [cron.split() for cron in crons]
    assert all(len(entry) == 5 for entry in fields)
    return fields


def _expand_values(spec, minimum, maximum):
    values = set()
    for part in spec.split(","):
        if "-" in part:
            start, end = map(int, part.split("-"))
            assert minimum <= start <= end <= maximum
            values.update(range(start, end + 1))
        else:
            value = int(part)
            assert minimum <= value <= maximum
            values.add(value)
    return values


def test_schedule_has_primary_and_two_off_peak_backups_for_every_target_hour():
    entries = _cron_fields()
    assert len(entries) == 3

    minute_sets = [_expand_values(entry[0], 0, 59) for entry in entries]
    assert minute_sets == [{0}, {20}, {40}]
    assert all(entry[2:] == ["*", "*", "*"] for entry in entries)

    expected_utc_hours = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 13, 15, 17, 19, 21, 23}
    for entry in entries:
        assert _expand_values(entry[1], 0, 23) == expected_utc_hours

    # 每个目标整点都有 :00/:20/:40 三次机会；相邻触发至少间隔 20 分钟，远高于 GitHub 的 5 分钟下限。
    all_minutes = sorted(minute for minutes in minute_sets for minute in minutes)
    assert all_minutes == [0, 20, 40]
    gaps = [b - a for a, b in zip(all_minutes, all_minutes[1:])] + [60 - all_minutes[-1]]
    assert min(gaps) >= 20
    assert sum(len(minutes) * len(expected_utc_hours) for minutes in minute_sets) == 51

    # GitHub cron 按 UTC；北京时间 = UTC+8，跨日的 UTC 17/19/21/23 对应次日凌晨 01/03/05/07。
    beijing_hours = {(hour + 8) % 24 for hour in expected_utc_hours}
    expected_targets = {1, 3, 5, 7} | set(range(8, 18)) | {19, 21, 23}
    assert beijing_hours == expected_targets
    assert len(expected_targets) == 17

    from scripts.schedule_gate import TARGET_HOURS

    assert set(TARGET_HOURS) == expected_targets


def test_schedule_documentation_matches_workflow():
    workflow = _workflow_text()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "'0 0-9,11,13,15,17,19,21,23 * * *'" in workflow
    assert "UTC `0 0-9,11,13,15,17,19,21,23 * * *`" in readme
    for hm in ("01:00", "03:00", "05:00", "07:00", "08:00", "17:00", "19:00", "21:00", "23:00"):
        assert hm in readme
    assert "每天 17 次" in readme


def test_gate_runs_before_build_and_only_false_skips_scheduled_builds():
    workflow = _workflow_text()
    gate_at = workflow.index("\n  gate:\n")
    build_at = workflow.index("\n  build:\n")
    deploy_at = workflow.index("\n  deploy:\n")
    assert gate_at < build_at < deploy_at
    gate_block = workflow[gate_at:build_at]
    build_block = workflow[build_at:deploy_at]

    # 只读、轻量、独立门控：不安装依赖、不运行抓取，只在检出后调用标准库脚本。
    assert "timeout-minutes: 5" in gate_block
    assert "permissions:\n      contents: read" in gate_block
    assert "sparse-checkout: scripts/schedule_gate.py" in gate_block
    assert "pip install" not in gate_block
    assert "outputs:\n      should_run: ${{ steps.gate.outputs.should_run }}" in gate_block
    assert "id: gate" in gate_block
    assert "EVENT_NAME: ${{ github.event_name }}" in gate_block
    assert "workflow_dispatch:" in workflow

    # 先写默认 true，再运行脚本；脚本异常由 || 分支告警，输出未被改成 false 时继续构建。
    default_at = gate_block.index('echo "should_run=true" >> "$GITHUB_OUTPUT"')
    script_at = gate_block.index('python3 scripts/schedule_gate.py --event-name "$EVENT_NAME"')
    fallback_at = gate_block.index("|| echo \"::warning::")
    assert default_at < script_at < fallback_at
    assert '--github-output "$GITHUB_OUTPUT"' in gate_block

    # 只有明确收到字符串 false 才跳过；门控失败、超时、无输出时表达式均为真（fail-open）。
    assert "needs: gate" in build_block
    assert "if: ${{ !cancelled() && needs.gate.outputs.should_run != 'false' }}" in build_block
    assert "needs: build" in workflow[deploy_at:]

    # 保留工作流级串行化：不取消正在进行的抓取/发布，只允许一个待运行实例。
    assert "concurrency:\n  group: github-pages\n  cancel-in-progress: false" in workflow


def test_workflow_self_heals_browser_dependencies_and_crawl_without_apt_by_default():
    workflow = _workflow_text()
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
