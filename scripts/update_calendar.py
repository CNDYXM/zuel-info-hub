"""从香港天文台（HKO）官方年度对照表生成前端的农历月首与二十四节气数据。

数据源（官方公开年表，覆盖 1901–2100）：
https://www.hko.gov.hk/en/gts/time/calendar/text/files/T{year}e.txt

用法：python scripts/update_calendar.py
生成：static/js/calendar-data.js（纯本地查询，页面运行时无需访问 HKO）
"""

from __future__ import annotations

import concurrent.futures as cf
import json
import re
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".scratch-calendar" / "hko"
OUTPUT = ROOT / "static" / "js" / "calendar-data.js"
YEARS = range(1901, 2101)
EPOCH = date(1901, 1, 1)
URL = "https://www.hko.gov.hk/en/gts/time/calendar/text/files/T{year}e.txt"
SOURCE = "Hong Kong Observatory (HKO) Gregorian-Lunar Calendar Conversion Tables"
BASE36 = "0123456789abcdefghijklmnopqrstuv"
MONTH_RE = re.compile(r"^(\d+)(?:st|nd|rd|th) Lunar month$", re.I)
CHINESE_TERMS = [
    "小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
    "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋", "处暑",
    "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至",
]


def fetch(year: int) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"T{year}e.txt"
    if path.exists() and path.stat().st_size > 10000:
        return path
    last_error = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(URL.format(year=year), headers={"User-Agent": "Mozilla/5.0 (zuel-info-hub calendar updater)"})
            with urllib.request.urlopen(req, timeout=35) as resp:
                text = resp.read().decode("utf-8", errors="replace")
            if not text.startswith(f"Gregorian-Lunar Calendar Conversion Table of {year}"):
                raise ValueError("unexpected HKO table header")
            path.write_text(text, encoding="utf-8")
            return path
        except Exception as exc:  # noqa: BLE001 - 重试后统一报告
            last_error = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f"下载 HKO {year} 年表失败: {type(last_error).__name__}: {last_error}")


def encode_month(month: int, leap: bool) -> str:
    return BASE36[(month - 1) * 2 + (1 if leap else 0)]


