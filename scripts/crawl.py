"""批处理抓取入口：供 GitHub Actions 或本机计划任务调用。"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import SOURCES  # noqa: E402
from spiders.zuel_spider import run_spider  # noqa: E402


def main():
    db_path = ROOT / "data" / "articles.json"
    started = time.time()
    report = run_spider(SOURCES, str(db_path))
    print("\n===== 巡览报告 =====")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"总耗时 {time.time() - started:.1f}s")
    if not report.get("ok"):
        print("巡览未达到健康阈值，保留原有缓存并终止发布。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
