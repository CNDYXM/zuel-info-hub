"""验证自续接力调度的目标档、REST 派发、重试交接、终止路径与 workflow 接线。"""
import json
import re
import signal
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

import pytest

from scripts import schedule_gate
from scripts import schedule_relay as relay

ROOT = Path(__file__).resolve().parents[1]
RELAY_WORKFLOW_PATH = ROOT / ".github" / "workflows" / "relay.yml"
TOKEN = "ghs_unit_test_secret_token_do_not_log_987654321"


def bj(year, month, day, hour, minute=0, second=0, microsecond=0):
    return datetime(
        year, month, day, hour, minute, second, microsecond, tzinfo=relay.BEIJING
    )


class FakeClock:
    def __init__(self, start):
        self.wall = start
        self.mono = 1000.0
        self.sleeps = []

    def now(self):
        return self.wall

    def monotonic(self):
        return self.mono

    def sleep(self, seconds):
        assert seconds > 0
        self.sleeps.append(seconds)
        self.wall += timedelta(seconds=seconds)
        self.mono += seconds


class FakeResponse:
    def __init__(self, status=204):
        self.status = status
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.closed = True
        return False


class RecordingOpener:
    def __init__(self, clock):
        self.clock = clock
        self.requests = []
        self.timeouts = []
        self.times = []
        self.responses = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        self.timeouts.append(timeout)
        self.times.append(self.clock.wall)
        response = FakeResponse(204)
        self.responses.append(response)
        return response

    @property
    def workflows(self):
        return [workflow_name(request) for request in self.requests]


def workflow_name(request):
    parts = urlsplit(request.full_url).path.split("/")
    assert parts[-1] == "dispatches"
    return parts[-2]


def run_default_shift(clock, opener, logs, **kwargs):
    return relay.run_shift(
        "CNDYXM/zuel-info-hub",
        TOKEN,
        "master",
        now=clock.now,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
        opener=opener,
        stop_event=kwargs.pop("stop_event", threading.Event()),
        log=logs.append,
        **kwargs,
    )


def test_schedule_constants_match_pages_and_fixed_beijing_time():
    assert relay.TARGET_HOURS == schedule_gate.TARGET_HOURS
    assert relay.TARGET_HOURS == (
        1, 3, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 21, 23
    )
    assert relay.BEIJING.utcoffset(None) == timedelta(hours=8)
    assert bj(2026, 1, 1, 12).utcoffset() == timedelta(hours=8)
    assert bj(2026, 7, 1, 12).utcoffset() == timedelta(hours=8)
    assert relay.SHIFT_SECONDS == 19800 == 330 * 60
    assert 355 * 60 - relay.SHIFT_SECONDS == 25 * 60 >= 20 * 60
    assert relay.PAGES_WORKFLOW == "pages.yml"
    assert relay.RELAY_WORKFLOW == "relay.yml"
    assert relay.DEFAULT_REF == "master"


@pytest.mark.parametrize(
    "now, expected",
    [
        (bj(2026, 12, 28, 0, 0), bj(2026, 12, 28, 1, 0)),
        (bj(2026, 12, 28, 0, 59, 59), bj(2026, 12, 28, 1, 0)),
        (bj(2026, 12, 28, 1, 0), bj(2026, 12, 28, 3, 0)),
        (bj(2026, 12, 28, 2, 59, 59, 999999), bj(2026, 12, 28, 3, 0)),
        (bj(2026, 12, 28, 7, 0), bj(2026, 12, 28, 8, 0)),
        (bj(2026, 12, 28, 8, 0, 0, 1), bj(2026, 12, 28, 9, 0)),
        (bj(2026, 12, 28, 14, 56), bj(2026, 12, 28, 15, 0)),
        (bj(2026, 12, 28, 15, 0), bj(2026, 12, 28, 16, 0)),
        (bj(2026, 12, 28, 17, 59, 59), bj(2026, 12, 28, 19, 0)),
        (bj(2026, 12, 28, 18, 0), bj(2026, 12, 28, 19, 0)),
        (bj(2026, 12, 28, 19, 0), bj(2026, 12, 28, 21, 0)),
        (bj(2026, 12, 28, 20, 0), bj(2026, 12, 28, 21, 0)),
        (bj(2026, 12, 28, 21, 0), bj(2026, 12, 28, 23, 0)),
        (bj(2026, 12, 28, 22, 30), bj(2026, 12, 28, 23, 0)),
        (bj(2026, 12, 28, 23, 0), bj(2026, 12, 29, 1, 0)),
        (bj(2026, 12, 28, 23, 59, 59, 999999), bj(2026, 12, 29, 1, 0)),
        (bj(2026, 12, 31, 23, 30), bj(2027, 1, 1, 1, 0)),
        (bj(2027, 1, 1, 0, 0, 1), bj(2027, 1, 1, 1, 0)),
        (bj(2028, 2, 28, 23, 59), bj(2028, 2, 29, 1, 0)),
        (bj(2028, 2, 29, 23, 59), bj(2028, 3, 1, 1, 0)),
    ],
)
def test_next_target_uses_beijing_schedule_across_midnight_and_year_boundaries(now, expected):
    result = relay.next_target(now)
    assert result == expected
    assert result.utcoffset() == timedelta(hours=8)
    assert result.minute == 0 and result.second == 0 and result.microsecond == 0


