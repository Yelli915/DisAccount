"""원본 CSV 적재 실행 파일.

uv run python AI/ingest.py hi_small
"""

import argparse
import sys
from pathlib import Path

from src.data.ingest import IngestError, ingest

DATA_DIR = Path(__file__).resolve().parent / "data"
SOURCES = {
    "hi_small": "HI-Small_Trans.csv",
    "hi_medium": "HI-Medium_Trans.csv",
    "hi_large": "HI-Large_Trans.csv",
}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="IBM AML 거래 CSV를 Parquet로 적재합니다.")
    parser.add_argument("dataset", choices=SOURCES)
    parser.add_argument("--memory-limit", default="4GB", help="DuckDB 최대 메모리 (기본 4GB)")
    parser.add_argument("--overwrite", action="store_true", help="기존 적재 결과를 다시 만듭니다")
    args = parser.parse_args()

    csv_path = DATA_DIR / "raw" / SOURCES[args.dataset]
    if not csv_path.is_file():
        print(f"원본 파일이 없습니다: {csv_path}", file=sys.stderr)
        return 1
    try:
        report = ingest(
            csv_path,
            DATA_DIR,
            args.dataset,
            memory_limit=args.memory_limit,
            overwrite=args.overwrite,
        )
    except IngestError as error:
        print(f"적재 실패: {error}", file=sys.stderr)
        return 1

    print(f"[{args.dataset}] 적재 완료 ({report['seconds']}초, {report['parquet_mb']}MB)")
    for label, result in report["checks"].items():
        print(f"  {label}: {result}")
    for label, value in report["quality"].items():
        print(f"  {label}: {value}")
    print("  날짜        거래      세탁")
    for day in report["daily"]:
        print(f"  {day['date']}  {day['transactions']:>9,}  {day['laundering']:>6,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
