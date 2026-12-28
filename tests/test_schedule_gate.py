"""验证调度门控的目标档、跨日边界、线上判定、缓存请求与 fail-open。"""
import json
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

from scripts import schedule_gate as gate


def bj(year, month, day, hour, minute=0, second=0):
    return datetime(year, month, day, hour, minute, second, tzinfo=gate.BEIJING)


def run_gate(now, last_update, event_name="schedule"):
    calls = []

    def fetch():
        calls.append(True)
        return last_update

    decision = gate.decide(event_name, now, fetch)
    return decision, calls


@pytest.mark.parametrize(
    "now, expected",
    [
        (bj(2026, 12, 28, 0, 0), bj(2026, 12, 27, 23, 0)),
        (bj(2026, 12, 28, 0, 59, 59), bj(2026, 12, 27, 23, 0)),
        (bj(2026, 12, 28, 1, 0), bj(2026, 12, 28, 1, 0)),
        (bj(2026, 12, 28, 2, 59, 59), bj(2026, 12, 28, 1, 0)),
        (bj(2026, 12, 28, 3, 0), bj(2026, 12, 28, 3, 0)),
        (bj(2026, 12, 28, 7, 0), bj(2026, 12, 28, 7, 0)),
        (bj(2026, 12, 28, 8, 0), bj(2026, 12, 28, 8, 0)),
        (bj(2026, 12, 28, 12, 30), bj(2026, 12, 28, 12, 0)),
        (bj(2026, 12, 28, 17, 59, 59), bj(2026, 12, 28, 17, 0)),
        (bj(2026, 12, 28, 18, 0), bj(2026, 12, 28, 17, 0)),
        (bj(2026, 12, 28, 18, 59, 59), bj(2026, 12, 28, 17, 0)),
        (bj(2026, 12, 28, 19, 0), bj(2026, 12, 28, 19, 0)),
        (bj(2026, 12, 28, 20, 0), bj(2026, 12, 28, 19, 0)),
        (bj(2026, 12, 28, 21, 0), bj(2026, 12, 28, 21, 0)),
        (bj(2026, 12, 28, 22, 30), bj(2026, 12, 28, 21, 0)),
        (bj(2026, 12, 28, 23, 0), bj(2026, 12, 28, 23, 0)),
        (bj(2026, 12, 28, 23, 59, 59), bj(2026, 12, 28, 23, 0)),
    ],
)
def test_latest_target_follows_beijing_schedule_including_exact_boundaries(now, expected):
    assert gate.latest_target(now) == expected


def test_latest_target_uses_fixed_beijing_time_not_runner_timezone():
    # UTC 仍是 12 月 27 日，北京已是 12 月 28 日凌晨。
    assert gate.latest_target(datetime(2026, 12, 27, 16, 30, tzinfo=timezone.utc)) == bj(2026, 12, 27, 23, 0)
    assert gate.latest_target(datetime(2026, 12, 28, 5, 25, tzinfo=timezone.utc)) == bj(2026, 12, 28, 13, 0)
    with pytest.raises(ValueError):
        gate.latest_target(datetime(2026, 12, 28, 13, 0))


def test_latest_target_crosses_year_boundary():
    assert gate.latest_target(bj(2027, 1, 1, 0, 30)) == bj(2026, 12, 31, 23, 0)
    assert gate.latest_target(bj(2027, 1, 1, 1, 0)) == bj(2027, 1, 1, 1, 0)


@pytest.mark.parametrize(
    "now, last_update, expected_run",
    [
        (bj(2026, 12, 28, 13, 25), "2026-12-28 13:04", False),
        # 分钟精度的 last_update 恰好等于整点目标档也算已覆盖。
        (bj(2026, 12, 28, 13, 0), "2026-12-28 13:00", False),
        (bj(2026, 12, 28, 13, 25), "2026-12-28 12:59", True),
        # 线上实测：13:18 时 API 仍停留在 08:24，必须继续构建。
        (bj(2026, 12, 28, 13, 25), "2026-12-28 08:24", True),
        # 排队把 08:00 主触发拖到 08:23：看实际启动时刻的最近目标档，而不是 cron 的 :00。
        (bj(2026, 12, 28, 8, 23), "2026-12-28 07:59", True),
        (bj(2026, 12, 28, 8, 23), "2026-12-28 08:00", False),
        # 08:40 备用被拖到 09:05 时，它应补 09:00，而不是拿 08:xx 的旧成功跳过。
        (bj(2026, 12, 28, 9, 5), "2026-12-28 08:45", True),
        (bj(2026, 12, 28, 9, 5), "2026-12-28 09:01", False),
        # 午夜后的迟到重试仍服务前一天 23:00 目标档。
        (bj(2026, 12, 28, 0, 30), "2026-12-27 23:05", False),
        (bj(2026, 12, 28, 0, 30), "2026-12-27 22:59", True),
        # 跨年：去年 23:xx 的成功不能覆盖新年 01:00。
        (bj(2027, 1, 1, 0, 30), "2026-12-31 23:05", False),
        (bj(2027, 1, 1, 1, 0), "2027-01-01 00:59", True),
        (bj(2027, 1, 1, 1, 0), "2027-01-01 01:00", False),
    ],
)
def test_schedule_is_covered_only_by_success_at_or_after_latest_target(now, last_update, expected_run):
    decision, calls = run_gate(now, last_update)
    assert decision.should_run is expected_run
    assert calls == [True]
    assert decision.target == gate.latest_target(now)
    assert decision.last_update == gate.parse_last_update(last_update)


