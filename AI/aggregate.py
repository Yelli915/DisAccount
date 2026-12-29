"""일별 집계 실행 파일. 적재(AI/ingest.py) 뒤에 실행한다.

uv run python AI/aggregate.py hi_small
"""

import argparse
import sys
from pathlib import Path

from src.data.daily import DailyError, build_daily
from src.data.ingest import dataset_paths

DATA_DIR = Path(__file__).resolve().parent / "data"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="거래를 일별로 집계합니다.")
    parser.add_argument("dataset", choices=["hi_small", "hi_medium", "hi_large"])
    parser.add_argument("--memory-limit", default="4GB", help="DuckDB 최대 메모리 (기본 4GB)")
    args = parser.parse_args()

    if not (dataset_paths(DATA_DIR, args.dataset)["processed"] / "accounts.parquet").is_file():
        print(
            f"적재된 데이터가 없습니다. 먼저 실행하세요: uv run python AI/ingest.py {args.dataset}",
            file=sys.stderr,
        )
        return 1
    try:
        report = build_daily(DATA_DIR, args.dataset, memory_limit=args.memory_limit)
    except DailyError as error:
        print(f"집계 실패: {error}", file=sys.stderr)
        return 1

    print(f"[{args.dataset}] 집계 완료 ({report['seconds']}초, {report['parquet_mb']}MB)")
    for label, result in report["checks"].items():
        print(f"  {label}: {result}")
    for table, count in report["rows"].items():
        print(f"  {table}: {count:,}행")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