@pytest.mark.parametrize(
    "now, expected",
    [
        (datetime(2026, 12, 28, 7, 30, tzinfo=timezone.utc), bj(2026, 12, 28, 16, 0)),
        (datetime(2026, 12, 27, 16, 30, tzinfo=timezone.utc), bj(2026, 12, 28, 1, 0)),
        (
            datetime(2026, 12, 28, 2, 30, tzinfo=timezone(timedelta(hours=-5))),
            bj(2026, 12, 28, 16, 0),
        ),
    ],
)
def test_next_target_converts_aware_inputs_to_fixed_beijing_time(now, expected):
    assert relay.next_target(now) == expected


def test_time_helpers_reject_naive_datetimes():
    naive = datetime(2026, 12, 28, 14, 56)
    with pytest.raises(ValueError):
        relay.next_target(naive)
    with pytest.raises(ValueError):
        relay.seconds_until(bj(2026, 12, 28, 15, 0), naive)
    with pytest.raises(ValueError):
        relay.seconds_until(naive, bj(2026, 12, 28, 14, 56))


def test_seconds_until_handles_future_past_and_equal_in_any_timezone():
    now = bj(2026, 12, 28, 14, 56)
    target = bj(2026, 12, 28, 15, 0)
    assert relay.seconds_until(target, now) == 240.0
    assert relay.seconds_until(target, datetime(2026, 12, 28, 6, 56, tzinfo=timezone.utc)) == 240.0
    assert relay.seconds_until(target, target + timedelta(seconds=1)) == 0.0
    assert relay.seconds_until(target, target) == 0.0


@pytest.mark.parametrize("workflow", ["pages.yml", "relay.yml"])
def test_post_workflow_dispatch_builds_exact_request(workflow):
    calls = []
    response = FakeResponse(204)

    def opener(request, timeout):
        calls.append((request, timeout))
        return response

    assert (
        relay.post_workflow_dispatch(
            "CNDYXM/zuel-info-hub",
            TOKEN,
            "master",
            workflow,
            opener=opener,
            timeout=7.5,
        )
        is None
    )
    assert response.closed is True
    ((request, timeout),) = calls
    assert timeout == 7.5
    assert (
        request.full_url
        == f"https://api.github.com/repos/CNDYXM/zuel-info-hub/actions/workflows/{workflow}/dispatches"
    )
    assert request.get_method() == "POST"
    headers = {key.lower(): value for key, value in request.header_items()}
    assert headers["authorization"] == f"Bearer {TOKEN}"
    assert headers["accept"] == "application/vnd.github+json"
    assert headers["x-github-api-version"] == "2022-11-28"
    assert headers["user-agent"] == relay.USER_AGENT
    assert headers["content-type"] == "application/json"
    assert request.data == b'{"ref":"master"}'
    assert json.loads(request.data.decode("utf-8")) == {"ref": "master"}


@pytest.mark.parametrize("status", [200, 204])
def test_post_workflow_dispatch_accepts_success_statuses(status):
    relay.post_workflow_dispatch(
        "owner/repo",
        TOKEN,
        "master",
        "pages.yml",
        opener=lambda request, timeout: FakeResponse(status),
    )


