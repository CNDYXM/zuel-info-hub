"""用 Node 执行前端真实函数，验证官方年表生成结果与 API 返回归一化。"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _calendar_results():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    script = r"""
const fs = require('fs');
global.window = {};
require(process.argv[1]);
const data = window.ZUEL_CALENDAR_DATA;
const src = fs.readFileSync(process.argv[2], 'utf8');
const start = src.indexOf('// ── 农历与二十四节气');
const end = src.indexOf('// ── 本地农历与节气', start);
const pure = src.slice(start, end);
const ns = src.indexOf('function normalizeOfficialLunar(payload)');
const ne = src.indexOf('function readOfficialLunarCache', ns);
const normalize = src.slice(ns, ne);
const api = new Function(pure + '\n' + normalize + '; return {getLunar, getJieqi, normalizeOfficialLunar};')();
const lunarDates = [
  '1901-01-01','2026-12-25','2026-02-17','2025-07-25','2023-03-22',
  '1933-07-22','1933-07-23','1996-07-15','1996-07-16','1996-09-12','1996-09-13',
  '2057-09-28','2060-04-30','2097-08-07','2100-12-31','1900-12-31','2101-01-01','2026-02-30'
];
const lunar = {};
for (const ds of lunarDates) {
  const [y,m,d] = ds.split('-').map(Number);
  lunar[ds] = api.getLunar(y,m,d);
}
const terms = {};
for (const ds of ['2026-12-22','2026-12-07','2026-02-17','2026-02-18','1912-11-22','1912-11-23','1913-09-24','1917-12-07','1927-09-08','1928-06-21','1979-01-21','1900-01-01','2101-01-01']) {
  const [y,m,d] = ds.split('-').map(Number);
  terms[ds] = api.getJieqi(y,m,d);
}
const norm = [
  [{LunarDate:'十一月十七'}, '冬月十七'],
  [{LunarDate:'十二月廿三'}, '腊月廿三'],
  [{LunarDate:'閏六月初一'}, '闰六月初一'],
  [{LunarDate:'正月初一'}, '正月初一'],
  [{LunarDate:'十月三十'}, '十月三十'],
  [{LunarDate:'Not Available'}, null],
  [{}, null], [null, null],
  [{LunarDate:'十一月三十一'}, null],
  [{LunarDate:'閏十三月初一'}, null],
  [{LunarDate:'十一月十七<script>'}, null],
].map(([payload, expected]) => ({payload, expected, actual: api.normalizeOfficialLunar(payload)}));
console.log(JSON.stringify({data, lunar, terms, norm}));
"""
    out = subprocess.run(
        [node, "-e", script, str(ROOT / "static/js/calendar-data.js"), str(ROOT / "static/js/index.js")],
        capture_output=True, text=True, encoding="utf-8", check=True, timeout=20,
    )
    return json.loads(out.stdout)


def test_generated_data_metadata_and_size():
    data = _calendar_results()["data"]
    assert "Hong Kong Observatory" in data["source"]
    assert data["coverage"] == [1901, 2100]
    assert len(data["lunarStarts"]) == len(data["lunarMonthCodes"]) == 2475
    assert len(data["solarTerms"]) == 200 * 24
    assert data["lunarStarts"][:3] == [-10, 19, 49]  # 1900-12-22、1901-01-20、1901-02-19


def test_lunar_dates_follow_hko_official_tables_including_previous_disputed_boundaries():
    lunar = _calendar_results()["lunar"]
    expected = {
        "1901-01-01": "冬月十一",
        "2026-12-25": "冬月十七",
        "2026-02-17": "正月初一",
        "2025-07-25": "闰六月初一",
        "2023-03-22": "闰二月初一",
        # 以下边界是旧位掩码表相对 HKO 官方年表偏差一天的日期，现应全部以官方为准
        "1933-07-22": "闰五月三十",
        "1933-07-23": "六月初一",
        "1996-07-15": "五月三十",
        "1996-07-16": "六月初一",
        "1996-09-12": "七月三十",
        "1996-09-13": "八月初一",
        "2057-09-28": "九月初一",
        "2060-04-30": "四月初一",
        "2097-08-07": "七月初一",
    }
    for day, label in expected.items():
        assert lunar[day] == label, day
    assert lunar["2100-12-31"] != ""
    assert lunar["1900-12-31"] == "" and lunar["2101-01-01"] == "" and lunar["2026-02-30"] == ""


def test_solar_terms_follow_hko_official_tables_including_six_boundary_fixes():
    terms = _calendar_results()["terms"]
    expected = {
        "2026-12-22": "冬至", "2026-12-07": "大雪", "2026-02-17": "", "2026-02-18": "雨水",
        "1912-11-22": "", "1912-11-23": "小雪",
        "1913-09-24": "秋分", "1917-12-07": "大雪", "1927-09-08": "白露", "1928-06-21": "夏至", "1979-01-21": "大寒",
        "1900-01-01": "", "2101-01-01": "",
    }
    for day, name in expected.items():
        assert terms[day] == name, day


def test_official_api_payload_normalization_and_validation():
    for item in _calendar_results()["norm"]:
        assert item["actual"] == item["expected"], item["payload"]
