"""巡览调度门控：线上数据已覆盖最近目标档才跳过，其余情况一律执行。"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

# 中国不使用夏令时；固定 UTC+8，不依赖运行器本地时区。
BEIJING = timezone(timedelta(hours=8), "Asia/Shanghai")
# 与 pages.yml 的目标档一致：01、03、05、07，08–17，19、21、23（北京时间）。
TARGET_HOURS = (1, 3, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 21, 23)
DEFAULT_API_URL = "https://cndyxm.github.io/zuel-info-hub/api/articles"
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_FUTURE_SKEW = timedelta(minutes=5)
DEFAULT_TIMEOUT_SECONDS = 15.0
_LAST_UPDATE_RE = re.compile(
    r"(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2}) "
    r"(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2})"
)


@dataclass(frozen=True)
class GateDecision:
    should_run: bool
    reason: str
    target: datetime | None = None
    last_update: datetime | None = None


def _require_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("时间必须带时区")
    return value


def latest_target(now: datetime) -> datetime:
    """返回不晚于 now 的最近一个北京时间目标档。"""
    local_now = _require_aware(now).astimezone(BEIJING)
    candidates = []
    for days_ago in (0, 1):
        day = local_now.date() - timedelta(days=days_ago)
        candidates.extend(
            datetime(day.year, day.month, day.day, hour, tzinfo=BEIJING)
            for hour in TARGET_HOURS
        )
    return max(slot for slot in candidates if slot <= local_now)


def parse_last_update(value: object) -> datetime | None:
    """解析线上 API 的北京时间分钟串；缺失、格式异常或非法日期返回 None。"""
    if not isinstance(value, str):
        return None
    match = _LAST_UPDATE_RE.fullmatch(value)
    if match is None:
        return None
    try:
        return datetime(
            int(match["year"]),
            int(match["month"]),
            int(match["day"]),
            int(match["hour"]),
            int(match["minute"]),
            tzinfo=BEIJING,
        )
    except ValueError:
        return None


def build_request_url(api_url: str) -> str:
    # 普通缓存可用随机参数区分；GitHub Pages 的 CDN 可能忽略查询串，
    # 仍返回最多 10 分钟的旧副本，此时只会多跑一次构建，不会误跳过。
    parts = urlsplit(api_url)
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key != "_schedule_gate"
    ]
    query.append(("_schedule_gate", secrets.token_hex(8)))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def fetch_last_update(
    api_url: str = DEFAULT_API_URL,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    opener: Callable[..., Any] = urlopen,
) -> object:
    """读取线上静态 API 的 last_update；响应异常时抛错，由上层 fail-open。"""
    request = Request(
        build_request_url(api_url),
        headers={
            "Accept": "application/json",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "User-Agent": "zuel-info-hub-schedule-gate/1.0",
        },
        method="GET",
    )
    with opener(request, timeout=timeout) as response:
        status = getattr(response, "status", None)
        if status is not None and status != 200:
            raise ValueError(f"线上 API 返回 HTTP {status}")
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("线上 API 响应超过大小上限")
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("线上 API 的 JSON 顶层不是对象")
    return payload.get("last_update")


def decide(
    event_name: str,
    now: datetime,
    fetch: Callable[[], object],
) -> GateDecision:
    """仅当定时事件且线上成功时间覆盖最近目标档时返回 should_run=False。"""
    if event_name != "schedule":
        return GateDecision(True, f"事件 {event_name or '未知'} 不是 schedule，始终执行")

    local_now = _require_aware(now).astimezone(BEIJING)
    target = latest_target(local_now)
    try:
        raw_last_update = fetch()
    except Exception as exc:
        return GateDecision(
            True,
            f"读取线上 API 失败（{type(exc).__name__}），按 fail-open 执行",
            target=target,
        )

    last_update = parse_last_update(raw_last_update)
    if last_update is None:
        return GateDecision(
            True,
            "线上 last_update 缺失或格式无效，按 fail-open 执行",
            target=target,
        )
    # 极端错误的未来时间不能让门控长期停摆；小容差容纳运行器之间的时钟偏差。
    if last_update > local_now + MAX_FUTURE_SKEW:
        return GateDecision(
            True,
            "线上 last_update 晚于当前时间超过 5 分钟，按 fail-open 执行",
            target=target,
            last_update=last_update,
        )
    if last_update >= target:
        return GateDecision(
            False,
            "线上 last_update 已覆盖最近目标档，跳过定时构建",
            target=target,
            last_update=last_update,
        )
    return GateDecision(
        True,
        "线上 last_update 尚未覆盖最近目标档，执行构建",
        target=target,
        last_update=last_update,
    )


def write_github_output(path: str, decision: GateDecision) -> None:
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(f"should_run={'true' if decision.should_run else 'false'}\n")


def _format_time(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value is not None else "无"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="判断定时巡览是否已被线上成功数据覆盖")
    parser.add_argument("--event-name", default="", help="GitHub 事件名，仅 schedule 参与跳过")
    parser.add_argument("--api-url", default=DEFAULT_API_URL, help="线上静态 API 地址")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS, help="HTTP 超时秒数")
    parser.add_argument("--now", help="本地演练用：带时区的 ISO 8601 时间，默认取当前时刻")
    parser.add_argument("--github-output", help="写入 should_run=true/false 的 GITHUB_OUTPUT 文件")
    args = parser.parse_args(argv)

    try:
        now = datetime.fromisoformat(args.now) if args.now else datetime.now(BEIJING)
        now = _require_aware(now).astimezone(BEIJING)
        decision = decide(
            args.event_name,
            now,
            lambda: fetch_last_update(args.api_url, args.timeout),
        )
    except Exception as exc:
        # 门控只做优化；自身故障不能阻断巡览。
        now = datetime.now(BEIJING)
        decision = GateDecision(True, f"调度门控内部异常（{type(exc).__name__}），按 fail-open 执行")

    if args.github_output:
        try:
            write_github_output(args.github_output, decision)
        except Exception as exc:
            print(
                f"schedule-gate: 写入 GITHUB_OUTPUT 失败（{type(exc).__name__}），保留工作流默认值。",
                file=sys.stderr,
            )
            return 1

    print(
        "[schedule-gate] "
        f"event={args.event_name or 'unknown'} "
        f"beijing_now={now.isoformat(timespec='seconds')} "
        f"target={_format_time(decision.target)} "
        f"last_update={_format_time(decision.last_update)} "
        f"should_run={'true' if decision.should_run else 'false'} "
        f"reason={decision.reason}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
