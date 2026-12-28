"""巡览接力调度：长班次守候北京时间目标档，派发 pages.yml，并在交班时自续 relay.yml。"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# 中国不使用夏令时；固定 UTC+8，不依赖运行器本地时区。
BEIJING = timezone(timedelta(hours=8), "Asia/Shanghai")
# 与 pages.yml / schedule_gate.py 的目标档一致：01、03、05、07，08–17，19、21、23。
TARGET_HOURS = (1, 3, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 21, 23)
API_BASE = "https://api.github.com"
API_VERSION = "2022-11-28"
PAGES_WORKFLOW = "pages.yml"
RELAY_WORKFLOW = "relay.yml"
DEFAULT_REF = "master"
USER_AGENT = "zuel-info-hub-patrol-relay/1.0"
# 5.5h = 330 分钟；workflow 的 timeout-minutes: 355 留出 25 分钟给检出与交接重试。
SHIFT_SECONDS = 19800
WAIT_SLICE_SECONDS = 30.0
STOP_POLL_SECONDS = 0.25
REQUEST_TIMEOUT_SECONDS = 10.0
# 首次之外的重试次数：pages 共 3 次尝试，relay 交接共 4 次尝试（重试 3 次）。
PAGES_DISPATCH_RETRIES = 2
RELAY_DISPATCH_RETRIES = 3
RETRY_DELAY_SECONDS = 5.0
_REPOSITORY_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_REF_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
_WORKFLOW_FILES = frozenset({PAGES_WORKFLOW, RELAY_WORKFLOW})


class StopEvent(Protocol):
    def set(self) -> None: ...

    def is_set(self) -> bool: ...


class StopFlag:
    """无锁停止标志：只做属性赋值，可由 Python 信号处理器安全置位。"""

    def __init__(self) -> None:
        self._requested = False

    def set(self) -> None:
        self._requested = True

    def is_set(self) -> bool:
        return self._requested


class DispatchStatusError(Exception):
    def __init__(self, status: int | None):
        self.status = status
        super().__init__(f"HTTP {status}")


@dataclass(frozen=True)
class DispatchResult:
    workflow: str
    ok: bool
    attempts: int
    error: str | None = None


@dataclass(frozen=True)
class ShiftResult:
    reason: str
    patrol_dispatched: int
    patrol_failed: int
    handoff: DispatchResult


def _default_log(message: str) -> None:
    print(message, flush=True)


def _require_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("时间必须带时区")
    return value


def _to_beijing(value: datetime) -> datetime:
    return _require_aware(value).astimezone(BEIJING)


def beijing_now() -> datetime:
    return datetime.now(BEIJING)


def _format_time(value: datetime) -> str:
    return _to_beijing(value).strftime("%Y-%m-%d %H:%M:%S")


def next_target(now: datetime) -> datetime:
    """返回严格晚于 now 的下一个北京时间目标整点。"""
    local_now = _to_beijing(now)
    for days_ahead in (0, 1):
        day = local_now.date() + timedelta(days=days_ahead)
        for hour in TARGET_HOURS:
            candidate = datetime(day.year, day.month, day.day, hour, tzinfo=BEIJING)
            if candidate > local_now:
                return candidate
    raise AssertionError("目标小时非空，两天内必有下一个目标档")


def seconds_until(target: datetime, now: datetime) -> float:
    """返回到目标时刻的秒数；已到或已过返回 0。"""
    return max(0.0, (_require_aware(target) - _require_aware(now)).total_seconds())


def parse_repository(value: str) -> tuple[str, str]:
    if not isinstance(value, str) or _REPOSITORY_RE.fullmatch(value) is None:
        raise ValueError("GITHUB_REPOSITORY 必须为 owner/repo")
    owner, repo = value.split("/", 1)
    if owner in {".", ".."} or repo in {".", ".."}:
        raise ValueError("GITHUB_REPOSITORY 必须为 owner/repo")
    return owner, repo


def validate_ref(ref: str) -> str:
    if (
        not isinstance(ref, str)
        or not ref
        or len(ref) > 255
        or _REF_RE.fullmatch(ref) is None
    ):
        raise ValueError("GITHUB_REF_NAME 格式无效")
    return ref


def parse_wake_now(value: str | None) -> bool:
    """仅显式 true 开启启动即时派发；未传或其它值保持原有守候行为。"""
    return isinstance(value, str) and value.strip().lower() == "true"


def _validate_token(token: str) -> None:
    if (
        not isinstance(token, str)
        or not token
        or any(ord(char) < 32 or ord(char) == 127 for char in token)
    ):
        raise ValueError("GITHUB_TOKEN 缺失或格式无效")


def dispatch_url(owner_repo: str, workflow: str) -> str:
    owner, repo = parse_repository(owner_repo)
    if workflow not in _WORKFLOW_FILES:
        raise ValueError("不支持的工作流文件")
    return (
        f"{API_BASE}/repos/{owner}/{repo}/actions/workflows/{workflow}/dispatches"
    )


def _describe_exception(exc: BaseException) -> str:
    # 只输出异常类型/HTTP 状态，绝不拼接请求头或异常文本，避免令牌进入日志。
    if isinstance(exc, DispatchStatusError):
        return f"HTTP {exc.status}"
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, URLError):
        return f"URLError/{type(exc.reason).__name__}"
    return type(exc).__name__


def post_workflow_dispatch(
    owner_repo: str,
    token: str,
    ref: str,
    workflow: str,
    *,
    opener: Callable[..., Any] = urlopen,
    timeout: float = REQUEST_TIMEOUT_SECONDS,
) -> None:
    """调用 Actions REST API 创建 workflow_dispatch 事件，成功返回 None，失败抛错。"""
    _validate_token(token)
    validate_ref(ref)
    url = dispatch_url(owner_repo, workflow)
    payload = json.dumps(
        {"ref": ref}, ensure_ascii=True, separators=(",", ":")
    ).encode("utf-8")
    request = Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with opener(request, timeout=timeout) as response:
        status = getattr(response, "status", None)
        if status is None:
            getcode = getattr(response, "getcode", None)
            status = getcode() if callable(getcode) else None
    if not isinstance(status, int) or not 200 <= status < 300:
        raise DispatchStatusError(status)


def _wait(
    seconds: float,
    *,
    stop_event: StopEvent | None,
    sleep: Callable[[float], None] | None,
) -> None:
    if seconds <= 0:
        return
    if sleep is not None:
        sleep(seconds)
    elif stop_event is None:
        time.sleep(seconds)
    else:
        # 不用 Event.wait：信号处理器若重入 Event.set 的持锁窗口可能自锁。
        # 无锁标志配合 0.25s 轮询，在终止信号到达后最迟约一个轮询周期离开等待。
        end = time.monotonic() + seconds
        while not stop_event.is_set():
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(remaining, STOP_POLL_SECONDS))


def dispatch_with_retries(
    workflow: str,
    *,
    owner_repo: str,
    token: str,
    ref: str,
    opener: Callable[..., Any] = urlopen,
    retries: int = 0,
    retry_delay: float = RETRY_DELAY_SECONDS,
    timeout: float = REQUEST_TIMEOUT_SECONDS,
    log: Callable[[str], None] = _default_log,
    sleep: Callable[[float], None] | None = None,
    stop_event: StopEvent | None = None,
) -> DispatchResult:
    if retries < 0:
        raise ValueError("retries 不能为负数")
    total = retries + 1
    for attempt in range(1, total + 1):
        try:
            post_workflow_dispatch(
                owner_repo,
                token,
                ref,
                workflow,
                opener=opener,
                timeout=timeout,
            )
        except Exception as exc:
            error = _describe_exception(exc)
            if attempt >= total:
                log(
                    f"[relay] 警告：派发 {workflow} 失败（第 {attempt}/{total} 次尝试，{error}），"
                    "重试已用尽。"
                )
                return DispatchResult(workflow, False, attempt, error)
            if stop_event is not None and stop_event.is_set():
                log(
                    f"[relay] 警告：派发 {workflow} 失败（第 {attempt}/{total} 次尝试，{error}）；"
                    "收到终止信号，不再重试。"
                )
                return DispatchResult(workflow, False, attempt, "stop_requested")
            log(
                f"[relay] 警告：派发 {workflow} 失败（第 {attempt}/{total} 次尝试，{error}），"
                f"{retry_delay:g}s 后重试。"
            )
            _wait(retry_delay, stop_event=stop_event, sleep=sleep)
            if stop_event is not None and stop_event.is_set():
                log(f"[relay] 收到终止信号，停止重试 {workflow}。")
                return DispatchResult(workflow, False, attempt, "stop_requested")
        else:
            log(f"[relay] 已派发 {workflow}（第 {attempt}/{total} 次尝试）。")
            return DispatchResult(workflow, True, attempt, None)
    raise AssertionError("循环必定返回")


def run_shift(
    owner_repo: str,
    token: str,
    ref: str = DEFAULT_REF,
    *,
    now: Callable[[], datetime] = beijing_now,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] | None = None,
    opener: Callable[..., Any] = urlopen,
    stop_event: StopEvent | None = None,
    wake_now: bool = False,
    shift_seconds: float = SHIFT_SECONDS,
    retry_delay: float = RETRY_DELAY_SECONDS,
    request_timeout: float = REQUEST_TIMEOUT_SECONDS,
    log: Callable[[str], None] = _default_log,
) -> ShiftResult:
    """运行一个长班次：目标整点派发 pages；wake_now 为真时启动先即时派发一次；到点或终止后交接一次。"""
    if shift_seconds <= 0:
        raise ValueError("shift_seconds 必须大于 0")
    parse_repository(owner_repo)
    _validate_token(token)
    validate_ref(ref)

    start_wall = _to_beijing(now())
    start_mono = float(monotonic())
    deadline = start_mono + float(shift_seconds)
    slot = next_target(start_wall)
    log(
        f"[relay] 启动：ref={ref}，班次 {shift_seconds:g}s，"
        f"wake_now={'true' if wake_now else 'false'}，"
        f"下一目标档 {_format_time(slot)}。"
    )

    patrol_dispatched = 0
    patrol_failed = 0
    reason = "shift_end"
    wake_pending = bool(wake_now)

    def dispatch_pages() -> DispatchResult:
        return dispatch_with_retries(
            PAGES_WORKFLOW,
            owner_repo=owner_repo,
            token=token,
            ref=ref,
            opener=opener,
            retries=PAGES_DISPATCH_RETRIES,
            retry_delay=retry_delay,
            timeout=request_timeout,
            log=log,
            sleep=sleep,
            stop_event=stop_event,
        )

    while True:
        if stop_event is not None and stop_event.is_set():
            reason = "stop_requested"
            break

        if wake_pending:
            wake_pending = False
            log(f"[relay] wake_now=true：启动后立即派发一次 {PAGES_WORKFLOW}。")
            outcome = dispatch_pages()
            if outcome.ok:
                patrol_dispatched += 1
            else:
                patrol_failed += 1
                if stop_event is not None and stop_event.is_set():
                    reason = "stop_requested"
                    break
                log(
                    f"[relay] 警告：启动即时派发 {PAGES_WORKFLOW} 未成功"
                    f"（{outcome.error}），继续守候下一目标档。"
                )
            if stop_event is not None and stop_event.is_set():
                reason = "stop_requested"
                break

        mono_now = float(monotonic())
        wall_now = _to_beijing(now())

        if slot <= wall_now:
            log(f"[relay] 到达目标档 {_format_time(slot)}，派发 {PAGES_WORKFLOW}。")
            outcome = dispatch_pages()
            if outcome.ok:
                patrol_dispatched += 1
            else:
                patrol_failed += 1
                if stop_event is not None and stop_event.is_set():
                    reason = "stop_requested"
                    break
                log(
                    f"[relay] 警告：目标档 {_format_time(slot)} 的 {PAGES_WORKFLOW} 派发未成功"
                    f"（{outcome.error}），不阻塞后续目标档。"
                )
            if stop_event is not None and stop_event.is_set():
                reason = "stop_requested"
                break
            # 以刚处理过的档位与当前 wall clock 的较大者为基准，时钟回拨也不会重复同一档。
            slot = next_target(max(slot, _to_beijing(now())))
            continue

        if mono_now >= deadline:
            reason = "shift_end"
            break

        wait_seconds = min(
            seconds_until(slot, wall_now),
            deadline - mono_now,
            WAIT_SLICE_SECONDS,
        )
        if wait_seconds <= 0:
            continue
        _wait(wait_seconds, stop_event=stop_event, sleep=sleep)

    if stop_event is not None and stop_event.is_set():
        reason = "stop_requested"
    if reason == "stop_requested":
        log("[relay] 收到终止信号，尝试立即派发下一班后退出。")
    else:
        log("[relay] 班次时长已到，派发下一班后退出。")

    handoff = dispatch_with_retries(
        RELAY_WORKFLOW,
        owner_repo=owner_repo,
        token=token,
        ref=ref,
        opener=opener,
        retries=RELAY_DISPATCH_RETRIES,
        retry_delay=retry_delay,
        timeout=request_timeout,
        log=log,
        sleep=sleep,
        stop_event=None,
    )
    if handoff.ok:
        log(f"[relay] 交接成功（第 {handoff.attempts} 次尝试），当前进程退出。")
    else:
        log(
            f"[relay] 错误：交接失败（{handoff.error}），已重试 {RELAY_DISPATCH_RETRIES} 次；"
            "等待自救 schedule 或人工 seed。"
        )
    return ShiftResult(
        reason=reason,
        patrol_dispatched=patrol_dispatched,
        patrol_failed=patrol_failed,
        handoff=handoff,
    )


def install_stop_handlers(stop_event: StopEvent) -> dict[int, Any]:
    def request_stop(signum: int, frame: Any) -> None:
        # 只置停止标志，不在信号处理器里发网络请求；主循环会在安全点完成交接。
        stop_event.set()

    previous: dict[int, Any] = {}
    for signum in (signal.SIGTERM, signal.SIGINT):
        previous[signum] = signal.getsignal(signum)
        signal.signal(signum, request_stop)
    return previous


def restore_stop_handlers(previous: dict[int, Any]) -> None:
    for signum, handler in previous.items():
        signal.signal(signum, handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="巡览接力调度班次")
    parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN", "")
    owner_repo = os.environ.get("GITHUB_REPOSITORY", "")
    ref = os.environ.get("GITHUB_REF_NAME", DEFAULT_REF) or DEFAULT_REF
    wake_now = parse_wake_now(os.environ.get("WAKE_NOW"))
    try:
        _validate_token(token)
        parse_repository(owner_repo)
        validate_ref(ref)
    except ValueError as exc:
        print(f"[relay] 配置错误：{exc}", flush=True)
        return 2

    stop_event = StopFlag()
    previous = install_stop_handlers(stop_event)
    try:
        result = run_shift(
            owner_repo,
            token,
            ref,
            stop_event=stop_event,
            wake_now=wake_now,
        )
    finally:
        restore_stop_handlers(previous)
    return 0 if result.handoff.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