@pytest.mark.parametrize("event_name", ["workflow_dispatch", "push", ""])
def test_non_scheduled_events_always_run_without_touching_api(event_name):
    def must_not_fetch():
        raise AssertionError("非 schedule 事件不应读取线上 API")

    decision = gate.decide(event_name, bj(2026, 12, 28, 13, 25), must_not_fetch)
    assert decision.should_run is True
    assert "始终执行" in decision.reason
    assert decision.target is None and decision.last_update is None


@pytest.mark.parametrize("error", [TimeoutError("slow"), OSError("network down"), ValueError("bad json")])
def test_api_fetch_failure_fails_open(error):
    now = bj(2026, 12, 28, 13, 25)

    def broken_fetch():
        raise error

    decision = gate.decide("schedule", now, broken_fetch)
    assert decision.should_run is True
    assert decision.target == bj(2026, 12, 28, 13, 0)
    assert decision.last_update is None
    assert "fail-open" in decision.reason


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "   ",
        "2026-12-28 13:04:00",
        "2026-12-28T13:04",
        "2026-12-28 13:04 ",
        "2026-12-28 13:04\n",
        "2026-02-30 13:04",
        "2026-13-28 13:04",
        "2026-12-28 24:00",
        "2026-12-28 8:24",
        123,
        ["2026-12-28 13:04"],
        {"last_update": "2026-12-28 13:04"},
    ],
)
def test_missing_or_malformed_last_update_never_skips(value):
    assert gate.parse_last_update(value) is None
    decision, _ = run_gate(bj(2026, 12, 28, 13, 25), value)
    assert decision.should_run is True
    assert decision.last_update is None
    assert "fail-open" in decision.reason


@pytest.mark.parametrize(
    "last_update, expected_run",
    [
        ("2026-12-28 13:25", False),
        ("2026-12-28 13:30", False),
        ("2026-12-28 13:31", True),
        ("2026-12-29 13:00", True),
        ("2099-01-01 00:00", True),
    ],
)
def test_future_timestamp_allowed_only_within_clock_tolerance(last_update, expected_run):
    decision, _ = run_gate(bj(2026, 12, 28, 13, 25), last_update)
    assert decision.should_run is expected_run
    if expected_run:
        assert "晚于当前时间超过 5 分钟" in decision.reason


def test_future_tolerance_compares_instant_across_utc_and_beijing():
    now = bj(2026, 12, 28, 13, 25)
    inside = datetime(2026, 12, 28, 5, 30, tzinfo=timezone.utc).astimezone(gate.BEIJING)
    decision, _ = run_gate(now, inside.strftime("%Y-%m-%d %H:%M"))
    assert decision.should_run is False
    outside = datetime(2026, 12, 28, 5, 31, tzinfo=timezone.utc).astimezone(gate.BEIJING)
    decision, _ = run_gate(now, outside.strftime("%Y-%m-%d %H:%M"))
    assert decision.should_run is True


class FakeResponse:
    def __init__(self, body, status=200):
        self.body = body
        self.status = status
        self.read_sizes = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.closed = True
        return False

    def read(self, amount=-1):
        self.read_sizes.append(amount)
        return self.body[:amount]


def test_fetch_reads_last_update_with_nonce_no_cache_and_size_cap():
    response = FakeResponse(
        json.dumps(
            {
                "last_update": "2026-12-28 13:04",
                # 这些字段是上次构建时写死的快照，门控不得用它们判断新鲜度。
                "age_hours": 0.0,
                "is_stale": False,
                "data_status": "fresh",
            }
        ).encode("utf-8")
    )
    calls = []

    def opener(request, timeout):
        calls.append((request, timeout))
        return response

    result = gate.fetch_last_update(
        "https://example.test/zuel-info-hub/api/articles?days=1&_schedule_gate=stale",
        timeout=3.5,
        opener=opener,
    )
    assert result == "2026-12-28 13:04"
    assert response.closed is True
    assert response.read_sizes == [gate.MAX_RESPONSE_BYTES + 1]

    request, timeout = calls[0]
    assert timeout == 3.5
    assert request.get_method() == "GET"
    assert request.get_header("Cache-control") == "no-cache"
    assert request.get_header("Pragma") == "no-cache"
    assert request.get_header("Accept") == "application/json"
    parts = urlsplit(request.full_url)
    assert parts.scheme == "https" and parts.netloc == "example.test"
    assert parts.path == "/zuel-info-hub/api/articles"
    query = parse_qs(parts.query)
    assert query["days"] == ["1"]
    assert len(query["_schedule_gate"]) == 1
    assert query["_schedule_gate"][0] != "stale"
    assert len(query["_schedule_gate"][0]) == 16