def test_post_workflow_dispatch_rejects_non_2xx_without_leaking_token():
    def opener(request, timeout):
        return FakeResponse(403)

    with pytest.raises(relay.DispatchStatusError) as excinfo:
        relay.post_workflow_dispatch(
            "owner/repo", TOKEN, "master", "pages.yml", opener=opener
        )
    assert excinfo.value.status == 403
    assert TOKEN not in str(excinfo.value)


@pytest.mark.parametrize(
    "repo",
    ["", "noslash", "a/b/c", "own er/repo", "owner/repo?x=1", "owner/repo\n", "owner/.."],
)
def test_invalid_repository_is_rejected_before_network(repo):
    called = []

    def opener(request, timeout):
        called.append(True)
        return FakeResponse(204)

    with pytest.raises(ValueError):
        relay.post_workflow_dispatch(
            repo, TOKEN, "master", "pages.yml", opener=opener
        )
    assert called == []


@pytest.mark.parametrize("workflow", ["", "other.yml", "../pages.yml", "pages.yml/x"])
def test_unknown_workflow_is_rejected_before_network(workflow):
    called = []

    def opener(request, timeout):
        called.append(True)
        return FakeResponse(204)

    with pytest.raises(ValueError):
        relay.post_workflow_dispatch(
            "owner/repo", TOKEN, "master", workflow, opener=opener
        )
    assert called == []


@pytest.mark.parametrize("ref", ["", "master\n", "master\r\nX: y", " master", "a b"])
def test_invalid_ref_is_rejected_before_network(ref):
    called = []

    def opener(request, timeout):
        called.append(True)
        return FakeResponse(204)

    with pytest.raises(ValueError):
        relay.post_workflow_dispatch(
            "owner/repo", TOKEN, ref, "pages.yml", opener=opener
        )
    assert called == []


@pytest.mark.parametrize("token", ["", "abc\ndef", "abc\r\ndef", "abc\x00def"])
def test_invalid_token_is_rejected_without_echoing_it(token):
    called = []

    def opener(request, timeout):
        called.append(True)
        return FakeResponse(204)

    with pytest.raises(ValueError) as excinfo:
        relay.post_workflow_dispatch(
            "owner/repo", token, "master", "pages.yml", opener=opener
        )
    assert called == []
    if token:
        assert token not in str(excinfo.value)


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, False),
        ("", False),
        ("false", False),
        ("FALSE", False),
        ("0", False),
        ("yes", False),
        ("true", True),
        ("TRUE", True),
        (" true ", True),
    ],
)
def test_parse_wake_now_only_enables_on_explicit_true(value, expected):
    assert relay.parse_wake_now(value) is expected


def test_default_shift_triggers_every_target_then_hands_off_once_at_5_5_hours():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    opener = RecordingOpener(clock)
    logs = []

    result = run_default_shift(clock, opener, logs)

    assert opener.workflows == [
        "pages.yml",
        "pages.yml",
        "pages.yml",
        "pages.yml",
        "relay.yml",
    ]
    assert opener.times == [
        bj(2026, 12, 28, 15, 0),
        bj(2026, 12, 28, 16, 0),
        bj(2026, 12, 28, 17, 0),
        bj(2026, 12, 28, 19, 0),
        bj(2026, 12, 28, 20, 26),
    ]
    assert all(response.closed for response in opener.responses)
    assert result.reason == "shift_end"
    assert result.patrol_dispatched == 4
    assert result.patrol_failed == 0
    assert result.handoff.ok is True
    assert result.handoff.attempts == 1
    assert result.handoff.workflow == "relay.yml"
    assert 0 < len(clock.sleeps) and max(clock.sleeps) <= relay.WAIT_SLICE_SECONDS
    assert abs(sum(clock.sleeps) - relay.SHIFT_SECONDS) < 1e-6
    assert any("交接成功" in line for line in logs)
    assert any("wake_now=false" in line for line in logs)


def test_wake_now_defaults_to_false_with_no_startup_dispatch():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    opener = RecordingOpener(clock)
    logs = []

    result = run_default_shift(clock, opener, logs, shift_seconds=60)

    assert opener.workflows == ["relay.yml"]
    assert opener.times == [bj(2026, 12, 28, 14, 57)]
    assert result.reason == "shift_end"
    assert result.patrol_dispatched == 0
    assert result.patrol_failed == 0
    assert result.handoff.ok is True
    assert clock.sleeps == [30.0, 30.0]
    assert any("wake_now=false" in line for line in logs)