def main() -> None:
    started = time.time()
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        paths = dict(zip(YEARS, pool.map(fetch, YEARS)))
    print(f"已就绪 {len(paths)} 个官方年表（{time.time() - started:.1f}s）")

    # 1901 年表从农历十一月十一开始，1月20日才标注十二月月首；据此反推前一个月首为 1900-12-22。
    starts = [-10]
    codes = [encode_month(11, False)]
    seen_months = {11}
    term_days: list[str] = []
    term_names_order: list[str] | None = None
    official_terms: dict[tuple[int, int, int], str] = {}

    for year in YEARS:
        rows = []
        for raw in paths[year].read_text(encoding="utf-8").splitlines()[2:]:
            parts = re.split(r"\s{2,}", raw.strip())
            if len(parts) >= 3 and re.match(r"^\d{4}/\d{1,2}/\d{1,2}$", parts[0]):
                y, m, d = map(int, parts[0].split("/"))
                rows.append((date(y, m, d), parts[1].strip(), parts[3].strip() if len(parts) > 3 else ""))
        assert len(rows) in (365, 366), (year, len(rows))
        year_terms = []
        for day, lunar_field, term_field in rows:
            match = MONTH_RE.match(lunar_field)
            if match:
                month = int(match.group(1))
                if month == 1:
                    seen_months = set()
                leap = month in seen_months
                seen_months.add(month)
                offset = (day - EPOCH).days
                assert offset > starts[-1], (year, day)
                starts.append(offset)
                codes.append(encode_month(month, leap))
            if term_field:
                year_terms.append((day.month, day.day, term_field))
                official_terms[(day.year, day.month, day.day)] = term_field
        if len(year_terms) != 24:
            raise ValueError(f"HKO {year} 年节气数量异常: {len(year_terms)}")
        names_this_year = [name for _, _, name in year_terms]
        if term_names_order is None:
            term_names_order = names_this_year
        elif names_this_year != term_names_order:
            raise ValueError(f"HKO {year} 年节气名称/顺序变化")
        # 每年 24 个节气按公历月份顺序排列，每月两个；编码只存日，getJieqi 用月份直接定位
        for index, (month, day, _) in enumerate(year_terms):
            if month != index // 2 + 1:
                raise ValueError(f"HKO {year} 年节气月份异常: {year_terms[index]}")
            term_days.append(BASE36[day])

    # 校验月长均为 29/30 天，且覆盖到 2100-12-31
    end_offset = (date(2100, 12, 31) - EPOCH).days
    for index in range(len(starts) - 1):
        length = starts[index + 1] - starts[index]
        if length not in (29, 30):
            raise ValueError(f"农历月长异常: starts[{index}]={starts[index]}, length={length}")
    if not (0 <= end_offset - starts[-1] < 30):
        raise ValueError("官方月首数据未覆盖到 2100-12-31")

    # 用官方逐日农历日号反查生成数据，确保逐日回放 100% 一致
    def replay(day: date) -> tuple[int, bool, int]:
        offset = (day - EPOCH).days
        lo, hi = 0, len(starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if starts[mid] <= offset:
                lo = mid
            else:
                hi = mid - 1
        code = int(codes[lo], 36)
        return code // 2 + 1, bool(code & 1), offset - starts[lo] + 1

    mismatches = 0
    for year in YEARS:
        for raw in paths[year].read_text(encoding="utf-8").splitlines()[2:]:
            parts = re.split(r"\s{2,}", raw.strip())
            if not (len(parts) >= 3 and re.match(r"^\d{4}/\d{1,2}/\d{1,2}$", parts[0])):
                continue
            y, m, d = map(int, parts[0].split("/"))
            lunar_field = parts[1].strip()
            day = date(y, m, d)
            month, leap, dom = replay(day)
            match = MONTH_RE.match(lunar_field)
            if match:
                expected_month, expected_day = int(match.group(1)), 1
            elif lunar_field.isdigit():
                expected_month, expected_day = month, int(lunar_field)
            else:
                raise ValueError(f"无法解析 {year} 年农历列: {lunar_field!r}")
            if (month, dom) != (expected_month, expected_day):
                mismatches += 1
    if mismatches:
        raise ValueError(f"生成数据与官方逐日农历日号不一致: {mismatches} 天")

    # 校验节气表回放结果与官方节气逐一对应（HKO 英文节气名按顺序映射到中文）
    assert term_names_order is not None
    english_to_chinese = dict(zip(term_names_order, CHINESE_TERMS))
    for (y, m, d), english in official_terms.items():
        idx = (y - 1901) * 24 + (m - 1) * 2
        replayed = None
        for k in (0, 1):
            if int(term_days[idx + k], 36) == d:
                replayed = CHINESE_TERMS[(m - 1) * 2 + k]
        if replayed != english_to_chinese[english]:
            raise ValueError(f"节气回放不一致: {(y, m, d, english, replayed)}")

    codes_text = "".join(codes)
    terms_text = "".join(term_days)
    lines = [
        "/*!",
        " * 晓观潮 · 农历与二十四节气内置数据",
        " * 权威来源：香港天文台（HKO）官方 Gregorian-Lunar Calendar Conversion Tables",
        f" * 覆盖范围：1901–2100；农历月首 {len(starts) - 1} 个、节气 {len(term_days)} 个。",
        " * 本文件由 scripts/update_calendar.py 从官方年度对照表自动生成，请勿手工修改。",
        " */",
        "window.ZUEL_CALENDAR_DATA = {",
        f'  "source": {json.dumps(SOURCE)},',
        '  "coverage": [1901, 2100],',
        "  // 农历月首：自 1901-01-01 起的天数偏移。首项 -10 为 1900-12-22（据官方 1901 年表 1 月 1 日“十一月十一”反推）",
        '  "lunarStarts": [' + ",".join(str(x) for x in starts) + "],",
        "  // 每个农历月一个字符（base36）：(月份-1)*2 + 是否闰月",
        f'  "lunarMonthCodes": "{codes_text}",',
        "  // 1901–2100 每年 24 个字符，依次对应小寒…冬至；字符为 base36 的节气日（1–31）",
        f'  "solarTerms": "{terms_text}"',
        "};",
        "",
    ]
    OUTPUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"已生成 {OUTPUT.relative_to(ROOT)}：农历月首 {len(starts)} 条（含 1900 年种子），节气 {len(term_days)} 条，逐日回放一致")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"生成失败: {exc}", file=sys.stderr)
        raise