def test_build_request_url_preserves_query_and_uses_fresh_cache_busting_nonce():
    first = gate.build_request_url("https://example.test/api/articles?days=1")
    second = gate.build_request_url("https://example.test/api/articles?days=1")
    assert first != second
    assert parse_qs(urlsplit(first).query)["days"] == ["1"]
    assert parse_qs(urlsplit(second).query)["days"] == ["1"]


def test_fetch_does_not_trust_payload_fields_other_than_last_update():
    body = json.dumps({"age_hours": 0.0, "is_stale": False, "data_status": "fresh"}).encode("utf-8")

    def opener(request, timeout):
        return FakeResponse(body)

    assert gate.fetch_last_update("https://example.test/api/articles", opener=opener) is None


@pytest.mark.parametrize(
    "body, status, message",
    [
        (b"{}", 503, "HTTP 503"),
        (b"<html>not json</html>", 200, None),
        (b"[]", 200, "不是对象"),
        (b"null", 200, "不是对象"),
        (b"\xff\xfe", 200, None),
    ],
)
def test_fetch_rejects_bad_responses_for_upstream_fail_open(body, status, message):
    def opener(request, timeout):
        return FakeResponse(body, status=status)

    with pytest.raises((ValueError, UnicodeError), match=message):
        gate.fetch_last_update("https://example.test/api/articles", opener=opener)


def test_fetch_rejects_oversized_response(monkeypatch):
    monkeypatch.setattr(gate, "MAX_RESPONSE_BYTES", 32)
    response = FakeResponse(b"x" * 33)

    def opener(request, timeout):
        return response

    with pytest.raises(ValueError, match="大小上限"):
        gate.fetch_last_update("https://example.test/api/articles", opener=opener)


def test_main_appends_false_after_workflow_default_for_covered_schedule(tmp_path, monkeypatch, capsys):
    output = tmp_path / "github_output"
    output.write_text("should_run=true\n", encoding="utf-8")
    seen = []

    def fake_fetch(api_url, timeout):
        seen.append((api_url, timeout))
        return "2026-12-28 13:04"

    monkeypatch.setattr(gate, "fetch_last_update", fake_fetch)
    rc = gate.main(
        [
            "--event-name",
            "schedule",
            "--api-url",
            "https://example.test/api/articles",
            "--timeout",
            "2.5",
            "--now",
            "2026-12-28T13:25:00+08:00",
            "--github-output",
            str(output),
        ]
    )
    assert rc == 0
    # GitHub Actions 解析同名输出时以后写入的值为准：默认 true 被脚本的 false 覆盖。
    assert output.read_text(encoding="utf-8") == "should_run=true\nshould_run=false\n"
    assert seen == [("https://example.test/api/articles", 2.5)]
    printed = capsys.readouterr().out
    assert "should_run=false" in printed and "target=2026-12-28 13:00" in printed
    assert "last_update=2026-12-28 13:04" in printed


@pytest.mark.parametrize("event_name", ["workflow_dispatch", "push"])
def test_main_non_schedule_event_keeps_true_without_fetch(tmp_path, monkeypatch, event_name):
    output = tmp_path / "github_output"
    output.write_text("should_run=true\n", encoding="utf-8")

    def must_not_fetch(api_url, timeout):
        raise AssertionError("非 schedule 事件不应读取线上 API")

    monkeypatch.setattr(gate, "fetch_last_update", must_not_fetch)
    rc = gate.main(
        [
            "--event-name",
            event_name,
            "--now",
            "2026-12-28T05:25:00+00:00",
            "--github-output",
            str(output),
        ]
    )
    assert rc == 0
    assert output.read_text(encoding="utf-8") == "should_run=true\nshould_run=true\n"


def test_main_fetch_failure_and_bad_clock_both_fail_open(tmp_path, monkeypatch, capsys):
    def broken_fetch(api_url, timeout):
        raise TimeoutError("timed out")

    monkeypatch.setattr(gate, "fetch_last_update", broken_fetch)
    for index, now_text in enumerate(("2026-12-28T13:25:00+08:00", "not-a-timestamp")):
        output = tmp_path / f"out-{index}"
        output.write_text("should_run=true\n", encoding="utf-8")
        rc = gate.main(
            [
                "--event-name",
                "schedule",
                "--now",
                now_text,
                "--github-output",
                str(output),
            ]
        )
        assert rc == 0
        assert output.read_text(encoding="utf-8") == "should_run=true\nshould_run=true\n"
    printed = capsys.readouterr().out
    assert printed.count("should_run=true") == 2
    assert "fail-open" in printed and "TimeoutError" in printed and "ValueError" in printed


def test_main_returns_nonzero_if_output_unwritable_so_workflow_default_remains(tmp_path, capsys):
    output = tmp_path / "missing-dir" / "github_output"
    rc = gate.main(["--event-name", "workflow_dispatch", "--github-output", str(output)])
    assert rc == 1
    assert "GITHUB_OUTPUT" in capsys.readouterr().err