def test_wake_now_true_dispatches_once_immediately_then_resumes_normal_schedule():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    opener = RecordingOpener(clock)
    logs = []

    result = run_default_shift(clock, opener, logs, wake_now=True)

    assert opener.workflows == [
        "pages.yml",
        "pages.yml",
        "pages.yml",
        "pages.yml",
        "pages.yml",
        "relay.yml",
    ]
    assert opener.times == [
        bj(2026, 12, 28, 14, 56),
        bj(2026, 12, 28, 15, 0),
        bj(2026, 12, 28, 16, 0),
        bj(2026, 12, 28, 17, 0),
        bj(2026, 12, 28, 19, 0),
        bj(2026, 12, 28, 20, 26),
    ]
    assert result.reason == "shift_end"
    assert result.patrol_dispatched == 5
    assert result.patrol_failed == 0
    assert result.handoff.ok is True
    assert result.handoff.attempts == 1
    assert sum("启动后立即派发一次" in line for line in logs) == 1
    assert any("wake_now=true" in line for line in logs)
    assert abs(sum(clock.sleeps) - relay.SHIFT_SECONDS) < 1e-6


def test_wake_now_failure_warns_and_still_serves_next_target():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    pages_attempts = 0
    pages_times = []
    relay_times = []

    def opener(request, timeout):
        nonlocal pages_attempts
        if workflow_name(request) == "pages.yml":
            pages_attempts += 1
            pages_times.append(clock.wall)
            if pages_attempts <= 3:
                raise HTTPError(request.full_url, 500, f"token {TOKEN}", None, None)
        else:
            relay_times.append(clock.wall)
        return FakeResponse(204)

    logs = []
    result = run_default_shift(
        clock, opener, logs, wake_now=True, shift_seconds=600
    )

    assert pages_times == [
        bj(2026, 12, 28, 14, 56),
        bj(2026, 12, 28, 14, 56, 5),
        bj(2026, 12, 28, 14, 56, 10),
        bj(2026, 12, 28, 15, 0),
    ]
    assert relay_times == [bj(2026, 12, 28, 15, 6)]
    assert result.reason == "shift_end"
    assert result.patrol_dispatched == 1
    assert result.patrol_failed == 1
    assert result.handoff.ok is True
    printed = "\n".join(logs)
    assert "启动即时派发 pages.yml 未成功（HTTP 500），继续守候下一目标档" in printed
    assert "到达目标档 2026-12-28 15:00:00，派发 pages.yml" in printed
    assert "已派发 pages.yml（第 1/3 次尝试）" in printed
    assert "交接成功（第 1 次尝试）" in printed
    assert clock.sleeps.count(5.0) == 2
    assert TOKEN not in printed


def test_shift_ending_exactly_on_target_triggers_it_then_hands_off_once():
    clock = FakeClock(bj(2026, 12, 28, 14, 30))
    opener = RecordingOpener(clock)
    logs = []

    result = run_default_shift(clock, opener, logs, shift_seconds=1800)

    assert opener.workflows == ["pages.yml", "relay.yml"]
    assert opener.times == [bj(2026, 12, 28, 15, 0), bj(2026, 12, 28, 15, 0)]
    assert result.reason == "shift_end"
    assert result.patrol_dispatched == 1
    assert result.handoff.ok is True
    assert abs(sum(clock.sleeps) - 1800.0) < 1e-6


def test_target_after_shift_deadline_is_left_to_next_shift():
    clock = FakeClock(bj(2026, 12, 28, 14, 30))
    opener = RecordingOpener(clock)
    logs = []

    result = run_default_shift(clock, opener, logs, shift_seconds=1799)

    assert opener.workflows == ["relay.yml"]
    assert opener.times == [bj(2026, 12, 28, 14, 59, 59)]
    assert result.reason == "shift_end"
    assert result.patrol_dispatched == 0
    assert result.handoff.ok is True
    assert abs(sum(clock.sleeps) - 1799.0) < 1e-6


def test_shift_crossing_new_year_triggers_next_day_target():
    clock = FakeClock(bj(2026, 12, 31, 23, 30))
    opener = RecordingOpener(clock)
    logs = []

    result = run_default_shift(clock, opener, logs, shift_seconds=7200)

    assert opener.workflows == ["pages.yml", "relay.yml"]
    assert opener.times == [bj(2027, 1, 1, 1, 0), bj(2027, 1, 1, 1, 30)]
    assert result.patrol_dispatched == 1
    assert result.handoff.ok is True


def test_patrol_failure_retries_with_short_delay_and_continues_to_next_target():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    pages_times = []
    workflows = []
    failures = [500, 502]

    def opener(request, timeout):
        workflows.append(workflow_name(request))
        if workflows[-1] == "pages.yml":
            pages_times.append(clock.wall)
            if failures:
                code = failures.pop(0)
                raise HTTPError(request.full_url, code, f"token {TOKEN}", None, None)
        return FakeResponse(204)

    logs = []
    result = run_default_shift(clock, opener, logs, shift_seconds=7200)

    assert workflows == [
        "pages.yml",
        "pages.yml",
        "pages.yml",
        "pages.yml",
        "relay.yml",
    ]
    assert pages_times == [
        bj(2026, 12, 28, 15, 0),
        bj(2026, 12, 28, 15, 0, 5),
        bj(2026, 12, 28, 15, 0, 10),
        bj(2026, 12, 28, 16, 0),
    ]
    assert result.reason == "shift_end"
    assert result.patrol_dispatched == 2
    assert result.patrol_failed == 0
    assert result.handoff.ok is True
    assert result.handoff.attempts == 1
    assert logs.count(f"[relay] 警告：派发 pages.yml 失败（第 1/3 次尝试，HTTP 500），5s 后重试。") == 1
    assert logs.count(f"[relay] 警告：派发 pages.yml 失败（第 2/3 次尝试，HTTP 502），5s 后重试。") == 1
    assert clock.sleeps.count(5.0) == 2
    assert TOKEN not in "\n".join(logs)


def test_patrol_exhaustion_warns_and_still_serves_following_target():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    pages_attempts = 0
    pages_times = []
    relay_times = []

    def opener(request, timeout):
        nonlocal pages_attempts
        if workflow_name(request) == "pages.yml":
            pages_attempts += 1
            pages_times.append(clock.wall)
            if pages_attempts <= 3:
                raise HTTPError(request.full_url, 503, "unavailable", None, None)
        else:
            relay_times.append(clock.wall)
        return FakeResponse(204)

    logs = []
    result = run_default_shift(clock, opener, logs, shift_seconds=7200)

    assert pages_times == [
        bj(2026, 12, 28, 15, 0),
        bj(2026, 12, 28, 15, 0, 5),
        bj(2026, 12, 28, 15, 0, 10),
        bj(2026, 12, 28, 16, 0),
    ]
    assert relay_times == [bj(2026, 12, 28, 16, 56)]
    assert result.reason == "shift_end"
    assert result.patrol_dispatched == 1
    assert result.patrol_failed == 1
    assert result.handoff.ok is True
    assert clock.sleeps.count(5.0) == 2
    printed = "\n".join(logs)
    assert "警告" in printed and "HTTP 503" in printed
    assert "重试已用尽" in printed and "不阻塞后续目标档" in printed
    assert "已派发 pages.yml" in printed and "交接成功" in printed
    assert TOKEN not in printed


def test_patrol_retry_wait_is_aborted_by_stop_event_then_hands_off_once():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    stop_event = threading.Event()
    workflows = []
    base_sleep = clock.sleep

    def sleep(seconds):
        base_sleep(seconds)
        if workflows:
            stop_event.set()

    def opener(request, timeout):
        workflows.append(workflow_name(request))
        if workflows[-1] == "pages.yml":
            raise HTTPError(request.full_url, 500, "boom", None, None)
        return FakeResponse(204)

    logs = []
    result = relay.run_shift(
        "CNDYXM/zuel-info-hub",
        TOKEN,
        "master",
        now=clock.now,
        monotonic=clock.monotonic,
        sleep=sleep,
        opener=opener,
        stop_event=stop_event,
        log=logs.append,
    )

    assert workflows == ["pages.yml", "relay.yml"]
    assert result.reason == "stop_requested"
    assert result.patrol_dispatched == 0
    assert result.patrol_failed == 1
    assert result.handoff.ok is True
    assert result.handoff.attempts == 1
    assert clock.sleeps == [30.0] * 8 + [5.0]
    assert sum(clock.sleeps) == 245.0
    assert any("收到终止信号" in line for line in logs)


def test_pre_set_stop_event_dispatches_successor_immediately_without_pages():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    opener = RecordingOpener(clock)
    stop_event = threading.Event()
    stop_event.set()
    logs = []

    result = run_default_shift(clock, opener, logs, stop_event=stop_event)

    assert opener.workflows == ["relay.yml"]
    assert opener.times == [bj(2026, 12, 28, 14, 56)]
    assert clock.sleeps == []
    assert result.reason == "stop_requested"
    assert result.patrol_dispatched == 0
    assert result.handoff.ok is True
    assert any("收到终止信号" in line for line in logs)


def test_handoff_retries_three_times_and_succeeds_once():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    relay_times = []
    relay_failures = 2

    def opener(request, timeout):
        nonlocal relay_failures
        assert workflow_name(request) == "relay.yml"
        relay_times.append(clock.wall)
        if relay_failures:
            relay_failures -= 1
            raise URLError(f"temporary network failure with {TOKEN}")
        return FakeResponse(204)

    logs = []
    result = run_default_shift(clock, opener, logs, shift_seconds=60)

    assert relay_times == [
        bj(2026, 12, 28, 14, 57),
        bj(2026, 12, 28, 14, 57, 5),
        bj(2026, 12, 28, 14, 57, 10),
    ]
    assert clock.sleeps == [30.0, 30.0, 5.0, 5.0]
    assert result.reason == "shift_end"
    assert result.handoff.ok is True
    assert result.handoff.attempts == 3
    assert result.handoff.error is None
    printed = "\n".join(logs)
    assert "第 1/4 次尝试，URLError/str），5s 后重试" in printed
    assert "第 2/4 次尝试，URLError/str），5s 后重试" in printed
    assert "已派发 relay.yml（第 3/4 次尝试）" in printed
    assert "交接成功（第 3 次尝试）" in printed
    assert TOKEN not in printed


def test_handoff_exhausts_initial_plus_three_retries_and_reports_failure():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))
    relay_times = []

    def opener(request, timeout):
        assert workflow_name(request) == "relay.yml"
        relay_times.append(clock.wall)
        raise HTTPError(request.full_url, 500, f"token {TOKEN}", None, None)

    logs = []
    result = run_default_shift(clock, opener, logs, shift_seconds=60)

    assert relay_times == [
        bj(2026, 12, 28, 14, 57),
        bj(2026, 12, 28, 14, 57, 5),
        bj(2026, 12, 28, 14, 57, 10),
        bj(2026, 12, 28, 14, 57, 15),
    ]
    assert clock.sleeps == [30.0, 30.0, 5.0, 5.0, 5.0]
    assert result.reason == "shift_end"
    assert result.handoff.ok is False
    assert result.handoff.attempts == 4
    assert result.handoff.error == "HTTP 500"
    printed = "\n".join(logs)
    assert "第 4/4 次尝试，HTTP 500），重试已用尽" in printed
    assert "已重试 3 次" in printed and "错误" in printed
    assert TOKEN not in printed


def test_logs_never_include_token_even_if_exception_message_does():
    clock = FakeClock(bj(2026, 12, 28, 14, 56))

    def opener(request, timeout):
        raise RuntimeError(f"unexpected failure carrying {TOKEN}")

    logs = []
    result = run_default_shift(clock, opener, logs, shift_seconds=60)

    assert result.handoff.ok is False
    assert result.handoff.attempts == 4
    printed = "\n".join(logs)
    assert "RuntimeError" in printed
    assert TOKEN not in printed


def test_install_stop_handlers_sets_lock_free_flag_for_sigterm_and_sigint_then_restores():
    originals = {
        sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)
    }
    for sig in originals:
        stop_event = relay.StopFlag()
        previous = relay.install_stop_handlers(stop_event)
        try:
            handler = signal.getsignal(sig)
            assert callable(handler)
            assert handler is not originals[sig]
            handler(sig, None)
            assert stop_event.is_set()
        finally:
            relay.restore_stop_handlers(previous)
        assert signal.getsignal(sig) == originals[sig]


def test_default_wait_polls_with_lock_free_stop_flag_and_exits_early(monkeypatch):
    stop_event = relay.StopFlag()
    clock = [0.0]
    sleeps = []

    def fake_monotonic():
        return clock[0]

    def fake_sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds
        stop_event.set()

    monkeypatch.setattr(relay.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(relay.time, "sleep", fake_sleep)

    assert stop_event.is_set() is False
    relay._wait(10.0, stop_event=stop_event, sleep=None)
    assert stop_event.is_set() is True
    assert sleeps == [relay.STOP_POLL_SECONDS]
    assert clock[0] == relay.STOP_POLL_SECONDS


def test_main_rejects_missing_or_malformed_configuration_without_network(
    monkeypatch, capsys
):
    monkeypatch.setenv("GITHUB_REPOSITORY", "CNDYXM/zuel-info-hub")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_REF_NAME", raising=False)
    assert relay.main([]) == 2
    assert "GITHUB_TOKEN" in capsys.readouterr().out

    bad_token = "ghs_bad_secret_token\nX-Injected: 1"
    monkeypatch.setenv("GITHUB_TOKEN", bad_token)
    assert relay.main([]) == 2
    output = capsys.readouterr().out
    assert "GITHUB_TOKEN" in output
    assert "ghs_bad_secret_token" not in output

    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("GITHUB_REPOSITORY", "not a repo slug")
    assert relay.main([]) == 2
    assert "GITHUB_REPOSITORY" in capsys.readouterr().out

    monkeypatch.setenv("GITHUB_REPOSITORY", "CNDYXM/zuel-info-hub")
    monkeypatch.setenv("GITHUB_REF_NAME", "bad ref")
    assert relay.main([]) == 2
    output = capsys.readouterr().out
    assert "GITHUB_REF_NAME" in output
    assert TOKEN not in output


@pytest.mark.parametrize("handoff_ok, expected_code", [(True, 0), (False, 1)])
def test_main_passes_env_to_shift_and_maps_handoff_result_to_exit_code(
    monkeypatch, handoff_ok, expected_code
):
    seen = []

    def fake_run_shift(owner_repo, token, ref, *, stop_event, wake_now):
        seen.append((owner_repo, token, ref, stop_event, wake_now))
        handoff = relay.DispatchResult(
            "relay.yml",
            handoff_ok,
            1 if handoff_ok else relay.RELAY_DISPATCH_RETRIES + 1,
            None if handoff_ok else "HTTP 500",
        )
        return relay.ShiftResult("shift_end", 0, 0, handoff)

    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("GITHUB_REPOSITORY", "CNDYXM/zuel-info-hub")
    monkeypatch.delenv("GITHUB_REF_NAME", raising=False)
    monkeypatch.delenv("WAKE_NOW", raising=False)
    monkeypatch.setattr(relay, "run_shift", fake_run_shift)

    assert relay.main([]) == expected_code
    assert len(seen) == 1
    owner_repo, token, ref, stop_event, wake_now = seen[0]
    assert owner_repo == "CNDYXM/zuel-info-hub"
    assert token == TOKEN
    assert ref == "master"
    assert isinstance(stop_event, relay.StopFlag)
    assert stop_event.is_set() is False
    assert wake_now is False


def test_main_passes_wake_now_true_env_to_shift(monkeypatch):
    seen = []

    def fake_run_shift(owner_repo, token, ref, *, stop_event, wake_now):
        seen.append(wake_now)
        handoff = relay.DispatchResult("relay.yml", True, 1, None)
        return relay.ShiftResult("shift_end", 0, 0, handoff)

    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("GITHUB_REPOSITORY", "CNDYXM/zuel-info-hub")
    monkeypatch.setenv("WAKE_NOW", "true")
    monkeypatch.setattr(relay, "run_shift", fake_run_shift)

    assert relay.main([]) == 0
    assert seen == [True]


def _workflow_text():
    return RELAY_WORKFLOW_PATH.read_text(encoding="utf-8")


def _top_level_block(text, key):
    lines = text.splitlines()
    try:
        start = lines.index(f"{key}:")
    except ValueError as exc:
        raise AssertionError(f"workflow 缺少顶层键 {key}") from exc
    block = []
    for line in lines[start + 1 :]:
        if line and not line.startswith((" ", "\t", "#")):
            break
        block.append(line)
    return "\n".join(block)


def _entries(block):
    return [
        line.split("#", 1)[0].strip()
        for line in block.splitlines()
        if line.split("#", 1)[0].strip()
    ]


def test_relay_workflow_name_triggers_permissions_concurrency_and_timeout():
    text = _workflow_text()
    assert text.splitlines()[0] == "name: 巡览接力调度"

    on_block = _top_level_block(text, "on")
    assert re.search(r"(?m)^  workflow_dispatch:\s*(?:#.*)?$", on_block)
    dispatch_block = on_block.split("  schedule:", 1)[0]
    inputs_match = re.search(r"(?m)^    inputs:\s*$", dispatch_block)
    assert inputs_match is not None
    inputs_block = dispatch_block[inputs_match.end() :]
    assert re.findall(r"(?m)^      ([A-Za-z0-9_-]+):\s*$", inputs_block) == [
        "wake_now"
    ]
    wake_block = inputs_block[inputs_block.index("      wake_now:") :]
    assert re.search(r"(?m)^        description:\s*\S.+$", wake_block)
    assert re.search(r"(?m)^        required:\s*false\s*$", wake_block)
    assert re.search(r"(?m)^        default:\s*false\s*$", wake_block)
    assert re.search(r"(?m)^        type:\s*boolean\s*$", wake_block)
    crons = re.findall(r"^\s*-\s*cron:\s*['\"]([^'\"]+)['\"]", on_block, re.M)
    assert len(crons) == 1
    minute, hour, day, month, weekday = crons[0].split()
    assert re.fullmatch(r"\d+", minute)
    assert 1 <= int(minute) <= 59
    assert minute not in {"0", "20", "40"}
    assert hour == "*/6"
    assert [day, month, weekday] == ["*", "*", "*"]
    beijing_self_rescue_hours = sorted((value + 8) % 24 for value in (0, 6, 12, 18))
    assert beijing_self_rescue_hours == [2, 8, 14, 20]
    assert {((b - a) % 24) for a, b in zip(beijing_self_rescue_hours, beijing_self_rescue_hours[1:])} == {6}
    assert _entries(_top_level_block(text, "permissions")) == [
        "actions: write",
        "contents: read",
    ]
    assert "contents: write" not in text
    concurrency = _top_level_block(text, "concurrency")
    assert _entries(concurrency) == [
        "group: patrol-relay",
        "cancel-in-progress: false",
    ]
    assert "queue:" not in concurrency


def test_relay_workflow_job_checkout_env_and_script_wiring():
    text = _workflow_text()
    jobs_block = _top_level_block(text, "jobs")
    assert re.findall(r"(?m)^  ([A-Za-z0-9_-]+):\s*(?:#.*)?$", jobs_block) == ["relay"]
    relay_match = re.search(r"(?m)^  relay:\s*(?:#.*)?$", jobs_block)
    relay_block = jobs_block[relay_match.end() :]
    assert re.search(r"(?m)^    runs-on: ubuntu-24\.04\s*$", relay_block)
    assert re.search(r"(?m)^    timeout-minutes: 355\s*$", relay_block)
    assert "permissions:" not in relay_block
    timeout = int(re.search(r"timeout-minutes:\s*(\d+)", relay_block).group(1))
    assert 330 < timeout < 360
    assert timeout * 60 - relay.SHIFT_SECONDS >= 20 * 60

    checkout_at = relay_block.index("- name: 稀疏检出接力脚本")
    run_at = relay_block.index("- name: 运行接力班次")
    checkout_block = relay_block[checkout_at:run_at]
    run_block = relay_block[run_at:]
    assert "uses: actions/checkout@v4" in checkout_block
    assert re.search(r"(?m)^\s+sparse-checkout:\s*scripts/schedule_relay\.py\s*$", checkout_block)
    assert re.search(r"(?m)^\s+sparse-checkout-cone-mode:\s*false\s*$", checkout_block)
    assert re.search(r"(?m)^\s+persist-credentials:\s*false\s*$", checkout_block)
    assert "token:" not in checkout_block

    assert "GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}" in run_block
    assert "GITHUB_REPOSITORY: ${{ github.repository }}" in run_block
    assert re.search(r"(?m)^\s+GITHUB_REF_NAME:\s*['\"]?master['\"]?\s*$", run_block)
    assert "WAKE_NOW: ${{ inputs.wake_now || false }}" in run_block
    assert re.search(r"(?m)^\s+run:\s*python3 scripts/schedule_relay\.py\s*$", run_block)
    assert re.search(r"secrets\.(?!GITHUB_TOKEN\b)", text) is None
    assert "pull_request_target" not in text
